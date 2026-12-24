#!/usr/bin/env python3
import concurrent.futures
import fcntl
import sys
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

OUT = Path("/var/www/server-dashboard/docker-updates.json")

DOCKER_BIN = shutil.which("docker") or "/usr/bin/docker"
SKOPEO_BIN = shutil.which("skopeo") or "/usr/bin/skopeo"

CONFIG_FILE = Path("/etc/server-dashboard.conf")
BACKUP_CONFIG_FILE = Path("/etc/spanish-empire-panel/docker-backups.json")
RECOVERY_DIR = Path(os.environ.get("MIURA_DOCKER_RECOVERY_DIR", "/var/lib/server-dashboard/docker-recovery"))
DEFAULT_CHECK_TIMEOUT = 180
DEFAULT_NET_TIMEOUT = 12
DEFAULT_TAGS_TIMEOUT = 15
DEFAULT_NET_RETRIES = 1
BACKUP_STRATEGIES = ("sqlite", "postgres", "mariadb", "none")
_deadline: float | None = None
_net_timeout = DEFAULT_NET_TIMEOUT
_tags_timeout = DEFAULT_TAGS_TIMEOUT
_net_retries = DEFAULT_NET_RETRIES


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


def demo_mode():
    config = load_dashboard_config()
    raw = config.get("DASHBOARD_MODE")
    # Keep compatibility when older installations have no mode key. Any
    # explicit value other than normal is treated as demo and skips host reads.
    return raw is not None and raw.strip().lower() != "normal"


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


IMMICH_SERVER_REPO = "ghcr.io/immich-app/immich-server"
IMMICH_ML_REPO = "ghcr.io/immich-app/immich-machine-learning"
_immich_group = None

VERSION_LABELS = (
    "org.opencontainers.image.version", "org.label-schema.version",
    "version", "build_version",
)
VERSION_ENVS = (
    "VERSION", "APP_VERSION", "N8N_VERSION", "NEXTCLOUD_VERSION",
    "REDIS_VERSION", "VALKEY_VERSION", "MARIADB_VERSION", "MYSQL_VERSION",
    "PIHOLE_VERSION", "IMMICH_VERSION", "NAVIDROME_VERSION", "PORTAINER_VERSION",
    "MOSQUITTO_VERSION", "SFTPGO_VERSION", "HOME_ASSISTANT_VERSION",
)

_cache_lock = threading.Lock()
_inspect_cache = {}
_tags_cache = {}


def run(cmd, timeout=45):
    try:
        p = subprocess.run(cmd, text=True, capture_output=True, timeout=timeout, check=False)
        return p.returncode, p.stdout.strip(), p.stderr.strip()
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    except Exception as e:
        return 125, "", str(e)


def _env_int(name, default):
    try:
        value = int(os.environ.get(name, ""))
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def _transient_registry_error(text):
    lowered = str(text or "").lower()
    needles = (
        "429", "too many requests", "rate limit", "rate-limited", "throttl",
        "timeout", "timed out", "temporarily unavailable", "connection reset",
        "connection refused", "tls handshake", "i/o timeout", "server misbehaving",
        "502", "503", "504", "service unavailable", "bad gateway",
    )
    return any(needle in lowered for needle in needles)


def run_retry(cmd, timeout, retries=None):
    """Run a registry command with bounded timeout and transient retries."""
    attempts = _net_retries if retries is None else max(0, int(retries))
    last = (125, "", "not executed")
    for attempt in range(attempts + 1):
        call_timeout = timeout
        if _deadline is not None:
            remaining = _deadline - time.monotonic()
            if remaining <= 0:
                return 124, "", "límite de tiempo de comprobación agotado"
            call_timeout = max(1.0, min(float(timeout), remaining))
        rc, out, err = run(cmd, timeout=call_timeout)
        last = (rc, out, err)
        if rc == 0:
            return last
        text = (err or out or "")
        if attempt >= attempts or not _transient_registry_error(text):
            return last
        delay = min(0.5 * (2 ** attempt), 2.0)
        if _deadline is not None:
            delay = min(delay, max(0.0, _deadline - time.monotonic()))
        if delay > 0:
            time.sleep(delay)
    return last


def _deadline_remaining():
    if _deadline is None:
        return None
    return _deadline - time.monotonic()


def _check_budget(message="comprobación de versiones sin tiempo disponible"):
    remaining = _deadline_remaining()
    if remaining is not None and remaining <= 0:
        raise RuntimeError(message)


def split_ref(ref):
    raw = (ref or "").strip()
    digest = None
    if "@" in raw:
        raw, digest = raw.split("@", 1)
    last = raw.rsplit("/", 1)[-1]
    if ":" in last:
        repo, tag = raw.rsplit(":", 1)
    else:
        repo, tag = raw, "latest"
    first = repo.split("/", 1)[0]
    explicit_registry = "." in first or ":" in first or first == "localhost"
    if explicit_registry:
        canonical = repo
    else:
        canonical = "docker.io/" + repo
        if "/" not in repo:
            canonical = "docker.io/library/" + repo
    return canonical, tag, digest


def version_tag(tag):
    m = re.fullmatch(r"(v?)(\d+(?:\.\d+)*)(-.+)?", tag or "")
    if not m:
        return None
    return {
        "v": m.group(1),
        "nums": tuple(int(x) for x in m.group(2).split(".")),
        "suffix": m.group(3) or "",
    }


def is_fixed_version_tag(tag):
    p = version_tag(tag)
    return bool(p and len(p["nums"]) >= 3)


def choose_latest_fixed(current, tags):
    cur = version_tag(current)
    if not cur or len(cur["nums"]) < 3:
        return current
    candidates = []
    for t in tags or []:
        p = version_tag(t)
        if not p or len(p["nums"]) < 3:
            continue
        if p["v"] != cur["v"] or p["suffix"] != cur["suffix"]:
            continue
        # No saltos mayores automáticos.
        if p["nums"][0] != cur["nums"][0]:
            continue
        candidates.append((p["nums"], t))
    if not candidates:
        return current
    candidates.sort(key=lambda x: x[0])
    return candidates[-1][1]


def choose_latest_versions(current, tags):
    """Return (latest same-major tag, latest tag overall) for a fixed tag."""
    cur = version_tag(current)
    if not cur or len(cur["nums"]) < 3:
        return current, current
    same_major = []
    overall = []
    for tag in tags or []:
        parsed = version_tag(tag)
        if not parsed or len(parsed["nums"]) < 3:
            continue
        if parsed["v"] != cur["v"] or parsed["suffix"] != cur["suffix"]:
            continue
        overall.append((parsed["nums"], tag))
        if parsed["nums"][0] == cur["nums"][0]:
            same_major.append((parsed["nums"], tag))
    overall.sort(key=lambda item: item[0])
    same_major.sort(key=lambda item: item[0])
    latest_same = same_major[-1][1] if same_major else current
    latest_any = overall[-1][1] if overall else current
    if version_tag(latest_same) and version_tag(latest_same)["nums"] < cur["nums"]:
        latest_same = current
    if version_tag(latest_any) and version_tag(latest_any)["nums"] < cur["nums"]:
        latest_any = current
    return latest_same, latest_any


def env_map(items):
    out = {}
    for item in items or []:
        if "=" in item:
            k, v = item.split("=", 1)
            out[k] = v
    return out


def metadata_version(meta, fallback_tag):
    if is_fixed_version_tag(fallback_tag):
        return fallback_tag
    labels = (meta or {}).get("Labels") or (((meta or {}).get("config") or {}).get("Labels") or {})
    env = (meta or {}).get("Env") or (((meta or {}).get("config") or {}).get("Env") or [])
    labels_l = {str(k).lower(): str(v) for k, v in labels.items() if v not in (None, "")}
    for key in VERSION_LABELS:
        val = labels_l.get(key.lower())
        if val:
            return val
    em = env_map(env)
    for key in VERSION_ENVS:
        val = em.get(key)
        if val:
            return val
    return fallback_tag or "N/D"


def load_backup_config():
    path = Path(os.environ.get("MIURA_DOCKER_BACKUP_CONFIG", str(BACKUP_CONFIG_FILE)))
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        return {"__error__": f"configuración de backups inválida: {exc}"}
    if not isinstance(raw, dict) or not isinstance(raw.get("containers", {}), dict):
        return {"__error__": "configuración de backups inválida"}
    return raw


def backup_plan_status(name, config=None):
    """Return (configured, strategy, reason) without touching any data."""
    cfg = load_backup_config() if config is None else config
    if cfg.get("__error__"):
        return False, None, cfg["__error__"]
    specs = cfg.get("containers") or {}
    spec = specs.get(name)
    if spec is None:
        return False, None, (
            f"sin estrategia de backup configurada para {name}; "
            "añádela en /etc/spanish-empire-panel/docker-backups.json"
        )
    if not isinstance(spec, dict):
        return False, None, f"estrategia de backup inválida para {name}"
    strategy = str(spec.get("strategy") or "").strip().lower()
    if strategy not in BACKUP_STRATEGIES:
        return False, strategy or None, f"estrategia de backup no soportada para {name}"
    if strategy == "none" and spec.get("acknowledge") is not True:
        return False, strategy, (
            f"la estrategia none de {name} requiere acknowledge=true explícito"
        )
    if strategy == "sqlite" and not isinstance(spec.get("path"), str):
        return False, strategy, f"la estrategia sqlite de {name} requiere path"
    if strategy == "sqlite" and isinstance(spec.get("path"), str):
        sqlite_path = Path(spec["path"])
        if not sqlite_path.is_absolute():
            return False, strategy, f"la ruta sqlite de {name} debe ser absoluta"
        if not sqlite_path.is_file():
            return False, strategy, f"la ruta sqlite de {name} no existe o no es un archivo regular"
    if strategy == "postgres" and not isinstance(spec.get("database"), str):
        return False, strategy, f"la estrategia postgres de {name} requiere database"
    if strategy == "mariadb" and not isinstance(spec.get("database"), str):
        return False, strategy, f"la estrategia mariadb de {name} requiere database"
    if strategy in ("postgres", "mariadb") and not isinstance(spec.get("user"), str):
        return False, strategy, f"la estrategia {strategy} de {name} requiere user"
    return True, strategy, "backup configurado"


def load_recovery(name):
    path = RECOVERY_DIR / f"{name}.json"
    try:
        if path.is_symlink() or not path.is_file():
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict) or raw.get("status") != "manual_recovery_required":
        return None
    raw["marker"] = str(path)
    return raw


def _environment_files(container_json):
    labels = ((container_json.get("Config") or {}).get("Labels") or {})
    raw = str(labels.get("com.docker.compose.project.environment_file") or "").strip()
    return [item.strip() for item in raw.split(",") if item.strip()]


def _depends_on(container_json):
    labels = ((container_json.get("Config") or {}).get("Labels") or {})
    raw = str(labels.get("com.docker.compose.depends_on") or "").strip()
    result = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        name = item.split(":", 1)[0].strip()
        if name:
            result.append(name)
    return result


def service_image_in_file(path, service):
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except Exception:
        return None
    services_indent = None
    service_indent = None
    in_service = False
    result = None
    service_re = re.compile(r"^\s*" + re.escape(service) + r"\s*:\s*(?:#.*)?$")
    image_re = re.compile(r"^\s*image\s*:\s*(.+?)\s*$")
    for line in lines:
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
            val = m.group(1).strip()
            if " #" in val:
                val = val.split(" #", 1)[0].rstrip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1]
            result = val
            break
    return result


def compose_source(container_json):
    labels = ((container_json.get("Config") or {}).get("Labels") or {})
    service = (labels.get("com.docker.compose.service") or "").strip()
    workdir = (labels.get("com.docker.compose.project.working_dir") or "").strip()
    raw = (labels.get("com.docker.compose.project.config_files") or "").strip()
    if service and workdir and not raw:
        # Los stacks de Portainer normalmente no exponen config_files.
        # Se comprueba la versión remota, pero jamás se actualizan desde SEP.
        return {"mode": "external", "reason": "Stack o Compose gestionado externamente (p. ej. Portainer); actualizar desde su gestor"}
    if not service or not workdir:
        return {"mode": "unknown", "reason": "Sin metadatos Compose completos"}
    wd = Path(workdir).resolve()
    if not wd.is_dir() or not path_under_allowed_root(wd):
        allowed = ", ".join(str(x) for x in configured_compose_roots()) or "ninguna"
        return {
            "mode": "unknown",
            "reason": f"Directorio Compose fuera de rutas autorizadas: {wd} "
                      f"(permitidas: {allowed})",
        }
    found = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        p = Path(item)
        if not p.is_absolute():
            p = wd / p
        try:
            p = p.resolve()
        except Exception:
            continue
        val = service_image_in_file(p, service)
        if val:
            found.append((str(p), val))
    if not found:
        return {"mode": "unknown", "reason": "No se localiza image: del servicio en Compose"}
    path, value = found[-1]  # el último -f tiene prioridad en Compose
    if "@sha256:" in value:
        return {"mode": "digest", "file": path, "value": value, "reason": "Imagen fijada por digest SHA256"}
    if "${" in value:
        return {"mode": "variable", "file": path, "value": value, "reason": "Versión gestionada por variable/.env"}
    return {"mode": "literal", "file": path, "value": value, "reason": None}


def local_image_info(container):
    rc, out, err = run([DOCKER_BIN, "inspect", container], 20)
    if rc != 0:
        raise RuntimeError(err or "docker inspect falló")
    j = json.loads(out)[0]
    image_ref = ((j.get("Config") or {}).get("Image") or "").strip()
    image_id = j.get("Image") or ""
    rc, out, err = run([DOCKER_BIN, "image", "inspect", image_id], 20)
    if rc != 0:
        raise RuntimeError(err or "docker image inspect falló")
    img = json.loads(out)[0]
    meta = {
        "Labels": ((img.get("Config") or {}).get("Labels") or {}),
        "Env": ((img.get("Config") or {}).get("Env") or []),
    }
    return j, image_ref, img.get("RepoDigests") or [], meta


def local_digest_for(repo_digests, canonical_repo):
    target = canonical_repo
    short = target.removeprefix("docker.io/library/").removeprefix("docker.io/")
    for rd in repo_digests or []:
        if "@" not in rd:
            continue
        name, digest = rd.rsplit("@", 1)
        names = {name, name.removeprefix("docker.io/")}
        if target in names or short in names or name.endswith("/" + short):
            return digest
    for rd in repo_digests or []:
        if "@" in rd:
            return rd.rsplit("@", 1)[1]
    return None


def skopeo_inspect(ref):
    with _cache_lock:
        if ref in _inspect_cache:
            return _inspect_cache[ref]
    _check_budget()
    rc, out, err = run_retry(
        [SKOPEO_BIN, "inspect", "--no-tags", ref], timeout=_net_timeout
    )
    if rc != 0:
        raise RuntimeError((err or out or "skopeo inspect falló")[-600:])
    data = json.loads(out)
    with _cache_lock:
        _inspect_cache[ref] = data
    return data


def skopeo_tags(canonical):
    with _cache_lock:
        if canonical in _tags_cache:
            return _tags_cache[canonical]
    _check_budget()
    rc, out, err = run_retry(
        [SKOPEO_BIN, "list-tags", f"docker://{canonical}"], timeout=_tags_timeout
    )
    if rc != 0:
        raise RuntimeError((err or out or "skopeo list-tags falló")[-600:])
    tags = json.loads(out).get("Tags") or []
    with _cache_lock:
        _tags_cache[canonical] = tags
    return tags


def read_env_value(path, key):
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except Exception:
        return None
    rx = re.compile(r"^\s*" + re.escape(key) + r"\s*=\s*(.*?)\s*$")
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = rx.match(line)
        if m:
            val = m.group(1).strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1]
            return val
    return None



def compose_workdir(container):
    rc, out, err = run([DOCKER_BIN, "inspect", container], 20)
    if rc != 0:
        raise RuntimeError(err or f"docker inspect falló para {container}")
    j = json.loads(out)[0]
    labels = ((j.get("Config") or {}).get("Labels") or {})
    workdir = (labels.get("com.docker.compose.project.working_dir") or "").strip()
    if not workdir:
        raise RuntimeError(f"{container}: sin directorio Compose")
    wd = Path(workdir).resolve()
    if not wd.is_dir() or not path_under_allowed_root(wd):
        allowed = ", ".join(str(x) for x in configured_compose_roots()) or "ninguna"
        raise RuntimeError(
            f"{container}: directorio Compose no permitido: {wd} "
            f"(rutas autorizadas: {allowed})"
        )
    return wd


def check_immich_group():
    group = {
        "id": "immich", "name": "Immich", "installed": "N/D", "latest": "N/D",
        "update": False, "actionable": False, "bulk_allowed": False,
        "check": "error", "reason": None,
        "backup_configured": None, "backup_strategy": None, "major_update": False,
        "members": ["immich_server", "immich_machine_learning"],
    }
    recovery = load_recovery("immich_server")
    if recovery:
        group.update({
            "installed": recovery.get("previous_image") or "N/D",
            "latest": recovery.get("failed_image") or "N/D",
            "update": True,
            "actionable": False,
            "bulk_allowed": False,
            "check": "manual_recovery",
            "reason": (
                "Recuperación manual requerida · servicios detenidos · "
                f"backup {recovery.get('backup')} · marcador {recovery.get('marker')}"
            ),
            "backup_configured": True,
            "backup_strategy": recovery.get("backup_strategy"),
            "recovery_backup": recovery.get("backup"),
            "recovery_instructions": recovery.get("instructions") or [],
            "recovery_marker": recovery.get("marker"),
        })
        return group
    try:
        immich_dir = compose_workdir("immich_server")
        immich_env = immich_dir / ".env"
        current = read_env_value(immich_env, "IMMICH_VERSION")
        if not current:
            raise RuntimeError(f"IMMICH_VERSION no está definida en {immich_env}")
        cur = version_tag(current)
        if not cur or len(cur["nums"]) < 3:
            raise RuntimeError(f"IMMICH_VERSION no está fijada a una versión completa: {current}")

        req = urllib.request.Request(
            "https://api.github.com/repos/immich-app/immich/releases/latest",
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": "server-dashboard",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        release = None
        last_error = None
        for attempt in range(2):
            try:
                with urllib.request.urlopen(req, timeout=min(12, max(1, int(_deadline_remaining() or 12)))) as response:
                    release = json.loads(response.read().decode("utf-8"))
                break
            except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
                last_error = exc
                if attempt:
                    break
                time.sleep(0.5)
        if release is None:
            raise RuntimeError(f"GitHub no respondió: {last_error}")

        latest = str(release.get("tag_name") or "").strip()
        if not latest:
            raise RuntimeError("GitHub no devolvió tag_name para la última release de Immich")
        lat = version_tag(latest)
        if not lat or len(lat["nums"]) < 3:
            raise RuntimeError(f"Versión remota de Immich no reconocida: {latest}")

        group["installed"] = current
        group["latest"] = latest

        # Un salto de versión mayor requiere revisión manual de las notas de migración.
        if lat["nums"][0] != cur["nums"][0]:
            group["update"] = lat["nums"] > cur["nums"]
            group["actionable"] = False
            group["major_update"] = bool(group["update"])
            group["check"] = "manual" if group["update"] else "current"
            group["reason"] = (
                f"Nueva versión mayor {latest}; requiere revisión manual antes de cambiar IMMICH_VERSION"
                if group["update"] else
                "server + machine-learning comparten IMMICH_VERSION; PostgreSQL y Redis permanecen fijados"
            )
            return group

        group["update"] = lat["nums"] > cur["nums"]
        if group["update"]:
            backup_ok, backup_strategy, backup_reason = backup_plan_status("immich_server")
            group["backup_configured"] = backup_ok
            group["backup_strategy"] = backup_strategy
            if not backup_ok:
                group["actionable"] = False
                group["check"] = "blocked"
                group["reason"] = f"Actualización bloqueada: {backup_reason}"
            else:
                group["actionable"] = True
                group["check"] = "update"
                group["reason"] = (
                    "server + machine-learning comparten IMMICH_VERSION; "
                    "PostgreSQL y Redis permanecen fijados"
                )
        else:
            group["actionable"] = False
            group["check"] = "current"
            group["reason"] = (
                "server + machine-learning comparten IMMICH_VERSION; "
                "PostgreSQL y Redis permanecen fijados"
            )
    except Exception as e:
        group["reason"] = str(e)
    return group

def check_one(row):
    name = row["name"]
    result = {
        "name": name, "status": row.get("status") or "", "image": row.get("image") or "",
        "installed": "N/D", "latest": "N/D", "remote_tag": None,
        "update": False, "actionable": False, "bulk_allowed": False,
        "action_mode": None, "check": "unknown", "error": None,
        "source_mode": None, "source_file": None, "source_value": None, "reason": None,
        "running": None, "stopped": None, "project": None, "service": None,
        "depends_on": [], "environment_files": [],
        "installed_tag": None, "candidate_tag": None,
        "installed_image": None, "installed_digest": None,
        "candidate_image": None, "candidate_digest": None,
        "backup_configured": None, "backup_strategy": None, "major_update": False,
        "recovery_backup": None, "recovery_instructions": [], "recovery_marker": None,
    }
    recovery = load_recovery(name)
    if recovery:
        result.update({
            "installed": recovery.get("previous_image") or "N/D",
            "latest": recovery.get("failed_image") or "N/D",
            "update": True,
            "actionable": False,
            "bulk_allowed": False,
            "check": "manual_recovery",
            "reason": (
                "Recuperación manual requerida · servicios detenidos · "
                f"backup {recovery.get('backup')} · marcador {recovery.get('marker')}"
            ),
            "backup_configured": True,
            "backup_strategy": recovery.get("backup_strategy"),
            "recovery_backup": recovery.get("backup"),
            "recovery_instructions": recovery.get("instructions") or [],
            "recovery_marker": recovery.get("marker"),
        })
        return result
    if name in ("immich_server", "immich_machine_learning") and _immich_group:
        result["installed"] = _immich_group.get("installed", "N/D")
        result["latest"] = _immich_group.get("latest", "N/D")
        result["check"] = "grouped"
        result["group"] = "immich"
        result["backup_configured"] = _immich_group.get("backup_configured")
        result["backup_strategy"] = _immich_group.get("backup_strategy")
        result["major_update"] = _immich_group.get("major_update", False)
        result["reason"] = "Gestionado conjuntamente mediante IMMICH_VERSION"
        return result
    try:
        j, image_ref, repo_digests, local_meta = local_image_info(name)
        labels = ((j.get("Config") or {}).get("Labels") or {})
        result["running"] = bool((j.get("State") or {}).get("Running"))
        result["stopped"] = not result["running"]
        result["project"] = str(labels.get("com.docker.compose.project") or "").strip() or None
        result["service"] = str(labels.get("com.docker.compose.service") or "").strip() or None
        result["depends_on"] = _depends_on(j)
        result["environment_files"] = _environment_files(j)
        canonical, current_tag, digest = split_ref(image_ref)
        if not canonical:
            raise RuntimeError("imagen sin referencia de registro")
        result["image"] = image_ref
        result["installed_image"] = image_ref
        result["installed_tag"] = current_tag
        result["installed"] = metadata_version(local_meta, current_tag)
        result["installed_digest"] = digest

        source = compose_source(j)
        result["source_mode"] = source.get("mode")
        result["source_file"] = source.get("file")
        result["source_value"] = source.get("value")
        result["reason"] = source.get("reason")

        # Un digest es una fijación intencionada: nunca lo cambia el panel.
        if digest or source.get("mode") == "digest":
            result["check"] = "protected"
            result["latest"] = "Fijado por SHA256"
            result["reason"] = "Imagen fijada por digest SHA256; no se modifica"
            return result

        # Si Compose no es identificable, mostramos información pero no habilitamos cambios.
        if source.get("mode") in ("unknown", "external"):
            result["check"] = "manual"
            result["reason"] = source.get("reason") or "Configuración Compose no identificable"

        # Etiqueta fija completa: busca una versión más nueva SOLO en la misma rama mayor.
        fixed = is_fixed_version_tag(current_tag)
        latest_tag = current_tag
        major_candidate = None
        if fixed:
            tags = skopeo_tags(canonical)
            latest_tag, latest_any = choose_latest_versions(current_tag, tags)
            cur = version_tag(current_tag)
            any_parsed = version_tag(latest_any)
            if (
                latest_any != current_tag
                and cur and any_parsed
                and any_parsed["nums"][0] != cur["nums"][0]
            ):
                major_candidate = latest_any

        if major_candidate:
            remote_candidate = skopeo_inspect(f"docker://{canonical}:{major_candidate}")
            candidate_digest = remote_candidate.get("Digest")
            result["remote_tag"] = major_candidate
            result["candidate_tag"] = major_candidate
            result["latest"] = metadata_version(remote_candidate, major_candidate)
            result["candidate_image"] = f"{canonical}:{major_candidate}"
            result["candidate_digest"] = candidate_digest
            result["major_update"] = True
            result["update"] = True
            result["actionable"] = False
            result["bulk_allowed"] = False
            result["check"] = "major"
            result["reason"] = (
                f"Nueva versión mayor {major_candidate}; requiere revisión manual "
                "antes de actualizar"
            )
            return result

        remote_ref = f"docker://{canonical}:{latest_tag}"
        remote = skopeo_inspect(remote_ref)
        remote_digest = remote.get("Digest")
        local_digest = local_digest_for(repo_digests, canonical)
        result["remote_tag"] = latest_tag
        result["candidate_tag"] = latest_tag
        result["latest"] = metadata_version(remote, latest_tag)
        result["candidate_image"] = f"{canonical}:{latest_tag}"
        result["candidate_digest"] = remote_digest
        result["local_digest"] = local_digest
        result["remote_digest"] = remote_digest
        result["installed_digest"] = local_digest

        version_advance = fixed and latest_tag != current_tag
        digest_advance = (not version_advance and local_digest and remote_digest and local_digest != remote_digest)
        available = bool(version_advance or digest_advance)
        result["update"] = available
        if available:
            if version_advance:
                result["reason"] = f"Nueva versión {latest_tag} en la misma rama mayor"
            elif digest_advance:
                result["reason"] = "Etiqueta sin cambio con digest nuevo publicado"

        # Variables como IMMICH_VERSION se revisan, pero el panel NO toca .env automáticamente.
        if source.get("mode") == "variable":
            result["actionable"] = False
            result["bulk_allowed"] = False
            result["check"] = "manual" if available else "managed"
            result["reason"] = "Versión gestionada por variable/.env; actualización manual protegida"
            return result

        if source.get("mode") != "literal":
            result["actionable"] = False
            result["bulk_allowed"] = False
            result["check"] = "manual" if (available or source.get("mode") == "external") else "managed"
            return result

        if available:
            backup_ok, backup_strategy, backup_reason = backup_plan_status(name)
            result["backup_configured"] = backup_ok
            result["backup_strategy"] = backup_strategy
            if not backup_ok:
                result["actionable"] = False
                result["bulk_allowed"] = False
                result["check"] = "blocked"
                result["reason"] = f"Actualización bloqueada: {backup_reason}"
                return result
            result["actionable"] = True
            if version_advance:
                # Cambia el tag literal del Compose, con copia y rollback. Nunca en actualización masiva.
                result["action_mode"] = "rewrite_tag"
                result["bulk_allowed"] = False
            else:
                # Tags flotantes (latest/stable/lts/15/11.8/8-alpine...) solo hacen pull del mismo tag.
                result["action_mode"] = "pull_only"
                result["bulk_allowed"] = bool(result["running"])
            if not result["running"]:
                result["bulk_allowed"] = False
                result["reason"] = (
                    (result.get("reason") or "")
                    + (" · " if result.get("reason") else "")
                    + "Contenedor detenido; se actualizará sin arrancarlo"
                )
            result["check"] = "update"
        else:
            result["check"] = "current"
    except Exception as e:
        result["error"] = str(e)
        result["check"] = "error"
        result["update"] = False
        result["actionable"] = False
        result["bulk_allowed"] = False
    return result


def main():
    global _immich_group
    try:
        timeout = int(load_dashboard_config().get(
            "DASHBOARD_DOCKER_CHECK_TIMEOUT",
            os.environ.get("MIURA_DOCKER_CHECK_TIMEOUT", DEFAULT_CHECK_TIMEOUT),
        ))
    except (TypeError, ValueError):
        timeout = DEFAULT_CHECK_TIMEOUT
    if timeout <= 0:
        timeout = DEFAULT_CHECK_TIMEOUT
    globals()["_deadline"] = time.monotonic() + timeout
    if demo_mode():
        print("Docker: comprobación omitida en modo demo")
        return
    if shutil.which("docker") is None:
        print("Docker: no instalado; comprobación omitida")
        return
    rc, out, err = run([DOCKER_BIN, "ps", "-a", "--format", "{{json .}}"], 25)
    if rc != 0:
        raise SystemExit(err or "docker ps falló")
    rows = []
    for line in out.splitlines():
        if not line.strip():
            continue
        j = json.loads(line)
        rows.append({"name": j.get("Names") or "", "image": j.get("Image") or "", "status": j.get("Status") or ""})

    names = {r["name"] for r in rows}
    if {"immich_server", "immich_machine_learning"}.issubset(names):
        _immich_group = check_immich_group()
    else:
        _immich_group = None

    results = []
    # Pocas conexiones simultáneas para no castigar Docker Hub/GHCR.
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
        futures = [ex.submit(check_one, row) for row in rows]
        for fut in concurrent.futures.as_completed(futures):
            results.append(fut.result())

    order = {r["name"]: i for i, r in enumerate(rows)}
    results.sort(key=lambda r: order.get(r["name"], 9999))
    group_updates = 1 if (_immich_group and _immich_group.get("update") and _immich_group.get("actionable")) else 0
    updates = sum(1 for r in results if r.get("update") and r.get("actionable")) + group_updates
    bulk_updates = sum(1 for r in results if r.get("update") and r.get("bulk_allowed"))
    manual_updates = sum(
        1 for r in results
        if r.get("update") and not r.get("actionable") and r.get("check") != "blocked"
    )
    blocked = sum(1 for r in results if r.get("check") == "blocked") + (
        1 if (_immich_group and _immich_group.get("check") == "blocked") else 0
    )
    protected = sum(1 for r in results if r.get("check") == "protected")
    errors = sum(1 for r in results if r.get("check") == "error") + (
        1 if (_immich_group and _immich_group.get("check") == "error") else 0
    )
    payload = {
        "timestamp": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "count": len(results), "updates": updates, "bulk_updates": bulk_updates,
        "manual_updates": manual_updates, "blocked": blocked, "protected": protected, "errors": errors,
        "groups": ([_immich_group] if _immich_group else []), "containers": results,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="docker-updates-", suffix=".json", dir=str(OUT.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
            f.write("\n")
        os.chmod(tmp, 0o644)
        os.replace(tmp, OUT)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    if _immich_group is None:
        immich_state = "Immich no instalado"
    elif _immich_group.get("check") == "error":
        immich_state = "Immich sin comprobar"
    else:
        immich_state = f"Immich {_immich_group.get('installed')}→{_immich_group.get('latest')}"
    print(f"Docker: {len(results)} comprobados · {updates} actualizables · {bulk_updates} seguros en lote · {manual_updates} manuales · {blocked} bloqueados · {protected} protegidos · {errors} sin comprobar · {immich_state}")


if __name__ == "__main__":
    if demo_mode():
        print("Docker: comprobación omitida en modo demo")
        sys.exit(0)
    lock_path = "/run/server-dashboard-docker-updates/docker-check.lock"
    os.makedirs(os.path.dirname(lock_path), exist_ok=True)
    with open(lock_path, "w", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Docker: comprobación de versiones ya en curso")
            sys.exit(0)
        main()
