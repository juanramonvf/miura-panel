#!/usr/bin/env python3
"""Conservative Miura Panel remover. Unknown or modified paths are never deleted."""
import argparse
import hashlib
import json
import re
import os
import pwd
import grp
import stat
import subprocess
import sys
import shutil
from pathlib import Path

ROOT = Path(os.environ.get("MIURA_ROOT_PREFIX", "/")).resolve()
MANIFEST_REL = "var/lib/server-dashboard/miura-owned.json"
DATA = ("/var/lib/server-dashboard", "/var/lib/spanish-empire-panel-admin")
DATA_FILES = tuple("/var/www/server-dashboard/" + name for name in
                   ("data.json", "history.json", "docker-updates.json", "panel-update.json",
                    "fleet-role.json", "admin-status.json"))
PURGE_DATA = (*DATA, *DATA_FILES)
CONFIG_PATH = "/etc/server-dashboard.conf"
UNITS = ("server-dashboard-web.service", "server-dashboard-collector.service",
         "server-dashboard-collector.timer", "server-dashboard-admin.service",
         "server-dashboard-admin-fleet-check.service", "server-dashboard-admin-fleet-update.service",
         "server-dashboard-admin-fleet-trigger.socket", "server-dashboard-admin-fleet-trigger@.service",
         "server-dashboard-admin-local-update.service", "server-dashboard-admin-update-trigger.socket",
         "server-dashboard-admin-update-trigger@.service",
         "server-dashboard-docker-action.service", "server-dashboard-docker-updates.service",
         "server-dashboard-docker-updates.timer")
ALIASES = ("server-dashboard-collect.py", "server-dashboard-live.py", "server-dashboard-admin.py",
           "miura-panel-admin-setup", "sep-admin-fleet.py", "miura-panel-fleet",
           "miura-panel-fleet-docker", "spanish-empire-panel-fleet-receiver",
           "server-dashboard-docker-action.py", "server-dashboard-docker-updates.py",
           "miura-panel-update", "spanish-empire-panel-update", "server-dashboard-admin-update-trigger",
           "server-dashboard-admin-fleet-trigger", "miura-panel-uninstall")
WEB_FILES = ("version.json", "index.html", "admin.html", "admin-login.html", "admin-reset.html",
             "assets/sep-logo.png", "collect.py", "live.py", "admin-web.py", "admin-setup.py",
             "admin-fleet.py", "fleet.py", "fleet-docker.py", "fleet-receiver.py",
             "docker-action.py", "docker-updates.py", "update.py", "miura-uninstall.py", "network_access.py")
OWNED_PATHS = ({"/var/www/server-dashboard/" + n for n in WEB_FILES} |
               {"/usr/local/sbin/" + n for n in ALIASES} |
               {"/etc/systemd/system/" + n for n in UNITS})

class UnsafeState(Exception): pass

def target(path):
    if not path.startswith("/") or ".." in Path(path).parts:
        raise UnsafeState(f"unsafe manifest path: {path}")
    result = ROOT / path.lstrip("/")
    current = ROOT
    for component in Path(path.lstrip("/")).parts[:-1]:
        current = current / component
        if current.is_symlink():
            raise UnsafeState(f"symlinked parent path: {current}")
    return result

def verify_file(path, digest, data=None):
    if data is None:
        p = target(path)
        if not p.is_file() or p.is_symlink():
            raise UnsafeState(f"missing or non-regular managed file: {path}")
        data = p.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise UnsafeState(f"managed file changed: {path}")
    return True

def validate_entry(path, entry):
    if path not in OWNED_PATHS or not isinstance(entry, dict) or set(entry) != {"sha256", "uid", "gid", "mode"}:
        raise UnsafeState(f"invalid ownership entry: {path}")
    if not isinstance(entry["sha256"], str) or len(entry["sha256"]) != 64 or any(c not in "0123456789abcdef" for c in entry["sha256"]):
        raise UnsafeState(f"invalid digest: {path}")
    if any(type(entry[k]) is not int or entry[k] < 0 for k in ("uid", "gid", "mode")):
        raise UnsafeState(f"invalid ownership metadata: {path}")
    return entry

def account_provenance(manifest):
    allowed_users = {"sep-admin"}
    allowed_groups = {"sep-admin", "server-dashboard-read", "server-dashboard-prefs"}
    users = manifest.get("created_users", [])
    groups = manifest.get("created_groups", [])
    if (not isinstance(users, list) or any(type(name) is not str or name not in allowed_users for name in users) or
            not isinstance(groups, list) or any(type(name) is not str or name not in allowed_groups for name in groups)):
        raise UnsafeState("ownership manifest account provenance invalid")
    return set(users), set(groups)

def plan(manifest, purge=False):
    files = manifest.get("files", {})
    if not isinstance(files, dict): raise UnsafeState("invalid ownership manifest")
    for path, entry in files.items(): validate_entry(path, entry)
    created_users, created_groups = account_provenance(manifest)
    config_entry = manifest.get("config")
    if config_entry is not None:
        validate_config_entry(config_entry)
    remove_paths = set(files)
    if not purge: remove_paths.discard("/usr/local/sbin/miura-panel-uninstall")
    return {"remove_paths": sorted(remove_paths), "purge_paths": list(PURGE_DATA) if purge else [],
            "purge_config": [CONFIG_PATH] if purge and config_entry is not None else [],
            "remove_users": sorted(created_users), "remove_groups": sorted(created_groups)}

def validate_config_entry(entry):
    if not isinstance(entry, dict) or set(entry) != {"sha256", "uid", "gid", "mode"}:
        raise UnsafeState("invalid Miura config ownership record")
    if not isinstance(entry["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]):
        raise UnsafeState("invalid Miura config digest")
    if any(type(entry[k]) is not int or entry[k] < 0 for k in ("uid", "gid", "mode")):
        raise UnsafeState("invalid Miura config metadata")
    return entry


def config_entry_for(path):
    p = target(path)
    if not p.is_file() or p.is_symlink():
        return None
    st = p.lstat()
    if st.st_nlink != 1 or st.st_mode & 0o022:
        return None
    return {"sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "uid": st.st_uid,
            "gid": st.st_gid, "mode": st.st_mode & 0o7777}


def remove_owned_config(path, entry):
    if path != CONFIG_PATH:
        raise UnsafeState("config path is not on the Miura allowlist")
    entry = validate_config_entry(entry)
    p = target(path)
    try:
        st = p.lstat()
    except FileNotFoundError:
        return
    if (not stat.S_ISREG(st.st_mode) or p.is_symlink() or st.st_nlink != 1 or
            st.st_uid != entry["uid"] or st.st_gid != entry["gid"] or
            (st.st_mode & 0o7777) != entry["mode"] or
            hashlib.sha256(p.read_bytes()).hexdigest() != entry["sha256"]):
        raise UnsafeState("Miura config changed or ownership ambiguous; preserving")
    p.unlink()


def remove_purge_path(path):
    p = target(path)
    try: st = p.lstat()
    except FileNotFoundError: return
    if stat.S_ISLNK(st.st_mode):
        raise UnsafeState(f"refusing to purge symlink: {path}")
    allowed_uids = {0, os.getuid()}
    allowed_gids = {0, os.getgid()}
    for user in ("www-data", "sep-admin"):
        try: allowed_uids.add(pwd.getpwnam(user).pw_uid)
        except KeyError: pass
    for group in ("www-data", "sep-admin", "server-dashboard-read", "server-dashboard-prefs"):
        try: allowed_gids.add(grp.getgrnam(group).gr_gid)
        except KeyError: pass
    if st.st_uid not in allowed_uids or st.st_gid not in allowed_gids:
        raise UnsafeState(f"foreign ownership on purge path: {path}")
    if stat.S_ISDIR(st.st_mode):
        if path not in DATA:
            raise UnsafeState(f"directory not on purge allowlist: {path}")
        shutil.rmtree(p)
    elif stat.S_ISREG(st.st_mode):
        if path not in DATA_FILES or st.st_nlink != 1 or st.st_mode & 0o022:
            raise UnsafeState(f"unsafe mutable data file: {path}")
        p.unlink()
    else:
        raise UnsafeState(f"special file on purge path: {path}")

def load_manifest():
    p = target("/" + MANIFEST_REL)
    try:
        st = p.lstat()
        if not p.is_file() or p.is_symlink() or st.st_mode & 0o077:
            raise UnsafeState("ownership manifest permissions/type unsafe")
        if ROOT == Path("/") and st.st_uid != 0:
            raise UnsafeState("ownership manifest must be root-owned")
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc: raise UnsafeState("ownership manifest absent/invalid; refusing legacy uninstall") from exc
    if data.get("schema") != 2 or data.get("product") != "miura-panel": raise UnsafeState("ownership manifest identity mismatch")
    return data

def verify_accounts(actions):
    if ROOT != Path("/"): return
    created_users, created_groups = set(actions["remove_users"]), set(actions["remove_groups"])
    for user in created_users:
        try: account = pwd.getpwnam(user)
        except KeyError: continue
        if user != "sep-admin" or account.pw_shell != "/usr/sbin/nologin" or account.pw_dir != "/var/lib/spanish-empire-panel-admin":
            raise UnsafeState(f"account provenance changed: {user}")
        try: primary = grp.getgrnam("sep-admin")
        except KeyError: raise UnsafeState("owned account group missing")
        if account.pw_gid != primary.gr_gid:
            raise UnsafeState(f"account primary group changed: {user}")
    for group in created_groups:
        try: entry = grp.getgrnam(group)
        except KeyError: continue
        allowed_members = {"sep-admin"} if group == "sep-admin" and "sep-admin" in created_users else set()
        if set(entry.gr_mem) - allowed_members:
            raise UnsafeState(f"group has foreign members; preserving: {group}")

def record():
    out = target("/" + MANIFEST_REL)
    previous_users, previous_groups = set(), set()
    if out.exists() or out.is_symlink():
        previous = load_manifest()
        previous_users, previous_groups = account_provenance(previous)
    paths = ["/var/www/server-dashboard/" + n for n in WEB_FILES]
    paths += ["/usr/local/sbin/" + n for n in ALIASES]
    paths += ["/etc/systemd/system/" + n for n in UNITS]
    files = {}
    for rel in paths:
        p = target(rel)
        if p.is_file() and not p.is_symlink():
            st = p.stat()
            files[rel] = {"sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "uid": st.st_uid,
                          "gid": st.st_gid, "mode": st.st_mode & 0o7777}
    config_entry = None
    if os.getenv("MIURA_CONF_CREATED") == "1":
        config_entry = config_entry_for(CONFIG_PATH)
    else:
        prior = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
        prior_config = prior.get("config")
        if prior_config is not None:
            try:
                validate_config_entry(prior_config)
                p = target(CONFIG_PATH)
                st = p.lstat()
                if (stat.S_ISREG(st.st_mode) and not p.is_symlink() and st.st_nlink == 1 and
                    st.st_uid == prior_config["uid"] and st.st_gid == prior_config["gid"] and
                    (st.st_mode & 0o7777) == prior_config["mode"] and
                    hashlib.sha256(p.read_bytes()).hexdigest() == prior_config["sha256"]):
                    config_entry = prior_config
            except (UnsafeState, OSError):
                pass
    created_users = sorted(previous_users | ({"sep-admin"} if os.getenv("MIURA_CREATED_USER") == "1" else set()))
    created_groups = sorted(previous_groups | {n for n, env in (("sep-admin", "MIURA_CREATED_ADMIN_GROUP"),
                                                                 ("server-dashboard-read", "MIURA_CREATED_READ_GROUP"),
                                                                 ("server-dashboard-prefs", "MIURA_CREATED_PREFS_GROUP"))
                            if os.getenv(env) == "1"})
    manifest = {"schema": 2, "product": "miura-panel", "files": files,
                "created_users": created_users, "created_groups": created_groups}
    if config_entry is not None:
        manifest["config"] = config_entry
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp"); tmp.write_text(json.dumps(manifest, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600); os.replace(tmp, out)

def run(purge=False):
    try: manifest = load_manifest()
    except UnsafeState:
        if not any(target(p).exists() or target(p).is_symlink() for p in
                   ("/var/www/server-dashboard/version.json", "/usr/local/sbin/miura-panel-uninstall",
                    "/etc/systemd/system/server-dashboard-web.service")):
            return
        raise
    actions = plan(manifest, purge)
    verify_accounts(actions if purge else {"remove_users": [], "remove_groups": []})
    for p, entry in manifest["files"].items():
        path = target(p)
        if path.exists() or path.is_symlink():
            entry = validate_entry(p, entry)
            st = path.lstat()
            if st.st_uid != entry["uid"] or st.st_gid != entry["gid"] or (st.st_mode & 0o7777) != entry["mode"]:
                raise UnsafeState(f"ownership or mode changed: {p}")
            verify_file(p, entry["sha256"])
    if ROOT == Path("/"):
        for unit in UNITS:
            if "@" in unit:
                # Template names are not valid enable/disable operands; stop
                # existing instances separately below.
                continue
            subprocess.run(["systemctl", "disable", "--now", unit],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        _stop_trigger_instances()
    for p in actions["remove_paths"]:
        target(p).unlink(missing_ok=True)
    if purge:
        for p in actions["purge_paths"]: remove_purge_path(p)
        config_entry = manifest.get("config")
        if config_entry is not None:
            remove_owned_config(CONFIG_PATH, config_entry)
        # Configuration without an exact installer-owned fingerprint remains preserved.
        # Delete only accounts explicitly recorded as created by this installer,
        # and only while their dedicated primary group/shell/home still match.
        for user in actions["remove_users"] if ROOT == Path("/") else []:
            try: pwd.getpwnam(user)
            except KeyError: continue
            subprocess.run(["userdel", user], check=True)
        for group in actions["remove_groups"] if ROOT == Path("/") else []:
            try: entry = grp.getgrnam(group)
            except KeyError: continue
            if group == "sep-admin":
                try: pwd.getpwnam("sep-admin")
                except KeyError: pass
                else: raise UnsafeState("admin primary account remains; preserving group")
            subprocess.run(["groupdel", group], check=True)
    if ROOT == Path("/"): subprocess.run(["systemctl", "daemon-reload"], check=True)
    for d in ("/var/www/server-dashboard/assets", "/var/www/server-dashboard",
              "/usr/local/sbin", "/etc/systemd/system"):
        p = target(d)
        try: p.rmdir()
        except OSError: pass


def _stop_trigger_instances():
    """Stop only actual trigger instances; never pass a template to systemctl."""
    patterns = ("server-dashboard-admin-update-trigger@*.service",
                "server-dashboard-admin-fleet-trigger@*.service")
    stopped = set()
    for pattern in patterns:
        try:
            listing = subprocess.run(
                ["systemctl", "list-units", "--all", "--type=service", "--no-legend",
                 "--plain", pattern],
                capture_output=True, text=True, timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if listing.returncode:
            continue
        for line in listing.stdout.splitlines():
            fields = line.split()
            if not fields:
                continue
            name = fields[0]
            if not re.fullmatch(
                    r"server-dashboard-admin-(?:update|fleet)-trigger@[A-Za-z0-9_.-]+\.service",
                    name):
                continue
            if name in stopped:
                continue
            stopped.add(name)
            subprocess.run(["systemctl", "stop", name],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--purge-data", action="store_true", help="remove Miura configuration and data after managed files")
    args = parser.parse_args()
    try: record() if args.record else run(args.purge_data)
    except UnsafeState as exc: print(f"Refusing uninstall: {exc}", file=sys.stderr); return 2
    return 0

if __name__ == "__main__": raise SystemExit(main())
