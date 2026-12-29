# CONTEXTO.md — Miura Panel

Estado y contexto verificado del proyecto en el momento de redactar este documento. Distingue hechos comprobados de observaciones estáticas y verificaciones no realizadas.

## 1. Fecha y método de verificación

- **Verificado el 2026-12-29** mediante inspección local de git y del código, ejecución local de builds/tests y una petición HTTPS GET pública de solo lectura al feed `stable.json` (sin autenticación y sin modificar GitHub).
- **No** se hizo `git fetch`, `git push`, ni creación de tags/releases/PRs: el `origin/main` mencionado es la ref local cacheada. La consulta HTTPS pública al feed no modificó ningún estado remoto.
- El estado de ajustes de GitHub (descripción, topics, homepage, etc.) no se ha modificado en esta tarea; se mantiene lo confirmado previamente por el propietario.

## 2. Estado actual del repositorio y versiones/releases

- Rama `main` local. `origin/main` local: `23c9275b126cad7d75aea9020cab347e3ea8e9aa` (tras el merge del PR #38). La base previa de esta tarea se sincronizó en `23c9275` desde el antiguo `59359f9`, tras comprobar que los archivos ya estaban integrados vía PR #37.
- **Commits locales de preparación de `v1.0.53` sobre `23c9275`** (todos locales, **sin push** y **sin tag**; el propietario decide cuándo y cómo publicarlos):
  - `429d6c47447b77f49706d86f92c9149439baec79` — `fix(admin): remove sudo paths and disable unsupported web batches` (código/UI/tests/documento de diseño).
  - `938c35267da0d8bcd503cd7b5b913eed6de20678` — `ci: group github-actions updates in Dependabot`.
  - `514d189ca8224149b49efc1e976845efb8aef151` — `chore(release): prepare v1.0.53 artifacts, notes and regression expectations`.
  - Un commit local final de documentación de contexto (`docs: update roadmap, security and context for v1.0.53 candidate`, `5f7ac9e52c33aace19e2770e9e192f313ae0f69a`) que actualiza `ROADMAP.md`, `SECURITY.md`, `AGENTS.md`, `CONTEXTO.md` y `docs/development/v1.0.53-admin-web-actions.md`.
  - Un commit local de corrección posterior a CI del PR #41 (`fix(admin): load updater from installed sbin aliases without sudo`) sobre `5f7ac9e` que corrige la carga del módulo actualizador en `admin-web.py`, añade regresiones realistas en `tests/test_admin_actions_v1053.py`, regenera los 4 artefactos locales de `dist/` para `v1.0.53` y actualiza la documentación. No cambia la versión `1.0.53` ni publica nada.
- **Tag `v1.0.53`: no existe** (no se ha creado). Los tags locales existentes llegan hasta `v1.0.52`.
- Versión en repo: `version.json` = `1.0.53`; `index.html` (`v1.0.53`, `installedAtLoad='1.0.53'`); `CHANGELOG.md` con `## v1.0.53`; `RELEASE_NOTES_v1.0.53.md`; `README.md` y `README.en.md` actualizados a `v1.0.53`.
- **Artefactos `dist/` de `v1.0.53`** (build reproducible local desde las fuentes exactas de este árbol; pendiente de verificar contra el asset oficial tras publicar el tag):
  - `dist/install-spanish-empire-panel-v1.0.53.sh` — `1845805` bytes (< 2 MiB), SHA-256 `00b5a6dbdc4bf00b70fd4f7024c9f3ba792714b7fda92019cb8071691a91fa3a` (build local regenerado tras la corrección del PR #41; sustituye al build previo de la preparación local sin cambiar la versión `1.0.53`).
  - `dist/install-spanish-empire-panel-v1.0.53.sh.sha256`.
  - `dist/miura-panel-update-manifest.v1.0.53.example.json` (3 claves: `version` `1.0.53`, `installer` URL GitHub Releases `v1.0.53`, `sha256` `00b5a6dbdc4bf00b70fd4f7024c9f3ba792714b7fda92019cb8071691a91fa3a`) y su `.sha256`.
  - Doble build independiente en `/tmp` idéntico byte a byte entre sí y con el copiado en `dist/`; `verify_installer` OK en los tres; payload de 21 archivos byte a byte con las fuentes.
- **Estado del feed público verificado por red de solo lectura el 2026-12-29**: `https://juanramonvf.github.io/miura-panel/updates/stable.json` responde HTTP 200 y sirve todavía `version: "1.0.52"`, URL `https://github.com/juanramonvf/miura-panel/releases/download/v1.0.52/install-spanish-empire-panel-v1.0.52.sh` y SHA-256 `8c1c8c296df773f089df0b7e3184f638556a388aafd5b8bfb159db4d5afbc219`. El feed remoto no sirve `v1.0.53` hasta la publicación del tag y de la release por el mantenedor.
- Referencia histórica: la release pública `v1.0.52` está verificada byte a byte con el asset oficial (`1844051` bytes, mismo SHA `8c1c...`).
- Ramas/worktrees locales: existen ramas locales de trabajo antiguas y refs locales de snapshot ajenas a `main` (algunas con commits no integrados) y worktrees externos al clon marcados `prunable`; no se han tocado ni limpiado.
- Runtime/dependencias: Python 3 (CI 3.12), `psutil` en `requirements.txt` (única dependencia externa), Bash, frontend HTML/JS vanilla sin build; herramientas de sistema `systemd`, `openssl`, `python3-psutil`; `node` opcional para los tests JS de frontend (`tests/test_frontend_refresh.py` omite limpiamente 10 pruebas si falta); opcionales `docker`, `skopeo`, `certbot`, `smartctl`, `wg`, `tailscale`, `sshd`.

## 3. Qué incluye la preparación `v1.0.53` (base `v1.0.52`)

Cambios principales de `v1.0.53`:

- **`update-check` en proceso**: el botón `↻` de cabecera llama a `POST /api/admin/update-check`; el backend ejecuta `updater.check()` de `update.py` (comprobación HTTPS acotada del manifiesto público, sin `sudo` ni escritura en `/var/www`) y persiste el resultado con `private_json` en modo `0600` en `/var/lib/spanish-empire-panel-admin/panel-update-web.json` (`StateDirectory` de `sep-admin`). `GET /panel-update.json` sirve el estado efectivo combinando por `checked_at` con `/var/www/server-dashboard/panel-update.json` y garantiza un `checked_at` estrictamente creciente para el sondeo del frontend.
- **Carga robusta de `update.py` (corrección PR #41)**: `admin-web.py` localiza el actualizador con `_load_updater_module()` en candidatos fijos (junto a `__file__`, `/usr/local/sbin/miura-panel-update`, `/usr/local/sbin/spanish-empire-panel-update`, `WEB/update.py`), usando `SourceFileLoader` para alias sin extensión y confinando la ruta resuelta a `MIURA_ROOT_PREFIX` cuando está definido. No existe `sudo`, no se tocan permisos y se conservan `updater.CONFIG`/`updater.WEB`; los alias instalados son legibles por el grupo `server-dashboard-read` de la unidad real.
- **Lotes de flota y rol web bloqueados explícitamente**: `check`, `update-all` y `primary` responden HTTP 400 con mensaje que remite a la CLI real (`miura-panel-fleet check`/`update` como usuario normal; `sudo miura-panel-fleet primary`/`secondary`), sin invocar `sudo`, `systemctl`, sockets ni `status_of_unit`. En `admin.html` los botones correspondientes aparecen deshabilitados con explicación; `launch()` rechaza lotes y no quedan llamadas `api('primary')`.
- **Limpieza de `sudo`**: eliminado `sudo_exact` y el `except subprocess.CalledProcessError` inalcanzable de `admin-web.py`; `admin-fleet.py` sustituye `sudo -n systemctl` por `trigger_local_update()` contra el socket fijo `/run/server-dashboard-admin-update/trigger.sock` (`START\n` → `OK\n`). `update-local` mantiene el lock, la comprobación de la unidad real y el socket con `SO_PEERCRED`.
- **Aviso de error en cabecera**: `index.html` muestra `No se pudo comprobar la actualización: …` cuando el estado es `status === 'error'` en lugar de «está al día».
- **Diagnóstico del instalador**: el resumen final lee `DASHBOARD_HTTP_BIND_IP` con respaldo de solo lectura `DASHBOARD_BIND_IP` y el aviso de loopback nombra la clave correcta; no cambia la configuración escrita.
- **Dependabot**: agrupa las actualizaciones de `github-actions` en un único PR mensual.
- **Tests**: `tests/test_admin_actions_v1053.py` (acciones web bloqueadas, auth/CSRF/origen, `update-check` en proceso y estado servido a invitado/admin, error, `update-local`, socket de `admin-fleet.py`, estado estático de UI) y pruebas de validación de entradas de `fleet.py` (PR #38).

Base heredada de `v1.0.52` (sigue vigente):

- Gestión Docker opcional robusta con backups verificados obligatorios (`sqlite`, `postgres`, `mariadb`, `none` con `acknowledge=true`), manifiesto SHA-256, cobertura de montajes, timeouts/reintentos acotados, orden `depends_on`, healthchecks y recuperación manual obligatoria tras migración de datos fallida.
- Asistente de primer arranque con allowlist CIDR fail-closed; HTTPS opcional con certificado local/PEM/Let's Encrypt; sin tocar firewall.
- Endurecimiento de upgrades/rollback (v1.0.49–v1.0.52): preflight, validación de propiedad/enlaces, snapshot sellado con metadatos completos (owner/grupo/modo/timestamps/ACL/xattrs), estados de unidades systemd (presentes/ausentes/opcionales/plantillas), cleanup seguro de rollback y allowlist loopback explícita en upgrades.
- Fixture TLS de actualización desactivado por defecto y limitado a `127.0.0.1` con `DASHBOARD_TEST_UPDATE_FIXTURE_DIR=/var/lib/server-dashboard/test-update-fixture`.
- Actualización local web por socket Unix con `SO_PEERCRED` y opcode fijo (`admin-update-trigger.py`), sin sudo y conservando `NoNewPrivileges`.

## 4. Decisiones arquitectónicas y de producto vigentes

1. **HTTP solo lectura / admin solo HTTPS autenticada**: la interfaz HTTP (`live.py`, `www-data`) es de solo lectura; toda administración pasa por HTTPS (`admin-web.py`, `sep-admin`) con sesión, CSRF, same-origin y allowlist.
2. **Red fail-closed sin tocar firewall/DNS/router**: allowlist CIDR explícita; los upgrades no amplían rangos; listeners no-loopback sin allowlist abortan.
3. **Mínimo privilegio y acciones fijas**: `www-data`, `sep-admin` y `sep-fleet` con comando forzado; root solo en broker/updater/helpers con socket Unix, `SO_PEERCRED` y opcode fijo; sin sudo en `admin-web.py` ni `admin-fleet.py`, sin sudoers para `sep-admin` y sin `sudo_exact`.
4. **Instalador autocontenido reproducible + releases inmutables en GitHub y manifiestos Pages no descendentes**: límite de 2 MiB del instalador por compatibilidad con v1.0.34; `update.py` actual tiene `MAX_INSTALLER = 8 * 1024 * 1024` pero la política de release mantiene ≤ 2 MiB; manifiesto ≤ 64 KiB (`MAX_MANIFEST = 65536`).
5. **Upgrades/rollback transaccionales y silenciosos**: sin wizard ni credenciales; snapshot sellado con metadatos completos y swap atómico.
6. **Compatibilidad heredada explícita**: prefijos `sep`/`spanish-empire-panel`/`server-dashboard`, alias de CLI y unidades legacy; migración solo de perfiles conocidos y nunca borrado de recursos ajenos/compartidos.
7. **Docker opt-in con backup verificado obligatorio**: una operación a la vez, healthcheck y recuperación manual tras fallo de migración de datos.
8. **Desinstalación conservadora por manifiesto de propiedad y hashes**: `--purge-data` estricto; `/etc` se conserva salvo huella y metadatos exactos (`remove_owned_config`); no borra paquetes ni cuentas salvo las dedicadas registradas.
9. **Estado en JSON/conf planos y modo demo**: sin base de datos propia ni broker; el modo demo usa datos sintéticos embebidos de solo lectura.

## 5. Estado de los pendientes verificados anteriormente

### 5.1 Acciones web de `admin-web.py`, `sudo_exact` y unidades inexistentes — **CORREGIDO en código en la preparación local de `v1.0.53`; pendiente de publicar**

- **Causa histórica (contexto de `v1.0.52`)**: `admin-web.py` conservaba `sudo_exact` con `sudo -n systemctl start --no-block` sobre 5 unidades (`server-dashboard-admin-primary.service`, `server-dashboard-admin-secondary.service`, `server-dashboard-admin-fleet-check.service`, `server-dashboard-admin-fleet-update.service`, `server-dashboard-update-check.service`) que no existían en ningún instalador del historial. `sep-admin` no tiene sudoers y la unidad tiene `NoNewPrivileges=true`/`RestrictSUIDSGID=true`, por lo que los botones fallaban cerrados con HTTP 400; además el `except subprocess.CalledProcessError` no capturaba el `ValueError`. `admin-fleet.py` conservaba un `sudo -n systemctl` residual en el camino `update`. No hubo escalada de privilegios.
- **Corrección en `v1.0.53`**:
  - `update-check` funciona en proceso con `updater.check()` y estado servido por `GET /panel-update.json`; sin `sudo` ni `/var/www`, persistencia `0600` en `StateDirectory` de `sep-admin`.
  - `check`, `update-all` y `primary` se rechazan explícitamente con HTTP 400 y mensaje CLI, sin consultar unidades ni lanzar subprocesos/sockets; botones deshabilitados con nota en la UI.
  - `update-local` conserva el flujo por socket (`SO_PEERCRED` + `START\n`).
  - `admin-fleet.py` usa el mismo socket fijo en lugar de `sudo -n systemctl`; no quedan llamadas `sudo` en `admin-web.py` ni `admin-fleet.py`.
  - Tests: `tests/test_admin_actions_v1053.py` (16 tests, incluidos 6 de regresión de localización de `update.py` con disposición real del instalador) y `tests/test_update_fixture.py` (8 tests).
  - Corrección post-CI del PR #41 (también en `v1.0.53`): los 2 tests de `tests/test_admin_https_bootstrap.py` que fallaron en CI (`test_setup_verifies_live_tls_before_enable_then_real_password_login` y `test_upgrade_v1038_omv7_profile_then_first_https_activation`) cargaban `WEB/update.py`, ausente en la instalación real; `_load_updater_module()` usa los alias de `/usr/local/sbin` con `SourceFileLoader` y confinamiento de prefijo. Evidencia pre-fix (`FileNotFoundError` en `var/www/server-dashboard/update.py` con `5f7ac9e`) y post-fix OK en `docs/development/v1.0.53-admin-web-actions.md`.
- **Pendiente del propietario**: llevar estos commits locales a `origin/main` vía PR/merge, obtener CI en verde, crear tag `v1.0.53`, publicar release y actualizar el feed Pages; verificar entonces el SHA oficial del asset frente al SHA local `00b5a6d...`.
- **Deuda restante (issue #35)**: decidir si se ofrece o se retira formalmente la ejecución web de lotes sobre la lista de flota web (`sep-admin`) y el cambio de rol. Si se ofrece, debe hacerse con helper/socket root fijo con `SO_PEERCRED` y opcodes constantes sobre unidades definidas en el instalador y con `job.json` funcional, nunca con sudoers para `sep-admin` ni quitando `NoNewPrivileges`/`RestrictSUIDSGID`. Incluye aclarar la convivencia de las dos listas de destinos: la web (`admin-fleet.py`, estado de `sep-admin`) y la CLI por usuario (`fleet.py`, en el home del usuario).
- Alternativas por consola documentadas en `README.md` y `README.en.md` con el usuario correcto (verificado en `fleet.py`):
  - CLI `miura-panel-fleet` por usuario **sin `sudo`** para `init`/`add`/`remove`/`list`/`check`/`update` (`ensure_user_mode()`/`require_initialized()` abortan con uid 0; clave en `~/.ssh/sep_fleet_ed25519` y destinos en `~/.config/spanish-empire-panel/fleet.json` del usuario).
  - `sudo` solo para `allow`/`revoke`/`primary`/`secondary`/`docker-*` (llaman a `root_only()`).
  - La lista y la clave de la CLI son **independientes** de los destinos y la clave de la interfaz web (`admin-fleet.py` usa el estado de `sep-admin`: `TARGETS = STATE / 'targets.json'` y `KEY = STATE / 'id_ed25519'` en `/var/lib/spanish-empire-panel-admin`).
- Sigue vigente la prohibición: **nunca** añadir sudoers a `sep-admin` ni quitar `NoNewPrivileges`/`RestrictSUIDSGID`.

### 5.2 `dist/` y estado de tests en este host (`nosuid`) — **RESUELTO para la preparación local**

- `dist/` contiene los artefactos de `v1.0.53` construidos localmente desde las fuentes exactas tras la corrección del PR #41 y los históricos hasta `v1.0.52` sin modificar. El build es reproducible (dos builds temporales + `dist/` idénticos byte a byte, `1845805` bytes, SHA-256 `00b5a6dbdc4bf00b70fd4f7024c9f3ba792714b7fda92019cb8071691a91fa3a`) y `verify_installer` valida allowlist de 21 archivos, versión embebida, payload frente a fuentes y límite < 2 MiB. La versión `1.0.53` no cambia y no se publica nada: solo se actualizó el build local de preparación pendiente de tag.
- **Validaciones locales sin `sudo`** sobre el árbol final:
  - Tests focalizados: `tests.test_admin_actions_v1053` `Ran 16 tests` OK; módulos `test_update_fixture`, `test_frontend_refresh`, `test_v1050_regressions`, `test_service_entrypoints`, `test_fleet_input_validation`: `Ran 35 tests` `OK (skipped=10)`.
  - Los 2 tests de `tests.test_admin_https_bootstrap.py` que fallaron en GitHub CI (PR #41): en este host fallan antes de arrancar el servicio por `chmod ... preferences: Operación no permitida` (`nosuid`), sin ningún `FileNotFoundError` de `update.py`.
  - Contratos de artefactos `test_sha256_and_legacy_manifest_contract` y `test_payload_archive_is_complete_safe_and_matches_sources`: 2/2 OK en modo `dist/` y 2/2 OK con `MIURA_*` apuntando a build temporal.
  - Subconjunto verde reproducible de no-instalador + tests nuevos: `Ran 123 tests` `OK (skipped=10)`, exit 0 (comando completo en `docs/development/v1.0.53-admin-web-actions.md`).
  - Suite completa oficial (`scripts/ci/run_unittest.py --run --start-directory tests`): `258 tests` en ambos modos. Modo `MIURA_*` (build temporal): `79 failures, 4 errors, 22 skipped` (83 bloques); modo `dist/`: `81 failures, 4 errors, 22 skipped` (85 bloques). **Todos** los fallos/errores (100 %) se clasificaron como `EPERM` de `chmod 2770`/setgid en `nosuid` (`Operación no permitida` / `PermissionError: [Errno 1] Operation not permitted`), incluidos los 2 errores de `install-spanish-empire-panel-v1.0.39.sh --demo` verificados aparte con `chmod ... preferences: Operación no permitida`. **0 fallos de otra causa.** En modo `MIURA_*` los 2 subtests de `test_unknown_unit_and_external_uninstall_link_fail_before_backup_or_payload_change` pasan con el instalador `v1.0.53`; en modo `dist` usan el histórico `v1.0.43` y fallan por el mismo `chmod 2770`.
  - Pendiente en CI de GitHub (no ejecutable aquí): `test_demo_install` de `package_release.py` con `chmod 2770`/`systemd-analyze verify`, tests JS con `node` (10 omitidos), y pruebas privilegiadas/integración systemd/TLS/SSH con `sudo`.
- `requirements.txt` (`psutil`) está incluido y usado en `validate.yml`; `release.yml` no se dispara en `pull_request`; Dependabot agrupa `github-actions` en un PR mensual.
- `dist/install-spanish-empire-panel-v1.0.52.sh` sigue siendo byte a byte el artefacto oficial; los 4 archivos de `v1.0.53` son build local reproducible y su SHA deberá contrastarse con el asset oficial tras publicar el tag.
- La demo directa con `live.py` (Vía A) funciona en `nosuid`; la vía `--demo` del instalador no puede completarse aquí por `nosuid` (documentado en README).

### 5.3 Otras correcciones documentales resueltas

- Contradicción del README sobre `--purge-data` y `/etc/server-dashboard.conf` corregida según `miura-uninstall.py` (`remove_owned_config` solo borra si huella `sha256` y `uid`/`gid`/`mode` coinciden; si difiere, conserva).
- Límite 2 MiB vs 8 MiB aclarado en README/README.en (`update.py` admite 8 MiB; la política de release mantiene ≤ 2 MiB por compatibilidad con v1.0.34).
- Comandos CLI de flota corregidos al usuario correcto en `README.md` y `README.en.md` (sin `sudo` salvo subcomandos `root_only`), con puesta en marcha de la CLI y nota de independencia respecto a la lista de la web.

## 6. Pendientes reales restantes y limitaciones vigentes

### Pendientes de publicación/adopción externos al código (solo propietario)

- Push/PR de los commits locales a `origin/main` y comprobación de `Miura CI` en GitHub Actions (x86_64 y ARM64), incluyendo `package_release.py` completo, tests JS con `node` y pruebas privilegiadas/integración.
- Crear el tag anotado `v1.0.53` solo tras CI verde en `main`; publicar la release inmutable con el instalador y su `.sha256`; verificar que el asset oficial coincide con el SHA local `00b5a6d...` y que el feed Pages `stable.json` sirve `v1.0.53` tras `release.yml`/`pages-after-release.yml`.
- Coordinar con los PRs abiertos #39 y #40, que también tocan `CHANGELOG.md`/`README.md`, para rebasarlos ordenadamente al fusionar.
- Activar Private Vulnerability Reporting para que el enlace de `SECURITY.md` y `config.yml` esté disponible.
- Revisar ajustes de GitHub (`description`, `topics`, `homepage`, `Social preview`), labels `bug`/`enhancement` y, opcionalmente, Discussions.
- Revisar el análisis CodeQL por defecto duplicado («neutral») con el job del workflow (nota menor de configuración de GitHub, no código).
- Decisión consciente sobre referencias históricas ya públicas en `origin/main` en documentos antiguos/evidencias (detalladas en `docs/lanzamiento-2026-12-28.md`), sin copiar valores privados.

### Deuda de diseño (`v1.0.53` en adelante)

- **Issue #35**: decisión explícita sobre lotes de flota web y cambio de rol (ofrecer con helper/socket root fijo con `SO_PEERCRED` y opcodes constantes sobre unidades definidas en el instalador y `job.json` funcional, o retirar formalmente las vistas limpiando restos). Nunca sudoers para `sep-admin` ni quitar `NoNewPrivileges`/`RestrictSUIDSGID`. Aclarar la convivencia de las dos listas de destinos (web `sep-admin` vs CLI por usuario `fleet.py`).
- Mantener la política de `dist/` en futuras releases y verificar los SHA contra los assets oficiales tras cada publicación.

### Limitaciones documentadas vigentes

- **Docker** (`docs/development/v1.0.52-docker-robustness.md`): `ReadWritePaths` por defecto cubre `/srv` y `/opt` (otras raíces Compose requieren drop-in systemd); solo existen las 4 estrategias de backup (`sqlite`, `postgres`, `mariadb`, `none`); las migraciones de datos fallidas tras recrear requieren recuperación manual; la matriz ARM64/Debian 12 depende de runners/entornos disponibles.
- **v1.0.34**: no hay instalador original auténtico para probar byte a byte (sí fixtures/snapshots desde v1.0.35). El límite de 2 MiB del instalador sigue vigente.
- **Sudoers personalizados de flota** que solo permiten `--check` no se amplían solos: requieren revisión y `sudo miura-panel-fleet allow '<clave>'`.
- **Allowlist fail-closed** en instalaciones antiguas con listener no-loopback y sin `DASHBOARD_ALLOWED_NETWORKS`: el operador debe definir CIDR explícitos; nunca se infieren ni amplían rangos automáticamente.
- **`nosuid` en LXC/contenedores**: el instalador `--normal`/`--demo` aborta en `chmod 2770` (`install-spanish-empire-panel.sh:1327`, `EPERM`); la demo directa con `live.py` (Vía A del README) sí funciona. No debe «solucionarse» con `sudo` ni forzando permisos del host.
- **`CHANGELOG.md`** cubre desde `v1.0.48`; se añadió una nota enlazando `RELEASE_NOTES_v1.0.35.md` … `v1.0.47.md`.
- **Documentos históricos** de `docs/development/` o `RELEASE_NOTES` pueden reflejar estados superados: no tomarlos como estado vigente ni reescribirlos para falsear historia.
- **Sin linters/formateadores** configurados; Dependabot solo cubre `github-actions` agrupado (no `pip`, porque `psutil` va sin versión fijada).
- **Dependencias externas**: `miura.srtgateway.ovh` (ayuda/novedades de la UI), GitHub Pages (`stable.json` verificado hoy sirviendo `1.0.52`; pasará a `1.0.53` tras publicación) y `raw.githubusercontent.com/homarr-labs/dashboard-icons` (iconos de terceros en `index.html`).

## 7. Referencias a documentación existente

| Ruta | Contenido |
|---|---|
| `README.md` | Guía completa en español: presentación, seguridad, requisitos, instalación rápida, demo local (Vía A/B), actualización, desinstalación, Docker, estado de flota y acciones web, desarrollo y licencia. |
| `README.en.md` | Guía completa en inglés con la misma estructura y contenidos. |
| `CONTRIBUTING.md` | Flujo de PR, entorno, dos modos de tests (`MIURA_*` vs `dist/`), límites del entorno y reglas no negociables. |
| `SECURITY.md` | Modelo de seguridad, alcance y reporte privado de vulnerabilidades (ES/EN). |
| `CODE_OF_CONDUCT.md` | Normas de convivencia del proyecto. |
| `ROADMAP.md` | Prioridades propuestas sin fechas ni compromisos, incluida la corrección implementada y la deuda del issue #35. |
| `requirements.txt` | Única dependencia Python externa (`psutil`). |
| `CHANGELOG.md`, `RELEASE_NOTES_v1.0.35.md` … `RELEASE_NOTES_v1.0.53.md`, `version.json` | Historial, notas de versión (actual `RELEASE_NOTES_v1.0.53.md`) y versión fuente de verdad (`1.0.53`). |
| `TRADEMARKS.md` | Política de marca Miura (independiente de la GPL). |
| `AGENTS.md` | Guía operativa del repositorio para colaboradores y agentes de IA. |
| `docs/development/v1.0.53-admin-web-actions.md` | Causa raíz, diseño, seguridad, deuda y validación real de la preparación `v1.0.53`. |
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
