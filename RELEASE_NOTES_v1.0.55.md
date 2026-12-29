# Miura Panel v1.0.55

Release inmutable `v1.0.55` (2026-12-29). Incorpora los lotes web de flota `check` y `update-all` mediante un socket Unix fijo y un helper root acotado (issue #35), sobre la base de `v1.0.54`.

## Cambios

- **«Comprobar todos» y «Actualizar todos» (`check` y `update-all`)**: los botones de la administración web dejan de estar deshabilitados y actúan sobre la **lista web de equipos autorizados de `sep-admin`** (`targets.json`, `id_ed25519`, `known_hosts`). El backend encola la acción enviando un opcode constante (`CHECK\n` o `UPDATE\n`) al socket Unix fijo `/run/server-dashboard-admin-fleet-trigger/trigger.sock` (`0660 root:sep-admin`, `Accept=yes`, `MaxConnections=1`).
- **Helper root acotado**: `admin-fleet-trigger.py` (instalado como `/usr/local/sbin/server-dashboard-admin-fleet-trigger`, fichero 22 del payload) exige `euid==0`, valida `SO_PEERCRED` contra el UID de `sep-admin`, lee como máximo 16 bytes con timeout de peer y solo inicia por argv fijo `server-dashboard-admin-fleet-check.service` o `server-dashboard-admin-fleet-update.service`. No acepta comandos, unidades ni argumentos desde HTTP y no usa shell, `sudo` ni sudoers para `sep-admin`.
- **Unidades systemd nuevas**: `server-dashboard-admin-fleet-check.service` (`TimeoutStartSec=1800`) y `server-dashboard-admin-fleet-update.service` (`TimeoutStartSec=7200`) son oneshot ejecutadas como `sep-admin` con `NoNewPrivileges=true`, `RestrictSUIDSGID=true`, `ProtectSystem=strict`, `ProtectHome=true`, `StateDirectory=spanish-empire-panel-admin` y `UnsetEnvironment=MIURA_ROOT_PREFIX`. El socket y la plantilla `server-dashboard-admin-fleet-trigger@.service` se ejecutan como root con capacidades acotadas y sin `[Install]` en los servicios de lote. El instalador las crea, valida, respalda, habilita/deshabilita el socket junto al de actualización local y las incluye en rollback y desinstalación.
- **Progreso, historial y límites**: `admin-fleet.py` escribe `job.json`/`job-history.json` de forma atómica (`0600`) bajo `job.lock` (`flock` no bloqueante, `0600`, `O_NOFOLLOW`); `GET /api/admin/job` reconcilia a `error` un `job.json` en `running` si el lock no está tomado. `POST /api/admin/check` y `/api/admin/update-all` mantienen sesión HTTPS, `allowed_origin`, `X-SEP-CSRF`, JSON ≤ 4096 bytes, cooldown de 10 s y comprobación de rol para `update-all`; `admin-web.py` no conoce nombres de unidades ni invoca `subprocess` para estas acciones.
- **Convivencia de listas**: los lotes web usan la lista y claves de `sep-admin`; la CLI por usuario (`fleet.py`) conserva su propia lista (`~/.config/spanish-empire-panel/fleet.json`) y clave (`~/.ssh/sep_fleet_ed25519`). No se sincronizan ni migran entre sí.

## Seguridad y compatibilidad

- **Sin cambios de privilegios**: `sep-admin` sigue sin reglas sudoers; se mantienen `NoNewPrivileges=true`, `RestrictSUIDSGID=true`, `ProtectSystem=strict` y la allowlist IPv4 fail-closed. El helper root solo compara bytes exactos y lanza unidades fijas mediante `systemctl start --no-block`.
- **Rol principal (`primary`/`secondary`)**: sigue siendo solo por consola (`sudo miura-panel-fleet primary|secondary`); la web mantiene HTTP 400, los botones de rol deshabilitados y el helper root no tiene opcode de rol.
- **Sesiones y actualización**: se conservan las sesiones HTTPS persistentes, la cookie `sep_adm_<puerto>` y el resto de garantías de `v1.0.54`; el instalador conserva configuración, credenciales/cuenta, certificados, allowlist y ajustes `session_hours`, y añade las cuatro unidades de flota y el helper en upgrades desde `v1.0.54`.
- **Paquete**: manifiesto JSON de como máximo 64 KiB, instalador por debajo de 2 MiB y contrato compatible con el actualizador `v1.0.34`; payload de 22 ficheros.

## Documentación y pruebas

- ADR, modelo de amenazas y contrato exacto: [docs/development/issue-35-fleet-web-actions-adr.md](docs/development/issue-35-fleet-web-actions-adr.md).
- Pruebas nuevas en `tests/test_admin_fleet_web_actions.py` (helper root, socket, unidades systemd, reconciliación de `job.json`, límites y UI); regresiones de sesión de `v1.0.54` en `tests/test_session_persistence_v1054.py`.
- La build del paquete, la validación de payload/sidecar, las pruebas unitarias y las comprobaciones JavaScript se ejecutan en el CI de GitHub (`x86_64`, `ARM64`, CodeQL) antes de la publicación del tag.

## Notas de actualización

- Desde `v1.0.54` la actualización conserva las sesiones y la configuración; las unidades y el helper de flota se crean en el upgrade.
- El feed oficial `https://juanramonvf.github.io/miura-panel/updates/stable.json` sirve esta release con su instalador y SHA-256.
