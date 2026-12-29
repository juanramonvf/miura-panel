# CONTEXTO.md — Miura Panel

Estado y contexto verificado del proyecto en el momento de redactar este documento. Distingue hechos comprobados de observaciones estáticas y verificaciones no realizadas.

## 1. Fecha y método de verificación

- **Verificado el 2026-12-29 (preparación local de la candidata `v1.0.54` sobre la release publicada `v1.0.53`)** mediante inspección local de git y del código, ejecución de las suites locales sin `sudo` y un GET HTTPS público de solo lectura al feed `stable.json`. Las consultas fueron sin autenticación, sin cookies y sin modificar GitHub.
- **No** se hizo `git push`, ni creación/modificación de tags/releases/PRs durante esta tarea; no se cambió de rama ni se hizo merge. La consulta HTTPS pública de solo lectura no modificó ningún estado remoto.
- El estado de ajustes de GitHub (descripción, topics, homepage, etc.) no se ha modificado en esta tarea; se mantiene lo confirmado previamente por el propietario.

## 2. Estado actual del repositorio y versiones/releases

- **Base remota**: `origin/main` en `19138d868077ed83d53bf95863cec55989add8f9` (merge commit del PR #41 que integró la corrección de `v1.0.53`), con tag anotado `v1.0.53` (`9fdacd9cf83e808aa4d7f8924eb46f1750bb3d9c` -> `19138d8`) y release `v1.0.53` inmutable publicada el `2026-12-29T01:37:00Z` (`draft: false`, `prerelease: false`, `immutable: true`, `target_commitish: main`). Workflows en `success`: `Miura CI` en `main` run `52424514724`, `Miura immutable release` run `52426086129` y `Miura Pages after immutable release` run `52426502924`.
- **Commits locales sobre `19138d8` (sin push)**: sobre `19138d8` ya existía el commit documental `95aab195c0124448cb7f1f3f9e0b7335652ad19f` (`docs: update context for published v1.0.53 release`). Sobre `95aab19` se han creado **3 commits locales** de esta tarea de `v1.0.54`:
  - `c13323ccbd2470f910848711361eb390cc17021d` — Run A: `fix(admin): persist sessions and isolate session cookies per instance` (`admin-web.py`, `scripts/ci/run_unittest.py`, `tests/test_admin_https_bootstrap.py`, `tests/test_admin_actions_v1053.py`, `tests/test_session_persistence_v1054.py`, `docs/development/v1.0.54-session-persistence.md`).
  - `4078644ef4104a39ce5c984fa230634b04fa831a` — Commit B1: `chore(release): prepare v1.0.54 session persistence release` (versión `1.0.54`, `index.html` solo 2 cadenas de versión, `CHANGELOG.md`, `RELEASE_NOTES_v1.0.54.md`, 4 artefactos nuevos `v1.0.54` en `dist/`, `tests/test_release_artifacts.py`, `tests/test_admin_actions_v1053.py` ajuste de fixture de versión, `.github/ISSUE_TEMPLATE/bug_report.yml`, `README.md`, `README.en.md`).
  - Commit B2: `docs: record v1.0.54 session validation and context` (`SECURITY.md`, `ROADMAP.md`, `AGENTS.md`, `CONTEXTO.md` y `docs/development/v1.0.54-session-persistence.md`); es este mismo commit, sin hash autorreferente en el texto.
- **Sin tag `v1.0.54`, sin push, sin release ni PR**: `v1.0.54` es una candidata local preparada en commits; la última release publicada e inmutable sigue siendo **`v1.0.53`**.
- **Versión en repo**: `version.json` = `1.0.54`; `index.html` (`v1.0.54` e `installedAtLoad='1.0.54'`, sin restos `1.0.53`); `CHANGELOG.md` con `## v1.0.54` encima de `## v1.0.53` (un solo `## v1.0.54`); `RELEASE_NOTES_v1.0.54.md` creado; `README.md` y `README.en.md` actualizados a `1.0.54` con la nota honesta de que `v1.0.53` es la última release publicada servida por `stable.json`.
- **Estado del feed público verificado por red de solo lectura el 2026-12-29**: `https://juanramonvf.github.io/miura-panel/updates/stable.json` responde `version: "1.0.53"`, `installer: "https://github.com/juanramonvf/miura-panel/releases/download/v1.0.53/install-spanish-empire-panel-v1.0.53.sh"` y `sha256: "00b5a6dbdc4bf00b70fd4f7024c9f3ba792714b7fda92019cb8071691a91fa3a"`. Seguirá sirviendo `1.0.53` mientras no se publique `v1.0.54` y se actualice Pages por el flujo oficial.
- **Artefactos `dist/` de `v1.0.53`** (byte a byte iguales al asset oficial publicado, sin tocar): `install-spanish-empire-panel-v1.0.53.sh` (`1845805` bytes, SHA-256 `00b5a6dbdc4bf00b70fd4f7024c9f3ba792714b7fda92019cb8071691a91fa3a`), su `.sha256`, `miura-panel-update-manifest.v1.0.53.example.json` y su `.sha256`.
- **Artefactos NUEVOS `dist/` de `v1.0.54`** (build local reproducible, **pendiente de verificar contra el asset oficial tras publicar tag/release**):
  - `dist/install-spanish-empire-panel-v1.0.54.sh` — `1846928` bytes (< 2 MiB), SHA-256 `5497fa4c20a9116e32999884aba61432d0cac3239936a4527628e83f604f8677`; dos builds independientes en directorios temporales vacíos idénticos byte a byte entre sí y con `dist/`; `bash -n` y `verify_installer(..., "1.0.54")` OK; payload de 21 archivos byte a byte con las fuentes.
  - `dist/install-spanish-empire-panel-v1.0.54.sh.sha256`.
  - `dist/miura-panel-update-manifest.v1.0.54.example.json` (3 claves: `version` `1.0.54`, `installer` URL GitHub Releases `v1.0.54`, `sha256` `5497fa4c...`) y su `.sha256` (SHA-256 del manifiesto `c38300f3c021596ded25c017244afd0970ba79f86c3f265e57e115b56b24437e`); `sha256sum -c` OK.
  - Los artefactos de `v1.0.52` (`1844051` bytes, SHA-256 `8c1c8c296df773f089df0b7e3184f638556a388aafd5b8bfb159db4d5afbc219`), `v1.0.53` y anteriores no se modificaron.
- **Issue #30 cerrado** (API: `state: closed`, `state_reason: completed`) y corregido en `v1.0.53`. El issue #35 (lotes web de flota/rol) sigue abierto y sin cambios en `v1.0.54`.
- Ramas/worktrees locales: existen ramas locales de trabajo antiguas y refs locales de snapshot ajenas a `main` y worktrees externos marcados `prunable`; no se han tocado ni limpiado.
- Runtime/dependencias: Python 3 (CI 3.12), `psutil` en `requirements.txt` (única dependencia externa), Bash, frontend HTML/JS vanilla sin build; herramientas de sistema `systemd`, `openssl`, `python3-psutil`; `node` opcional para los tests JS de frontend (`tests/test_frontend_refresh.py` omite limpiamente 10 pruebas si falta); opcionales `docker`, `skopeo`, `certbot`, `smartctl`, `wg`, `tailscale`, `sshd`. `tests/` tiene 30 `test_*.py` y 264 métodos `test_` en conteo estático.

## 3. Qué incluye `v1.0.54` (sobre base `v1.0.53`)

Cambios principales de `v1.0.54` (candidata local):

- **Sesiones HTTPS persistentes**: `admin-web.py` guarda las sesiones en `/var/lib/spanish-empire-panel-admin/sessions.json` (`StateDirectory` de `sep-admin`, directorio `0700`, fichero `0600` con escritura atómica `private_json`). Solo persiste `version`, una clave MAC aleatoria de 64 hex y entradas `{sha256(token): {"until": ...}}`; el token CSRF se deriva por HMAC-SHA256 (`_derive_csrf`) a partir de la clave MAC usando el digest como mensaje. **Ni token de sesión ni CSRF en claro en disco**. Al arrancar, `_load_sessions` valida fichero regular sin symlink, `st_nlink == 1`, tamaño ≤ 256 KiB, `version == 1`, clave/digests de 64 hex y `until` numérico; poda caducadas y limita a 1000 sesiones; ante ausencia/corrupción/enlace falla cerrado con cero sesiones, aviso genérico en stderr y reescritura limpia `0600` sin tumbar el servicio.
- **Cookie por instancia y navegación de retorno**: `SESSION_COOKIE = f'sep_adm_{PORT}'` host-only (sin `Domain`), sin leer ni borrar la cookie legacy `sep_adm`. Login con `Secure; HttpOnly; SameSite=Lax; Path=/; Max-Age=<session_hours*3600>`; logout borra la misma cookie `Max-Age=0`. Evita colisiones/borrados entre paneles del mismo host en puertos distintos y permite el GET top-level de retorno desde otro equipo/origen. `SameSite=Lax` mantiene el bloqueo de cookies en POST cross-site en navegadores; el servidor conserva `allowed_origin` (`Origin`/`Host`/`Sec-Fetch-Site`) y exige `X-SEP-CSRF` válido en cada POST (doble guarda).
- **Caducidad absoluta y revocaciones persistentes**: `ttl = session_hours() * 3600` (`session_hours` ∈ 1, 4, 12, 24, 168 horas; 12 por defecto) y `until = now + ttl` fijados al crear la sesión; cambiar el ajuste solo afecta a nuevas sesiones. `store_session`, `pop_session`, `clear_sessions`, `_prune_sessions_locked` y `_save_sessions` centralizan mutaciones y persistencia; `logout`, `logout-all`, cambio de contraseña/correo (`account`), `confirm-email` y `reset-password` invalidan y persisten; la expiración detectada en `_session()` poda y persiste. Múltiples sesiones concurrentes siguen permitidas (hasta 1000).
- **Pruebas y sanitizer**: `tests/test_session_persistence_v1054.py` (6 pruebas) cubre HTTPS real con `CookieJar` y reinicio de módulo/proceso real (`server-dashboard-admin.py` en subproceso), atributos/caducidad/`session_hours`, dos instancias en puertos distintos y aislamiento de token, navegación cross-site/`SameSite` modelada por RFC y CSRF real (`403` con `Origin` externo o sin `X-SEP-CSRF`), caducidad/poda, revocaciones persistentes, rate limit (`429`), fichero corrupto/symlink y sanitizer. `scripts/ci/run_unittest.py` redacta también cookies `sep_adm_<puerto>` (`ADMIN_COOKIE` y fixture `sep_adm_8767=test-session-cookie`).
- **Documentación y release**: `RELEASE_NOTES_v1.0.54.md`, sección `## v1.0.54` en `CHANGELOG.md`, READMEs con sección de sesión HTTPS/duración y estado honesto de publicación, 4 artefactos nuevos en `dist/`, y `docs/development/v1.0.54-session-persistence.md` con causa raíz, diseño y validación completa.
- **Nota de actualización**: al actualizar desde `v1.0.53` o anterior hay que iniciar sesión una vez (las sesiones previas estaban en memoria y usaban la cookie antigua `sep_adm`; no se migran). El instalador conserva `/var/lib/spanish-empire-panel-admin`, por lo que las sesiones creadas tras actualizar persisten en reinicios y actualizaciones posteriores.

Base heredada de `v1.0.53` (sigue vigente y sin cambios en flota/rol):

- `update-check` en proceso sin `sudo` ni `systemctl` reutilizando `update.py` `check()` y estado servido por `GET /panel-update.json` con persistencia `0600` en el `StateDirectory` de `sep-admin`; `update-local` por socket fijo con `SO_PEERCRED` y `START\n`.
- Acciones web de lotes de flota (`check`, `update-all`) y cambio de rol (`primary`) rechazadas explícitamente con HTTP 400 y alternativa CLI, botones deshabilitados; `admin-web.py` y `admin-fleet.py` sin `sudo` ni `sudo_exact`; `admin-fleet.py` usa el socket fijo para `update`.
- Aviso de error real en cabecera (`status: error`) y agrupación de Dependabot para `github-actions`.
- Base de `v1.0.52` vigente: Docker opcional con backups verificados obligatorios (`sqlite`, `postgres`, `mariadb`, `none`), instalador autocontenido con rollback transaccional y validación de metadatos/ACL/xattrs, allowlists fail-closed, desinstalador conservador.

## 4. Decisiones arquitectónicas y de producto vigentes

1. **HTTP solo lectura / admin solo HTTPS autenticada**: la interfaz HTTP (`live.py`, `www-data`) es de solo lectura; toda administración pasa por HTTPS (`admin-web.py`, `sep-admin`) con sesión persistente, CSRF, same-origin y allowlist.
2. **Sesiones persistentes sin secretos en claro**: `sessions.json` `0600` atómico en el `StateDirectory` (`0700` de `sep-admin`), solo digests SHA-256 y caducidad, CSRF derivado por HMAC-SHA256 con clave MAC `0600`, cookie host-only `sep_adm_<puerto>` con `Secure`/`HttpOnly`/`Path=/`/`SameSite=Lax`, caducidad absoluta `session_hours` (1/4/12/24/168), revocaciones persistidas, límite 1000 y fallo cerrado ante corrupción. Cualquier cambio futuro en sesiones debe conservar estas garantías y la doble guarda `allowed_origin` + `X-SEP-CSRF`.
3. **Red fail-closed sin tocar firewall/DNS/router**: allowlist CIDR explícita; los upgrades no amplían rangos; listeners no-loopback sin allowlist abortan.
4. **Mínimo privilegio y acciones fijas**: `www-data`, `sep-admin` y `sep-fleet` con comando forzado; root solo en broker/updater/helpers con socket Unix, `SO_PEERCRED` y opcode fijo; sin sudo en `admin-web.py` ni `admin-fleet.py`, sin sudoers para `sep-admin` y sin `sudo_exact`.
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
- **Deuda restante (issue #35, abierto)**: decidir si se ofrece o retira formalmente la ejecución web de lotes de flota (`sep-admin`) y cambio de rol; si se ofrece, helper/socket root fijo con `SO_PEERCRED` y opcodes constantes, sin sudoers para `sep-admin` ni quitar `NoNewPrivileges`/`RestrictSUIDSGID`; aclarar convivencia de la lista web y la lista CLI por usuario (`fleet.py`, en el home del usuario). Sin cambios en `v1.0.54`.
- Alternativas por consola documentadas en `README.md` y `README.en.md`: CLI `miura-panel-fleet` usuario normal sin `sudo` para `init`/`add`/`remove`/`list`/`check`/`update`; `sudo` solo para `allow`/`revoke`/`primary`/`secondary`/`docker-*`. La lista web (estado propio en `/var/lib/spanish-empire-panel-admin`) y la de la CLI son independientes.
- **Prohibición vigente**: nunca añadir sudoers a `sep-admin` ni quitar `NoNewPrivileges`/`RestrictSUIDSGID`.

### 5.2 Sesiones persistentes y cookies por instancia — **IMPLEMENTADO EN CANDIDATA LOCAL `v1.0.54` (pendiente de publicar)**

- **Causa raíz reproducida en Run A antes del cambio** (script temporal con HTTPS real, `CookieJar` y dos instancias):
  - Sesión solo en memoria: puerto `40321`, `status: true` antes de reiniciar módulo, `authenticated: false` y `/api/admin/state` `401` después, aunque el jar conservaba cookie viva (54 chars, `Max-Age=43200`).
  - Colisión de cookie: puertos `52771` y `54001`, jar compartido con una sola cookie `sep_adm` tras ambos login; A `false`, B `true`; logout en B `200` con `sep_adm=; ... Max-Age=0` y jar pierde la cookie, A queda `false`.
  - `SameSite=Strict` en retorno cross-site: simulación RFC sin cookie → `status: false`, `/configuracion` `303 /login?next=%2Fconfiguracion`; con `Lax` adjunta cookie → `status: true`; POST cross-site `Lax` sin cookie. Existe `/usr/bin/firefox` pero no se automatizó navegador real; la regla `SameSite` se modeló por RFC.
- **Solución implementada en Run A** (commit `c13323c`) y documentada con detalle en `docs/development/v1.0.54-session-persistence.md`: almacén `sessions.json` `0600` atómico dentro del `StateDirectory` `0700`, solo digests SHA-256 y `until`, clave MAC de 64 hex y CSRF por HMAC-SHA256, sin token ni CSRF en claro; validación de fichero regular/sin symlink/nlink 1/≤256 KiB/version 1, poda de caducadas, máximo 1000, fallo cerrado con reescritura limpia; cookie `sep_adm_<puerto>` host-only `Secure; HttpOnly; SameSite=Lax; Path=/; Max-Age=session_hours*3600`; caducidad absoluta desde login; revocaciones persistidas en logout, logout-all, cambio de contraseña/correo, confirm-email y reset; `SameSite=Lax` con doble guarda CSRF de servidor. El sanitizer de CI redacta `sep_adm_<puerto>`.
- **Pruebas y validación**: `tests/test_session_persistence_v1054.py` 6/6 OK en 3 ejecuciones de Run A; en Run B `6/6 OK` (`11.751s`), focalizados `51 tests OK (skipped=10)`, contratos de artefactos `2/2 OK` tanto desde `dist/` como con `MIURA_*` a build temporal, y subconjunto verde `131 tests OK (skipped=10)` con `MIURA_*`. Suites completas (`264 tests`): modo `MIURA_*` `79 failures, 4 errors, 22 skipped` (83 bloques) y modo `dist/` `81 failures, 4 errors, 22 skipped` (85 bloques); **100 % clasificados como `nosuid`/`chmod 2770`/`EPERM`** (incluidos los 2 errores de `install-spanish-empire-panel-v1.0.39.sh --demo` verificados aparte y los 2 subtests extra de `unknown-unit`/`external-link` en modo dist con `v1.0.43`), **0 fallos de otra causa**.
- **No ejecutado en este host**: `package_release.py` completo (`test_demo_install` con `chmod 2770`/`systemd-analyze verify`) por `nosuid`; 10 tests JS por falta de `node`; pruebas privilegiadas con `sudo`/`systemd`/integración TLS-SSH; UI real de navegador concreto del propietario (perfil/extensiones/certificado autofirmado/proxy). Debe ejecutarse en CI de GitHub antes de publicar tag `v1.0.54`.
- **Estado**: candidata local en commits `c13323c` + `4078644` + B2; sin tag/release/push. Tras publicar `v1.0.54`, verificar SHA local `5497fa4c...` contra asset oficial y actualizar `stable.json` por el flujo oficial.

### 5.3 `dist/` y estado de tests en este host (`nosuid`)

- `dist/` contiene los artefactos históricos hasta `v1.0.52`, los 4 de `v1.0.53` (coincidentes byte a byte con el asset oficial publicado, SHA-256 `00b5a6db...`, sin modificar) y los 4 nuevos de `v1.0.54` (build local reproducible `1846928` bytes, SHA-256 `5497fa4c20a9116e32999884aba61432d0cac3239936a4527628e83f604f8677`; pendiente de verificación contra asset oficial tras publicar tag/release).
- **Validaciones locales sin `sudo`** sobre el árbol final `1.0.54`: estática (`ast.parse` 6 `.py`, `bash -n` de `./*.sh` y del instalador `v1.0.54`, `yaml.safe_load` de plantilla bug y `dependabot`/4 workflows) OK; focalizados `51 tests OK (skipped=10)`; métodos sin instalador de `test_admin_https_bootstrap` (`test_password_mismatch_reprompts_until_matching_passwords` y `test_transient_https_unit_cleanup_on_startup_failure`) `2 tests OK`; contratos `2/2 OK` en `dist/` y `2/2 OK` con `MIURA_*`; subconjunto verde `131 tests OK (skipped=10)`; suites completas con clasificación `nosuid` arriba. En `tests/test_admin_actions_v1053.py` se actualizó un fixture `latest` a `1.0.55` al subir la versión actual a `1.0.54` (sin cambiar aserciones de seguridad).
- **No ejecutable en este host y resuelto en CI de GitHub**: `test_demo_install`/`systemd-analyze verify`, tests JS con `node` (10 omitidos) y pruebas privilegiadas/integración systemd/TLS/SSH con `sudo`; en `v1.0.53` se ejecutaron en `main` (`52424514724`) y workflows de release (`52426086129`, `52426502924`). Para `v1.0.54` deben ejecutarse antes de publicar el tag.
- `requirements.txt` (`psutil`) incluido y usado en `validate.yml`; `release.yml` no se dispara en `pull_request`; Dependabot agrupa `github-actions` en un PR mensual.
- La demo directa con `live.py` (Vía A) funciona en `nosuid`; la vía `--demo` del instalador no puede completarse aquí por `nosuid` (documentado en README).

### 5.4 Otras correcciones documentales resueltas

- Contradicción del README sobre `--purge-data` y `/etc/server-dashboard.conf` corregida según `miura-uninstall.py` (`remove_owned_config` solo borra si huella `sha256` y `uid`/`gid`/`mode` coinciden; si difiere, conserva).
- Límite 2 MiB vs 8 MiB aclarado en README/README.en (`update.py` admite 8 MiB; la política de release mantiene ≤ 2 MiB por compatibilidad con v1.0.34).
- Comandos CLI de flota corregidos al usuario correcto en `README.md` y `README.en.md` (sin `sudo` salvo subcomandos `root_only`), con puesta en marcha de la CLI y nota de independencia respecto a la lista de la web.

## 6. Pendientes reales restantes y limitaciones vigentes

### Pendientes de publicación de `v1.0.54` (solo propietario)

- Revisar los 3 commits locales sobre `95aab19`, abrir PR/merge en `main`, conseguir CI verde en `main` (incluida matriz x86_64/ARM64, CodeQL, tests privilegiados, `test_demo_install` y tests JS con `node`).
- Crear tag anotado `v1.0.54` sobre `main` y publicar release inmutable `v1.0.54` con los 4 assets; verificar que `dist/install-spanish-empire-panel-v1.0.54.sh` coincide byte a byte con el asset oficial y que `stable.json` pasa a servir `1.0.54` por el flujo oficial.
- Tras publicar, actualizar documentación/estado post-publicación como se hizo con `v1.0.53` y avisar a los usuarios de `v1.0.53` de que tras actualizar a `v1.0.54` hay que iniciar sesión una vez.

### Pendientes de adopción y configuración externos al código (solo propietario)

- Activar Private Vulnerability Reporting para que el enlace de `SECURITY.md` y `config.yml` esté disponible.
- Revisar ajustes de GitHub (`description`, `topics`, `homepage`, `Social preview`), labels `bug`/`enhancement` y, opcionalmente, Discussions.
- Revisar el análisis CodeQL por defecto duplicado («neutral») con el job del workflow (nota menor de configuración de GitHub, no código).
- Decisión consciente sobre referencias históricas ya públicas en `origin/main` en documentos antiguos/evidencias (detalladas en `docs/lanzamiento-2026-12-28.md`), sin copiar valores privados.

### Deuda de diseño (`v1.0.54` en adelante)

- **Issue #35**: decisión explícita sobre lotes de flota web y cambio de rol (ofrecer con helper/socket root fijo con `SO_PEERCRED` y opcodes constantes sobre unidades definidas en el instalador y `job.json` funcional, o retirar formalmente las vistas limpiando restos). Nunca sudoers para `sep-admin` ni quitar `NoNewPrivileges`/`RestrictSUIDSGID`. Aclarar la convivencia de las dos listas de destinos (web `sep-admin` vs CLI por usuario `fleet.py`).
- Mantener la política de `dist/` en futuras releases: `v1.0.54` local debe verificarse contra el asset oficial tras publicar; futuras releases igual.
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
- **Release inmutable `v1.0.53`**: sus assets publicados en GitHub Releases (incluido `RELEASE_NOTES.md` como asset) no se reemplazan ni se modifican; cualquier cambio posterior va en una nueva versión.
- **Dependencias externas**: `miura.srtgateway.ovh` (ayuda/novedades de la UI), GitHub Pages (`stable.json` verificado hoy sirviendo `1.0.53`) y `raw.githubusercontent.com/homarr-labs/dashboard-icons` (iconos de terceros en `index.html`).

## 7. Referencias a documentación existente

| Ruta | Contenido |
|---|---|
| `README.md` | Guía completa en español: presentación, seguridad, sesión HTTPS persistente, requisitos, instalación rápida, demo local (Vía A/B), actualización, desinstalación, Docker, estado de flota y acciones web, desarrollo y licencia. |
| `README.en.md` | Guía completa en inglés con la misma estructura y contenidos. |
| `CONTRIBUTING.md` | Flujo de PR, entorno, dos modos de tests (`MIURA_*` vs `dist/`), límites del entorno y reglas no negociables. |
| `SECURITY.md` | Modelo de seguridad, sesiones persistentes, alcance y reporte privado de vulnerabilidades (ES/EN). |
| `CODE_OF_CONDUCT.md` | Normas de convivencia del proyecto. |
| `ROADMAP.md` | Prioridades propuestas sin fechas ni compromisos, estado publicado de `v1.0.53`, candidata local `v1.0.54` y deuda del issue #35. |
| `requirements.txt` | Única dependencia Python externa (`psutil`). |
| `CHANGELOG.md`, `RELEASE_NOTES_v1.0.35.md` … `RELEASE_NOTES_v1.0.54.md`, `version.json` | Historial, notas de versión (actual `RELEASE_NOTES_v1.0.54.md`) y versión fuente de verdad (`1.0.54`, candidata local). |
| `TRADEMARKS.md` | Política de marca Miura (independiente de la GPL). |
| `AGENTS.md` | Guía operativa del repositorio para colaboradores y agentes de IA. |
| `docs/development/v1.0.54-session-persistence.md` | Causa raíz, diseño, seguridad, validación real y estado de publicación de la candidata `v1.0.54`. |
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
