# CONTEXTO.md — Miura Panel

Estado y contexto verificado del proyecto en el momento de redactar este documento. Distingue hechos comprobados de observaciones estáticas y verificaciones no realizadas.

## 1. Fecha y método de verificación

- **Verificado el 2026-12-29 en la rama `openclaw/miura-issue35-fleet-web` (issue #35, lotes web `check`/`update-all` sobre `v1.0.54` publicado)** mediante inspección local de git y del código, ejecución de las suites locales sin `sudo` y sin modificar GitHub.
- **No** se hizo `git push`, ni creación/modificación de tags/releases/PRs; no se cambió de rama ni se hizo merge. `main` local preexistente sigue divergido en `4ba55dc` y no se ha tocado ni reseteado.
- El estado de ajustes de GitHub (descripción, topics, homepage, etc.) no se ha modificado en esta tarea; se mantiene lo confirmado previamente por el propietario.

## 2. Estado actual del repositorio y versiones/releases

- **Base remota y release publicada**: `origin/main` = `cc3dbd0329a9b78a203bad9c30b4f0b80da9e26f` (merge PR #44, release publicada **`v1.0.54`**; tag `v1.0.54` sobre esa línea). `version.json` sigue en `1.0.54`; `index.html` y `dist/` no se han modificado en esta rama.
- **Rama de trabajo**: `openclaw/miura-issue35-fleet-web`, creada desde `origin/main` (`cc3dbd0`), con 2 commits locales sin push ni PR remoto:
  - `03bf2aaba906114781654f762c6f8fd58a83f6a4` — `feat(admin): run fleet web check and update via fixed root socket` (código, instalador, empaquetado, `CHANGELOG.md` `## Unreleased`, tests nuevos/actualizados).
  - Commit documental posterior de esta rama — `docs: add issue 35 ADR and update fleet web docs` (`docs/development/issue-35-fleet-web-actions-adr.md`, `README.md`, `README.en.md`, `SECURITY.md`, `ROADMAP.md`, `AGENTS.md`, `CONTEXTO.md`); sin hash autorreferente en el texto.
- **Sin push, sin PR remoto, sin tag/release nuevos**: `gh` no está autenticado y el remoto HTTPS no tiene `credential.helper`; el cuerpo de PR y los pasos de publicación quedan fuera del repositorio (`/tmp/opencode/miura-issue35-pr-body.md` y `/tmp/opencode/miura-issue35-publish-steps.txt`). No existe versión `v1.0.55` publicada ni preparada; este PR es un cambio normal sobre `v1.0.54`.
- **Versión y `dist/`**: `version.json` = `1.0.54`; `index.html` con `v1.0.54` e `installedAtLoad='1.0.54'`; `CHANGELOG.md` con `## Unreleased` encima de `## v1.0.54`; `dist/` intacto (4 artefactos de `v1.0.54`: instalador `1846928` bytes, SHA-256 `5497fa4c20a9116e32999884aba61432d0cac3239936a4527628e83f604f8677`; artefactos `v1.0.53`/`v1.0.52` y anteriores sin tocar). El build temporal de esta rama (no en `dist/`) es `/tmp/miura-i35-build-final/install-spanish-empire-panel-v1.0.54.sh`: `1854330` bytes, SHA-256 `2b8726f6c5ebc34db4fe3b84e9fea92f67cea7c216aa0f4e98a66bc00fb15520`, payload de 22 ficheros.
- **Issue #30 cerrado** y corregido en `v1.0.53`; **issue #35 abierto** con `check`/`update-all` implementados en esta rama/PR (pendiente de aprobación del ADR en el issue #35, CI, merge y publicación) y `primary`/`secondary` aún solo por consola (el PR usa `Refs #35`, no `Closes #35`).
- Ramas/worktrees locales: existen ramas locales de trabajo antiguas y refs locales de snapshot ajenas a `main` y worktrees externos marcados `prunable`; no se han tocado ni limpiado.
- Runtime/dependencias: Python 3 (CI 3.12), `psutil` en `requirements.txt` (única dependencia externa), Bash, frontend HTML/JS vanilla sin build; herramientas de sistema `systemd`, `openssl`, `python3-psutil`; `node` opcional para los tests JS de frontend (`tests/test_frontend_refresh.py` omite limpiamente 10 pruebas si falta); opcionales `docker`, `skopeo`, `certbot`, `smartctl`, `wg`, `tailscale`, `sshd`. `tests/` tiene **31** `test_*.py` y **296** métodos `test_` en conteo estático (antes 30/264; +32 de `tests/test_admin_fleet_web_actions.py`).

## 3. Qué incluye `v1.0.54` (publicado) y qué añade esta rama (issue #35, sin publicar)

Cambios principales de `v1.0.54` (release publicada):

- **Sesiones HTTPS persistentes**: `admin-web.py` guarda las sesiones en `/var/lib/spanish-empire-panel-admin/sessions.json` (`StateDirectory` de `sep-admin`, directorio `0700`, fichero `0600` con escritura atómica `private_json`). Solo persiste `version`, una clave MAC aleatoria de 64 hex y entradas `{sha256(token): {"until": ...}}`; el token CSRF se deriva por HMAC-SHA256 (`_derive_csrf`) a partir de la clave MAC usando el digest como mensaje. **Ni token de sesión ni CSRF en claro en disco**. Al arrancar, `_load_sessions` valida fichero regular sin symlink, `st_nlink == 1`, tamaño ≤ 256 KiB, `version == 1`, clave/digests de 64 hex y `until` numérico; poda caducadas y limita a 1000 sesiones; ante ausencia/corrupción/enlace falla cerrado con cero sesiones, aviso genérico en stderr y reescritura limpia `0600` sin tumbar el servicio.
- **Cookie por instancia y navegación de retorno**: `SESSION_COOKIE = f'sep_adm_{PORT}'` host-only (sin `Domain`), sin leer ni borrar la cookie legacy `sep_adm`. Login con `Secure; HttpOnly; SameSite=Lax; Path=/; Max-Age=<session_hours*3600>`; logout borra la misma cookie `Max-Age=0`. Evita colisiones/borrados entre paneles del mismo host en puertos distintos y permite el GET top-level de retorno desde otro equipo/origen. `SameSite=Lax` mantiene el bloqueo de cookies en POST cross-site en navegadores; el servidor conserva `allowed_origin` (`Origin`/`Host`/`Sec-Fetch-Site`) y exige `X-SEP-CSRF` válido en cada POST (doble guarda).
- **Caducidad absoluta y revocaciones persistentes**: `ttl = session_hours() * 3600` (`session_hours` ∈ 1, 4, 12, 24, 168 horas; 12 por defecto) y `until = now + ttl` fijados al crear la sesión; cambiar el ajuste solo afecta a nuevas sesiones. `store_session`, `pop_session`, `clear_sessions`, `_prune_sessions_locked` y `_save_sessions` centralizan mutaciones y persistencia; `logout`, `logout-all`, cambio de contraseña/correo (`account`), `confirm-email` y `reset-password` invalidan y persisten; la expiración detectada en `_session()` poda y persiste. Múltiples sesiones concurrentes siguen permitidas (hasta 1000).
- **Pruebas y sanitizer**: `tests/test_session_persistence_v1054.py` (6 pruebas) cubre HTTPS real con `CookieJar` y reinicio de módulo/proceso real (`server-dashboard-admin.py` en subproceso), atributos/caducidad/`session_hours`, dos instancias en puertos distintos y aislamiento de token, navegación cross-site/`SameSite` modelada por RFC y CSRF real (`403` con `Origin` externo o sin `X-SEP-CSRF`), caducidad/poda, revocaciones persistentes, rate limit (`429`), fichero corrupto/symlink y sanitizer. `scripts/ci/run_unittest.py` redacta también cookies `sep_adm_<puerto>` (`ADMIN_COOKIE` y fixture `sep_adm_8767=test-session-cookie`).
- **Documentación y release**: `RELEASE_NOTES_v1.0.54.md`, sección `## v1.0.54` en `CHANGELOG.md`, READMEs con sección de sesión HTTPS/duración y estado honesto de publicación, 4 artefactos nuevos en `dist/`, y `docs/development/v1.0.54-session-persistence.md` con causa raíz, diseño y validación completa.
- **Nota de actualización**: al actualizar desde `v1.0.53` o anterior hay que iniciar sesión una vez (las sesiones previas estaban en memoria y usaban la cookie antigua `sep_adm`; no se migran). El instalador conserva `/var/lib/spanish-empire-panel-admin`, por lo que las sesiones creadas tras actualizar persisten en reinicios y actualizaciones posteriores.

Base heredada de `v1.0.53` y `v1.0.54` (en `v1.0.54` publicado los lotes web siguen deshabilitados y `primary` sigue 400):

- `update-check` en proceso sin `sudo` ni `systemctl` reutilizando `update.py` `check()` y estado servido por `GET /panel-update.json` con persistencia `0600` en el `StateDirectory` de `sep-admin`; `update-local` por socket fijo con `SO_PEERCRED` y `START\n`.
- Acciones web de lotes de flota (`check`, `update-all`) y cambio de rol (`primary`) rechazadas explícitamente con HTTP 400 y alternativa CLI, botones deshabilitados; `admin-web.py` y `admin-fleet.py` sin `sudo` ni `sudo_exact`; `admin-fleet.py` usa el socket fijo para `update`.
- Aviso de error real en cabecera (`status: error`) y agrupación de Dependabot para `github-actions`.
- Base de `v1.0.52` vigente: Docker opcional con backups verificados obligatorios (`sqlite`, `postgres`, `mariadb`, `none`), instalador autocontenido con rollback transaccional y validación de metadatos/ACL/xattrs, allowlists fail-closed, desinstalador conservador.

**Añadido en la rama `openclaw/miura-issue35-fleet-web` (sin publicar aún):**

- `admin-fleet-trigger.py` (fichero 22 del payload; alias `/usr/local/sbin/server-dashboard-admin-fleet-trigger`, `0750 root:root`): helper root de socket con `euid==0`, `SO_PEERCRED` uid de `sep-admin`, timeout de peer 5 s, lectura máxima 16 bytes, opcodes exactos `CHECK\n`/`UPDATE\n` y `systemctl start --no-block` por argv fijo sobre `server-dashboard-admin-fleet-check.service` o `server-dashboard-admin-fleet-update.service`; cualquier otro caso `ERROR\n`/rc 1 sin `systemctl`.
- 4 unidades nuevas en el instalador: socket `server-dashboard-admin-fleet-trigger.socket` (`/run/server-dashboard-admin-fleet-trigger/trigger.sock`, `0660 root:sep-admin`, `Accept=yes`, `MaxConnections=1`), plantilla root `server-dashboard-admin-fleet-trigger@.service` y servicios oneshot `server-dashboard-admin-fleet-check.service` (`TimeoutStartSec=1800`) y `server-dashboard-admin-fleet-update.service` (`TimeoutStartSec=7200`) como `sep-admin` con `NoNewPrivileges=true`, `RestrictSUIDSGID=true`, `ProtectSystem=strict`, `ProtectHome=true`, `StateDirectory=spanish-empire-panel-admin` y `UnsetEnvironment=MIURA_ROOT_PREFIX`.
- `admin-web.py`: `POST check`/`update-all` usan el socket fijo mediante `trigger_fleet_action()` con allowlist de opcodes; `update-all` exige rol principal; cooldown de 10 s, `fleet.job_in_progress()` bajo lock, sesión/CSRF/origin; `GET /api/admin/job` reconcilia `running` sin lock a `error` (items en curso a `error`, `save_history`) y normaliza JSON válido no-objeto a `{'state':'idle'}`. `primary` sigue 400. `admin-web.py` no contiene nombres de unidades ni `sudo_exact`.
- `admin-fleet.py`: `ROLE` constante con `is_principal()` limpio, `job_in_progress()` con `flock` no bloqueante `0600`/`O_NOFOLLOW`, lock `0600` forzado en `run()`.
- `admin.html`: reactivados `#checkAll`/`#updateAll` (este último según `isPrincipal`) con `isPrincipal` desde `/api/admin/state`, confirmación de `update-all`, `if(awaitingRun)return` antes de mutar `expectVersionChange`, texto de convivencia de listas web/CLI y socket `SO_PEERCRED`; `#setPrincipal`/`#unsetPrincipal` siguen deshabilitados con nota de consola.
- Instalador/empaquetado/uninstall/upgrade_state/admin-setup: `build-installer.sh`, `package_release.py` y `test_release_artifacts.py` con 22 ficheros; `upgrade_state.MANAGED_UNITS`/`BACKUP_PATHS`/`restart_units`; `miura-uninstall.UNITS`/`ALIASES` y parada segura de instancias `@` de ambos triggers; `BACKUP_PATHS` y allowlists `managed`; enable/disable del socket en `systemctl` real y `--root` y en `admin-setup.py`. Cero sudoers nuevos.

## 4. Decisiones arquitectónicas y de producto vigentes

1. **HTTP solo lectura / admin solo HTTPS autenticada**: la interfaz HTTP (`live.py`, `www-data`) es de solo lectura; toda administración pasa por HTTPS (`admin-web.py`, `sep-admin`) con sesión persistente, CSRF, same-origin y allowlist.
2. **Sesiones persistentes sin secretos en claro**: `sessions.json` `0600` atómico en el `StateDirectory` (`0700` de `sep-admin`), solo digests SHA-256 y caducidad, CSRF derivado por HMAC-SHA256 con clave MAC `0600`, cookie host-only `sep_adm_<puerto>` con `Secure`/`HttpOnly`/`Path=/`/`SameSite=Lax`, caducidad absoluta `session_hours` (1/4/12/24/168), revocaciones persistidas, límite 1000 y fallo cerrado ante corrupción. Cualquier cambio futuro en sesiones debe conservar estas garantías y la doble guarda `allowed_origin` + `X-SEP-CSRF`.
3. **Red fail-closed sin tocar firewall/DNS/router**: allowlist CIDR explícita; los upgrades no amplían rangos; listeners no-loopback sin allowlist abortan.
4. **Mínimo privilegio y acciones fijas**: `www-data`, `sep-admin` y `sep-fleet` con comando forzado; root solo en broker/updater/helpers con socket Unix, `SO_PEERCRED` y opcode fijo; sin sudo en `admin-web.py` ni `admin-fleet.py`, sin sudoers para `sep-admin` y sin `sudo_exact`. En esta rama, los lotes web `check`/`update-all` usan dos opcodes fijos (`CHECK\n`/`UPDATE\n`) y dos unidades oneshot como `sep-admin`; `primary`/`secondary` siguen solo por consola. Las dos listas de destinos (web `sep-admin` vs CLI por usuario) son independientes y no se sincronizan; comparten rol global y socket de actualización local.
5. **Instalador autocontenido reproducible + releases inmutables en GitHub y manifiestos Pages no descendentes**: límite de 2 MiB del instalador por compatibilidad con v1.0.34; `update.py` actual tiene `MAX_INSTALLER = 8 * 1024 * 1024` pero la política de release mantiene ≤ 2 MiB; manifiesto ≤ 64 KiB (`MAX_MANIFEST = 65536`).
6. **Upgrades/rollback transaccionales y silenciosos**: sin wizard ni credenciales; snapshot sellado con metadatos completos y swap atómico; `upgrade_state.py` y el instalador conservan `var/lib/spanish-empire-panel-admin` (incluido `sessions.json` en futuros reinicios/upgrades).
7. **Compatibilidad heredada explícita**: prefijos `sep`/`spanish-empire-panel`/`server-dashboard`, alias de CLI y unidades legacy; migración solo de perfiles conocidos y nunca borrado de recursos ajenos/compartidos.
8. **Docker opt-in con backup verificado obligatorio**: una operación a la vez, healthcheck y recuperación manual tras fallo de migración de datos.
9. **Desinstalación conservadora por manifiesto de propiedad y hashes**: `--purge-data` estricto; `/etc` se conserva salvo huella y metadatos exactos (`remove_owned_config`); no borra paquetes ni cuentas salvo las dedicadas registradas.
10. **Estado en JSON/conf planos y modo demo**: sin base de datos propia ni broker; el modo demo usa datos sintéticos embebidos de solo lectura.

## 5. Estado de los puntos verificados anteriormente

### 5.1 Acciones web de `admin-web.py`, `sudo_exact` y unidades inexistentes — **CORREGIDO, fusionado en `main` y publicado en `v1.0.53` (issue #30 cerrado)**

- **Causa histórica (contexto de `v1.0.52`)**: `admin-web.py` conservaba `sudo_exact` con `sudo -n systemctl start --no-block` sobre 5 unidades inexistentes; `sep-admin` no tiene sudoers y la unidad tiene `NoNewPrivileges=true`/`RestrictSUIDSGID=true`, por lo que fallaba cerrado con HTTP 400; `admin-fleet.py` conservaba un `sudo -n systemctl` residual en `update`. No hubo escalada de privilegios.
- **Corrección en `v1.0.53`**: `update-check` en proceso con `updater.check()` y estado servido por `GET /panel-update.json`; `check`, `update-all` y `primary` rechazados explícitamente con HTTP 400 y mensaje CLI; `update-local` por socket; `admin-fleet.py` sin `sudo`; tests `test_admin_actions_v1053.py` y `test_update_fixture.py`; corrección PR #41 de carga de `update.py` desde `/usr/local/sbin` con `SourceFileLoader` y confinamiento de prefijo.
- **Estado publicado**: corregido en `main` (PR #41, merge `19138d8`), release inmutable `v1.0.53` con asset oficial `00b5a6db...` idéntico a `dist/`, feed `stable.json` sirviendo `1.0.53`, issue #30 cerrado.
- **Issue #35 en esta rama (abierto)**: `check` y `update-all` implementados con helper/socket root fijo, `SO_PEERCRED`, opcodes constantes, unidades systemd en el instalador y `job.json` funcional, sin sudoers para `sep-admin` ni quitar `NoNewPrivileges`/`RestrictSUIDSGID`; convivencia de listas web/CLI documentada en `docs/development/issue-35-fleet-web-actions-adr.md` y `README.md`/`README.en.md`. `primary`/`secondary` siguen solo por consola (HTTP 400 y botones deshabilitados); el PR usa `Refs #35` porque la decisión de si el rol debe seguir siempre CLI queda abierta. En `v1.0.54` publicado nada de esto estaba aún publicado.
- Alternativas por consola documentadas en `README.md` y `README.en.md`: CLI `miura-panel-fleet` usuario normal sin `sudo` para `init`/`add`/`remove`/`list`/`check`/`update`; `sudo` solo para `allow`/`revoke`/`primary`/`secondary`/`docker-*`. La lista web (estado propio en `/var/lib/spanish-empire-panel-admin`) y la de la CLI son independientes.
- **Prohibición vigente**: nunca añadir sudoers a `sep-admin` ni quitar `NoNewPrivileges`/`RestrictSUIDSGID`.

### 5.2 Sesiones persistentes y cookies por instancia — **PUBLICADO EN `v1.0.54`**

- **Causa raíz reproducida en Run A antes del cambio** (script temporal con HTTPS real, `CookieJar` y dos instancias):
  - Sesión solo en memoria: puerto `40321`, `status: true` antes de reiniciar módulo, `authenticated: false` y `/api/admin/state` `401` después, aunque el jar conservaba cookie viva (54 chars, `Max-Age=43200`).
  - Colisión de cookie: puertos `52771` y `54001`, jar compartido con una sola cookie `sep_adm` tras ambos login; A `false`, B `true`; logout en B `200` con `sep_adm=; ... Max-Age=0` y jar pierde la cookie, A queda `false`.
  - `SameSite=Strict` en retorno cross-site: simulación RFC sin cookie → `status: false`, `/configuracion` `303 /login?next=%2Fconfiguracion`; con `Lax` adjunta cookie → `status: true`; POST cross-site `Lax` sin cookie. Existe `/usr/bin/firefox` pero no se automatizó navegador real; la regla `SameSite` se modeló por RFC.
- **Solución implementada en Run A** (commit `c13323c`) y documentada con detalle en `docs/development/v1.0.54-session-persistence.md`: almacén `sessions.json` `0600` atómico dentro del `StateDirectory` `0700`, solo digests SHA-256 y `until`, clave MAC de 64 hex y CSRF por HMAC-SHA256, sin token ni CSRF en claro; validación de fichero regular/sin symlink/nlink 1/≤256 KiB/version 1, poda de caducadas, máximo 1000, fallo cerrado con reescritura limpia; cookie `sep_adm_<puerto>` host-only `Secure; HttpOnly; SameSite=Lax; Path=/; Max-Age=session_hours*3600`; caducidad absoluta desde login; revocaciones persistidas en logout, logout-all, cambio de contraseña/correo, confirm-email y reset; `SameSite=Lax` con doble guarda CSRF de servidor. El sanitizer de CI redacta `sep_adm_<puerto>`.
- **Pruebas y validación**: `tests/test_session_persistence_v1054.py` 6/6 OK en 3 ejecuciones de Run A; en Run B `6/6 OK` (`11.751s`), focalizados `51 tests OK (skipped=10)`, contratos de artefactos `2/2 OK` tanto desde `dist/` como con `MIURA_*` a build temporal, y subconjunto verde `131 tests OK (skipped=10)` con `MIURA_*`. Suites completas (`264 tests`): modo `MIURA_*` `79 failures, 4 errors, 22 skipped` (83 bloques) y modo `dist/` `81 failures, 4 errors, 22 skipped` (85 bloques); **100 % clasificados como `nosuid`/`chmod 2770`/`EPERM`** (incluidos los 2 errores de `install-spanish-empire-panel-v1.0.39.sh --demo` verificados aparte y los 2 subtests extra de `unknown-unit`/`external-link` en modo dist con `v1.0.43`), **0 fallos de otra causa**.
- **No ejecutado en este host**: `package_release.py` completo (`test_demo_install` con `chmod 2770`/`systemd-analyze verify`) por `nosuid`; 10 tests JS por falta de `node`; pruebas privilegiadas con `sudo`/`systemd`/integración TLS-SSH; UI real de navegador concreto del propietario (perfil/extensiones/certificado autofirmado/proxy). Se validó en CI de GitHub al publicar `v1.0.54`.
- **Estado**: publicado en `v1.0.54` (`origin/main` = `cc3dbd0`); el historial local de preparación anterior (`c13323c` + `4078644` + B2) quedó integrado en la release publicada.

### 5.3 `dist/` y estado de tests en este host (`nosuid`)

- `dist/` contiene los artefactos históricos hasta `v1.0.52`, los 4 de `v1.0.53` (coincidentes byte a byte con el asset oficial publicado, SHA-256 `00b5a6db...`, sin modificar) y los 4 de `v1.0.54` (`1846928` bytes, SHA-256 `5497fa4c20a9116e32999884aba61432d0cac3239936a4527628e83f604f8677`), correspondientes a la release publicada `v1.0.54`. Esta rama del issue #35 no modifica `dist/`.
- **Validaciones locales sin `sudo` sobre esta rama (issue #35, post-ajustes):** `ast.parse` de los `.py` modificados/creados, `bash -n` de `./*.sh` y del instalador temporal y `git diff --check` OK; `tests.test_admin_fleet_web_actions` `Ran 32 tests OK`; batería focalizada verde sin instaladores `nosuid` `Ran 118 tests OK (skipped=10)` (solo JS sin `node`); 2 métodos sin instalador de `test_admin_https_bootstrap` `2 tests OK`; contratos de artefactos con build temporal `2 tests OK`; build temporal `/tmp/miura-i35-build-final` (`1854330` bytes, SHA-256 `2b8726f6c5ebc34db4fe3b84e9fea92f67cea7c216aa0f4e98a66bc00fb15520`, 22 ficheros byte a byte, `sha256sum -c` y `verify_installer` OK); suite completa oficial `296 tests, 79 failures, 4 errors, 22 skipped`, 83 bloques clasificados 100 % como `nosuid` (0 fallos de otra causa).
- **No ejecutable en este host por `nosuid`/sin `node`/sin root:** `test_demo_install`/`package_release.py` completo (todos los FS escribibles son `nosuid`: `/tmp`, `/var/tmp`, `/dev/shm`, `$HOME`, `/srv/opencode-projects`), tests de instalador/root-prefix de la suite completa, 10 tests JS con `node` y pruebas privilegiadas/integración systemd/TLS/SSH con `sudo`; deben validarse en CI de GitHub (matriz x86_64/ARM64) y/o VM aislada antes del merge.
- Validaciones históricas de `v1.0.54` publicadas: estática (`ast.parse` 6 `.py`, `bash -n`, `yaml.safe_load`), focalizados `51 tests OK (skipped=10)`, contratos `2/2 OK` en `dist/` y con `MIURA_*`, subconjunto verde `131 tests OK (skipped=10)` y suites completas `264 tests` con 100 % de fallos/errores clasificados `nosuid`; se ejecutaron además en CI de GitHub de `v1.0.54`.
- `requirements.txt` (`psutil`) incluido y usado en `validate.yml`; `release.yml` no se dispara en `pull_request`; Dependabot agrupa `github-actions` en un PR mensual.
- La demo directa con `live.py` (Vía A) funciona en `nosuid`; la vía `--demo` del instalador no puede completarse aquí por `nosuid` (documentado en README).

### 5.4 Otras correcciones documentales resueltas

- Contradicción del README sobre `--purge-data` y `/etc/server-dashboard.conf` corregida según `miura-uninstall.py` (`remove_owned_config` solo borra si huella `sha256` y `uid`/`gid`/`mode` coinciden; si difiere, conserva).
- Límite 2 MiB vs 8 MiB aclarado en README/README.en (`update.py` admite 8 MiB; la política de release mantiene ≤ 2 MiB por compatibilidad con v1.0.34).
- Comandos CLI de flota corregidos al usuario correcto en `README.md` y `README.en.md` (sin `sudo` salvo subcomandos `root_only`), con puesta en marcha de la CLI y nota de independencia respecto a la lista de la web.

### 5.5 Lotes web de flota del issue #35 — **IMPLEMENTADO EN RAMA/PR, SIN PUBLICAR**

- **Rama**: `openclaw/miura-issue35-fleet-web` sobre `origin/main` `cc3dbd0` (`v1.0.54` publicado); commit de código `03bf2aaba906114781654f762c6f8fd58a83f6a4` (`feat(admin): run fleet web check and update via fixed root socket`) y commit documental posterior de esta rama. Sin push/PR remoto/tag/release.
- **Diseño**: `docs/development/issue-35-fleet-web-actions-adr.md` (ADR propuesto para aprobación del propietario en el issue #35; `Refs #35`, no `Closes #35`). Incluye helper root `admin-fleet-trigger.py` con `SO_PEERCRED`+opcodes `CHECK\n`/`UPDATE\n`, socket `server-dashboard-admin-fleet-trigger.socket` `0660 root:sep-admin`, plantilla root y dos oneshot como `sep-admin` con `NoNewPrivileges`/`RestrictSUIDSGID`, flujo web, `job.json`/lock/reconciliación, modelo de amenazas, convivencia de listas web/CLI y compatibilidad/upgrade/rollback/uninstall.
- **Estado de alcance**: `check` y `update-all` reactivados en la UI y backend por socket fijo; `update-all` exige rol principal; `primary`/`secondary` siguen 400 y solo por consola (botones de rol deshabilitados); sin sudoers nuevos para `sep-admin`; payload de 22 ficheros; 4 unidades systemd nuevas en `MANAGED_UNITS`/`UNITS`/`BACKUP_PATHS` y habilitación del socket junto al de update-local.
- **Validación local**: ver 5.3 (32 tests nuevos, 118 focalizados OK con 10 skips de `node`, 2 contratos OK, suite completa 296 tests con 83 bloques 100 % `nosuid`, `systemd-analyze verify` OK dentro de los tests). Pendiente de CI GitHub (x86_64/ARM64, `test_demo_install` real sin `nosuid`, tests JS con `node`, integración systemd/TLS/SSH) y de revisión/aprobación del ADR antes de merge.

## 6. Pendientes reales restantes y limitaciones vigentes

### Pendientes de la rama/PR del issue #35 (solo propietario/mantenedor)

- Revisar y aprobar el ADR y el modelo de amenazas en el issue #35 (`docs/development/issue-35-fleet-web-actions-adr.md`); el PR usa `Refs #35`, no `Closes #35`, porque la decisión sobre `primary`/`secondary` queda abierta.
- Publicar la rama y abrir PR en GitHub cuando haya credenciales (`git push -u origin openclaw/miura-issue35-fleet-web` + `gh pr create ...`; instrucciones exactas en `/tmp/opencode/miura-issue35-publish-steps.txt` fuera del repo) y conseguir CI verde en la matriz x86_64/ARM64 (incluidos `test_demo_install`/`systemd-analyze verify` real, tests JS con `node` y pruebas privilegiadas/integración).
- Tras merge y release futura (no se ha preparado `v1.0.55` ni tocado `version.json`/`index.html`/`dist/`), actualizar notas/estado post-publicación y decidir si `primary`/`secondary` siguen definitivamente solo por consola.

### Pendientes de adopción y configuración externos al código (solo propietario)

- Activar Private Vulnerability Reporting para que el enlace de `SECURITY.md` y `config.yml` esté disponible.
- Revisar ajustes de GitHub (`description`, `topics`, `homepage`, `Social preview`), labels `bug`/`enhancement` y, opcionalmente, Discussions.
- Revisar el análisis CodeQL por defecto duplicado («neutral») con el job del workflow (nota menor de configuración de GitHub, no código).
- Decisión consciente sobre referencias históricas ya públicas en `origin/main` en documentos antiguos/evidencias (detalladas en `docs/lanzamiento-2026-12-28.md`), sin copiar valores privados.

### Deuda de diseño (`v1.0.54` en adelante)

- **Issue #35**: `check`/`update-all` implementados en rama/PR con helper/socket root fijo, `SO_PEERCRED`, opcodes constantes, unidades en el instalador, `job.json` funcional y convivencia de listas web/CLI documentada, sin sudoers para `sep-admin` ni quitar `NoNewPrivileges`/`RestrictSUIDSGID`. Queda abierta la decisión sobre si el cambio de rol (`primary`/`secondary`) debe seguir definitivamente solo por consola (propuesta del ADR) o diseñarse aparte.
- Mantener la política de `dist/` en futuras releases: no se modifica `dist/` en PRs normales sobre `v1.0.54`; futuras releases verifican su SHA-256 contra el asset oficial tras publicar el tag.
- Cualquier cambio futuro en sesiones debe conservar revocación persistida, caducidad absoluta, límite 1000, fallo cerrado y doble guarda CSRF sin guardar tokens/CSRF en claro.

### Limitaciones documentadas vigentes

- **Docker** (`docs/development/v1.0.52-docker-robustness.md`): `ReadWritePaths` por defecto cubre `/srv` y `/opt` (otras raíces Compose requieren drop-in systemd); solo existen las 4 estrategias de backup (`sqlite`, `postgres`, `mariadb`, `none`); las migraciones de datos fallidas tras recrear requieren recuperación manual; la matriz ARM64/Debian 12 depende de runners/entornos disponibles.
- **v1.0.34**: no hay instalador original auténtico para probar byte a byte (sí fixtures/snapshots desde v1.0.35). El límite de 2 MiB del instalador sigue vigente.
- **Sudoers personalizados de flota** que solo permiten `--check` no se amplían solos: requieren revisión y `sudo miura-panel-fleet allow '<clave>'`.
- **Allowlist fail-closed** en instalaciones antiguas con listener no-loopback y sin `DASHBOARD_ALLOWED_NETWORKS`: el operador debe definir CIDR explícitos; nunca se infieren ni amplían rangos automáticamente.
- **`nosuid` en LXC/contenedores**: el instalador `--normal`/`--demo` aborta en `chmod 2770` (`install-spanish-empire-panel.sh:1327`, `EPERM`); la demo directa con `live.py` (Vía A del README) sí funciona. No debe «solucionarse» con `sudo` ni forzando permisos del host.
- **`CHANGELOG.md`** cubre desde `v1.0.48`; se añadió una nota enlazando `RELEASE_NOTES_v1.0.35.md` … `v1.0.47.md`.
- **Documentos históricos** de `docs/development/` o `RELEASE_NOTES` pueden reflejar estados superados: no tomarlos como estado vigente ni reescribirlos para falsear historia.
- **Sin linters/formateadores** configurados; Dependabot solo cubre `github-actions` agrupado (no `pip`, porque `psutil` va sin versión fijada).
- **Releases inmutables**: los assets publicados en GitHub Releases (incluido `RELEASE_NOTES.md` como asset) no se reemplazan ni se modifican; cualquier cambio posterior va en una nueva versión. `v1.0.54` es la última release publicada; esta rama no cambia `dist/` ni prepara release nueva.
- **Dependencias externas**: `miura.srtgateway.ovh` (ayuda/novedades de la UI), GitHub Pages (`stable.json`) y `raw.githubusercontent.com/homarr-labs/dashboard-icons` (iconos de terceros en `index.html`).

## 7. Referencias a documentación existente

| Ruta | Contenido |
|---|---|
| `README.md` | Guía completa en español: presentación, seguridad, sesión HTTPS persistente, requisitos, instalación rápida, demo local (Vía A/B), actualización, desinstalación, Docker, estado de flota y acciones web, desarrollo y licencia. |
| `README.en.md` | Guía completa en inglés con la misma estructura y contenidos. |
| `CONTRIBUTING.md` | Flujo de PR, entorno, dos modos de tests (`MIURA_*` vs `dist/`), límites del entorno y reglas no negociables. |
| `SECURITY.md` | Modelo de seguridad, sesiones persistentes, alcance y reporte privado de vulnerabilidades (ES/EN). |
| `CODE_OF_CONDUCT.md` | Normas de convivencia del proyecto. |
| `ROADMAP.md` | Prioridades propuestas sin fechas ni compromisos, estado publicado de `v1.0.54`, rama/PR del issue #35 y deuda restante de rol web. |
| `requirements.txt` | Única dependencia Python externa (`psutil`). |
| `CHANGELOG.md`, `RELEASE_NOTES_v1.0.35.md` … `RELEASE_NOTES_v1.0.54.md`, `version.json` | Historial (`## Unreleased` para esta rama + `v1.0.54` publicado), notas de versión y versión fuente de verdad (`1.0.54`). |
| `TRADEMARKS.md` | Política de marca Miura (independiente de la GPL). |
| `AGENTS.md` | Guía operativa del repositorio para colaboradores y agentes de IA (22 ficheros de payload, 4 unidades nuevas y 31/296 tests en esta rama). |
| `docs/development/issue-35-fleet-web-actions-adr.md` | ADR, arquitectura, modelo de amenazas, convivencia de listas y validación de los lotes web `check`/`update-all` (rama/PR issue #35, sin publicar). |
| `docs/development/v1.0.54-session-persistence.md` | Causa raíz, diseño, seguridad, validación real y estado de publicación de `v1.0.54`. |
| `docs/development/v1.0.53-admin-web-actions.md` | Causa raíz, diseño, seguridad, deuda, validación real y estado publicado de `v1.0.53`. |
| `docs/lanzamiento-2026-12-28.md` | Auditoría histórica de preparación de lanzamiento y resultados de pruebas. |
| `docs/release-migration.md` | Contrato del actualizador v1.0.34 (HTTPS/SHA-256/límites), migración a GitHub Releases/Pages, Release immutability, `IMMUTABILITY_CHECK_TOKEN`, `workflow_run` y recuperación `publish_pages_only`. |
| `docs/upgrade-v1.0.34-to-v1.0.44.md` | Runbook histórico de upgrade/rollback con preflight, sidecars y `--rollback`. |
| `docs/development/v1.0.52-docker-robustness.md` | Diseño, permisos, backups, flujo y limitaciones conocidas Docker de v1.0.52. |
| `docs/development/v1.0.51-unit-state-rollback.md` | Estados systemd, `metadata_records`, ACL/xattrs, allowlist loopback y sudoers de flota. |
| `docs/development/v1.0.50-upgrade-regressions.md` | Regresiones v1.0.49 corregidas en v1.0.50. |
| `docs/development/upgrade-hardening-and-ci-audit.md` | Auditoría histórica v1.0.49 / PR #19, matriz CI y proveniencia de fixtures. |
| `docs/superpowers/specs/2026-12-10-first-run-setup.md`, `docs/superpowers/plans/2026-12-10-first-run-setup.md` | Especificación y plan históricos del asistente de primer arranque. |
| `.github/workflows/validate.yml`, `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `.github/workflows/pages-after-release.yml` | Gates de CI/CD y publicación real. |
| `.github/dependabot.yml` | Actualizaciones mensuales de `github-actions` agrupadas en un PR (límite 5, sin auto-merge). |
| `.github/ISSUE_TEMPLATE/`, `.github/pull_request_template.md` | Plantillas de issues (bug, feature, config) y de Pull Request. |
| `scripts/release/package_release.py` y resto de `scripts/release/` | Reglas exactas de empaquetado y verificación de releases/Pages. |
| `scripts/ci/run_unittest.py` | Runner de tests con reporte sanitizado. |
| `tests/integration/systemd_tls_ssh.py` | Prueba de integración systemd/TLS/SSH en entorno aislado. |
| `LICENSE`, `TRADEMARKS.md` | GPL v3 y política de marca Miura. |
| `artifacts/e2e-v1.0.47/INFORME.md`, `artifacts/v1.0.47/`, `artifacts/v1.0.48/` | Evidencias históricas de candidatos. |

Para instrucciones operativas, límites y convenciones de cambio, consulta `AGENTS.md` y `CONTRIBUTING.md`.
