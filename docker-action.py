#!/usr/bin/env python3
import grp
import gzip
import hashlib
import json
import os
import re
import shlex
import shutil
import sqlite3
import socketserver
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path

SOCKET = "/run/server-dashboard/docker-action.sock"
CHECKER = "/usr/local/sbin/server-dashboard-docker-updates.py"
VERSIONS = Path("/var/www/server-dashboard/docker-updates.json")
LOG = Path("/var/lib/server-dashboard/docker-actions.log")
COMPOSE_BACKUPS = Path("/var/lib/server-dashboard/compose-backups")
BACKUP_ROOT = Path(os.environ.get("MIURA_DOCKER_BACKUP_DIR", "/var/backups/miura-docker"))
BACKUP_CONFIG = Path(os.environ.get("MIURA_DOCKER_BACKUP_CONFIG", "/etc/spanish-empire-panel/docker-backups.json"))
RECOVERY_DIR = Path(os.environ.get("MIURA_DOCKER_RECOVERY_DIR", "/var/lib/server-dashboard/docker-recovery"))
RECOVERY_LABEL = "Recuperación manual requerida"
HEALTH_TIMEOUT_DEFAULT = 180
BACKUP_STRATEGIES = ("sqlite", "postgres", "mariadb", "none")

DOCKER_BIN = shutil.which("docker") or "/usr/bin/docker"
WEB_GROUP = "server-dashboard-read"
PROJECT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,62}\Z")
SERVICE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")

CONFIG_FILE = Path("/etc/server-dashboard.conf")


def load_dashboard_config():
    config = {}
    try:
        for raw in CONFIG_FILE.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            config[key.strip()] = value.strip().strip('"').strip("'")
    except OSError:
        pass
    return config


def configured_compose_roots():
    raw = load_dashboard_config().get("DASHBOARD_COMPOSE_ROOTS", "/srv")
    roots = []
    for item in raw.split(":"):
        item = item.strip()
        if not item:
            continue
        try:
            p = Path(item).resolve()
        except Exception:
            continue
        if p.is_dir():
            roots.append(p)
    return roots


def path_under_allowed_root(path):
    try:
        target = Path(path).resolve()
    except Exception:
        return False
    for root in configured_compose_roots():
        try:
            target.relative_to(root)
            return True
        except ValueError:
            continue
    return False


def backup_config_path():
    return Path(os.environ.get("MIURA_DOCKER_BACKUP_CONFIG", str(BACKUP_CONFIG)))


def backup_root():
    return Path(os.environ.get("MIURA_DOCKER_BACKUP_DIR", str(BACKUP_ROOT)))


def _health_timeout():
    try:
        value = int(load_dashboard_config().get(
            "DASHBOARD_DOCKER_HEALTH_TIMEOUT", str(HEALTH_TIMEOUT_DEFAULT)
        ))
    except (TypeError, ValueError):
        value = HEALTH_TIMEOUT_DEFAULT
    return value if value > 0 else HEALTH_TIMEOUT_DEFAULT


def _sanitize_error(text, secrets=()):
    out = str(text or "")
    for secret in secrets:
        if secret:
            out = out.replace(str(secret), "***")
    return out[-1800:]


def _container_env(name):
    j = docker_inspect(name)
    values = {}
    for item in ((j.get("Config") or {}).get("Env") or []):
        if isinstance(item, str) and "=" in item:
            key, value = item.split("=", 1)
            values[key] = value
    return values


def _check_free_space(path, required):
    try:
        st = os.statvfs(path)
    except OSError as exc:
        raise RuntimeError(f"No se puede comprobar espacio libre en {path}: {exc}")
    free = st.f_bavail * st.f_frsize
    if free < required:
        raise RuntimeError(
            f"Espacio insuficiente para backup en {path}: "
            f"libres={free // (1024 * 1024)} MiB, necesarios≈{required // (1024 * 1024)} MiB"
        )


def _load_backup_specs():
    path = backup_config_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RuntimeError(
            f"Actualización bloqueada: no existe {path} con una estrategia de backup fiable"
        )
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"Actualización bloqueada: configuración de backups inválida: {exc}")
    if not isinstance(raw, dict) or not isinstance(raw.get("containers", {}), dict):
        raise RuntimeError("Actualización bloqueada: configuración de backups inválida")
    return raw.get("containers") or {}


def _validate_backup_spec(name, spec):
    if not isinstance(spec, dict):
        raise RuntimeError(f"Estrategia de backup inválida para {name}")
    strategy = str(spec.get("strategy") or "").strip().lower()
    if strategy not in BACKUP_STRATEGIES:
        raise RuntimeError(f"Estrategia de backup no soportada para {name}: {strategy or 'vacía'}")
    if strategy == "none":
        if spec.get("acknowledge") is not True:
            raise RuntimeError(
                f"La estrategia none de {name} requiere acknowledge=true explícito"
            )
        return strategy, spec
    if strategy == "sqlite":
        path = spec.get("path")
        if not isinstance(path, str) or not path:
            raise RuntimeError(f"La estrategia sqlite de {name} requiere path")
        src = Path(path)
        if not src.is_absolute():
            raise RuntimeError(f"La ruta sqlite de {name} debe ser absoluta")
        try:
            src = src.resolve(strict=True)
        except OSError as exc:
            raise RuntimeError(f"Ruta sqlite de {name} no disponible: {exc}")
        if not src.is_file():
            raise RuntimeError(f"La ruta sqlite de {name} no es un archivo regular")
        spec = dict(spec)
        spec["path"] = str(src)
        return strategy, spec
    if strategy in ("postgres", "mariadb"):
        if not isinstance(spec.get("database"), str) or not re.fullmatch(
            r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", spec["database"]
        ):
            raise RuntimeError(f"La estrategia {strategy} de {name} requiere database")
        if not isinstance(spec.get("user"), str) or not re.fullmatch(
            r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", spec["user"]
        ):
            raise RuntimeError(f"La estrategia {strategy} de {name} requiere user")
        password_env = spec.get("password_env")
        if password_env is not None and (
            not isinstance(password_env, str)
            or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", password_env)
        ):
            raise RuntimeError(f"password_env inválido en {name}")
        container = spec.get("container") or name
        if not isinstance(container, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", container):
            raise RuntimeError(f"Contenedor de backup inválido en {name}")
        spec = dict(spec)
        spec["container"] = container
        return strategy, spec
    raise RuntimeError(f"Estrategia de backup no soportada para {name}")


def _writable_mounts(container):
    mounts = []
    for item in (container or {}).get("Mounts") or []:
        if not isinstance(item, dict) or item.get("RW") is False:
            continue
        source = item.get("Source")
        destination = item.get("Destination")
        if isinstance(source, str) and source and isinstance(destination, str) and destination:
            mounts.append(item)
    return mounts


def validate_backup_coverage(name, strategy, spec, container):
    """Reject strategies that do not cover the writable persistent data.

    A database dump only covers one logical database; a SQLite backup only
    covers the selected database file. Other writable mounts or files in the
    same mount are not covered and therefore block an automatic update.
    """
    mounts = _writable_mounts(container)
    if strategy == "none":
        if mounts:
            details = ", ".join(str(m.get("Destination")) for m in mounts)
            raise RuntimeError(
                f"la estrategia none no cubre datos persistentes del contenedor {name}: {details}"
            )
        return {"writable_mounts": [], "covered": []}
    if strategy == "sqlite":
        db_path = Path(spec["path"]).resolve(strict=True)
        resolved_mounts = []
        for mount in mounts:
            try:
                source = Path(mount["Source"]).resolve(strict=True)
            except OSError as exc:
                raise RuntimeError(
                    f"no se puede verificar la cobertura sqlite de {name} en "
                    f"{mount.get('Destination')}: {exc}"
                )
            resolved_mounts.append((mount, source))
        matched = [
            (mount, source) for mount, source in resolved_mounts
            if db_path == source or source in db_path.parents
        ]
        if matched:
            primary_source = max((source for _mount, source in matched),
                                 key=lambda value: len(str(value)))
            primary = [(mount, source) for mount, source in matched if source == primary_source]
            uncovered_mounts = [
                mount for mount, source in resolved_mounts if source != primary_source
            ]
            matched = primary
        else:
            uncovered_mounts = [mount for mount, _source in resolved_mounts]
        if not matched:
            raise RuntimeError(
                f"la base sqlite de {name} no está dentro de un montaje persistente "
                "con escritura del contenedor; la copia no cubriría los datos afectados"
            )
        if uncovered_mounts:
            details = ", ".join(str(m.get("Destination")) for m in uncovered_mounts)
            raise RuntimeError(
                f"la estrategia sqlite de {name} no cubre los montajes persistentes: {details}"
            )
        allowed_files = {
            db_path,
            Path(str(db_path) + "-wal"),
            Path(str(db_path) + "-shm"),
            Path(str(db_path) + "-journal"),
        }
        for mount, source in matched:
            if not source.exists():
                raise RuntimeError(
                    f"no se puede verificar el contenido del montaje {mount.get('Destination')} de {name}"
                )
            if source.is_file():
                if source != db_path:
                    raise RuntimeError(f"la ruta sqlite de {name} no coincide con el archivo montado")
                continue
            if not source.is_dir():
                raise RuntimeError(f"el montaje sqlite de {name} no es un archivo ni un directorio")
            allowed_dirs = {source}
            parent = db_path.parent
            while parent == source or source in parent.parents:
                allowed_dirs.add(parent)
                if parent == source:
                    break
                parent = parent.parent
            extras = []
            for path in source.rglob("*"):
                if path in allowed_files or path in allowed_dirs:
                    continue
                extras.append(str(path.relative_to(source)))
                if len(extras) >= 8:
                    break
            if extras:
                raise RuntimeError(
                    f"la estrategia sqlite de {name} solo copia {db_path.name}; "
                    f"hay datos no cubiertos en {mount.get('Destination')}: "
                    + ", ".join(extras)
                )
        return {
            "writable_mounts": [m.get("Destination") for m in mounts],
            "covered": [str(db_path)],
        }
    if strategy in ("postgres", "mariadb"):
        if mounts:
            details = ", ".join(str(m.get("Destination")) for m in mounts)
            raise RuntimeError(
                f"la estrategia {strategy} de {name} solo cubre la base "
                f"{spec.get('database')} del contenedor {spec.get('container')}; "
                f"el contenedor tiene datos persistentes no cubiertos: {details}"
            )
        return {
            "writable_mounts": [],
            "covered": [f"{spec.get('container')}:{spec.get('database')}"],
        }
    raise RuntimeError(f"Estrategia de cobertura no soportada para {name}: {strategy}")


def _stream_command_gzip(cmd, destination, timeout, secret="", env=None):
    destination = Path(destination)
    timed_out = {"value": False}
    with tempfile.TemporaryFile() as err_file:
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=err_file, env=env
        )
        def _kill():
            timed_out["value"] = True
            try:
                proc.kill()
            except OSError:
                pass
        timer = threading.Timer(timeout, _kill)
        timer.daemon = True
        timer.start()
        try:
            with gzip.open(destination, "wb", compresslevel=3) as out:
                while True:
                    block = proc.stdout.read(1024 * 1024)
                    if not block:
                        break
                    out.write(block)
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise RuntimeError("Backup excedió el tiempo máximo permitido")
            if timed_out["value"]:
                raise RuntimeError("Backup excedió el tiempo máximo permitido")
            err_file.seek(0)
            err = err_file.read().decode("utf-8", errors="replace")
            if proc.returncode != 0:
                raise RuntimeError(_sanitize_error(err or "comando de backup falló", (secret,)))
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            try:
                proc.stdout.close()
            except OSError:
                pass
    h = hashlib.sha256()
    size = 0
    with destination.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
            size += len(block)
    if size <= 0:
        raise RuntimeError("El backup generado está vacío")
    return {"file": destination.name, "size": size, "sha256": h.hexdigest()}


def _snapshot_service_config(info, bdir):
    """Copy the exact Compose/environment inputs used by this update."""
    if not info:
        return []
    sources = []
    for raw in (info.get("files") or []) + (info.get("env_files") or []):
        path = Path(raw)
        if path.is_file():
            sources.append(path)
    workdir_env = Path(info.get("workdir") or "") / ".env"
    if workdir_env.is_file() and workdir_env not in sources:
        sources.append(workdir_env)
    if not sources:
        return []
    target = bdir / "config"
    target.mkdir(mode=0o700)
    recorded = []
    seen = set()
    for index, source in enumerate(sources):
        name = source.name
        if name in seen:
            name = f"{index}-{name}"
        seen.add(name)
        destination = target / name
        shutil.copy2(source, destination)
        os.chmod(destination, 0o600)
        digest = hashlib.sha256(destination.read_bytes()).hexdigest()
        recorded.append({
            "file": str(Path("config") / name),
            "source": str(source),
            "size": destination.stat().st_size,
            "sha256": digest,
        })
    return recorded


def prepare_update_backup(name, job_id, info=None, container_info=None):
    """Create a verified, container-specific backup before mutating anything."""
    specs = _load_backup_specs()
    if name not in specs:
        raise RuntimeError(
            f"Actualización bloqueada: no hay estrategia de backup configurada para {name} "
            f"en {backup_config_path()}"
        )
    strategy, spec = _validate_backup_spec(name, specs[name])
    if container_info is None:
        container_info = docker_inspect(name)
    coverage = validate_backup_coverage(name, strategy, spec, container_info)
    if strategy == "none":
        append_job(job_id, f"{name}: sin backup de datos (estrategia none declarada por el administrador); se conservará la configuración")

    root = backup_root()
    try:
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(root, 0o700)
        _check_free_space(root, 512 * 1024 * 1024)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        bdir = root / f"{stamp}-{name}"
        suffix = 1
        while bdir.exists():
            bdir = root / f"{stamp}-{name}-{suffix}"
            suffix += 1
        bdir.mkdir(mode=0o700)
        files = []
        if strategy == "sqlite":
            src = Path(spec["path"])
            _check_free_space(bdir, max(64 * 1024 * 1024, src.stat().st_size * 2))
            dst = bdir / "database.sqlite"
            source = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
            target = sqlite3.connect(str(dst))
            try:
                source.backup(target)
            finally:
                target.close()
                source.close()
            check = sqlite3.connect(f"file:{dst}?mode=ro", uri=True)
            try:
                integrity = check.execute("PRAGMA integrity_check").fetchone()
            finally:
                check.close()
            if not integrity or integrity[0] != "ok":
                raise RuntimeError(f"Backup SQLite de {name} no supera integrity_check: {integrity}")
            os.chmod(dst, 0o600)
            digest = hashlib.sha256()
            with dst.open("rb") as handle:
                for block in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(block)
            files.append({
                "file": dst.name, "size": dst.stat().st_size, "sha256": digest.hexdigest()
            })
        elif strategy in ("postgres", "mariadb"):
            container = spec["container"]
            env_name = spec.get("password_env")
            secret = ""
            cmd = [DOCKER_BIN, "exec"]
            command_env = None
            if env_name:
                secret = _container_env(container).get(env_name, "")
                if not secret:
                    raise RuntimeError(
                        f"El contenedor {container} no define {env_name} para el backup de {name}"
                    )
                command_env = os.environ.copy()
                if strategy == "postgres":
                    cmd += ["-e", "PGPASSWORD"]
                    command_env["PGPASSWORD"] = secret
                else:
                    cmd += ["-e", "MYSQL_PWD"]
                    command_env["MYSQL_PWD"] = secret
            if strategy == "postgres":
                cmd += [
                    container, "pg_dump", "-U", spec["user"], "-d", spec["database"],
                    "--clean", "--if-exists"
                ]
                destination = bdir / "database.sql.gz"
            else:
                cmd += [
                    container, "mariadb-dump", "-u", spec["user"], "--single-transaction",
                    "--quick", "--routines", "--triggers", "--events",
                    "--default-character-set=utf8mb4", spec["database"]
                ]
                destination = bdir / "database.sql.gz"
            info = _stream_command_gzip(
                cmd, destination, timeout=1800, secret=secret, env=command_env
            )
            os.chmod(destination, 0o600)
            files.append(info)
        elif strategy == "none":
            pass
        else:
            raise RuntimeError(f"Estrategia de backup no implementada: {strategy}")

        try:
            source_image = ((docker_inspect(name).get("Config") or {}).get("Image") or "")
        except Exception:
            source_image = ""
        config_files = _snapshot_service_config(info, bdir)
        restore = {"strategy": strategy}
        if strategy == "sqlite":
            restore.update({"file": "database.sqlite", "target_path": spec["path"]})
        elif strategy in ("postgres", "mariadb"):
            restore.update({
                "file": "database.sql.gz",
                "container": spec["container"],
                "database": spec["database"],
                "user": spec["user"],
                "uses_env_auth": bool(spec.get("password_env")),
            })
        manifest = {
            "container": name,
            "strategy": strategy,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "source_image": source_image,
            "files": files,
            "config_files": config_files,
            "coverage": coverage,
            "restore": restore,
        }
        manifest_path = bdir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.chmod(manifest_path, 0o600)
        manifest["path"] = str(bdir)
        summary = ", ".join(f["file"] + " " + str(f["size"]) + "B" for f in files)
        if not summary:
            summary = "sin datos persistentes; configuración conservada"
        append_job(job_id, f"{name}: backup {strategy} verificado en {bdir} ({summary})")
        return manifest
    except Exception as exc:
        raise RuntimeError(f"Backup previo de {name} falló; actualización bloqueada: {exc}")


def recovery_path(name):
    if not NAME.fullmatch(str(name)):
        raise RuntimeError(f"Nombre de contenedor inválido para recuperación: {name}")
    return RECOVERY_DIR / f"{name}.json"


def read_recovery(name):
    path = recovery_path(name)
    if not path.exists() and not path.is_symlink():
        return None
    if path.is_symlink() or not path.is_file():
        raise RuntimeError(f"Marcador de recuperación inválido: {path}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("status") != "manual_recovery_required":
        return None
    raw["marker"] = str(path)
    return raw


def write_recovery(name, record):
    directory = RECOVERY_DIR
    if directory.is_symlink():
        raise RuntimeError(f"Directorio de recuperación simbólico: {directory}")
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(directory, 0o700)
    path = recovery_path(name)
    if path.is_symlink():
        raise RuntimeError(f"Marcador de recuperación simbólico: {path}")
    fd, tmp = tempfile.mkstemp(prefix=".recovery-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            fd = -1
            handle.write(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        if os.geteuid() == 0:
            os.chown(tmp, 0, 0)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
        tmp = None
    finally:
        if fd >= 0:
            os.close(fd)
        if tmp:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass
    return path


def recovery_instructions(name, manifest, info=None, services=None):
    backup = Path(manifest["path"])
    restore = manifest.get("restore") or {}
    strategy = manifest.get("strategy")
    steps = [
        f"Mantén detenido el servicio {name}; no arranques la imagen anterior sobre datos posiblemente incompatibles.",
        f"Copia verificada: {backup} (manifiesto {backup / 'manifest.json'}, con SHA-256).",
    ]
    if strategy == "sqlite":
        target = str(restore.get("target_path") or "")
        source = str(backup / "database.sqlite")
        steps.append(
            "Con el servicio detenido, restaura la base: "
            f"sudo cp --preserve=mode,ownership {shlex.quote(source)} {shlex.quote(target)}"
        )
        steps.append(
            f"Verifica la integridad: sqlite3 {shlex.quote(target)} "
            "'PRAGMA integrity_check;' (debe responder ok)."
        )
    elif strategy == "postgres":
        container = restore.get("container") or ""
        database = restore.get("database") or ""
        user = restore.get("user") or ""
        uses_env_auth = bool(restore.get("uses_env_auth"))
        if uses_env_auth:
            steps.append("La base usa contraseña desde variable de entorno: expórtala como PGPASSWORD en el entorno de root antes de restaurar.")
        exec_env = " -e PGPASSWORD" if uses_env_auth else ""
        steps.append(
            f"Restaura la base: gunzip -c {shlex.quote(str(backup / 'database.sql.gz'))} | "
            f"docker exec -i{exec_env} {shlex.quote(str(container))} "
            f"psql -U {shlex.quote(str(user))} -d {shlex.quote(str(database))}"
        )
    elif strategy == "mariadb":
        container = restore.get("container") or ""
        database = restore.get("database") or ""
        user = restore.get("user") or ""
        uses_env_auth = bool(restore.get("uses_env_auth"))
        if uses_env_auth:
            steps.append("La base usa contraseña desde variable de entorno: expórtala como MYSQL_PWD en el entorno de root antes de restaurar.")
        exec_env = " -e MYSQL_PWD" if uses_env_auth else ""
        steps.append(
            f"Restaura la base: gunzip -c {shlex.quote(str(backup / 'database.sql.gz'))} | "
            f"docker exec -i{exec_env} {shlex.quote(str(container))} "
            f"mariadb -u {shlex.quote(str(user))} {shlex.quote(str(database))}"
        )
    steps.append(
        "Comprueba logs, healthcheck y datos con la versión anterior; no reintentes la actualización hasta validar la restauración."
    )
    if info and info.get("base") and info.get("service"):
        target_services = list(services or [info["service"]])
        start_cmd = shlex.join(list(info["base"]) + [
            "up", "-d", "--no-deps", "--force-recreate", *target_services
        ])
        steps.append(f"Cuando la restauración esté verificada, arranca la versión anterior con: {start_cmd}")
    else:
        steps.append("Cuando la restauración esté verificada, arranca el servicio con la configuración anterior.")
    steps.append(
        "Tras verificar el arranque y los datos, elimina el marcador: "
        f"sudo rm -f {shlex.quote(str(recovery_path(name)))}"
    )
    steps.append("Después refresca el inventario Docker del panel; el bloqueo desaparecerá al eliminar el marcador.")
    return steps


def _current_container_id(name):
    try:
        return str(docker_inspect(name).get("Id") or "")
    except Exception:
        return ""


def _container_running(name):
    try:
        return bool((docker_inspect(name).get("State") or {}).get("Running"))
    except Exception:
        return False


def _stop_service_for_recovery(name, job_id):
    if not _container_running(name):
        return True
    rc, out = run([DOCKER_BIN, "stop", name], timeout=120)
    if rc != 0:
        append_job(job_id, f"{name}: ERROR no se pudo detener el servicio tras el fallo: {out[-800:]}")
        return False
    append_job(job_id, f"{name}: servicio detenido para no arrancar la versión anterior sobre datos posiblemente incompatibles")
    return True



jobs = {}
jobs_lock = threading.Lock()
action_lock = threading.Lock()


def run(cmd, cwd=None, timeout=900):
    p = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True, timeout=timeout, check=False)
    out = ((p.stdout or "") + ("\n" + p.stderr if p.stderr else "")).strip()
    return p.returncode, out[-16000:]


def docker_inspect(name):
    p = subprocess.run([DOCKER_BIN, "inspect", name], text=True, capture_output=True, timeout=30, check=False)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout or f"No existe el contenedor {name}").strip())
    return json.loads(p.stdout)[0]


def service_image_line(path, service):
    lines = Path(path).read_text(encoding="utf-8").splitlines(True)
    services_indent = None
    service_indent = None
    in_service = False
    service_re = re.compile(r"^\s*" + re.escape(service) + r"\s*:\s*(?:#.*)?$")
    image_re = re.compile(r"^(\s*image\s*:\s*)(['\"]?)([^'\"#\s]+)(\2)(\s*(?:#.*)?\r?\n?)$")
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if services_indent is None:
            if re.match(r"^\s*services\s*:\s*(?:#.*)?$", line):
                services_indent = indent
            continue
        if not in_service:
            if indent > services_indent and service_re.match(line):
                service_indent = indent
                in_service = True
            continue
        if indent <= service_indent:
            break
        m = image_re.match(line)
        if m:
            return lines, idx, m
    return None, None, None


def replace_tag(ref, new_tag):
    if "@" in ref:
        raise RuntimeError("No se modifica una imagen fijada por digest")
    last = ref.rsplit("/", 1)[-1]
    if ":" in last:
        repo = ref.rsplit(":", 1)[0]
    else:
        repo = ref
    return f"{repo}:{new_tag}"


def compose_info(name):
    j = docker_inspect(name)
    labels = ((j.get("Config") or {}).get("Labels") or {})
    project = (labels.get("com.docker.compose.project") or "").strip()
    service = (labels.get("com.docker.compose.service") or "").strip()
    workdir = (labels.get("com.docker.compose.project.working_dir") or "").strip()
    config_raw = (labels.get("com.docker.compose.project.config_files") or "").strip()
    env_raw = (labels.get("com.docker.compose.project.environment_file") or "").strip()
    running = bool((j.get("State") or {}).get("Running"))
    if not project or not service or not workdir:
        raise RuntimeError(f"{name}: no está gestionado por Docker Compose")
    if not PROJECT_RE.fullmatch(project) or not SERVICE_RE.fullmatch(service):
        raise RuntimeError(f"{name}: proyecto o servicio Compose inválido")
    # Portainer y otros gestores pueden no publicar config_files en Docker.
    # Nunca invocar docker compose sin el fichero exacto autorizado.
    if not config_raw:
        raise RuntimeError(f"{name}: Compose gestionado externamente o sin config_files; solo lectura")
    wd = Path(workdir).resolve()
    if not wd.is_dir() or not path_under_allowed_root(wd):
        allowed = ", ".join(str(x) for x in configured_compose_roots()) or "ninguna"
        raise RuntimeError(
            f"{name}: directorio Compose no permitido: {wd} "
            f"(rutas autorizadas: {allowed})"
        )
    dotenv = wd / ".env"
    if dotenv.is_symlink():
        raise RuntimeError(f"{name}: .env del proyecto no puede ser un enlace simbólico")
    if dotenv.exists():
        if not dotenv.is_file():
            raise RuntimeError(f"{name}: .env del proyecto no es un archivo regular")
        try:
            dotenv.resolve(strict=True).relative_to(wd)
        except (OSError, ValueError):
            raise RuntimeError(f"{name}: .env del proyecto queda fuera del directorio Compose")
    files = []
    for raw in config_raw.split(",") if config_raw else []:
        raw = raw.strip()
        if not raw:
            continue
        p = Path(raw)
        if not p.is_absolute():
            p = wd / p
        p = p.resolve()
        try:
            p.relative_to(wd)
        except ValueError:
            raise RuntimeError(f"{name}: compose file fuera del proyecto: {p}")
        if not p.is_file():
            raise RuntimeError(f"{name}: no existe {p}")
        files.append(str(p))
    env_files = []
    for raw in env_raw.split(",") if env_raw else []:
        raw = raw.strip()
        if not raw:
            continue
        p = Path(raw)
        if not p.is_absolute():
            p = wd / p
        try:
            p = p.resolve(strict=True)
        except OSError as exc:
            raise RuntimeError(f"{name}: environment_file no disponible: {p}: {exc}")
        if not path_under_allowed_root(p):
            allowed = ", ".join(str(x) for x in configured_compose_roots()) or "ninguna"
            raise RuntimeError(
                f"{name}: environment_file fuera de rutas permitidas: {p} "
                f"(rutas autorizadas: {allowed})"
            )
        if not p.is_file():
            raise RuntimeError(f"{name}: environment_file no es un archivo regular: {p}")
        env_files.append(str(p))
    base = [DOCKER_BIN, "compose", "--project-directory", str(wd), "--project-name", project]
    for env_file in env_files:
        base += ["--env-file", env_file]
    for f in files:
        base += ["-f", f]
    rc, out = run(base + ["config", "--services"], cwd=str(wd), timeout=60)
    if rc != 0:
        raise RuntimeError(f"{name}: configuración Compose inválida: {out}")
    if service not in {x.strip() for x in out.splitlines() if x.strip()}:
        raise RuntimeError(f"{name}: servicio {service} no aparece en Compose")
    return {
        "name": name, "project": project, "service": service, "workdir": str(wd),
        "files": files, "env_files": env_files, "base": base, "running": running,
    }


def version_row(name):
    try:
        data = json.loads(VERSIONS.read_text(encoding="utf-8"))
    except Exception as e:
        raise RuntimeError(f"No puedo leer el estado de versiones: {e}")
    for row in data.get("containers", []):
        if row.get("name") == name:
            return row
    raise RuntimeError(f"{name}: no aparece en la última comprobación de versiones")


def group_row(group_id):
    try:
        data = json.loads(VERSIONS.read_text(encoding="utf-8"))
    except Exception as e:
        raise RuntimeError(f"No puedo leer el estado de versiones: {e}")
    for row in data.get("groups", []):
        if row.get("id") == group_id:
            return row
    raise RuntimeError(f"Grupo {group_id}: no aparece en la última comprobación de versiones")


def env_value(path, key):
    rx = re.compile(r"^\s*" + re.escape(key) + r"\s*=\s*(.*?)\s*$")
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = rx.match(line)
        if m:
            val = m.group(1).strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1]
            return val
    return None


def replace_env_value(path, key, expected, target):
    path = Path(path)
    original = path.read_text(encoding="utf-8")
    lines = original.splitlines(True)
    rx = re.compile(r"^(\s*" + re.escape(key) + r"\s*=\s*)(['\"]?)([^'\"#\r\n]*)(\2)(\s*(?:#.*)?)(\r?\n?)$")
    done = False
    for i, line in enumerate(lines):
        if line.lstrip().startswith("#"):
            continue
        m = rx.match(line)
        if not m:
            continue
        current = m.group(3).strip()
        if current != expected:
            raise RuntimeError(f"{key} cambió desde la comprobación ({current} != {expected}); refresca el panel")
        lines[i] = f"{m.group(1)}{m.group(2)}{target}{m.group(4)}{m.group(5)}{m.group(6)}"
        done = True
        break
    if not done:
        raise RuntimeError(f"No encuentro {key} en {path}")
    path.write_text("".join(lines), encoding="utf-8")
    return original


def append_job(job_id, line):
    line = str(line).strip()
    if not line:
        return
    ts = time.strftime("%H:%M:%S")
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return
        job["log"].append(f"[{ts}] {line}")
        job["log"] = job["log"][-100:]
        job["updated_at"] = time.time()
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {job_id} {line}\n")


def rewrite_compose_tag(info, row, job_id):
    if row.get("action_mode") != "rewrite_tag":
        return None
    target = str(row.get("remote_tag") or "").strip()
    source_file = str(row.get("source_file") or "").strip()
    source_value = str(row.get("source_value") or "").strip()
    if not target or not source_file or not source_value:
        raise RuntimeError("faltan datos para modificar el tag de Compose")
    path = Path(source_file).resolve()
    wd = Path(info["workdir"]).resolve()
    if not str(path).startswith(str(wd) + os.sep) or str(path) not in info["files"]:
        raise RuntimeError(f"compose file no permitido: {path}")
    lines, idx, m = service_image_line(path, info["service"])
    if m is None:
        raise RuntimeError(f"no encuentro image: del servicio {info['service']} en {path}")
    current_value = m.group(3)
    if "${" in current_value or "@sha256:" in current_value:
        raise RuntimeError("la imagen está gestionada por variable o digest; no se modifica automáticamente")
    if current_value != source_value:
        raise RuntimeError(f"el Compose cambió desde la comprobación ({current_value} != {source_value}); refresca el panel")
    new_value = replace_tag(current_value, target)
    if new_value == current_value:
        return None

    stamp = time.strftime("%Y%m%d-%H%M%S")
    bdir = COMPOSE_BACKUPS / stamp / info["project"]
    bdir.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(bdir, 0o700)
    backup = bdir / path.name
    shutil.copy2(path, backup)
    os.chmod(backup, 0o600)
    original = "".join(lines)
    lines[idx] = f"{m.group(1)}{m.group(2)}{new_value}{m.group(4)}{m.group(5)}"
    path.write_text("".join(lines), encoding="utf-8")

    rc, out = run(info["base"] + ["config"], cwd=info["workdir"], timeout=90)
    if rc != 0:
        path.write_text(original, encoding="utf-8")
        raise RuntimeError(f"Compose inválido tras cambiar el tag; restaurado: {out[-1200:]}")
    append_job(job_id, f"{info['name']}: copia {backup}; tag {current_value} → {new_value}")
    return {"path": path, "backup": backup, "original": original, "old_value": current_value, "new_value": new_value}


def recreate(info, job_id):
    service = info["service"]
    base = info["base"]
    cwd = info["workdir"]
    was_running = info["running"]
    append_job(job_id, f"{info['name']}: descargando imagen de {service}…")
    rc, out = run(base + ["pull", service], cwd=cwd, timeout=1200)
    if rc != 0:
        raise RuntimeError(f"pull falló: {out[-2000:]}")
    if was_running:
        append_job(job_id, f"{info['name']}: recreando servicio y manteniéndolo activo…")
        rc, out = run(base + ["up", "-d", "--no-deps", "--force-recreate", service], cwd=cwd, timeout=1200)
    else:
        append_job(job_id, f"{info['name']}: recreando servicio; seguirá detenido…")
        rc, out = run(base + ["create", "--force-recreate", service], cwd=cwd, timeout=1200)
    if rc != 0:
        raise RuntimeError(f"recreación falló: {out[-2000:]}")
    now = docker_inspect(info["name"])
    is_running = bool((now.get("State") or {}).get("Running"))
    if was_running and not is_running:
        raise RuntimeError("estaba activo y no ha quedado activo")
    if not was_running and is_running:
        run([DOCKER_BIN, "stop", info["name"]], timeout=120)
        append_job(job_id, f"{info['name']}: detenido de nuevo para conservar su estado anterior")


def append_result(job_id, name, ok, **details):
    entry = {"name": name, "ok": bool(ok)}
    entry.update(details)
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return
        job.setdefault("results", []).append(entry)
        job["results"] = job["results"][-200:]


def wait_container_health(name, was_running, job_id):
    if not was_running:
        j = docker_inspect(name)
        if bool((j.get("State") or {}).get("Running")):
            run([DOCKER_BIN, "stop", name], timeout=120)
            append_job(job_id, f"{name}: detenido de nuevo para conservar su estado anterior")
        return {"health": "skipped-stopped"}
    timeout = _health_timeout()
    deadline = time.monotonic() + timeout
    last = None
    while True:
        j = docker_inspect(name)
        state = j.get("State") or {}
        if not state.get("Running"):
            raise RuntimeError(f"{name}: no está en ejecución tras actualizar")
        health = state.get("Health")
        if not health:
            return {"health": "none"}
        status = health.get("Status")
        last = status
        if status == "healthy":
            return {"health": "healthy"}
        if status == "unhealthy":
            log = health.get("Log") or []
            detail = ""
            if log and isinstance(log[-1], dict):
                detail = _sanitize_error(str(log[-1].get("Output") or "").strip())
            raise RuntimeError(
                f"{name}: healthcheck unhealthy tras actualizar"
                + (f": {detail}" if detail else "")
            )
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError(
                f"{name}: healthcheck no alcanzó healthy en {timeout}s (estado={last or 'desconocido'})"
            )
        time.sleep(min(2.0, max(0.1, remaining)))


def _image_id(ref):
    if not ref:
        return None
    rc, out, _err = run([DOCKER_BIN, "image", "inspect", "-f", "{{.Id}}", ref], timeout=30)
    return out.strip() if rc == 0 and out.strip() else None


def restore_update_artifacts(info, edit, previous_image_id, previous_image_ref, job_id):
    name = info["name"]
    if edit:
        edit["path"].write_text(edit["original"], encoding="utf-8")
        append_job(job_id, f"{name}: Compose restaurado desde copia ({edit['backup']})")
    elif previous_image_id and previous_image_ref:
        current_id = _image_id(previous_image_ref)
        if current_id and current_id != previous_image_id:
            rc, out = run([DOCKER_BIN, "tag", previous_image_id, previous_image_ref], timeout=120)
            if rc != 0:
                raise RuntimeError(f"no se pudo reetiquetar la imagen anterior: {out}")
            append_job(job_id, f"{name}: etiqueta {previous_image_ref} restaurada a la imagen anterior")


def rollback_service(info, edit, previous_image_id, previous_image_ref, was_running, job_id, start=True):
    name = info["name"]
    service = info["service"]
    restore_update_artifacts(info, edit, previous_image_id, previous_image_ref, job_id)
    if not start:
        if not _stop_service_for_recovery(name, job_id):
            raise RuntimeError("no se pudo detener el servicio durante el rollback")
        append_job(job_id, f"{name}: artefactos restaurados; servicio NO arrancado")
        return
    if was_running:
        rc, out = run(
            info["base"] + ["up", "-d", "--no-deps", "--force-recreate", service],
            cwd=info["workdir"], timeout=1200,
        )
    else:
        rc, out = run(
            info["base"] + ["create", "--force-recreate", service],
            cwd=info["workdir"], timeout=1200,
        )
    if rc != 0:
        raise RuntimeError(f"recreación con versión anterior falló: {out[-1800:]}")
    if was_running:
        j = docker_inspect(name)
        if not bool((j.get("State") or {}).get("Running")):
            raise RuntimeError("el servicio anterior no quedó en ejecución")
    append_job(job_id, f"{name}: servicio restaurado con la imagen/configuración anterior")


def _parse_depends_on(value):
    result = []
    for item in str(value or "").split(","):
        item = item.strip()
        if not item:
            continue
        service = item.split(":", 1)[0].strip()
        if service:
            result.append(service)
    return result


def order_targets(targets, job_id):
    """Order update targets so Compose dependencies are updated first."""
    targets = list(dict.fromkeys(targets))
    if len(targets) < 2:
        return targets
    info = {}
    for name in targets:
        try:
            j = docker_inspect(name)
            labels = ((j.get("Config") or {}).get("Labels") or {})
            project = str(labels.get("com.docker.compose.project") or "").strip()
            service = str(labels.get("com.docker.compose.service") or "").strip()
            deps = _parse_depends_on(labels.get("com.docker.compose.depends_on"))
            info[name] = {"project": project, "service": service, "deps": deps}
        except Exception:
            info[name] = {"project": "", "service": "", "deps": []}
    by_service = {
        (item["project"], item["service"]): name
        for name, item in info.items()
        if item["project"] and item["service"]
    }
    edges = {name: set() for name in targets}
    for name, item in info.items():
        for dep in item["deps"]:
            dep_name = by_service.get((item["project"], dep))
            if dep_name and dep_name != name:
                edges[name].add(dep_name)
    ordered = []
    remaining = set(targets)
    while remaining:
        ready = [name for name in targets if name in remaining and not (edges[name] & remaining)]
        if not ready:
            append_job(job_id, "Aviso: ciclo de dependencias Compose; se conserva el orden original")
            ordered.extend(name for name in targets if name in remaining)
            break
        for name in ready:
            ordered.append(name)
            remaining.discard(name)
    return ordered



def recalc_version_counters(data):
    rows = data.get("containers") or []
    groups = data.get("groups") or []
    group_updates = sum(1 for g in groups if g.get("update") is True and g.get("actionable") is True)
    data["updates"] = sum(1 for r in rows if r.get("update") is True and r.get("actionable") is True) + group_updates
    data["bulk_updates"] = sum(1 for r in rows if r.get("update") is True and r.get("bulk_allowed") is True)
    data["manual_updates"] = sum(1 for r in rows if r.get("update") is True and r.get("actionable") is not True)
    data["protected"] = sum(1 for r in rows if r.get("check") == "protected")
    data["errors"] = sum(1 for r in rows if r.get("check") == "error") + sum(1 for g in groups if g.get("check") == "error")
    data["count"] = len(rows)
    data["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")


def write_versions_atomic(data):
    tmp = VERSIONS.with_name(VERSIONS.name + ".tmp-local")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, VERSIONS)


def image_tag(ref):
    raw = str(ref or "").split("@", 1)[0]
    last = raw.rsplit("/", 1)[-1]
    return raw.rsplit(":", 1)[1] if ":" in last else "latest"


def mark_container_current(name, previous_row, job_id):
    """Actualiza inmediatamente la caché del panel tras una recreación validada.
    La comprobación remota completa seguirá ejecutándose después en segundo plano.
    """
    try:
        data = json.loads(VERSIONS.read_text(encoding="utf-8"))
        row = next((x for x in data.get("containers", []) if x.get("name") == name), None)
        if row is None:
            return
        j = docker_inspect(name)
        image = ((j.get("Config") or {}).get("Image") or "").strip()
        tag = image_tag(image)

        # Antes de actualizar ya conocíamos la versión remota que acabamos de instalar.
        verified = str(previous_row.get("latest") or "").strip()
        if not verified or verified == "N/D":
            verified = str(previous_row.get("remote_tag") or tag).strip() or tag

        row["image"] = image or row.get("image")
        row["installed"] = verified
        row["latest"] = verified
        row["update"] = False
        row["actionable"] = False
        row["bulk_allowed"] = False
        row["action_mode"] = None
        row["check"] = "current"
        row["error"] = None
        if image:
            row["source_value"] = image
        if previous_row.get("remote_digest"):
            row["local_digest"] = previous_row.get("remote_digest")
            row["remote_digest"] = previous_row.get("remote_digest")

        recalc_version_counters(data)
        write_versions_atomic(data)
        append_job(job_id, f"{name}: panel actualizado al instante → AL DÍA ({verified})")
    except Exception as e:
        append_job(job_id, f"Aviso: no pude refrescar inmediatamente {name} en el panel: {e}")


def mark_immich_current(target, job_id):
    try:
        data = json.loads(VERSIONS.read_text(encoding="utf-8"))
        for g in data.get("groups", []):
            if g.get("id") == "immich":
                g["installed"] = target
                g["latest"] = target
                g["update"] = False
                g["actionable"] = False
                g["bulk_allowed"] = False
                g["check"] = "current"
                g["reason"] = "server + machine-learning comparten IMMICH_VERSION; PostgreSQL y Redis permanecen fijados"
        for row in data.get("containers", []):
            if row.get("name") in ("immich_server", "immich_machine_learning"):
                row["installed"] = target
                row["latest"] = target
                row["update"] = False
                row["actionable"] = False
                row["bulk_allowed"] = False
                row["action_mode"] = None
                row["check"] = "grouped"
                row["error"] = None
        recalc_version_counters(data)
        write_versions_atomic(data)
        append_job(job_id, f"Immich: panel actualizado al instante → AL DÍA ({target})")
    except Exception as e:
        append_job(job_id, f"Aviso: no pude refrescar inmediatamente Immich en el panel: {e}")

def update_service(name, job_id):
    recovery = read_recovery(name)
    if recovery:
        raise RuntimeError(
            f"{name}: {RECOVERY_LABEL}; backup verificado en {recovery.get('backup')}; "
            f"elimina {recovery.get('marker')} solo tras restaurar y verificar los datos"
        )
    row = version_row(name)
    if not row.get("update"):
        raise RuntimeError(f"{name}: ya no figura con actualización pendiente")
    if not row.get("actionable"):
        raise RuntimeError(f"{name}: actualización protegida/manual ({row.get('reason') or 'sin motivo'})")
    mode = row.get("action_mode")
    if mode not in ("pull_only", "rewrite_tag"):
        raise RuntimeError(f"{name}: modo de actualización no permitido")
    info = compose_info(name)
    before = docker_inspect(name)
    previous_container_id = str(before.get("Id") or "")
    previous_state = bool((before.get("State") or {}).get("Running"))
    previous_image_id = str(before.get("Image") or "")
    previous_image_ref = str((before.get("Config") or {}).get("Image") or "").strip()
    try:
        backup = prepare_update_backup(name, job_id, info, container_info=before)
    except Exception as exc:
        append_result(job_id, name, False, error=str(exc), stage="backup")
        raise
    strategy = (backup or {}).get("strategy")
    data_backed = strategy in ("sqlite", "postgres", "mariadb")
    edit = None
    try:
        if mode == "rewrite_tag":
            edit = rewrite_compose_tag(info, row, job_id)
        recreate(info, job_id)
        health = wait_container_health(name, previous_state, job_id)
    except Exception as e:
        current_id = _current_container_id(name)
        runtime_touched = current_id != previous_container_id
        new_image = ((docker_inspect(name).get("Config") or {}).get("Image") or "") if _container_exists(name) else None
        if data_backed and runtime_touched and previous_state:
            stopped = _stop_service_for_recovery(name, job_id)
            artifact_error = None
            try:
                restore_update_artifacts(info, edit, previous_image_id, previous_image_ref, job_id)
            except Exception as exc:
                artifact_error = str(exc)
                append_job(job_id, f"{name}: ERROR al restaurar artefactos para recuperación manual: {exc}")
            instructions = recovery_instructions(name, backup, info=info)
            record = {
                "container": name,
                "status": "manual_recovery_required",
                "label": RECOVERY_LABEL,
                "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "error": str(e),
                "backup": backup.get("path"),
                "backup_strategy": strategy,
                "backup_manifest": str(Path(backup["path"]) / "manifest.json"),
                "restore": backup.get("restore"),
                "coverage": backup.get("coverage"),
                "previous_image": previous_image_ref,
                "previous_image_id": previous_image_id,
                "failed_image": new_image,
                "service_stopped": stopped,
                "instructions": instructions,
            }
            marker_error = None
            try:
                write_recovery(name, record)
            except Exception as exc:
                marker_error = str(exc)
                append_job(job_id, f"{name}: ERROR al guardar el marcador de recuperación: {exc}")
            rollback_error = artifact_error or marker_error or (
                None if stopped else "no se pudo detener el servicio afectado"
            )
            append_result(
                job_id, name, False, error=str(e), stage="update",
                status="manual_recovery_required", label=RECOVERY_LABEL,
                manual_recovery=True, data_recovered=False, rollback_ok=False,
                rollback="manual_recovery_required", rollback_error=rollback_error,
                service_stopped=stopped,
                backup=backup.get("path"), backup_strategy=strategy,
                backup_manifest=record["backup_manifest"],
                restore=record["restore"], instructions=instructions,
                recovery_marker=str(recovery_path(name)),
                previous_image=previous_image_ref, previous_image_id=previous_image_id,
                new_image=new_image,
            )
            append_job(
                job_id,
                f"{name}: {RECOVERY_LABEL}: servicio detenido; backup verificado en "
                f"{backup.get('path')}; marcador {recovery_path(name)}",
            )
            for step in instructions:
                append_job(job_id, f"{name}: {RECOVERY_LABEL}: {step}")
            raise
        rollback_error = None
        try:
            if runtime_touched:
                rollback_service(
                    info, edit, previous_image_id, previous_image_ref,
                    previous_state, job_id,
                )
            else:
                restore_update_artifacts(info, edit, previous_image_id, previous_image_ref, job_id)
        except Exception as exc:
            rollback_error = str(exc)
            append_job(job_id, f"{name}: ERROR también durante rollback: {exc}")
        append_result(
            job_id, name, False, error=str(e), stage="update",
            rollback_error=rollback_error, rollback_ok=rollback_error is None,
            data_recovered=None,
            backup=(backup or {}).get("path"), backup_strategy=strategy,
            previous_image=previous_image_ref, previous_image_id=previous_image_id,
            new_image=new_image,
        )
        raise
    mark_container_current(name, row, job_id)
    append_job(job_id, f"{name}: actualización completada")
    after = docker_inspect(name)
    append_result(
        job_id, name, True,
        backup=(backup or {}).get("path"),
        backup_strategy=(backup or {}).get("strategy"),
        previous_image=previous_image_ref,
        previous_image_id=previous_image_id,
        new_image=((after.get("Config") or {}).get("Image") or ""),
        new_image_id=after.get("Image"),
        health=(health or {}).get("health"),
        state_after="running" if bool((after.get("State") or {}).get("Running")) else "stopped",
    )
    append_job(
        job_id,
        f"{name}: imagen anterior conservada {previous_image_ref} "
        f"({str(previous_image_id)[:19]}…) y backup en {(backup or {}).get('path', 'configuración none')}",
    )
    return True


def _container_exists(name):
    rc, _out = run([DOCKER_BIN, "inspect", name], timeout=20)
    return rc == 0


def update_immich_group(job_id):
    recovery = read_recovery("immich_server")
    if recovery:
        raise RuntimeError(
            f"Immich: {RECOVERY_LABEL}; backup verificado en {recovery.get('backup')}; "
            f"elimina {recovery.get('marker')} solo tras restaurar y verificar los datos"
        )
    group = group_row("immich")
    if not group.get("update") or not group.get("actionable"):
        raise RuntimeError("Immich no tiene una actualización de grupo permitida")
    current = str(group.get("installed") or "").strip()
    target = str(group.get("latest") or "").strip()
    if not current or not target or current == "N/D" or target == "N/D":
        raise RuntimeError("No hay versiones válidas para actualizar Immich")

    info = compose_info("immich_server")
    env = Path(info["workdir"]) / ".env"
    if not env.is_file():
        raise RuntimeError(f"No existe {env}")
    actual = env_value(env, "IMMICH_VERSION")
    if actual != current:
        raise RuntimeError(f"IMMICH_VERSION cambió desde la comprobación ({actual} != {current}); refresca el panel")
    server_before = docker_inspect("immich_server")
    try:
        backup = prepare_update_backup("immich_server", job_id, info, container_info=server_before)
    except Exception as exc:
        append_result(job_id, "Immich", False, error=str(exc), stage="backup")
        raise
    data_backed = (backup or {}).get("strategy") in ("sqlite", "postgres", "mariadb")

    stamp = time.strftime("%Y%m%d-%H%M%S")
    bdir = COMPOSE_BACKUPS / stamp / "immich"
    bdir.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(bdir, 0o700)
    env_backup = bdir / ".env"
    shutil.copy2(env, env_backup)
    os.chmod(env_backup, 0o600)
    original = env.read_text(encoding="utf-8")

    members = [("immich_server", "immich-server"), ("immich_machine_learning", "immich-machine-learning")]
    states = {}
    previous_images = {}
    previous_ids = {}
    for container, _service in members:
        j = docker_inspect(container)
        states[container] = bool((j.get("State") or {}).get("Running"))
        previous_ids[container] = str(j.get("Id") or "")
        previous_images[container] = {
            "id": str(j.get("Image") or ""),
            "ref": str((j.get("Config") or {}).get("Image") or ""),
        }

    try:
        replace_env_value(env, "IMMICH_VERSION", current, target)
        append_job(job_id, f"Immich: copia {env_backup}; IMMICH_VERSION {current} → {target}")
        rc, out = run(info["base"] + ["config"], cwd=info["workdir"], timeout=90)
        if rc != 0:
            raise RuntimeError(f"Compose de Immich inválido tras cambiar .env: {out[-1800:]}")

        services = [service for _container, service in members]
        append_job(job_id, f"Immich: descargando {target} para server y machine-learning…")
        rc, out = run(info["base"] + ["pull"] + services, cwd=info["workdir"], timeout=1800)
        if rc != 0:
            raise RuntimeError(f"pull de Immich falló: {out[-2500:]}")

        append_job(job_id, "Immich: recreando server y machine-learning; PostgreSQL y Redis no se tocan…")
        rc, out = run(info["base"] + ["up", "-d", "--no-deps", "--force-recreate"] + services, cwd=info["workdir"], timeout=1800)
        if rc != 0:
            raise RuntimeError(f"recreación de Immich falló: {out[-2500:]}")

        for container, _service in members:
            j = docker_inspect(container)
            image = ((j.get("Config") or {}).get("Image") or "")
            if not image.endswith(":" + target):
                raise RuntimeError(f"{container} no quedó en {target}: {image}")
            if not states[container] and bool((j.get("State") or {}).get("Running")):
                run([DOCKER_BIN, "stop", container], timeout=120)
                append_job(job_id, f"{container}: detenido de nuevo para conservar su estado anterior")
            elif states[container] and not bool((j.get("State") or {}).get("Running")):
                raise RuntimeError(f"{container} estaba activo y no ha quedado activo")
        for container, _service in members:
            wait_container_health(container, states[container], job_id)
        mark_immich_current(target, job_id)
        append_job(job_id, f"Immich: actualización de grupo completada en {target}")
        append_result(
            job_id, "Immich", True,
            backup=(backup or {}).get("path"), backup_strategy=(backup or {}).get("strategy"),
            previous_image=current, new_image=target,
            containers=members, health="verified",
        )
    except Exception as exc:
        env.write_text(original, encoding="utf-8")
        services = [service for _container, service in members]
        runtime_touched = any(
            _current_container_id(container) != previous_ids.get(container, "")
            for container, _service in members
        )
        if data_backed and any(states.values()) and runtime_touched:
            stopped = all(
                _stop_service_for_recovery(container, job_id)
                for container, _service in members
            )
            instructions = recovery_instructions(
                "immich_server", backup, info=info,
                services=["immich-server", "immich-machine-learning"],
            )
            record = {
                "container": "immich_server",
                "status": "manual_recovery_required",
                "label": RECOVERY_LABEL,
                "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "error": str(exc),
                "backup": backup.get("path"),
                "backup_strategy": (backup or {}).get("strategy"),
                "backup_manifest": str(Path(backup["path"]) / "manifest.json"),
                "restore": backup.get("restore"),
                "coverage": backup.get("coverage"),
                "previous_image": current,
                "previous_image_id": previous_images.get("immich_server", {}).get("id"),
                "failed_image": target,
                "service_stopped": stopped,
                "containers": [container for container, _service in members],
                "instructions": instructions,
            }
            marker_error = None
            try:
                write_recovery("immich_server", record)
            except Exception as marker_exc:
                marker_error = str(marker_exc)
                append_job(job_id, f"Immich: ERROR al guardar el marcador de recuperación: {marker_exc}")
            append_job(
                job_id,
                f"Immich: {RECOVERY_LABEL}: servicios detenidos; backup verificado en "
                f"{backup.get('path')}; marcador {recovery_path('immich_server')}",
            )
            for step in instructions:
                append_job(job_id, f"Immich: {RECOVERY_LABEL}: {step}")
            append_result(
                job_id, "Immich", False, error=str(exc), stage="update",
                status="manual_recovery_required", label=RECOVERY_LABEL,
                manual_recovery=True, data_recovered=False, rollback_ok=False,
                rollback="manual_recovery_required",
                rollback_error=marker_error or (None if stopped else "no se pudieron detener todos los servicios"),
                service_stopped=stopped, backup=backup.get("path"),
                backup_strategy=(backup or {}).get("strategy"),
                backup_manifest=record["backup_manifest"],
                restore=record["restore"], instructions=instructions,
                recovery_marker=str(recovery_path("immich_server")),
                previous_image=current, new_image=target,
                containers=[container for container, _service in members],
            )
            raise
        append_job(job_id, "Immich: ERROR; .env restaurado. Intentando rollback de server y machine-learning…")
        rollback_error = None
        if runtime_touched:
            rc, out = run(
                info["base"] + ["up", "-d", "--no-deps", "--force-recreate"] + services,
                cwd=info["workdir"], timeout=1800,
            )
            rollback_error = None if rc == 0 else out[-1500:]
            if rollback_error:
                append_job(job_id, f"Immich: ERROR en rollback: {rollback_error}")
            for container, _service in members:
                if not states.get(container, True):
                    run([DOCKER_BIN, "stop", container], timeout=120)
        append_result(
            job_id, "Immich", False, error=str(exc),
            rollback_error=rollback_error,
            backup=(backup or {}).get("path"), backup_strategy=(backup or {}).get("strategy"),
            previous_image=current, new_image=target,
        )
        raise


def pending_names():
    try:
        data = json.loads(VERSIONS.read_text(encoding="utf-8"))
    except Exception as e:
        raise RuntimeError(f"No puedo leer las actualizaciones pendientes: {e}")
    # En lote solo tags flotantes/canales. Los tags fijos requieren clic individual.
    return [
        x.get("name") for x in data.get("containers", [])
        if x.get("update") is True and x.get("actionable") is True
        and x.get("bulk_allowed") is True and x.get("name")
        and x.get("running") is not False
    ]


def refresh_versions(job_id):
    append_job(job_id, "Actualización completada; refrescando versiones en segundo plano…")
    try:
        subprocess.Popen(
            ["/usr/bin/python3", CHECKER],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except Exception as e:
        append_job(job_id, f"Aviso: no se pudo iniciar el refresco de versiones: {e}")


def worker(job_id, action, container=None):
    with action_lock:
        with jobs_lock:
            jobs[job_id]["state"] = "running"
            jobs[job_id]["started_at"] = time.time()
        failures = []
        try:
            if action == "update_group":
                with jobs_lock:
                    jobs[job_id]["total"] = 1
                    jobs[job_id]["current"] = "Immich"
                    jobs[job_id]["done"] = 0
                try:
                    update_immich_group(job_id)
                except Exception as e:
                    failures.append({"name": "Immich", "error": str(e)})
                    append_job(job_id, f"ERROR Immich: {e}")
                with jobs_lock:
                    jobs[job_id]["done"] = 1
            else:
                targets = [container] if action == "update_one" else pending_names()
                if action == "update_all" and not targets:
                    append_job(job_id, "No hay actualizaciones seguras en lote pendientes")
                elif action == "update_all":
                    targets = order_targets(targets, job_id)
                with jobs_lock:
                    jobs[job_id]["total"] = len(targets)
                for idx, name in enumerate(targets, 1):
                    with jobs_lock:
                        jobs[job_id]["current"] = name
                        jobs[job_id]["done"] = idx - 1
                    try:
                        update_service(name, job_id)
                    except Exception as e:
                        failures.append({"name": name, "error": str(e)})
                        append_job(job_id, f"ERROR {name}: {e}")
                    with jobs_lock:
                        jobs[job_id]["done"] = idx
            refresh_versions(job_id)
            with jobs_lock:
                jobs[job_id]["failures"] = failures
                manual = any(
                    item.get("status") == "manual_recovery_required"
                    for item in jobs[job_id].get("results", [])
                )
                jobs[job_id]["state"] = (
                    "manual_recovery" if manual else ("partial" if failures else "done")
                )
                jobs[job_id]["finished_at"] = time.time()
                jobs[job_id]["current"] = None
        except Exception as e:
            append_job(job_id, f"ERROR: {e}")
            with jobs_lock:
                jobs[job_id]["state"] = "error"
                jobs[job_id]["error"] = str(e)
                jobs[job_id]["finished_at"] = time.time()
                jobs[job_id]["current"] = None


def new_job(action, container=None):
    with jobs_lock:
        if any(j.get("state") in ("queued", "running") for j in jobs.values()):
            raise RuntimeError("Ya hay una actualización Docker en curso")
        job_id = uuid.uuid4().hex[:12]
        jobs[job_id] = {
            "job_id": job_id, "action": action, "container": container,
            "state": "queued", "created_at": time.time(), "started_at": None,
            "finished_at": None, "current": None, "done": 0,
            "total": 1 if action in ("update_one", "update_group") else 0,
            "failures": [], "results": [], "log": [],
        }
    threading.Thread(target=worker, args=(job_id, action, container), daemon=True).start()
    return job_id


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        try:
            req = json.loads(self.rfile.readline(65536).decode("utf-8"))
            action = req.get("action")
            if action == "status":
                job_id = str(req.get("job_id") or "")
                with jobs_lock:
                    job = jobs.get(job_id)
                    if not job:
                        raise RuntimeError("Trabajo no encontrado")
                    resp = {"ok": True, "job": dict(job)}
            elif action == "update_one":
                name = str(req.get("container") or "").strip()
                if not name or len(name) > 128:
                    raise RuntimeError("Nombre de contenedor inválido")
                recovery = read_recovery(name)
                if recovery:
                    raise RuntimeError(
                        f"{name}: {RECOVERY_LABEL}; backup verificado en {recovery.get('backup')}; "
                        f"elimina {recovery.get('marker')} solo tras restaurar y verificar los datos"
                    )
                compose_info(name)
                row = version_row(name)
                if not row.get("update") or not row.get("actionable"):
                    raise RuntimeError(
                        "Actualización no permitida: "
                        + str(row.get("reason") or "el contenedor no tiene una actualización automática permitida")
                    )
                resp = {"ok": True, "job_id": new_job(action, name)}
            elif action == "update_group":
                group_id = str(req.get("group") or "").strip()
                if group_id != "immich":
                    raise RuntimeError("Grupo no permitido")
                recovery = read_recovery("immich_server")
                if recovery:
                    raise RuntimeError(
                        f"Immich: {RECOVERY_LABEL}; backup verificado en {recovery.get('backup')}; "
                        f"elimina {recovery.get('marker')} solo tras restaurar y verificar los datos"
                    )
                row = group_row(group_id)
                if not row.get("update") or not row.get("actionable"):
                    raise RuntimeError(
                        "Actualización de Immich no permitida: "
                        + str(row.get("reason") or "el grupo no tiene una actualización permitida")
                    )
                resp = {"ok": True, "job_id": new_job(action, group_id)}
            elif action == "update_all":
                resp = {"ok": True, "job_id": new_job(action)}
            else:
                raise RuntimeError("Acción no permitida")
        except Exception as e:
            resp = {"ok": False, "error": str(e)}
        self.wfile.write((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True


if __name__ == "__main__":
    Path(SOCKET).parent.mkdir(parents=True, exist_ok=True)
    try:
        os.unlink(SOCKET)
    except FileNotFoundError:
        pass
    srv = Server(SOCKET, Handler)
    try:
        socket_gid = grp.getgrnam(WEB_GROUP).gr_gid
    except KeyError:
        raise SystemExit(f"No existe el grupo requerido: {WEB_GROUP}")
    os.chown(SOCKET, 0, socket_gid)
    os.chmod(SOCKET, 0o660)
    srv.serve_forever()
