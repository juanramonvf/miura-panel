# Roadmap de Miura Panel

Este documento separa hechos del estado publicado y propuestas en evaluación. **Nada de lo listado aquí implica fechas, compromisos de entrega ni funciones garantizadas.** El mantenedor puede reordenar, cambiar o descartar prioridades según el tiempo disponible y las necesidades reales.

## Estado publicado: v1.0.54

La última release publicada es **`v1.0.54`**, que incluye panel HTTP de solo lectura con allowlist fail-closed, administración HTTPS opcional (`sep-admin`) con sesión HTTPS persistente (`sessions.json` `0600` en el `StateDirectory` sin tokens ni CSRF en claro, cookie por instancia `sep_adm_<puerto>` con `Secure`/`HttpOnly`/`Path=/`/`SameSite=Lax`, caducidad absoluta `session_hours`, revocaciones persistidas y doble guarda CSRF `Origin`/`Sec-Fetch-Site` + `X-SEP-CSRF`), actualización local web segura por socket Unix con `SO_PEERCRED`, gestión SSH de flota con `sep-fleet`, gestión Docker opcional con backups verificados y recuperación manual ante migraciones fallidas, instalador autocontenido con rollback y desinstalador conservador por manifiesto de propiedad.

En la release publicada `v1.0.54`, los botones «Comprobar todos» y «Actualizar todos» siguen deshabilitados y el backend rechaza `check`, `update-all` y `primary` con HTTP 400 (comportamiento heredado de `v1.0.53`, que incorporó la corrección del issue #30).

## Estado de rama/PR sin publicar: issue #35 (lotes web `check`/`update-all`)

La rama local/PR `openclaw/miura-issue35-fleet-web` (sobre `v1.0.54` publicado, pendiente de revisión del ADR, CI, aprobación del propietario y merge; **no forma parte de `v1.0.54`**) implementa los lotes web `check` y `update-all` sobre la lista web de `sep-admin` mediante helper/socket root fijo con `SO_PEERCRED` y opcodes constantes (`CHECK\n`/`UPDATE\n`) sobre dos unidades oneshot definidas en el instalador que corren como `sep-admin` con `NoNewPrivileges=true` y `RestrictSUIDSGID=true`, con `job.json` funcional, reconciliación de interrupciones, cooldown/lock y sin sudoers para `sep-admin`. El cambio de rol `primary`/`secondary` **no se expone**: sigue solo por consola con `sudo miura-panel-fleet primary|secondary` y HTTP 400 desde la web. La convivencia de las dos listas (web `sep-admin` vs CLI por usuario) está documentada en [docs/development/issue-35-fleet-web-actions-adr.md](docs/development/issue-35-fleet-web-actions-adr.md) y [README.md](README.md). El PR usa `Refs #35` y no cierra el issue: queda como decisión abierta del propietario si `primary`/`secondary` debe seguir definitivamente solo por consola (propuesta del ADR) o diseñarse aparte en el futuro.

## Prioridad 1 — corrección del issue #30 (publicada) y deuda de diseño

La corrección del issue #30 está fusionada en `main` y publicada en `v1.0.53`:

- `update-check` (botón `↻`) funciona en proceso, sin `sudo` ni `systemctl`, reutilizando la consulta HTTPS acotada de `update.py` `check()` y sirviendo el estado actualizado en `GET /panel-update.json` con escritura `0600` en el `StateDirectory` de `sep-admin`.
- Las acciones web de lotes de flota (`check`, `update-all`) y cambio de rol (`primary`) se rechazan explícitamente en el backend con HTTP 400 y mensaje que remite a la CLI; en la interfaz los botones quedan deshabilitados con explicación.
- Eliminados `sudo_exact` y el `except subprocess.CalledProcessError` inalcanzable de `admin-web.py`, y sustituido el `sudo -n systemctl` residual de `admin-fleet.py` por el socket fijo de actualización local existente.
- Tests de regresión en `tests/test_admin_actions_v1053.py` y `tests/test_update_fixture.py`.

**Issue #35 (abierto, parcialmente implementado en rama/PR)**: los lotes web `check`/`update-all` ya tienen diseño aprobado por directriz del propietario e implementación probada en la rama pendiente de revisión/CI/merge, con helper/socket root fijo, `SO_PEERCRED`, opcodes constantes, unidades systemd en el instalador y `job.json` funcional, sin sudoers para `sep-admin` ni quitar `NoNewPrivileges`/`RestrictSUIDSGID`. La convivencia de la lista web (`sep-admin`) y la lista por usuario de la CLI (`fleet.py`) está aclarada. Queda como decisión abierta del issue #35 si el cambio de rol (`primary`/`secondary`) debe seguir definitivamente solo por consola (propuesta del ADR) o diseñarse aparte en el futuro.

También se propone mantener actualizada la política de `dist/` en futuras releases: los artefactos `v1.0.52` y los 4 de `v1.0.53` (SHA-256 `00b5a6dbdc4bf00b70fd4f7024c9f3ba792714b7fda92019cb8071691a91fa3a`) están verificados byte a byte con sus releases oficiales publicadas; los 4 artefactos de `v1.0.54` en `dist/` (instalador `1846928` bytes y SHA-256 `5497fa4c20a9116e32999884aba61432d0cac3239936a4527628e83f604f8677`) se conservan sin cambios en este PR y corresponden a la release publicada `v1.0.54`. En futuras releases debe verificarse igualmente su SHA-256 contra el asset oficial tras publicar el tag.

## Prioridad 2 — documentación y adopción

- Mantener la documentación de ayuda esencial también en el repositorio, además del sitio oficial `https://miura.srtgateway.ovh/help/`.
- Mantener sincronizada la guía en inglés (`README.en.md`) con la española.
- Preparar issues de primer contacto (`good first issue`) con alcance acotado y verificable.
- Revisar referencias históricas que contengan datos de infraestructura antiguos.

## Prioridad 3 — capacidades Docker solo con garantías

- Evaluar nuevas estrategias de backup verificado más allá de `sqlite`, `postgres`, `mariadb` y `none` únicamente si se puede comprobar cobertura real y restauración.
- No ampliar el alcance de `ReadWritePaths` por defecto (`/srv` y `/opt`) sin necesidad justificada.

## Decisiones futuras de compatibilidad

- Mantener la compatibilidad con el actualizador `v1.0.34` y el límite de 2 MiB del instalador hasta una decisión explícita y comunicada del mantenedor.
- Conservar los alias y rutas heredados (`miura-panel-update`/`spanish-empire-panel-update`, unidades `server-dashboard-*`, `/var/www/server-dashboard`, `/etc/server-dashboard.conf`, `/etc/spanish-empire-panel`) mientras existan instalaciones activas conocidas.
