#!/usr/bin/env python3
"""Fail-closed network preflight and sealed rollback snapshots for Miura Panel."""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import pathlib
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
from typing import Any

MANIFEST_VERSION = 1
MANIFEST_NAME = "rollback-state.json"
PERSISTENT_PATHS = (
    "etc/server-dashboard.conf",
    "etc/spanish-empire-panel",
    "etc/sudoers.d/server-dashboard-admin-update",
    "var/lib/server-dashboard/preferences",
    "var/lib/spanish-empire-panel-admin",
)
MANAGED_UNITS = (
    "server-dashboard-web.service",
    "server-dashboard-collect.service",
    "server-dashboard-collect.timer",
    "server-dashboard-collector.service",
    "server-dashboard-collector.timer",
    "server-dashboard-admin.service",
    "server-dashboard-admin-local-update.service",
    "server-dashboard-admin-update-trigger.socket",
    "server-dashboard-admin-update-trigger@.service",
)
UNIT_PATHS = tuple(f"etc/systemd/system/{unit}" for unit in MANAGED_UNITS)
BACKUP_PATHS = PERSISTENT_PATHS + UNIT_PATHS + (
    "var/www/server-dashboard",
    "usr/local/sbin/server-dashboard-collect.py",
    "usr/local/sbin/server-dashboard-live.py",
    "usr/local/sbin/server-dashboard-admin.py",
    "usr/local/sbin/miura-panel-admin-setup",
    "usr/local/sbin/spanish-empire-panel-admin-setup",
    "usr/local/sbin/sep-admin-fleet.py",
    "usr/local/sbin/miura-panel-fleet",
    "usr/local/sbin/miura-panel-fleet-docker",
    "usr/local/sbin/spanish-empire-panel-fleet-receiver",
    "usr/local/sbin/server-dashboard-docker-action.py",
    "usr/local/sbin/server-dashboard-docker-updates.py",
    "usr/local/sbin/miura-panel-update",
    "usr/local/sbin/spanish-empire-panel-update",
    "usr/local/sbin/server-dashboard-admin-update-trigger",
    "usr/local/sbin/miura-panel-uninstall",
    "usr/local/sbin/uninstall-server-dashboard.sh",
)
AUTHORIZED_V4 = tuple(map(ipaddress.ip_network, (
    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10",
)))


class UpgradeStateError(Exception):
    """Base error that can be shown without leaking snapshot content."""


class NetworkPolicyUnknown(UpgradeStateError):
    pass


class NetworkPolicyInvalid(UpgradeStateError):
    pass


class UnsafeStatePath(UpgradeStateError):
    pass


class BackupIntegrityError(UpgradeStateError):
    pass


def _rooted(root: pathlib.Path, rel: str) -> pathlib.Path:
    if pathlib.PurePosixPath(rel).is_absolute() or ".." in pathlib.PurePosixPath(rel).parts or "\\" in rel:
        raise UnsafeStatePath(f"ruta de snapshot inválida: {rel}")
    root = root.resolve(strict=True)
    current = root
    for part in pathlib.PurePosixPath(rel).parts:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode):
            allowed_aliases = {
                "usr/local/sbin/miura-panel-update": "spanish-empire-panel-update",
                "usr/local/sbin/miura-panel-uninstall": "uninstall-server-dashboard.sh",
            }
            expected = allowed_aliases.get(rel)
            if part != pathlib.PurePosixPath(rel).parts[-1] or expected is None or os.readlink(current) != expected:
                raise UnsafeStatePath(f"no se siguen enlaces en estado de rollback: {rel}")
    return current


def _read_config(path: pathlib.Path) -> dict[str, list[str]]:
    try:
        info = path.lstat()
    except FileNotFoundError as exc:
        raise NetworkPolicyUnknown("falta /etc/server-dashboard.conf; se cancela antes de modificar la instalación") from exc
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise UnsafeStatePath("server-dashboard.conf debe ser regular y sin enlaces físicos")
    values: dict[str, list[str]] = {}
    with path.open("r", encoding="utf-8") as source:
        for raw in source:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key in {"DASHBOARD_ALLOWED_NETWORKS", "DASHBOARD_HTTP_BIND_IP", "DASHBOARD_BIND_IP"}:
                values.setdefault(key, []).append(value.strip().strip("\"'").strip())
    return values


def check_upgrade_network_policy(root: os.PathLike[str] | str) -> str:
    """Validate that a legacy upgrade has an explicit, safe-to-preserve ACL.

    We do not infer missing ACLs from a newer default or widen them. A missing
    ACL is safe only when the configured read-only listener is provably bound
    to loopback; otherwise the operator must set the intended CIDRs explicitly.
    """
    root_path = pathlib.Path(root).resolve(strict=True)
    values = _read_config(_rooted(root_path, "etc/server-dashboard.conf"))
    allowed = values.get("DASHBOARD_ALLOWED_NETWORKS", [])
    if len(allowed) > 1:
        raise NetworkPolicyInvalid("DASHBOARD_ALLOWED_NETWORKS está duplicada; corrige la ACL antes de actualizar")
    if allowed:
        raw = allowed[0]
        if not raw:
            raise NetworkPolicyInvalid("DASHBOARD_ALLOWED_NETWORKS está vacía; define explícitamente las redes autorizadas")
        parts = [part.strip() for part in raw.split(",") if part.strip()]
        if len(parts) != len(raw.split(",")) or not parts or len(parts) > 64:
            raise NetworkPolicyInvalid("DASHBOARD_ALLOWED_NETWORKS tiene una lista vacía o demasiadas entradas")
        try:
            nets = [ipaddress.ip_network(part, strict=False) for part in parts]
        except ValueError as exc:
            raise NetworkPolicyInvalid("DASHBOARD_ALLOWED_NETWORKS contiene un CIDR inválido") from exc
        if any(net.version != 4 or not any(net.subnet_of(parent) for parent in AUTHORIZED_V4) for net in nets):
            raise NetworkPolicyInvalid("DASHBOARD_ALLOWED_NETWORKS contiene una red no admitida")
        return "explicit"

    bind_values = values.get("DASHBOARD_HTTP_BIND_IP") or values.get("DASHBOARD_BIND_IP") or ["127.0.0.1"]
    if len(bind_values) != 1:
        raise NetworkPolicyUnknown("bind HTTP duplicado; no se puede inferir el acceso previo de forma segura")
    try:
        bind_ip = ipaddress.ip_address(bind_values[0])
    except ValueError as exc:
        raise NetworkPolicyUnknown("bind HTTP no es una IP verificable; define la ACL explícitamente") from exc
    if bind_ip.version != 4 or not bind_ip.is_loopback:
        raise NetworkPolicyUnknown(
            "falta DASHBOARD_ALLOWED_NETWORKS y el bind HTTP no es loopback; no se puede determinar la ACL previa. "
            "No se modificó la instalación. Añade a /etc/server-dashboard.conf los CIDR exactos ya autorizados "
            "(LAN RFC1918, peers Tailscale /32, redes ZeroTier/WireGuard) y vuelve a ejecutar; no uses 100.64.0.0/10."
        )
    return "loopback-only"


def _backup_directory(path: os.PathLike[str] | str) -> pathlib.Path:
    candidate = pathlib.Path(path)
    try:
        info = candidate.lstat()
    except FileNotFoundError as exc:
        raise BackupIntegrityError("directorio de backup inexistente") from exc
    if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
        raise UnsafeStatePath("directorio de backup no debe ser symlink")
    if stat.S_IMODE(info.st_mode) & 0o077:
        raise BackupIntegrityError("el directorio de backup debe ser privado (0700)")
    if info.st_uid != os.geteuid():
        raise BackupIntegrityError("el directorio de backup no pertenece al usuario de recuperación")
    return candidate.resolve(strict=True)


def _check_archive(path: pathlib.Path, *, require_private: bool) -> None:
    try:
        info = path.lstat()
    except FileNotFoundError as exc:
        raise BackupIntegrityError("archivo de backup inexistente") from exc
    if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or info.st_nlink != 1:
        raise UnsafeStatePath("archivo de backup debe ser regular y exclusivo")
    if info.st_uid != os.geteuid():
        raise BackupIntegrityError("archivo de backup no pertenece al usuario de recuperación")
    if require_private and stat.S_IMODE(info.st_mode) != 0o600:
        raise BackupIntegrityError("archivo de backup debe ser privado (0600)")


def _hash_file(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    fd = os.open(path, flags)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            raise UnsafeStatePath(f"archivo de estado inseguro: {path.name}")
        while True:
            block = os.read(fd, 1024 * 1024)
            if not block:
                break
            digest.update(block)
    finally:
        os.close(fd)
    return digest.hexdigest()


def _tree_records(root: pathlib.Path, rel: str) -> list[dict[str, Any]]:
    path = _rooted(root, rel)
    try:
        st = path.lstat()
    except FileNotFoundError:
        return []
    records: list[dict[str, Any]] = []
    stack = [(path, rel)]
    while stack:
        current, current_rel = stack.pop()
        info = current.lstat()
        if stat.S_ISLNK(info.st_mode):
            # The only state symlinks supported are the two documented command aliases.
            if current_rel == "usr/local/sbin/miura-panel-update" and os.readlink(current) == "spanish-empire-panel-update":
                records.append({"path": current_rel, "kind": "symlink", "target": "spanish-empire-panel-update",
                                "uid": info.st_uid, "gid": info.st_gid, "mode": stat.S_IMODE(info.st_mode), "mtime_ns": info.st_mtime_ns})
                continue
            if current_rel == "usr/local/sbin/miura-panel-uninstall" and os.readlink(current) == "uninstall-server-dashboard.sh":
                records.append({"path": current_rel, "kind": "symlink", "target": "uninstall-server-dashboard.sh",
                                "uid": info.st_uid, "gid": info.st_gid, "mode": stat.S_IMODE(info.st_mode), "mtime_ns": info.st_mtime_ns})
                continue
            raise UnsafeStatePath(f"symlink no permitido en snapshot: {current_rel}")
        if stat.S_ISDIR(info.st_mode):
            records.append({"path": current_rel, "kind": "directory", "uid": info.st_uid, "gid": info.st_gid,
                            "mode": stat.S_IMODE(info.st_mode), "mtime_ns": info.st_mtime_ns})
            children = sorted(current.iterdir(), key=lambda p: p.name, reverse=True)
            for child in children:
                stack.append((child, f"{current_rel}/{child.name}"))
        elif stat.S_ISREG(info.st_mode):
            if info.st_nlink != 1:
                raise UnsafeStatePath(f"hardlink no permitido en snapshot: {current_rel}")
            records.append({"path": current_rel, "kind": "file", "uid": info.st_uid, "gid": info.st_gid,
                            "mode": stat.S_IMODE(info.st_mode), "size": info.st_size,
                            "sha256": _hash_file(current), "mtime_ns": info.st_mtime_ns})
        else:
            raise UnsafeStatePath(f"archivo especial no permitido en snapshot: {current_rel}")
    return records


def _systemctl(root_prefix: pathlib.Path | None, *args: str) -> tuple[str, int]:
    command = ["systemctl"]
    if root_prefix is not None:
        command.append(f"--root={root_prefix}")
    command.extend(args)
    result = subprocess.run(command, text=True, capture_output=True, check=False)
    return result.stdout.strip() or result.stderr.strip(), result.returncode


def _root_links(root: pathlib.Path, unit: str) -> dict[str, str]:
    targets = ("multi-user.target.wants", "timers.target.wants", "sockets.target.wants", "basic.target.wants")
    links: dict[str, str] = {}
    for target in targets:
        link = root / "etc/systemd/system" / target / unit
        try:
            info = link.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISLNK(info.st_mode):
            raise UnsafeStatePath(f"estado systemd no es symlink gestionado: {target}/{unit}")
        target_text = os.readlink(link)
        target_path = root / target_text.lstrip("/") if target_text.startswith("/") else link.parent / target_text
        try:
            resolved = target_path.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise UnsafeStatePath(f"ruta de wants enlazada/no verificable: {target}/{unit}") from exc
        allowed = {root / "etc/systemd/system" / unit, root / "usr/lib/systemd/system" / unit,
                   root / "lib/systemd/system" / unit}
        if resolved not in allowed or not resolved.is_file() or resolved.is_symlink():
            raise UnsafeStatePath(f"destino inesperado enlazado en wants: {target}/{unit}")
        links[target] = target_text
    return links


def _unit_snapshot(root: pathlib.Path, root_prefix: bool) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    systemd_root = root / "etc/systemd/system"
    for unit in MANAGED_UNITS:
        unit_file = systemd_root / unit
        if unit_file.exists() and not unit_file.is_file():
            raise UnsafeStatePath(f"unidad systemd no regular: {unit}")
        if unit_file.is_symlink():
            raise UnsafeStatePath(f"no se puede respaldar una unidad enmascarada/enlazada: {unit}")
        if root_prefix:
            links = _root_links(root, unit)
            enabled = "enabled" if links else "disabled"
            active = None
        else:
            is_template = "@" in unit
            enabled_text, enabled_status = _systemctl(None, "is-enabled", unit)
            active_text = ""
            enabled = enabled_text.splitlines()[0].strip().lower() if enabled_text else "not-found"
            known_enabled = {"enabled", "enabled-runtime", "linked", "linked-runtime", "disabled", "static", "indirect", "generated", "transient", "alias", "masked", "masked-runtime", "not-found"}
            known_active = {"active", "reloading", "inactive", "failed", "activating", "deactivating", "maintenance", "refreshing", "unknown", "not-found"}
            if enabled not in known_enabled:
                if "not found" in enabled_text.lower() or "could not be found" in enabled_text.lower():
                    enabled = "not-found"
                else:
                    raise UnsafeStatePath(f"no se pudo determinar el estado enabled de {unit}: {enabled_text}")
            if enabled == "not-found":
                active = "not-found"
            elif is_template:
                # systemd refuses is-active on a template name such as
                # foo@.service; only its instances can be active.  Snapshotting
                # the template as inactive avoids calling that invalid query.
                active = "inactive"
            else:
                active_text, active_status = _systemctl(None, "is-active", unit)
                active = active_text.splitlines()[0].strip().lower() if active_text else "unknown"
                if active not in known_active:
                    if "not found" in active_text.lower() or "could not be found" in active_text.lower():
                        active = "not-found"
                    else:
                        raise UnsafeStatePath(f"no se pudo determinar el estado active de {unit}: {active_text}")
            if enabled in ("masked", "masked-runtime"):
                raise UnsafeStatePath(f"unidad enmascarada; no se puede snapshotear sin alterar la política: {unit}")
        result[unit] = {"enabled": enabled, "active": active}
        if root_prefix:
            result[unit]["links"] = links
    return result


def _atomic_json(path: pathlib.Path, value: dict[str, Any]) -> None:
    tmp = path.with_name(path.name + f".tmp-{os.getpid()}")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(tmp, flags, 0o600)
    try:
        payload = (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()
        offset = 0
        while offset < len(payload):
            offset += os.write(fd, payload[offset:])
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)
    os.chmod(path, 0o600)


def capture_state(root: os.PathLike[str] | str, backup: os.PathLike[str] | str, *, root_prefix: bool = False) -> dict[str, Any]:
    root_path = pathlib.Path(root).resolve(strict=True)
    backup_path = _backup_directory(backup)
    records: list[dict[str, Any]] = []
    for rel in PERSISTENT_PATHS + UNIT_PATHS:
        records.extend(_tree_records(root_path, rel))
    value: dict[str, Any] = {
        "schema_version": MANIFEST_VERSION,
        "root_prefix": bool(root_prefix),
        "records": records,
        "units": _unit_snapshot(root_path, root_prefix),
        "archive_sha256": None,
    }
    _atomic_json(backup_path / MANIFEST_NAME, value)
    return value


def _load_manifest(backup: pathlib.Path) -> dict[str, Any]:
    backup = _backup_directory(backup)
    manifest_path = backup / MANIFEST_NAME
    try:
        info = manifest_path.lstat()
    except FileNotFoundError as exc:
        raise BackupIntegrityError("backup heredado sin rollback-state.json: no se puede asegurar una restauración íntegra; conserva y restaura manualmente ese backup") from exc
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o600:
        raise BackupIntegrityError("manifiesto de rollback debe ser regular, exclusivo y modo 0600")
    try:
        value = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BackupIntegrityError("manifiesto de rollback inválido") from exc
    if value.get("schema_version") != MANIFEST_VERSION or not isinstance(value.get("records"), list):
        raise BackupIntegrityError("versión/formato de manifiesto de rollback no compatible")
    return value


def _safe_archive_members(archive: pathlib.Path) -> dict[str, tarfile.TarInfo]:
    try:
        tar = tarfile.open(archive, "r:gz")
    except (OSError, tarfile.TarError) as exc:
        raise BackupIntegrityError("archivo de backup gzip inválido") from exc
    with tar:
        members = tar.getmembers()
        if len(members) > 20000 or sum(max(0, item.size) for item in members) > 1024 * 1024 * 1024:
            raise BackupIntegrityError("backup supera límites de tamaño")
        result: dict[str, tarfile.TarInfo] = {}
        for item in members:
            path = pathlib.PurePosixPath(item.name)
            name = str(path)
            if path.is_absolute() or ".." in path.parts or not name or "\\" in item.name or name in result:
                raise BackupIntegrityError("backup contiene rutas inseguras o duplicadas")
            if item.issym():
                allowed = {"usr/local/sbin/miura-panel-update": "spanish-empire-panel-update",
                           "usr/local/sbin/miura-panel-uninstall": "uninstall-server-dashboard.sh"}
                if allowed.get(name) != item.linkname:
                    raise BackupIntegrityError("backup contiene un enlace fuera de la allowlist")
            elif not (item.isdir() or item.isfile()):
                raise BackupIntegrityError("backup contiene enlaces duros o archivos especiales")
            if item.mode & 0o7000 and not (name == "var/lib/server-dashboard/preferences" and item.isdir() and item.mode & 0o7777 == 0o2770):
                raise BackupIntegrityError(f"backup contiene permisos especiales no permitidos: {name}")
            result[name] = item
        return result


def _manifest_entries(value: dict[str, Any]) -> dict[str, dict[str, Any]]:
    entries: dict[str, dict[str, Any]] = {}
    allowed_roots = set(PERSISTENT_PATHS + UNIT_PATHS)
    for item in value["records"]:
        rel = item.get("path")
        path = pathlib.PurePosixPath(str(rel))
        if path.is_absolute() or ".." in path.parts or "\\" in str(rel) or rel in entries:
            raise BackupIntegrityError("manifiesto contiene ruta inválida o duplicada")
        if not any(rel == root or rel.startswith(root + "/") for root in allowed_roots):
            raise BackupIntegrityError("manifiesto contiene ruta fuera del estado protegido")
        if item.get("kind") not in ("directory", "file", "symlink"):
            raise BackupIntegrityError("tipo de entrada de manifiesto desconocido")
        entries[rel] = item
    return entries


def _verify_records(value: dict[str, Any], members: dict[str, tarfile.TarInfo]) -> None:
    records = _manifest_entries(value)
    with tarfile.open(value["_archive"], "r:gz") as tar:
        for rel, item in records.items():
            member = members.get(rel)
            if member is None:
                raise BackupIntegrityError(f"backup incompleto: falta {rel}")
            if item["kind"] == "directory" and not member.isdir():
                raise BackupIntegrityError(f"tipo alterado en backup: {rel}")
            if item["kind"] == "symlink":
                if not member.issym() or member.linkname != item.get("target"):
                    raise BackupIntegrityError(f"symlink alterado en backup: {rel}")
            if item["kind"] == "file":
                if not member.isfile() or member.size != item.get("size"):
                    raise BackupIntegrityError(f"archivo alterado en backup: {rel}")
                stream = tar.extractfile(member)
                if stream is None:
                    raise BackupIntegrityError(f"archivo ilegible en backup: {rel}")
                digest = hashlib.sha256()
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(block)
                if digest.hexdigest() != item.get("sha256"):
                    raise BackupIntegrityError(f"hash no coincide en backup: {rel}")
            expected = (item.get("uid"), item.get("gid"), item.get("mode"))
            actual = (member.uid, member.gid, member.mode & 0o7777)
            if actual != expected:
                raise BackupIntegrityError(f"propietario/permisos no coinciden en backup: {rel}")


def seal_backup(backup: os.PathLike[str] | str, archive: os.PathLike[str] | str) -> None:
    backup_path = pathlib.Path(backup)
    archive_path = pathlib.Path(archive)
    value = _load_manifest(backup_path)
    _check_archive(archive_path, require_private=False)
    members = _safe_archive_members(archive_path)
    value["_archive"] = str(archive_path)
    _verify_records(value, members)
    value.pop("_archive", None)
    os.chmod(archive_path, 0o600)
    _check_archive(archive_path, require_private=True)
    value["archive_sha256"] = _hash_file(archive_path)
    _atomic_json(backup_path / MANIFEST_NAME, value)


def verify_backup(backup: os.PathLike[str] | str, archive: os.PathLike[str] | str) -> dict[str, Any]:
    backup_path = _backup_directory(backup)
    archive_path = pathlib.Path(archive)
    _check_archive(archive_path, require_private=True)
    value = _load_manifest(backup_path)
    digest = value.get("archive_sha256")
    if not isinstance(digest, str) or _hash_file(archive_path) != digest:
        raise BackupIntegrityError("SHA-256 del archivo de rollback no coincide")
    members = _safe_archive_members(archive_path)
    value["_archive"] = str(archive_path)
    _verify_records(value, members)
    value.pop("_archive", None)
    return value


def _remove_path(path: pathlib.Path) -> None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if stat.S_ISLNK(info.st_mode):
        raise UnsafeStatePath(f"rollback rechaza destino enlazado: {path}")
    if stat.S_ISDIR(info.st_mode):
        shutil.rmtree(path)
    elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
        path.unlink()
    else:
        raise UnsafeStatePath(f"rollback rechaza destino especial: {path}")


def _apply_metadata(path: pathlib.Path, item: dict[str, Any]) -> None:
    if os.geteuid() == 0:
        os.chown(path, int(item["uid"]), int(item["gid"]), follow_symlinks=False)
    else:
        st = path.lstat()
        if (st.st_uid, st.st_gid) != (int(item["uid"]), int(item["gid"])):
            try:
                os.chown(path, int(item["uid"]), int(item["gid"]), follow_symlinks=False)
            except PermissionError as exc:
                raise BackupIntegrityError(f"no se pueden restaurar owner/group de {item['path']}") from exc
    if item["kind"] != "symlink":
        os.chmod(path, int(item["mode"]), follow_symlinks=False)
    if item.get("mtime_ns") is not None and item["kind"] != "symlink":
        os.utime(path, ns=(int(item["mtime_ns"]), int(item["mtime_ns"])), follow_symlinks=False)


def restore_persistent_state(root: os.PathLike[str] | str, backup: os.PathLike[str] | str,
                             archive: os.PathLike[str] | str, *, root_prefix: bool = False) -> None:
    root_path = pathlib.Path(root).resolve(strict=True)
    backup_path = pathlib.Path(backup)
    archive_path = pathlib.Path(archive)
    value = verify_backup(backup_path, archive_path)
    records = _manifest_entries(value)
    members = _safe_archive_members(archive_path)
    with tempfile.TemporaryDirectory(prefix="miura-state-restore-") as temp_name:
        stage = pathlib.Path(temp_name)
        os.chmod(stage, 0o700)
        with tarfile.open(archive_path, "r:gz") as tar:
            for rel, item in records.items():
                target = stage / rel
                target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                if item["kind"] == "directory":
                    target.mkdir(exist_ok=True, mode=0o700)
                elif item["kind"] == "symlink":
                    target.symlink_to(item["target"])
                else:
                    member = members[rel]
                    source = tar.extractfile(member)
                    if source is None:
                        raise BackupIntegrityError(f"archivo ilegible: {rel}")
                    with source, target.open("xb") as output:
                        shutil.copyfileobj(source, output, length=1024 * 1024)
                _apply_metadata(target, item)
        # Validate all target chains before the first replacement.
        for rel in PERSISTENT_PATHS + UNIT_PATHS:
            _rooted(root_path, rel)
        # Replace only the declared snapshot roots, deepest roots first only
        # where they are independent; no broad /etc or /var replacement.
        for rel in reversed(PERSISTENT_PATHS + UNIT_PATHS):
            _remove_path(root_path / rel)
        for rel in PERSISTENT_PATHS + UNIT_PATHS:
            item = records.get(rel)
            source = stage / rel
            if item is None:
                continue
            target = root_path / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if item["kind"] == "directory":
                shutil.copytree(source, target, symlinks=False, copy_function=shutil.copyfile)
                # copytree does not preserve ownership or directory metadata.
                subtree = [r for key, r in records.items() if key == rel or key.startswith(rel + "/")]
                for entry in sorted(subtree, key=lambda x: (x["path"].count("/"), x["kind"] == "directory"), reverse=True):
                    _apply_metadata(root_path / entry["path"], entry)
            elif item["kind"] == "symlink":
                target.symlink_to(item["target"])
                _apply_metadata(target, item)
            else:
                shutil.copyfile(source, target)
                _apply_metadata(target, item)


def restore_unit_states(root: os.PathLike[str] | str, backup: os.PathLike[str] | str, *, root_prefix: bool = False) -> None:
    root_path = pathlib.Path(root).resolve(strict=True)
    value = _load_manifest(pathlib.Path(backup))
    units = value.get("units")
    if not isinstance(units, dict) or set(units) != set(MANAGED_UNITS):
        raise BackupIntegrityError("estado original de unidades no está completo")
    if root_prefix:
        wants_root = root_path / "etc/systemd/system"
        targets = ("multi-user.target.wants", "timers.target.wants", "sockets.target.wants", "basic.target.wants")
        for unit in MANAGED_UNITS:
            state = units[unit]
            for target in targets:
                link = wants_root / target / unit
                try:
                    info = link.lstat()
                except FileNotFoundError:
                    continue
                if not stat.S_ISLNK(info.st_mode):
                    raise UnsafeStatePath(f"rollback rechaza entrada wants no simbólica: {target}/{unit}")
                link_text = os.readlink(link)
                # During rollback, payload restoration may already have removed
                # a newly introduced unit, leaving its exact managed wants link
                # dangling. Validate its normalized lexical destination (not
                # the referent) so that this one safe link can be removed.
                if link_text.startswith("/"):
                    target_path = root_path / link_text.lstrip("/")
                else:
                    target_path = pathlib.Path(os.path.normpath(os.path.join(str(link.parent), link_text)))
                allowed = {root_path / "etc/systemd/system" / unit, root_path / "usr/lib/systemd/system" / unit,
                           root_path / "lib/systemd/system" / unit}
                if target_path not in allowed:
                    raise UnsafeStatePath(f"rollback rechaza destino wants ajeno: {target}/{unit}")
                link.unlink()
            for target, link_text in state.get("links", {}).items():
                if target not in targets or link_text not in (f"../{unit}", f"/etc/systemd/system/{unit}"):
                    raise BackupIntegrityError(f"manifiesto contiene enlace wants inválido: {unit}")
                link_dir = wants_root / target
                link_dir.mkdir(parents=True, exist_ok=True)
                link = link_dir / unit
                if link.exists() or link.is_symlink():
                    raise UnsafeStatePath(f"rollback no puede reemplazar wants existente: {target}/{unit}")
                os.symlink(link_text, link)
        return
    _systemctl(None, "daemon-reload")
    for unit in MANAGED_UNITS:
        if "@" in unit:
            # Template names cannot be passed to enable/disable/start/stop.
            # Their definitions were already restored and daemon-reloaded.
            continue
        state = units[unit]
        enabled = state.get("enabled")
        active = state.get("active")
        if enabled in ("enabled", "enabled-runtime", "linked", "linked-runtime"):
            args = ("enable", "--runtime", unit) if enabled.endswith("-runtime") else ("enable", unit)
            output, status = _systemctl(None, *args)
            if status:
                raise BackupIntegrityError(f"no se pudo restaurar enabled de {unit}: {output}")
        elif enabled in ("disabled", "not-found"):
            output, status = _systemctl(None, "disable", "--now", unit)
            if status and enabled != "not-found":
                raise BackupIntegrityError(f"no se pudo deshabilitar {unit}: {output}")
        if active == "active":
            # Restart long-lived units whose definitions/socket/listener may
            # have changed; never re-run oneshot jobs merely to restore state.
            restart_units = {
                "server-dashboard-web.service", "server-dashboard-admin.service",
                "server-dashboard-collect.timer", "server-dashboard-collector.timer",
                "server-dashboard-admin-update-trigger.socket",
            }
            action = "restart" if unit in restart_units else "start"
            output, status = _systemctl(None, action, unit)
            if status:
                raise BackupIntegrityError(f"no se pudo restaurar activo de {unit}: {output}")
        elif active in ("inactive", "failed", "unknown", "not-found"):
            _systemctl(None, "stop", unit)
    _systemctl(None, "daemon-reload")


def transition_to_current_units(root: os.PathLike[str] | str, *, root_prefix: bool = False) -> None:
    root_path = pathlib.Path(root).resolve(strict=True)
    if root_prefix:
        _systemctl(root_path, "disable", "server-dashboard-collect.timer")
        _systemctl(root_path, "disable", "server-dashboard-collect.service")
        return
    _systemctl(None, "stop", "server-dashboard-collect.timer")
    _systemctl(None, "stop", "server-dashboard-collect.service")
    _systemctl(None, "disable", "server-dashboard-collect.timer")
    _systemctl(None, "disable", "server-dashboard-collect.service")


def main(argv: list[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser()
    subs = parser.add_subparsers(dest="command", required=True)
    net = subs.add_parser("check-network"); net.add_argument("--root", required=True)
    snap = subs.add_parser("capture"); snap.add_argument("--root", required=True); snap.add_argument("--backup", required=True); snap.add_argument("--root-prefix", action="store_true")
    seal = subs.add_parser("seal"); seal.add_argument("--backup", required=True); seal.add_argument("--archive", required=True)
    verify = subs.add_parser("verify"); verify.add_argument("--backup", required=True); verify.add_argument("--archive", required=True)
    restore = subs.add_parser("restore"); restore.add_argument("--root", required=True); restore.add_argument("--backup", required=True); restore.add_argument("--archive", required=True); restore.add_argument("--root-prefix", action="store_true")
    unitstate = subs.add_parser("restore-unit-state"); unitstate.add_argument("--root", required=True); unitstate.add_argument("--backup", required=True); unitstate.add_argument("--root-prefix", action="store_true")
    transition = subs.add_parser("transition-units"); transition.add_argument("--root", required=True); transition.add_argument("--root-prefix", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "check-network":
            print(check_upgrade_network_policy(args.root))
        elif args.command == "capture":
            capture_state(args.root, args.backup, root_prefix=args.root_prefix)
        elif args.command == "seal":
            seal_backup(args.backup, args.archive)
        elif args.command == "verify":
            verify_backup(args.backup, args.archive)
        elif args.command == "restore":
            restore_persistent_state(args.root, args.backup, args.archive, root_prefix=args.root_prefix)
        elif args.command == "restore-unit-state":
            restore_unit_states(args.root, args.backup, root_prefix=args.root_prefix)
        elif args.command == "transition-units":
            transition_to_current_units(args.root, root_prefix=args.root_prefix)
    except UpgradeStateError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
