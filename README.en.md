# Miura Panel

[![Miura CI](https://github.com/juanramonvf/miura-panel/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/juanramonvf/miura-panel/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/juanramonvf/miura-panel)](https://github.com/juanramonvf/miura-panel/releases/latest)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)

[Versión en español](README.md) · [Releases](https://github.com/juanramonvf/miura-panel/releases) · [Issues](https://github.com/juanramonvf/miura-panel/issues) · [Discussions](https://github.com/juanramonvf/miura-panel/discussions) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Roadmap](ROADMAP.md)

## What is Miura Panel?

Miura Panel is a lightweight monitoring and optional remote administration dashboard for Debian/Ubuntu servers with systemd: VPSs, homelabs and small infrastructure that need visibility and tightly scoped administration without running its own database or message broker. All state lives in plain JSON and configuration files.

- **Read-only HTTP view** (`live.py`, `www-data` user, `DASHBOARD_PORT`, 8766 by default): CPU, RAM, temperatures, load, disks and SMART (`smartctl` optional; `DASHBOARD_SMART=0` disables it), Docker status and updatable images, failed systemd services, APT updates (`apt list`/`apt-get -s upgrade`), network/IP/VPN and cached weather/public IP, 7-day history (`history.json`) and visual preferences (`/api/preferences`, same-origin JSON; demo mode rejects writes with 403).
- **Optional HTTPS administration** (`admin-web.py`, `sep-admin` user, `DASHBOARD_PORT+1`, 8767 by default): sessions, CSRF, allowlist, self-panel updates and fleet/Docker actions as documented below.
- **Optional Docker management** with mandatory verified backups and manual recovery after failed data migrations.
- **Optional SSH fleet management** with a forced-command receiver and minimal permissions.
- **No database or message broker**: a systemd timer runs the collector every 60 s, using plain JSON/conf files and locks.
- **Official help linked from the UI**: guide at <https://miura.srtgateway.ovh/help/> and news at <https://miura.srtgateway.ovh/news/>. The public URL <https://juanramonvf.github.io/miura-panel/> is the update feed page (`Miura Panel update feeds`), linking the stable manifest `updates/stable.json`.

> If Miura Panel is useful to you, a [star on GitHub](https://github.com/juanramonvf/miura-panel) helps more people discover it. To contribute, check the issues labelled [good first issue](https://github.com/juanramonvf/miura-panel/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22) or browse the full [issue list](https://github.com/juanramonvf/miura-panel/issues).

![Miura Panel local demo interface showing synthetic system metrics](docs/assets/miura-panel-demo.png)

*Real screenshot of the local demo in demonstration mode: the data shown is 100% synthetic (no real host data).*

## Security by design and what it does NOT do

- **Privilege separation**: `www-data` serves read-only HTTP; `sep-admin` (no shell, `/usr/sbin/nologin`) runs HTTPS administration; `sep-fleet` (no shell) serves forced-command SSH; `root` is limited to the collector (`server-dashboard-collector.timer`, `OnUnitActiveSec=60s`, oneshot with `ProtectSystem=strict`), the Docker broker, the updater and socket helpers.
- **Fail-closed network allowlist**: `DASHBOARD_ALLOWED_NETWORKS` only accepts loopback `127.0.0.0/8`, RFC1918 `10/8`, `172.16/12`, `192.168/16` and CGNAT/Tailscale `100.64.0.0/10`, with loopback always included. An empty, invalid or disallowed list makes `parse_allowed_networks` return `()` (fail-closed); on upgrades or non-loopback listeners without a valid allowlist the service refuses to start.
- **Hardened HTTPS admin**: PBKDF2-SHA256 password with 510,000 iterations (`admin.json` under `/etc/spanish-empire-panel/`), persistent sessions in the `StateDirectory`, `sep_adm_<port>` cookie, `X-SEP-CSRF` CSRF token, `allowed_origin`/same-origin checks, HSTS/CSP headers, rate limiting, SMTP email recovery/change (`smtplib`) and local recovery via `sudo miura-panel-admin-setup --recover`. The unit applies `NoNewPrivileges=true`, `RestrictSUIDSGID=true`, `ProtectSystem=strict` and `UMask=0077`.
- **Certificates**: local self-signed with `openssl`, existing PEM or Let's Encrypt with `certbot` (`certbot` may be installed via apt only with explicit operator consent in `admin-setup`).
- **Least-privilege SSH fleet**: `sep-fleet` uses forced command `restrict,command=".../spanish-empire-panel-fleet-receiver"` accepting only `check`, `update`, `docker-probe` and `docker`. The `sudoers` entry written by `fleet.py` exists only for `sep-fleet` (`--fleet-apply`, updater `--check` and the `miura-panel-fleet-docker` wrapper with JSON on stdin ≤ 4096 bytes and allowlisted actions `probe/list/update_one/update_group/update_all/status`).
- **The installer creates NO sudoers rules for `sep-admin`**. It only removes the legacy scoped rule for `server-dashboard-admin-local-update.service` when it matches exactly (mode `440`, no hardlinks, exact content); otherwise it aborts without touching it.
- **Local update from the web UI** ("Update this panel only"): same-origin, session and CSRF; the backend uses Unix socket `/run/server-dashboard-admin-update/trigger.sock` (group `sep-admin`, mode `0660`, `Accept=yes`, `MaxConnections=1`). `admin-update-trigger.py` validates `SO_PEERCRED` (`sep-admin` UID), reads exactly `START\n` and only starts `server-dashboard-admin-local-update.service`. No sudo, keeping `NoNewPrivileges` and empty capabilities.
- **Deliberate limits**: Miura does **not** touch firewall (`nftables`/`ufw`/`iptables`), DNS, router or VPN configuration. A `--normal` install never downloads packages (`python3-psutil` and `openssl` must already be present).
- **Conservative uninstaller**: uses the ownership manifest `/var/lib/server-dashboard/miura-owned.json` and only removes regular files whose hash, owner and mode match.
- **Immutable releases**: GitHub Releases with SHA-256 and non-descending Pages manifests at <https://juanramonvf.github.io/miura-panel/updates/stable.json> (update feed serving the latest published release, currently `v1.0.54`).
- **Test TLS fixture disabled by default**: only with `DASHBOARD_TEST_UPDATE_FIXTURE_DIR=/var/lib/server-dashboard/test-update-fixture`, bind exactly `127.0.0.1` and root-owned files does admin HTTPS (`127.0.0.1:8767`) serve fixed feed/installer/slow-redirect routes. The updater accepts a local test CA only under that exact configuration; normal mode requires HTTPS with a system CA and rejects arbitrary URLs and redirects outside the approved origin.

### HTTPS session and configured lifetime

- The administrative session survives reloads (`F5`), navigating back from another selector host and service/process restarts.
- Lifetime is configured in Settings through `session_hours` (`1`, `4`, `12`, `24` or `168` hours; default 12). Expiry is absolute from login: on expiry or logout the session is actually invalidated on the server. Changing the setting applies to new sessions and does not extend or make existing sessions eternal.
- The cookie is named `sep_adm_<port>` (per-instance, avoiding collisions between panels on the same host and different ports), host-only (no `Domain`) with `Secure`, `HttpOnly` (not readable from JavaScript), `Path=/`, `Max-Age` matching the expiry and `SameSite=Lax`. `Lax` allows returning from another host; `POST` writes require a valid origin (`Origin`/`Host`/`Sec-Fetch-Site`) and the `X-SEP-CSRF` CSRF token.
- The store lives at `/var/lib/spanish-empire-panel-admin/sessions.json` (`0600` inside the `0700` `sep-admin` directory) with atomic writes and no plaintext session tokens or CSRF in disk: only SHA-256 token digests and expiry, with CSRF derived by HMAC-SHA256 from a protected MAC key. On startup expired sessions are pruned, the store is capped at 1000 sessions and a corrupt or unsafe file fails closed without bringing the service down. Revocations (logout, logout all, password change or password recovery) are persisted.
- **When upgrading from `v1.0.53` or earlier** one login is required: previous sessions lived in memory and used the old `sep_adm` cookie, so they are not migrated. From that login onward persistence is complete until expiry or revocation.

## Requirements

Target host:

- Debian or Ubuntu with active systemd, `groupadd` and `useradd`.
- Python 3, `python3-psutil` and `openssl` (`--normal` does not download packages; if missing: `sudo apt install python3-psutil openssl`).
- A filesystem that allows `chmod 2770`/setgid. On filesystems mounted with `nosuid` (common in some LXC/containers), `install-spanish-empire-panel.sh:1327` returns `EPERM` ("Operation not permitted") and `--normal`/`--demo` aborts, including historical installers. The direct `live.py` demo does work on `nosuid`.
- Optional: `smartctl` (SMART), Docker/Compose and `skopeo` (Docker management), `certbot` (Let's Encrypt with consent), OpenSSH (`ssh`/`scp`, fleet targets), `tailscale` (`tailscale status --json` to discover `/32` peers).

Development:

- Python 3 with `psutil` (`requirements.txt`).
- Full git history (do not use `--depth 1`: tests inspect commit `b262303...` from `v1.0.34`).
- `bash`, `sha256sum`, `systemd-analyze` for packaging.
- `node` optional for the JavaScript checks in `tests/test_frontend_refresh.py` (they are skipped cleanly when missing).

## Quick install (v1.0.54)

Self-contained `v1.0.54` installer prepared in this local branch (`1846928` bytes, < 2 MiB; SHA-256 `5497fa4c20a9116e32999884aba61432d0cac3239936a4527628e83f604f8677`):

```sh
curl -fLO https://github.com/juanramonvf/miura-panel/releases/download/v1.0.54/install-spanish-empire-panel-v1.0.54.sh
curl -fLO https://github.com/juanramonvf/miura-panel/releases/download/v1.0.54/install-spanish-empire-panel-v1.0.54.sh.sha256
sha256sum -c install-spanish-empire-panel-v1.0.54.sh.sha256
sudo bash install-spanish-empire-panel-v1.0.54.sh --normal
```

> **Version status:** the latest published release is **`v1.0.54`** (`version.json` stays at `1.0.54` and `dist/` keeps the 4 `v1.0.54` artifacts unchanged in this PR). The web batch backend `check`/`update-all` described in the fleet section is in the issue #35 branch/PR, pending ADR review, CI and merge; it is not part of published `v1.0.54`. In published `v1.0.54` those buttons remain disabled and the backend returns HTTP 400.

On a new interactive TTY install, `--normal` offers a first-run wizard: it starts from loopback and lets you explicitly choose LAN candidates, WireGuard (`wg*`), ZeroTier (`zt*`) and individual Tailscale peers (`/32`, via `tailscale status --json`); it never offers the whole CGNAT range or Docker/virtual interfaces, and manual CIDR entry is available as a fallback. Optionally it configures HTTPS (local self-signed certificate, existing PEM or Let's Encrypt), creates the admin account and validates the endpoint before enabling `server-dashboard-admin.service`; it prints the exact URLs at the end. Without a TTY (or if skipped), the installer asks for no credentials and does not enable HTTPS; administration can be configured later with `sudo miura-panel-admin-setup` (local recovery: `--recover`).

- HTTP view: `http://<IP>:8766/`.
- HTTPS admin (when enabled): `https://<IP>:8767/`.
- Ports are configurable via `DASHBOARD_PORT` (admin uses `DASHBOARD_PORT+1`).
- Preserved aliases and paths: `miura-panel-update`/`spanish-empire-panel-update`, `miura-panel-admin-setup` (and legacy alias `spanish-empire-panel-admin-setup` if it existed), `/var/www/server-dashboard`, `/etc/server-dashboard.conf`, `/etc/spanish-empire-panel`, `/var/lib/server-dashboard`, `/var/lib/spanish-empire-panel-admin`.

## Try locally without installing on the system (demo mode)

### Path A: direct `live.py` demo (no installer, loopback only)

Works on `nosuid` systems too and was verified on a free port and on `8766`. Requires `python3-psutil` because `live.py` imports `psutil` at load time, although demo data is 100% synthetic and embedded (`hostname` `miura-demo`, documentation IPs `192.0.2.10`/`203.0.113.20`).

```sh
# Run from the root of the cloned repository
DEMO_ROOT="$(mktemp -d /tmp/miura-demo.XXXXXX)"
mkdir -p "$DEMO_ROOT/etc" "$DEMO_ROOT/var/www/server-dashboard/assets"
cp index.html "$DEMO_ROOT/var/www/server-dashboard/"
cp sep-logo.png "$DEMO_ROOT/var/www/server-dashboard/assets/sep-logo.png"
printf 'DASHBOARD_MODE=demo\nDASHBOARD_HTTP_BIND_IP=127.0.0.1\nDASHBOARD_ALLOWED_NETWORKS=127.0.0.0/8\nDASHBOARD_PORT=8766\n' \
  > "$DEMO_ROOT/etc/server-dashboard.conf"
MIURA_ROOT_PREFIX="$DEMO_ROOT" python3 live.py
```

Open `http://127.0.0.1:8766/` (you will see the `MODO DEMOSTRACIÓN` banner). If the port is busy, edit `DASHBOARD_PORT` in `"$DEMO_ROOT/etc/server-dashboard.conf"` before starting. `/admin.html` and `*.py` return 404 and `POST /api/preferences` returns 403 because the demo is read-only. Press `Ctrl+C` to stop and remove only the temporary directory you created:

```sh
rm -rf -- "$DEMO_ROOT"
```

### Path B: isolated installer with `MIURA_ROOT_PREFIX`

The artifact `dist/install-spanish-empire-panel-v1.0.54.sh` is versioned in the repository:

```sh
MIURA_ROOT_PREFIX=/tmp/miura-test-root bash dist/install-spanish-empire-panel-v1.0.54.sh --normal
# or --demo
```

In this mode the installer uses `systemctl --root` only to prepare boot links under the prefix, without starting or modifying the host's systemd. It requires a non-`nosuid` filesystem (because of `chmod 2770` on `var/lib/server-dashboard/preferences`). After stopping processes associated with the prefix, remove only your temporary directory: `rm -rf -- /tmp/miura-test-root`.

## Updating

- Apply: `sudo miura-panel-update` (alias `spanish-empire-panel-update` also exists).
- Check without applying: `miura-panel-update --check` (prints update state JSON; it only writes state to disk when run as root: `sudo miura-panel-update --check`). `--fleet-apply` is internal for fleet/update units; with no arguments it applies after confirmation.
- Updates preserve `/etc/server-dashboard.conf`, certificates, credentials (hash/salt), networks and unit state; they do not rerun the wizard or ask for credentials.
- Contract: HTTPS JSON manifest (max 64 KiB, `MAX_MANIFEST = 65536`, keys `version`, `installer`, `sha256`) plus SHA-256 and `bash -n` verification before running the installer. Credentials in URLs and redirects outside the approved origin are rejected.
- **Size limit**: current `update.py` accepts up to 8 MiB (`MAX_INSTALLER`), but release policy (`package_release.py`, `MAX_LEGACY_INSTALLER`) requires installers ≤ 2 MiB to stay compatible with panels still on updater v1.0.34 (whose actual limit was 2 MiB). See [docs/release-migration.md](docs/release-migration.md), [RELEASE_NOTES_v1.0.54.md](RELEASE_NOTES_v1.0.54.md) and [RELEASE_NOTES_v1.0.53.md](RELEASE_NOTES_v1.0.53.md).

## Uninstalling

`sudo miura-panel-uninstall` stops and disables Miura units and removes only regular files whose SHA-256, owner and mode match the ownership manifest created by the installer.

- Without `--purge-data`, `/etc/server-dashboard.conf` and data are preserved.
- With `sudo miura-panel-uninstall --purge-data`, Miura data directories and the listed runtime JSON files (`PURGE_DATA`) are removed as well. `/etc/server-dashboard.conf` is removed **only** through `remove_owned_config` when a `config` entry exists in the manifest and its `sha256` fingerprint and `uid`/`gid`/`mode` metadata match; modified configuration or one without an exact fingerprint is preserved.
- It never removes system packages, accounts or groups, except dedicated accounts recorded as created that still meet strict conditions. An installation without a manifest, or with foreign/modified files, is conservatively rejected and requires manual inspection/backup.
- The installer also supports `--upgrade` (requires a prior installation and cannot be combined with `--normal`/`--demo`) and `--rollback [dir]`.

## Local and remote Docker management, and backups

The installer ships `server-dashboard-docker-action.service`, `server-dashboard-docker-updates.service` and `server-dashboard-docker-updates.timer`, disabled by default. Docker management is optional and stays off on hosts without Docker:

- Explicit local enable: `sudo miura-panel-fleet docker-local-enable` (sets `DASHBOARD_DOCKER_UPDATER=1`, starts broker and updater). Disable: `sudo miura-panel-fleet docker-local-disable`.
- Independent remote authorization per target: `sudo miura-panel-fleet docker-enable`; revoke: `sudo miura-panel-fleet docker-disable`. This only lets the forced SSH user `sep-fleet` call the restricted JSON broker; it grants no shell or general root.
- After each web tree update, the installer restarts the broker to refresh its systemd namespace and briefly pauses collector/updater to avoid writes during the swap; the collector retries transient atomic writes.
- The broker serializes one operation at a time. Before modifying a container it requires a verified backup strategy in `/etc/spanish-empire-panel/docker-backups.json` (root-owned, mode `0600` recommended). Example:

```json
{
  "containers": {
    "miapp-db": {"strategy": "sqlite", "path": "/srv/miapp/data/miapp.db"},
    "miapp-mariadb": {
      "strategy": "mariadb", "container": "miapp-mariadb",
      "database": "miapp", "user": "miapp", "password_env": "MARIADB_PASSWORD"
    },
    "miapp-postgres": {
      "strategy": "postgres", "container": "miapp-postgres",
      "database": "miapp", "user": "postgres", "password_env": "POSTGRES_PASSWORD"
    },
    "stateless-example": {"strategy": "none", "acknowledge": true}
  }
}
```

- Copies are stored in `/var/backups/miura-docker` with a SHA-256 manifest, restore data and coverage checked against real mounts, including a snapshot of Compose and environment files. Strict rules: `sqlite` requires the database on a persistent mount and no uncovered files/mounts (checked with `sqlite3` API and `PRAGMA integrity_check`); `postgres` uses `pg_dump`; `mariadb` uses `mariadb-dump`; `none` requires `acknowledge=true` and is only accepted when there are no persistent writable mounts. Without a reliable strategy or verified coverage the update is blocked.
- Updates follow `depends_on` order, wait for healthchecks (`DASHBOARD_DOCKER_HEALTH_TIMEOUT`, 180 s default) and use registry check timeouts (`DASHBOARD_DOCKER_CHECK_TIMEOUT`, 180 s) via `docker inspect`/`skopeo` with backoff.
- Compose/image/state rollback is implemented, but if a persistent data migration fails after recreating a container, the previous image is **not** started: the service is stopped, the verified backup is kept and "Manual recovery required" is shown with instructions and marker `/var/lib/server-dashboard/docker-recovery/<container>.json`.
- Batch update exclusions: major changes, digest-pinned images, variable-driven versions and stopped containers.
- External environment files: `--env-file` entries declared by Compose (`com.docker.compose.project.environment_file`) are honored after validating they stay inside `DASHBOARD_COMPOSE_ROOTS` (default `/srv`).
- `docker probe` distinguishes updater disabled, insufficient permission, Docker missing, broker missing and missing remote authorization.

Documented limitations (`docs/development/v1.0.52-docker-robustness.md`): default `ReadWritePaths` covers `/srv` and `/opt` (other Compose roots need a systemd drop-in); only the 4 backup strategies above exist; data migrations that fail after recreation require manual recovery; ARM64/Debian 12 coverage depends on available runners and environments.

## SSH fleet and web actions

The latest published release is **`v1.0.54`**. In that release the "Check all" and "Update all" buttons remain disabled and the backend rejects `check`, `update-all` and `primary` with HTTP 400. **The web batch backend described below is implemented in the issue #35 branch/PR and is pending ADR review, CI and merge; it is not yet published in `v1.0.54`.**

In HTTPS administration, target/key management and SSH host-key fingerprint scanning and remote Docker (`docker-remote` with an operation allowlist and confirmation) remain available as before and stay bound to the targets in `sep-admin` state:

- **"Update this panel only" (`update-local`)**: works with an HTTPS session, CSRF and same-origin through the fixed Unix socket validated with `SO_PEERCRED` (no `sudo`).
- **Header `↻` check button (`update-check`)**: works from the web UI without `sudo` or `systemctl`; it runs the official updater's bounded HTTPS check (`update.py` `check()`) in process and serves the updated status through `GET /panel-update.json` to both session and HTTPS guest according to the existing public allowlist. The result is stored with mode `0600` inside the `sep-admin` `StateDirectory`.
- **"Check all" and "Update all" (issue #35 branch/PR, not yet published)**: they act on the **web list of authorised hosts on this page** (`sep-admin` state, `targets.json`), not on the CLI's personal list. They use a fixed local Unix socket (`/run/server-dashboard-admin-fleet-trigger/trigger.sock`, `0660 root:sep-admin`) and a narrow root helper (`admin-fleet-trigger.py`) that validates `euid==0` and `SO_PEERCRED` against the `sep-admin` UID, reads at most 16 bytes and only accepts exact `CHECK\n`/`UPDATE\n` opcodes to start the fixed units `server-dashboard-admin-fleet-check.service` (1800 s timeout) and `server-dashboard-admin-fleet-update.service` (7200 s timeout). Both oneshot units run as `sep-admin` with `NoNewPrivileges=true`, `RestrictSUIDSGID=true`, `ProtectSystem=strict`, `ProtectHome=true` and `StateDirectory=spanish-empire-panel-admin`; they use no `sudo`, `sudoers`, shell or HTTP-supplied commands/arguments.
- **Progress, history and limits**: `admin-fleet.py` writes `job.json`/`job-history.json` atomically (`0600`) under `job.lock` (`flock`, `0600`, `O_NOFOLLOW`); the UI shows live progress and history and `GET /api/admin/job` reconciles a `running` job whose lock is no longer held to `error` (interrupted process). `check`/`update-all` require an HTTPS session, `allowed_origin`, `X-SEP-CSRF` and JSON ≤ 4096 bytes; they apply a 10 s cooldown and check `job_in_progress()` under lock. `update-all` requires this panel to be `principal`, checks every target first and only updates if they are reachable, then updates this panel at the end if a version is pending.
- **Primary role ("★ Set as primary" / "Remove primary role")**: remains **console-only** through `sudo miura-panel-fleet primary` or `sudo miura-panel-fleet secondary`; the backend keeps `primary` rejected with HTTP 400, the role buttons remain disabled and the root helper has no role opcode. In the UI, "Update all" appears disabled with an explanation when this node is not primary.
- **No privilege changes**: `sep-admin` still has no sudoers rules, and `NoNewPrivileges=true`, `RestrictSUIDSGID=true`, `ProtectSystem=strict` and the fail-closed IPv4 allowlist remain intact. If the version check fails, the header shows the real error instead of "up to date".

**Two separate lists (never synchronised):**

| Aspect | Web list (`sep-admin`) | Per-user CLI list (`fleet.py`) |
|---|---|---|
| Store | `/var/lib/spanish-empire-panel-admin/targets.json` | `~/.config/spanish-empire-panel/fleet.json` |
| Key/fingerprints | `id_ed25519` and `known_hosts` in `sep-admin` state | `~/.ssh/sep_fleet_ed25519` and `~/.ssh/known_hosts` of the user |
| Use | Web buttons, `job.json` and web history | `miura-panel-fleet check|update` on the console, normal user without `sudo` |
| Management | "Authorised hosts" in the UI | `miura-panel-fleet init/add/remove` |

A host added only through the web UI does not appear in `miura-panel-fleet list` and vice versa. What they do share is the global role designation (`/var/www/server-dashboard/fleet-role.json`, only modifiable with `sudo miura-panel-fleet primary|secondary`) and the panel's fixed local update socket (`server-dashboard-admin-update-trigger.socket`, `START\n`) when the web batch updates the primary panel at the end.

The design, threat model and validation are in [docs/development/issue-35-fleet-web-actions-adr.md](docs/development/issue-35-fleet-web-actions-adr.md); tracking is in [ROADMAP.md](ROADMAP.md) (issue #35). **Do not add sudoers rules for `sep-admin` or remove `NoNewPrivileges`.**

Verified command-line alternatives:

| Goal | Who runs it | Command |
|---|---|---|
| Initialise CLI key and target list | Normal user, **no `sudo`** | `miura-panel-fleet init` |
| List targets | Normal user, **no `sudo`** | `miura-panel-fleet list` |
| Add/remove target | Normal user, **no `sudo`** | `miura-panel-fleet add "<name>" <host> [--port 22]` / `miura-panel-fleet remove <name>` |
| Check fleet (synchronous) | Normal user, **no `sudo`** | `miura-panel-fleet check` |
| Update fleet (synchronous) | Normal user, **no `sudo`**; interactive `[s/N]` confirmation; the final local update step invokes the updater via `sudo` and needs local `sudo` permission | `miura-panel-fleet update` |
| Authorize/revoke key or primary role | On each target / locally **with `sudo`** | `sudo miura-panel-fleet allow '<ed25519 public key>'` / `sudo miura-panel-fleet revoke '<key>'`; `sudo miura-panel-fleet primary` / `sudo miura-panel-fleet secondary` (manage `fleet-role.json`; no web API is enabled) |
| Optional Docker activation | With `sudo` | `sudo miura-panel-fleet docker-local-enable` / `sudo miura-panel-fleet docker-local-disable`, `sudo miura-panel-fleet docker-enable` / `sudo miura-panel-fleet docker-disable` |
| Check panel update | Any console user; `sudo` also saves state | `miura-panel-update --check` / `sudo miura-panel-update --check` |
| Apply panel update | With `sudo` | `sudo miura-panel-update` |

**CLI fleet setup (separate from the web UI)**

1. On the managing host, as your normal user without `sudo` (requires `openssh-client`): `miura-panel-fleet init`. It creates the `~/.ssh/sep_fleet_ed25519` key and the target list in `~/.config/spanish-empire-panel/fleet.json` (permissions `0700`/`0600`) and prints the `sudo miura-panel-fleet allow '<public key>'` command.
2. On each target server, once and with `sudo`: `sudo miura-panel-fleet allow '<ed25519 public key>'` (creates the `sep-fleet` user, its `authorized_keys` with `restrict,command=".../spanish-empire-panel-fleet-receiver"` and the `visudo -cf`-validated `sudoers` entry).
3. On the managing host, as your normal user: verify the target's SSH host-key fingerprint and add it to your `~/.ssh/known_hosts` (the CLI uses `StrictHostKeyChecking=yes` and never accepts keys automatically). Optionally, if this panel is primary, run with `sudo`: `sudo miura-panel-fleet primary` (writes the global `fleet-role.json`; it does not enable any web API). Remove it with `sudo miura-panel-fleet secondary`.
4. On the managing host, as your normal user: `miura-panel-fleet add "<name>" <host> [--port 22]` (validates the SSH connection before saving; max 100 targets), `miura-panel-fleet list`, `miura-panel-fleet check` and `miura-panel-fleet update` (interactive).

Note: the CLI target list and SSH key live in the home directory of the user who runs it and are **separate** from the targets and key managed by the web UI (`sep-admin` state). A host added only through the web UI will not appear in `miura-panel-fleet list` until the CLI setup is configured.

## Development and tests

```sh
python3 -m venv .venv && . .venv/bin/activate
python3 -m pip install -r requirements.txt
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

When testing code changes, build your own package and export `MIURA_INSTALLER_PATH`/`MIURA_MANIFEST_PATH` before running the suite (exact commands in [CONTRIBUTING.md](CONTRIBUTING.md)). On `nosuid` environments the full suite fails in `chmod 2770`/setgid even for correct code; without `node`, JS checks are skipped cleanly. Real measured results and a reproducible green subset are documented in [docs/lanzamiento-2026-12-28.md](docs/lanzamiento-2026-12-28.md). The `v1.0.53` regressions (web actions without `sudo`, local update socket, disabled UI and `fleet.py` input validation) are in `tests/test_admin_actions_v1053.py`, `tests/test_update_fixture.py` and `tests/test_fleet_input_validation.py`; validation details are in [docs/development/v1.0.53-admin-web-actions.md](docs/development/v1.0.53-admin-web-actions.md). The `v1.0.54` regressions (persistent sessions, per-instance cookie, CSRF and revocations) are in `tests/test_session_persistence_v1054.py` and [docs/development/v1.0.54-session-persistence.md](docs/development/v1.0.54-session-persistence.md). The issue #35 web batch backend tests (root helper, socket, systemd units, `job.json` reconciliation, limits and UI) are in `tests/test_admin_fleet_web_actions.py` (32 tests) and the ADR is [docs/development/issue-35-fleet-web-actions-adr.md](docs/development/issue-35-fleet-web-actions-adr.md); the release payload now contains 22 files including `admin-fleet-trigger.py`. Privileged `sudo` tests and the systemd/TLS/SSH integration test must run only in CI or disposable VMs.

## Documentation

| Document | Contents |
|---|---|
| [README.md](README.md) | Full Spanish guide. |
| [ROADMAP.md](ROADMAP.md) | Proposed priorities without dates or commitments. |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Contribution workflow, environment, tests and security rules. |
| [SECURITY.md](SECURITY.md) | Security model and private vulnerability reporting (ES/EN). |
| [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) | Project community standards. |
| [CHANGELOG.md](CHANGELOG.md) | Changes by version. |
| [RELEASE_NOTES_v1.0.54.md](RELEASE_NOTES_v1.0.54.md) | `v1.0.54` release notes. |
| [RELEASE_NOTES_v1.0.53.md](RELEASE_NOTES_v1.0.53.md) | `v1.0.53` release notes. |
| [docs/release-migration.md](docs/release-migration.md) | Update and release migration contract. |
| [docs/development/issue-35-fleet-web-actions-adr.md](docs/development/issue-35-fleet-web-actions-adr.md) | ADR, threat model and validation for web fleet batches (issue #35, unpublished branch/PR). |
| [docs/development/v1.0.54-session-persistence.md](docs/development/v1.0.54-session-persistence.md) | v1.0.54 session persistence design, security and validation. |
| [docs/development/v1.0.53-admin-web-actions.md](docs/development/v1.0.53-admin-web-actions.md) | v1.0.53 web actions design, security and validation. |
| [docs/development/v1.0.52-docker-robustness.md](docs/development/v1.0.52-docker-robustness.md) | v1.0.52 Docker design and limitations. |
| [docs/development/v1.0.51-unit-state-rollback.md](docs/development/v1.0.51-unit-state-rollback.md) | Unit state and rollback in v1.0.51. |
| [AGENTS.md](AGENTS.md) | Repository operating guide, including AI agents. |
| [docs/lanzamiento-2026-12-28.md](docs/lanzamiento-2026-12-28.md) | Launch-readiness audit and test results (Spanish). |
| [Official help](https://miura.srtgateway.ovh/help/) · [News](https://miura.srtgateway.ovh/news/) · [Releases](https://github.com/juanramonvf/miura-panel/releases) | Public online resources. |

## License and trademark

Source code is licensed under GNU GPL v3: see [LICENSE](LICENSE). The Miura name and logo have separate terms in [TRADEMARKS.md](TRADEMARKS.md); modified versions must be clearly identified as unofficial.
