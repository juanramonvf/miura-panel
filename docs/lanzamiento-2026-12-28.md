# Auditoría y preparación de lanzamiento público — 2026-12-28

> **Actualización de estado (2026-12-28, posterior al PR #24):** parte de los pasos manuales listados abajo como pendientes ya se han ejecutado tras la auditoría. Consulta la sección 7 (al final) para conocer el estado vigente de publicación, issues, Discussions, Social Preview y la captura del README.

## 1. Checkpoint persistente y estado inicial

- **Fecha:** 2026-12-28.
- **Alcance:** solo local. Sin `git push`, sin publicación de releases ni cambios en los ajustes de GitHub. Las operaciones con efectos laterales se limitan a `/tmp/miura-launch-*`, al árbol de trabajo y a commits locales.
- **Rama:** `main`.
- **Commit base (`HEAD`):** `7a90179ee871828d698aef474a4807c978771027` (`docs: add AGENTS.md and CONTEXTO.md project guidance`).
- **`origin/main` local:** `e4f46c771aeb4f8414d96d2c391cac1ed330d125` (tag anotado `v1.0.52`).
- **Árbol inicial:** limpio (`git status --porcelain` vacío).
- **Entorno:** Python 3.13.5, usuario no-root (uid 994), `psutil` 7.0.0, `PyYAML` instalado, `systemd-analyze` 257, `systemctl` presente; sin `node` ni `shellcheck`.
- **Identidad de commits locales:** ya configurada en el repositorio para los commits locales de esta preparación.
- **Nota de reconciliación:** Antes de repetir una fase tras una interrupción, comprobar `git status` y `git log --oneline origin/main..HEAD`: las fases commiteadas no se repiten; solo se limpian directorios temporales `/tmp/miura-launch-*` propios si quedaron a medias.

## 2. Plan de fases y checkpoints

- [x] **Fase 1:** checkpoint persistente, build reproducible de `v1.0.52` en `dist/` y demo verificada sin root en prefijo temporal.
  - [x] Checkpoint inicial de `docs/lanzamiento-2026-12-28.md` (previo a los efectos laterales).
  - [x] Verificación de fuentes empaquetables, comprobaciones HTTP públicas, build reproducible, artefactos en `dist/` y prueba demo en ejecución.
- [x] **Fase 2:** `requirements`, CI y Dependabot; omisión limpia de tests que requieren `node`; ejecución de la suite de tests.
- [x] **Fase 3:** README ES/EN, `CONTRIBUTING`, `SECURITY`, `CODE_OF_CONDUCT`, `ROADMAP`, plantillas de issues/PR y marca.
- [x] **Fase 4:** saneado de `AGENTS.md`/`CONTEXTO.md`, auditoría priorizada, materiales de lanzamiento/difusión y verificación final.

## 3. Resultados de ejecución de Fase 1

### 3.1 Checkpoint, árbol y fuentes

- Commit base: `7a90179ee871828d698aef474a4807c978771027`; commit de checkpoint persistente: `a7e1bbefc63fe1df180c2c578f23024d2a231ad7`.
- `git diff --stat v1.0.52 --` sobre las 21 fuentes empaquetables, `install-spanish-empire-panel.sh`, `build-installer.sh` y `version.json`: vacío.
- `git cat-file -e b262303b7c891a667eb6ade550d623ab94558ea1^{commit}`: existe (referencia usada por los tests para `v1.0.34`).
- Árbol inicial y final de la fase limpios salvo los artefactos y este documento.

### 3.2 Limitación ambiental `nosuid` y alcance de la validación

- `findmnt -no TARGET,FSTYPE,OPTIONS --target /tmp`: `tmpfs rw,nosuid,nodev,...`.
- `findmnt -no TARGET,FSTYPE,OPTIONS --target .`: `ext4 rw,nosuid,relatime,errors=remount-ro`.
- Prueba mínima reproducible en un directorio temporal nuevo con `mktemp -d /tmp/miura-chmod-check.XXXXXX`: `chmod 2770` devuelve exit 1 con `chmod: cambiando los permisos de '...': Operación no permitida` (EPERM); el directorio vacío se borró con `rmdir`.
- Causa: el instalador aplica `chmod 2770 "$PREFS_DIR"` (`install-spanish-empire-panel.sh:1327`) y todos los sistemas de archivos escribibles del host están montados con `nosuid`, por lo que el bit setgid no puede fijarse sin privilegios. No es un fallo del producto ni del instalador; no se usó `sudo` ni se modificó código, tests ni scripts para ocultarlo. La fase `test_demo_install` de `scripts/release/package_release.py` no pudo completarse en este host por ese motivo. En CI (`.github/workflows/validate.yml`) `package_release.py` se ejecuta en runners de GitHub sin `nosuid` y sí ejecuta `test_demo_install` y `systemd-analyze verify`.
- Nota para documentación de usuario: en sistemas de archivos montados con `nosuid` (p. ej. ciertos LXC/contenedores), el instalador con `MIURA_ROOT_PREFIX` aborta en `chmod 2770`; para la instalación real o para probar `--demo` del instalador se requiere un sistema de archivos que permita setgid (o una VM/instalación estándar). Para ver la interfaz demo sin instalar basta arrancar `live.py` directamente en modo demo, como se verifica en 3.4.

### 3.3 Build reproducible, verificación del payload y manifiesto

- Dos directores nuevos y vacíos (`/tmp/miura-launch-...-pkg1`, `/tmp/miura-launch-...-pkg2`) y dos ejecuciones con `PYTHONDONTWRITEBYTECODE=1`:
  - `MIURA_OUTPUT_DIR="$PKG1" bash build-installer.sh` → exit 0; genera `install-spanish-empire-panel-v1.0.52.sh` y `.sha256`.
  - `MIURA_OUTPUT_DIR="$PKG2" bash build-installer.sh` → exit 0; mismos archivos.
- `sha256sum -c` en ambos directorios: `La suma coincide` (exit 0). `bash -n` en ambos: exit 0.
- SHA-256 idéntico entre ambos builds y con el sidecar oficial descargado de GitHub Releases: `8c1c8c296df773f089df0b7e3184f638556a388aafd5b8bfb159db4d5afbc219` (`install-spanish-empire-panel-v1.0.52.sh`). Formato del `.sha256` oficial verificado: `<64 hex>  <nombre>`.
- Tamaño del instalador: `1844051` bytes en ambos builds (≤ 2 MiB).
- `verify_installer` de `scripts/release/package_release.py` importado con `importlib.util.spec_from_file_location`, con `PYTHONDONTWRITEBYTECODE=1`, sobre ambos instaladores: exit 0 y digest idéntico; valida sidecar, `bash -n`, payload base64/tar con allowlist exacta de 21 archivos byte a byte contra las fuentes y versión embebida, sin invocar `test_demo_install`.
- Manifiesto generado con el JSON exacto de `package_release.py:214-220` (`version`, `installer`, `sha256`, `indent=2`, salto final): es idéntico (`==` de diccionarios) al `stable.json` público de Pages (`https://juanramonvf.github.io/miura-panel/updates/stable.json`), versión `1.0.52`, con el mismo `sha256` e `installer`.
- Artefactos copiados a `dist/` sin tocar otros archivos existentes:
  - `dist/install-spanish-empire-panel-v1.0.52.sh` (`1844051` bytes).
  - `dist/install-spanish-empire-panel-v1.0.52.sh.sha256` (sidecar con nombre base).
  - `dist/miura-panel-update-manifest.v1.0.52.example.json`.
  - `dist/miura-panel-update-manifest.v1.0.52.example.json.sha256`.
- Verificado en `dist/`: `sha256sum -c` de ambos sidecars OK, `bash -n` OK, `json.load` con claves exactas `{"version", "installer", "sha256"}`, `version == "1.0.52"` y `sha256` coincidente con el instalador en `dist/`.

### 3.4 Comprobaciones HTTP públicas

- `https://miura.srtgateway.ovh/help/`: HTTP 200, `text/html; charset=utf-8`.
- `https://miura.srtgateway.ovh/news/`: HTTP 200, `text/html; charset=utf-8`.
- `https://juanramonvf.github.io/miura-panel/`: HTTP 200, `text/html; charset=utf-8`. No es una landing comercial: su `<title>` es `Miura Panel update feeds`, el `<h1>` es `Miura Panel update feeds` y el contenido enlaza el manifiesto estable (`updates/stable.json`).
- Sin redirecciones fuera de HTTPS; URLs efectivas iguales a las solicitadas; sin credenciales ni cookies.

### 3.5 Prueba demo real con `live.py` directo (sin instalador)

Se preparó un prefijo temporal propio con `etc/server-dashboard.conf` (`DASHBOARD_MODE=demo`, `DASHBOARD_HTTP_BIND_IP=127.0.0.1`, `DASHBOARD_ALLOWED_NETWORKS=127.0.0.0/8`, puerto elegido) y los estáticos `index.html` y `assets/sep-logo.png`; se lanzó `python3 live.py` desde la raíz del repositorio con `MIURA_ROOT_PREFIX` y `PYTHONDONTWRITEBYTECODE=1`. Se probó con puerto efímero libre `57173` y, como `127.0.0.1:8766` estaba libre, también con `DASHBOARD_PORT=8766` (valor por defecto). Para cambiar el puerto del README basta editar `DASHBOARD_PORT` en `etc/server-dashboard.conf` (o usar el valor de ejemplo con el puerto disponible).

Resultados idénticos en ambas ejecuciones (servidor listo en ~0,2 s):

| Petición | Resultado |
|---|---|
| `GET /` | 200; HTML de 128 396 bytes; contiene `MODO DEMOSTRACIÓN` |
| `GET /assets/sep-logo.png` | 200; 1 138 354 bytes |
| `GET /api/mode` | 200; `{"mode": "demo"}` |
| `GET /data.json` | 200; `hostname == "miura-demo"` |
| `GET /docker-updates.json` | 200; JSON con 10 claves, `count == 3` |
| `GET /history.json` | 200; lista JSON de 25 elementos |
| `GET /api/live` | 200; JSON con 19 claves (`cpu: 24.0`, `ram: 46.0`, `timestamp`, `disks`, etc.) |
| `GET /admin.html` | 404 |
| `GET /live.py` | 404 |
| `POST /api/preferences` con `{}` y cabeceras `Content-Type: application/json`, `X-Dashboard-Action: 1` | 403; `{"ok": false, "error": "El modo demo es de solo lectura"}` |

- Parada limpia con SIGTERM al PID exacto (código de salida `-15`), puerto cerrado tras la parada (`ConnectionRefusedError`), `ps -eo pid,args` sin procesos con la ruta del prefijo temporal, prefijo temporal borrado y directorios de demo eliminados.
- `systemctl is-active server-dashboard-web.service` antes y después: `active` (exit 0) en ambos casos; el servicio preexistente del host no se modificó ni se inició/detuvo desde esta prueba. No quedaron procesos `live.py` asociados a la prueba.

### 3.6 Estado de artefactos y cierre de fase

- Commit de la fase: `ee3302de1c2bd72715ae761fdf3879a06a23b3bf` — `chore(dist): add verified v1.0.52 installer and manifest example`.
- Sin `git push`, sin creación de tags/releases y sin cambios en ajustes de GitHub.

## 4. Resultados de fases siguientes

### Fase 2 — requirements, CI/Dependabot y ejecución de tests

- **Commits de la fase:**
  - `9fd3bb06d281c6590aa9474b15d724fe4ad05882` — `ci: streamline PR validation and declare runtime requirement`.
  - `29eb47affb618ffa915f43c10dd982bc6a389a8b` — `test: skip node-based checks when node is unavailable and record test results` (modifica solo `tests/test_frontend_refresh.py` y este documento).
- **Cambios de CI/dependencias (commit `9fd3bb0`):**
  - Nuevo `requirements.txt` con la única dependencia runtime `psutil`; `.github/workflows/validate.yml` instala con `python -m pip install --disable-pip-version-check -r requirements.txt` (resto del archivo intacto).
  - `.github/workflows/ci.yml` limitado a `push` a `main`, `pull_request` a `main` y `workflow_dispatch`, sin ramas internas ni candidates hardcodeadas.
  - `.github/workflows/release.yml` sin trigger `pull_request`; se conservan `push` de tags `v*`, `workflow_dispatch` y todos los jobs/permisos/scripts (`publish_pages_only`, `path: workflow-source`, `python3 workflow-source/scripts/release/release_draft.py verify`).
  - Nuevo `.github/dependabot.yml` con actualizaciones mensuales de `github-actions` (`open-pull-requests-limit: 5`, sin auto-merge).
  - Validación YAML con `yaml.safe_load` en `ci.yml`, `pages-after-release.yml`, `release.yml`, `validate.yml` y `dependabot.yml`: exit 0. Triggers de `ci.yml` exactos (`push`/`pull_request` a `main` y `workflow_dispatch: None`); `release.yml` sin `pull_request` y con `push` y `workflow_dispatch`. `git diff --check`: exit 0.
- **Omisión limpia sin `node` (commit `29eb47a`):**
  - `tests/test_frontend_refresh.py` añade `require_node()` (comprueba `shutil.which("node")` y lanza `unittest.SkipTest("node no está instalado; se omiten pruebas de JavaScript que requieren node")`) en `run_reload_check` y al inicio de los 9 métodos que invocan `node` directamente; los 3 tests estáticos de HTML/extracción que no usan `node` siguen ejecutándose.
  - `ast.parse`: exit 0. `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v tests.test_frontend_refresh`: `Ran 13 tests in 0.003s`, `OK (skipped=10)`, exit 0 (3 `ok`, 10 `skipped` por falta de `node`, 0 fallos/errores).
- **Tests focalizados de artefactos `dist/` (sin variables `MIURA_*`):**
  - `tests.test_release_artifacts.ReleaseArtifactTests.test_sha256_and_legacy_manifest_contract` y `...test_payload_archive_is_complete_safe_and_matches_sources`: `Ran 2 tests in 0.070s`, `OK`, exit 0. Verifican SHA-256 contra el release oficial `v1.0.52`, manifiesto de 3 claves, contrato del actualizador `v1.0.34` real, tamaño <2 MiB y payload de 21 archivos byte a byte contra las fuentes.
- **Tests focalizados de workflows/release:**
  - `tests.test_release_draft` + `tests.test_release_workflow_run`: `Ran 14 tests in 0.003s`, `OK`, exit 0.
  - `tests.test_package_release` (ejecutado junto a los anteriores): `Ran 18 tests`, 1 fallo, exit 1. Único fallo: `test_candidate_version_is_built_and_validated_without_changing_stable_manifest`; `package_release.py --candidate` invoca `test_demo_install` y el instalador candidato aborta en `chmod 2770 .../preferences` con `Operación no permitida` (EPERM por `nosuid`, misma categoría a). Sus otros 3 tests de precondiciones pasan.
- **Suite completa sin variables `MIURA_*`** (`PYTHONDONTWRITEBYTECODE=1 python3 scripts/ci/run_unittest.py --run --start-directory tests --report-file /tmp/miura-fase2-unittest-report.txt`, timeout 1200 s):
  - Resultado real: `Candidate unittest suite failed: 85 failing test(s); see sanitized traceback below.` y reporte `236 tests, 81 failures, 4 errors, 22 skipped.`; exit 1. El runner oficial devuelve 1 ante cualquier fallo/error (y escribe el reporte saneado). El reporte temporal se borró tras analizarlo.
  - Clasificación disjunta de las 85 entradas (81 `FAIL` + 4 `ERROR`):
    - **a) `chmod 2770` / setgid en `nosuid` o `chmod(0o2770)` EPERM: 85.** 83 entradas muestran literalmente `chmod: cambiando los permisos de '.../preferences': Operación no permitida` o `PermissionError: [Errno 1] Operation not permitted` en `prefs.chmod(0o2770)` (setUp de `test_upgrade_state_safety`). Las 2 restantes (`test_demo_mode_survives_published_v1039_upgrade_and_manual_rollback` y `test_failed_published_v1039_upgrade_rolls_back_demo_config_and_web_tree`) capturan la salida del instalador `v1.0.39 --demo`; reproducido aparte con prefijo temporal: exit 1 y `chmod: cambiando los permisos de '.../preferences': Operación no permitida` (`dist/install-spanish-empire-panel-v1.0.39.sh:802`, `chmod 2770 "$PREFS_DIR"`), misma causa `nosuid`/EPERM.
    - **b) Falta de privilegios root / systemd real no auto-omitida: 0.**
    - **c) Otras causas ambientales (node, sshd, git, sticky/suid): 0** (los 22 `skipped` incluyen los 10 de `test_frontend_refresh` por falta de `node` y omisiones explícitas de tests que requieren root/systemd; ninguno es fallo).
    - **d) Fallos ajenos a entorno: 0.** No hay indicios de regresión causada por los cambios de esta fase; no se modificó código de producto.
  - Limitación ambiental confirmada: usuario no-root uid 994 y `/tmp`/`/srv` montados con `nosuid` (EPERM al fijar bit setgid); `node` ausente. En CI de GitHub (`ubuntu-24.04`/`ubuntu-24.04-arm` sin `nosuid`, con `sudo`, `node` disponible para `test_frontend_refresh` y pasos privilegiados) estos tests se ejecutan; aquí no se pudo validar la suite completa en verde, solo el subconjunto siguiente.
- **Subconjunto reproducible 100% en verde en este host (exit 0):**

  ```sh
  PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v \
    tests.test_admin_setup_root_prefix_guard \
    tests.test_legacy_feed_defaults \
    tests.test_miura_uninstall \
    tests.test_network_access \
    tests.test_release_draft \
    tests.test_release_preflight \
    tests.test_release_workflow_run \
    tests.test_service_entrypoints \
    tests.test_update_fixture \
    tests.test_v1050_regressions \
    tests.test_verify_published_release \
    tests.test_web_service_permissions \
    tests.test_release_artifacts.ReleaseArtifactTests.test_sha256_and_legacy_manifest_contract \
    tests.test_release_artifacts.ReleaseArtifactTests.test_payload_archive_is_complete_safe_and_matches_sources \
    tests.test_package_release.PackageReleasePreconditionTests.test_candidate_must_be_newer_than_stable_and_output_outside_checkout \
    tests.test_package_release.PackageReleasePreconditionTests.test_nonempty_output_directory_is_rejected_without_changes \
    tests.test_package_release.PackageReleasePreconditionTests.test_version_mismatch_fails_before_creating_output_directory
  ```

  Resultado: `Ran 96 tests in 0.291s`, `OK (skipped=8)`, exit 0. Los 8 `skipped` son tests de `test_web_service_permissions` que se auto-omiten por requerir UID 0/`setpriv`; el resto pasa. No se modificaron fuentes empaquetables ni módulos de producto.

### Fase 3 — Guías de comunidad, plantillas y README (commits `95c89c8`, `4faa0ce`, `7c639ea`)

- **Commits completos y archivos:**
  - `95c89c80a5d8702a9b654ac97f6d2bd1a05c39a9` — `docs: add community, security, conduct and roadmap guides`: crea `CODE_OF_CONDUCT.md`, `CONTRIBUTING.md`, `ROADMAP.md`, `SECURITY.md` y `TRADEMARKS.md` (5 archivos, 221 inserciones).
  - `4faa0ceb2947a93c79744dd628f9ccce8208f58a` — `chore(github): add issue and pull request templates`: crea `.github/ISSUE_TEMPLATE/bug_report.yml`, `.github/ISSUE_TEMPLATE/config.yml`, `.github/ISSUE_TEMPLATE/feature_request.yml` y `.github/pull_request_template.md` (4 archivos, 143 inserciones).
  - `7c639eae06fbb17cdb597ab78eff09c3625e49a6` — `docs: restructure README with verified quickstart and add English guide`: reescribe `README.md` y crea `README.en.md` (373 inserciones, 32 eliminaciones).
- **Validaciones ejecutadas en Fase 3:**
  - `yaml.safe_load` OK en los formularios de `.github/ISSUE_TEMPLATE/` y en `.github/dependabot.yml`.
  - Enlaces relativos de todos los Markdown nuevos/modificados: todos existen en disco.
  - Bloques `sh` de `README.md` (5) y `README.en.md` (5) extraídos y comprobados con `bash -n` por stdin sin ejecutarlos: OK en los 10.
  - Escaneo de privacidad/secretos sobre los archivos nuevos/modificados: sin datos privados ni tokens.
  - `git diff --check`: exit 0.

### Fase 4 — Saneado, corrección CLI verificada y cierre de materiales

- **Commit 1 (corrección CLI en README):** `4760b257347fc79b1f2a72a2fb5bc807de558e0d` — `docs: correct fleet CLI commands and per-user scope in README`. Modifica solo `README.md` y `README.en.md`.
- **Commit final de cierre:** `docs: finalize launch audit, context guides and discovery materials` (commit final de cierre sobre los anteriores; hash en `git log -1`). Modifica `AGENTS.md`, `CONTEXTO.md`, `CHANGELOG.md` y este documento `docs/lanzamiento-2026-12-28.md`.
- **Corrección de los comandos CLI de flota:** el primer borrador de README (Fase 3) listaba `sudo miura-panel-fleet list/add/remove/check/update`. Tras verificar `fleet.py` línea a línea se comprobó que era incorrecto: `ensure_user_mode()` (`fleet.py:253-255`) aborta con `die('Ejecuta esta operación con tu usuario normal, sin sudo.')` si `geteuid() == 0`; `require_initialized()` (`:324`), `init()` (`:330`), `remove()` (`:547`) y `list_targets()` (`:558`) lo invocan, y `add()`/`execute()` (`check` y `update`) pasan por `require_initialized()` (`:518`, `:590`). Además, la clave (`~/.ssh/sep_fleet_ed25519`) y la lista de destinos (`~/.config/spanish-empire-panel/fleet.json`) viven en el home del usuario que ejecuta la CLI (`fleet.py:44-45`), no en el estado de `sep-admin`. Solo `allow`, `revoke`, `primary`, `secondary` y `docker-*` llaman a `root_only()` (`fleet.py:53-55`) y requieren `sudo`. También se aclaró que `admin-fleet.py` (UI web) usa su propio estado (`TARGETS = STATE / 'targets.json'`, `KEY = STATE / 'id_ed25519'` con `STATE = /var/lib/spanish-empire-panel-admin`, `admin-fleet.py:10-25`), independiente de la CLI. `README.md` y `README.en.md` quedaron verificados contra `fleet.py` (tabla con columna «quién lo ejecuta», bloque de puesta en marcha de 4 pasos y nota de independencia).
- **Corrección de la «landing»:** la comprobación GET pública del Paso 0 mostró que `https://juanramonvf.github.io/miura-panel/` no es una landing comercial sino la página `Miura Panel update feeds` que enlaza `updates/stable.json`. Se corrigieron las frases de `README.md` y `README.en.md` para describirla con su título y contenido reales.
- **Otros cambios del cierre:** nota en `CHANGELOG.md` enlazando las release notes `v1.0.35`–`v1.0.47`; `AGENTS.md` y `CONTEXTO.md` saneados sin rutas privadas/datos personales y actualizados con el estado real (dos modos de tests, `requirements.txt`, `node` opcional, `nosuid`, CI/release actuales, Dependabot, límites, reglas de release y `dist/`).
- **Verificación final (Paso 6, ejecutada antes del commit final):** se detalla en la sección 5.1 (bloqueantes de repo resueltos) y en el resumen de comprobaciones de cierre: privacidad/secretos en todos los archivos modificados respecto a `origin/main` con 0 hallazgos, enlaces relativos OK, YAML de `.github/` OK, `bash -n` de `./*.sh` y del instalador `v1.0.52` OK, `sha256sum -c` de los sidecars nuevos de `dist/` OK, 5+5 bloques `sh` de README/README.en con `bash -n` OK, subconjunto reproducible de 96 tests re-ejecutado en verde (`OK (skipped=8)`), `tests.test_frontend_refresh` (`Ran 13 tests`, `OK (skipped=10)`), `git diff --check` y `git diff --cached --check` exit 0 y diff vacío de las 21 fuentes empaquetables + instalador + build + `version.json` respecto al tag `v1.0.52`.

## 5. Informe de auditoría priorizado

### 5.1 Bloqueantes y acciones previas antes de difundir ampliamente

#### A) Pendientes del propietario (fuera del repo; NO ejecutados en esta tarea)

Ordenados por impacto:

1. **Publicar en `origin/main` los commits locales de forma segura.** Tras el cierre, `git log --oneline origin/main..HEAD` lista **10** commits (los 8 previos + los 2 de Fase 4: `4760b25` y el commit final de cierre). Opciones recomendadas:
   - (a) Crear una rama remota temporal desde local (`git branch <nombre>` y `git push origin <nombre>`) y abrir un PR hacia `main`: `ci.yml` escucha `pull_request` cuyo destino es `main`, así que un PR de cualquier rama a `main` ejecuta `Miura CI` y se revisa antes de mergear.
   - (b) Push directo del propietario a `main` (dispara `Miura CI` en `push` a `main`), asumiendo su propia política de protección de rama.
   - **Antes del push**, decidir sobre la identidad de autor local de los commits (`OpenCode` con correo local no vinculado a GitHub; también `7a90179` la usa): si prefiere su autoría/identidad de GitHub, reescribir autor localmente **antes** del push (por ejemplo `git rebase`/`--reset-author` según sus preferencias; cambia hashes; no se ha hecho aquí).
   - **Tras publicar**, comprobar en GitHub Actions que `Miura CI` termina en verde en `ubuntu-24.04` y `ubuntu-24.04-arm` (cubre los tests que aquí fallaron por `nosuid`, los tests privilegiados con `sudo` y los 10 tests JS con `node`).
2. **Confirmar Private Vulnerability Reporting activado** en GitHub (Settings → Advanced Security / Security and analysis) para que el enlace `https://github.com/juanramonvf/miura-panel/security/advisories/new` de `SECURITY.md` y `.github/ISSUE_TEMPLATE/config.yml` esté disponible.
3. **Configurar `description`, `topics` y `homepage`** (propuestas exactas en la sección 6.2) y subir `Social preview` con una captura **real** del modo demo local (no se ha generado ninguna imagen en esta tarea).
4. **Revisar labels y Discussions:** `bug` y `enhancement` (referenciadas por los formularios; si faltan, GitHub las omite al crear el issue), valorar `documentation`, `good first issue` y `help wanted` para los issues de arranque de 6.5, y activar Discussions opcionalmente para preguntas/soporte.
5. **Decisión consciente sobre privacidad histórica ya pública en `origin/main`** (no introducida por esta tarea y no reescrita para preservar evidencia). Ubicaciones concretas con `archivo:línea` y tipo de dato, sin copiar valores privados:
   - `docs/development/v1.0.51-unit-state-rollback.md:5,32,61,63` (nombre de host/plataforma interna) y `:63` (una IP privada RFC1918 concreta de un host con puertos del panel) y `:47` (rama de trabajo y ejecución CI históricos).
   - `docs/development/upgrade-hardening-and-ci-audit.md:12,14,50,66-68` (referencias a una ciudad de despliegue y nombre de snapshot de estado desplegado, y detalles de flujo de publicación gestionado en fases antiguas ya superadas).
   - `docs/upgrade-v1.0.34-to-v1.0.44.md:3,52,54` (menciones a roles/nombres internos de máquina/operador y un identificador de host concreto, además de cifras de tests de una ejecución histórica).
   - `artifacts/e2e-v1.0.47/INFORME.md:6,32` y `artifacts/v1.0.48/INFORME.md:6` (rutas de trabajo en `/srv/...` y copia en directorio del usuario root con su SHA-256, correspondientes a compilaciones de candidatas).
   - Dominios públicos del proyecto: `sep.mundopeke.es` (dominio legacy del propio producto, también probado en tests y presente en `CHANGELOG.md:30` y `docs/release-migration.md`) y `miura.srtgateway.ovh` (ayuda/novedades oficiales enlazadas en UI y exigidas por `tests/test_v1050_regressions.py:115-117`): **no** son rutas privadas, pero conviene que el propietario tenga claro que aparecen en el código/documentación públicos y mantener el control de ellos.
   - **Recomendación:** `AGENTS.md` y `CONTEXTO.md` (documentos vivos) ya están saneados en esta tarea. Para los documentos de evidencia histórica ya publicados en `origin/main`, si esas IPs/rutas/hostnames no importan públicamente pueden dejarse como evidencia; si se considera que revelan demasiado de la infraestructura interna, editarlos con marcadores genéricos en un commit separado y simple **antes** de una campaña de difusión (no hace falta reescribir historia de git salvo que se considere crítico purgarlos de versiones antiguas; reescribir historia rompería clones/tags, y los tags de release no se tocan nunca).

#### B) Bloqueantes de repo ya resueltos en los commits locales (no requieren más trabajo técnico salvo publicarlos)

- **Ausencia de instalador/manifiesto `v1.0.52` en `dist/`** (causaba `AssertionError` en `setUpClass` de tests y ruta rota en README) -> resuelto con instalador idéntico al oficial verificado por SHA-256, sidecar, manifiesto de ejemplo `v1.0.52` y su sidecar (commit `ee3302d`).
- **Contradicción de desinstalación `--purge-data` en README y ejemplo roto** -> corregida y verificada contra `miura-uninstall.py:90-96,272-277`; ejemplo de configuración Docker revisado.
- **Ausencia total de presentación/quickstart/demo/inglés en README** -> README reestructurado + `README.en.md` + Vía A de demo ejecutada y verificada en vivo (`docs/lanzamiento-2026-12-28.md` 3.5).
- **Ausencia de `CONTRIBUTING`, `SECURITY`, `CODE_OF_CONDUCT`, `ROADMAP` y plantillas de issues/PR** -> creados y validados (YAML, enlaces, `git diff --check`; commit `95c89c8` y `4faa0ce`).
- **CI con doble ejecución completa de `validate.yml` por PR** (`ci.yml` + `release.yml`) y rama interna en `ci.yml` -> corregido en `9fd3bb0`; Dependabot de `github-actions` añadido.
- **Tests JS fallaban por `FileNotFoundError` cuando faltaba `node`** -> ahora skip explícito puntual manteniendo los 3 tests estáticos activos (`29eb47a`).
- **`AGENTS.md`/`CONTEXTO.md` con rutas personales/privadas y estado técnico desactualizado** -> saneados y actualizados en el commit final de Fase 4.
- **Comandos CLI de flota incorrectos en README/README.en** (`sudo` en subcomandos que exigen usuario normal) -> corregidos y verificados contra `fleet.py` en `4760b25`; frase de «landing» de Pages corregida con el contenido real (`Miura Panel update feeds`).

### 5.2 Hallazgo técnico principal verificado: `admin-web.py` y flota/rol/update-check

- **Qué ocurre:** `admin-web.py` expone 4 acciones en la UI (`primary`/rol con `enable` true/false, `check`, `update-all`, `update-check`) que llaman a `sudo_exact()` (`admin-web.py:262-264`, llamadas en `:710`, `:787`, `:790`), que ejecuta `/usr/bin/sudo -n /usr/bin/systemctl start --no-block <unidad>`. Las 5 unidades destino (`server-dashboard-admin-primary.service`, `server-dashboard-admin-secondary.service`, `server-dashboard-admin-fleet-check.service`, `server-dashboard-admin-fleet-update.service`, `server-dashboard-update-check.service`) **no existen en ninguna revisión histórica de `install-spanish-empire-panel.sh`** (verificado con `git log --all -S` y `git rev-list --all -- install-spanish-empire-panel.sh`).
- **Clasificación exacta:** es **código legacy alcanzable desde la UI que falla cerrado**, no código 100 % muerto ni escalada de privilegios. `admin-web.py` ya traía esas unidades desde el commit inicial de importación `b43da67` (2026-10-09), anterior al primer instalador autocontenido (`4376f34`, 2026-11-02); en v1.0.43 (`beeb5e6`, 2026-11-29) solo `update-local` pasó a socket. Hay botones visibles en `admin.html` («★ Designar como principal»/«Quitar rol principal», «Comprobar todos», «Actualizar todos» con rol principal) e `index.html` (botón `↻`).
- **Impacto funcional:** al pulsarlos en una instalación estándar, `sep-admin` no tiene sudoers y `server-dashboard-admin.service` aplica `NoNewPrivileges=true` y `RestrictSUIDSGID=true` (`install-spanish-empire-panel.sh:1911-1912`); `sudo -n` falla, `sudo_exact` lanza `ValueError` y `do_POST` responde HTTP 400 JSON con aviso de error en la UI. No hay fallback a `admin-fleet.py`, `job.json` no avanza y no se modifica el sistema. Conclusión estática de código + historial (no probada sobre instancia real levantada en esta tarea).
- **Seguridad:** sin riesgo de escalada ni bypass (falla cerrado, argumentos fijos sin input de usuario, sin shell). No añadir sudoers a `sep-admin` ni quitar `NoNewPrivileges`/`RestrictSUIDSGID`.
- **`update-local` sí funciona:** «Actualizar solo este panel» está migrado a socket Unix (`admin-web.py:266-275,786`) con `admin-update-trigger.py` (`SO_PEERCRED`, opcode `START\n`), y arranca `server-dashboard-admin-local-update.service` (`install-spanish-empire-panel.sh:402-419,1941-1995`), sin sudo.
- **Detalles para la corrección futura:** `except subprocess.CalledProcessError` en `admin-web.py:790-791` no captura el `ValueError` real; `admin-fleet.py:237-241` conserva un `sudo -n systemctl start --no-block server-dashboard-admin-local-update.service` en el flujo de flota web; `upgrade_state.py:22-27` incluye `etc/sudoers.d/server-dashboard-admin-update` en `PERSISTENT_PATHS` (un rollback a snapshot antiguo podría restaurar la regla estrecha antigua, aunque NNP la bloquea en el servicio admin actual). Existe un commit no integrado en `main` (`6bda95524d4225508527aeddc68dc35285ca39c9`, 2026-12-11, solo en una ref local de snapshot, no en ramas públicas de `origin`) que sustituye `update-check` por lectura en proceso `read_update_status()` y añade `tests/test_update_check_nnp.py`; no se ha integrado ni ejecutado aquí.
- **Por qué NO se tocó código en esta tarea:** cambiar seguridad/privilegios o unidades exige nueva release autorizada y validación en CI/entorno real; además se decidió preservar el instalador y las fuentes empaquetables idénticos a `v1.0.52` (SHA oficial). Esquema recomendado para `v1.0.53` (detallado en `ROADMAP.md` y en el issue 1 de 6.5): (1) `update-check` como lectura local segura de `panel-update.json` en proceso o consulta acotada sin privilegios; (2) `check`/`update-all`/rol mediante helper/socket root acotado con `SO_PEERCRED` y opcodes fijos (patrón `admin-update-trigger.py`), o deshabilitar/ocultar botones mientras no exista backend; (3) corregir el `except` para capturar `ValueError`; (4) revisar `admin-fleet.py:237-241`; (5) tests de regresión unitarios con mocks y en prefijo temporal/CI.
- **Resumen CLI correcto:** `miura-panel-fleet init/add/remove/list/check/update` se ejecutan como **usuario normal sin `sudo`** (clave en `~/.ssh/sep_fleet_ed25519` y destinos en `~/.config/spanish-empire-panel/fleet.json` del usuario; `ensure_user_mode()`/`require_initialized()` abortan bajo uid 0; `check` devuelve 1 si falla algún SSH y 0 si todos responden; `update` es interactivo `[s/N]` y el paso final local usa `sudo` del updater); `allow`/`revoke`/`primary`/`secondary`/`docker-*` sí requieren `sudo` (`root_only()`, `fleet.py:53-55`). La UI web usa `admin-fleet.py` con estado propio de `sep-admin` (`/var/lib/spanish-empire-panel-admin/targets.json` e `id_ed25519`), independiente de la CLI.

### 5.3 Mejoras recomendadas no aplicadas (priorizadas, con motivo)

| Prioridad | Mejora | Evidencia/motivo | Por qué no se aplicó en esta tarea |
|---|---|---|---|
| Alta | Corregir las 4 acciones de `admin-web.py` (`check`, `update-all`, `primary`/rol, `update-check`), el `except CalledProcessError`/`ValueError` y el sudo residual de `admin-fleet.py:237-241`, con tests en prefijo real/CI | Problema funcional real alcanzable desde botones visibles de la UI (sección 5.2); `ROADMAP.md` prioridad 1 | Cambio de código de seguridad/instalador -> requiere nueva release `v1.0.53` autorizada y validación en CI; no reemplazar `v1.0.52` |
| Alta/Media | Decidir política de `dist/` para futuras releases: mantener sincronizados instalador/manifiesto versionados en cada release o dejar de versionar binarios generados y exigir `MIURA_*` en CI | `dist/` tiene `v1.0.52` verificado; `CONTRIBUTING.md` documenta los dos modos para que no sorprenda a contribuidores | Decisión de producto del propietario; ya documentado en `CONTRIBUTING.md` y `AGENTS.md` |
| Media | Limpieza controlada de `etc/sudoers.d/server-dashboard-admin-update` en `upgrade_state.PERSISTENT_PATHS` (`upgrade_state.py:22-27`) para que rollbacks a snapshots antiguos no restauren la regla legacy | Regla estrecha antigua podría volver en rollback, aunque NNP la bloquea en el servicio admin actual | Requiere análisis de compatibilidad con `upgrade_state` y tests específicos; cambio de código/instalador en nueva release |
| Media | Añadir check explícito `node --version` en `validate.yml` (o `setup-node` fijado por SHA verificado) para no depender implícitamente del `node` preinstalado en `ubuntu-24.04` | `tests/test_frontend_refresh.py` omite JS si falta `node`; hoy los runners de GitHub lo traen | No añadir actions sin SHA verificado ni alargar cambios de CI ya validados en esta preparación |
| Media | Rango/pin razonado de `psutil` (hoy `psutil` sin versión en `requirements.txt`) y Dependabot `pip` solo si se decide pinear con tests en matriz de versiones | `requirements.txt` y `validate.yml` instalan `psutil` sin pin; Dependabot solo cubre `github-actions` | Evitar romper compatibilidad con `python3-psutil` de Debian/Ubuntu y matrices sin probar; decisión del mantenedor |
| Media/Baja | Incluir en el repo la documentación de ayuda esencial (`miura.srtgateway.ovh/help/` hoy responde 200 y los tests exigen sus enlaces en UI) | Dependencia de sitio externo para ayuda; `tests/test_v1050_regressions.py:115-117` exige enlaces | No tocar enlaces de UI ni ampliar alcance documental en esta fase; recomendado en `ROADMAP.md` |
| Baja | Reescritura/mejora estética de documentos históricos `docs/development/` o eliminación de ramas remotas antiguas de candidatas | Evidencias históricas ya publicadas; ramas remotas antiguas pueden confundir | No necesaria antes del lanzamiento; no ejecutada para no borrar evidencia ni hacer acciones remotas |

### 5.4 Riesgos

| Riesgo | Tipo | Evidencia | Nivel | Mitigación ya aplicada o recomendada |
|---|---|---|---|---|
| Escalada de privilegios vía `sudo_exact` en admin | Seguridad | `admin-web.py:262-264`, `NoNewPrivileges`/`RestrictSUIDSGID` en la unidad, sin sudoers para `sep-admin`, argumentos fijos; falla cerrado | Bajo / mitigado por diseño | Riesgo real asociado: que alguien intente «arreglarlo» añadiendo sudoers a `sep-admin` o quitando NNP -> advertido en `README.md`, `README.en.md`, `SECURITY.md`, `AGENTS.md`, `CONTRIBUTING.md` |
| Botones rotos en primera impresión de nuevos usuarios | Funcional / reputacional | Sección 5.2; acciones visibles con sesión HTTPS | Medio-alto si no se comunica | Documentado con transparencia en README ES/EN y este informe; workarounds CLI correctos; priorizar fix en `v1.0.53` pronto (o ocultar/deshabilitar botones en una `v1.0.53` mínima si se prefiere corrección rápida) |
| Hosts `nosuid` (LXC/contenedores unprivileged) | Operativo | `chmod 2770` en `install-spanish-empire-panel.sh:1327` devuelve EPERM; 85 fallos de entorno clasificados | Medio (entorno) | Documentado en requisitos/README/CONTRIBUTING con Vía A demo alternativa sin setgid; recomendación futura: mensaje explícito previo si `findmnt`/`stat -f` detecta `nosuid` antes de mutar (propuesta sin implementar) |
| Allowlist fail-closed en upgrades antiguos con listener no-loopback sin `DASHBOARD_ALLOWED_NETWORKS`, y sudoers de flota custom `--check` que no se amplían solos | Operativo | `RELEASE_NOTES_v1.0.51.md`, `docs/development/v1.0.51-unit-state-rollback.md`, `docs/development/v1.0.50-upgrade-regressions.md` | Medio | Documentado en release notes y docs; requiere acción explícita del operador (`sudo miura-panel-fleet allow '<clave>'` / definir CIDR) |
| Compatibilidad `v1.0.34` sin instalador original auténtico | Operativo / compatibilidad | Snapshot privado y fixtures desde `v1.0.35`; tests contra commit `b262303...` de `v1.0.34` | Residual cubierto | Límite 2 MiB mantenido y verificado; contrato v1.0.34 real probado en tests |
| Dependencias de servicios/dominios externos | Disponibilidad / funcional | `miura.srtgateway.ovh` (ayuda/novedades UI, hoy 200 OK), GitHub Pages (`stable.json` hoy `1.0.52`), `raw.githubusercontent.com/homarr-labs/dashboard-icons` (`index.html:1059`, iconos de terceros) | Bajo-medio | Si caen o cambian, solo afectan a ayuda/iconos/feed; recomendado copiar ayuda esencial al repo (sección 5.3) y mantener control de dominios |
| Backups Docker en `/var/backups/miura-docker` en el mismo host | Operativo / pérdida de datos | Backups verificados pero locales al host | Medio | Buena práctica documentada: copia externa periódica por el operador (no se cambia código) |
| Marca/licencia: código GPL v3 pero marca/logotipo no cubiertos por GPL (`TRADEMARKS.md`) | Marca / legal | `LICENSE`, `TRADEMARKS.md`, README | Bajo | Comunicado en README; forks modificados deben identificarse como no oficiales; uso referencial aclarado |
| Commits aún sin push y workflow CI modificado aún no ejecutado en GitHub Actions | Proceso / integración | `origin/main` local; cambios en `.github/workflows/` | Medio hasta publicar | Mitigación en checklist 6.6: push/PR y verificar `Miura CI` verde antes de anunciar públicamente |

## 6. Recomendaciones priorizadas de lanzamiento y difusión (NO ejecutadas)

Todo lo de esta sección es **propuesta no ejecutada** para copiar/usar por el propietario. No se han creado issues, no se han cambiado ajustes de GitHub ni publicado mensajes; no se inventan métricas, usuarios, estrellas, servidores en producción ni benchmarks. Los borradores están en primera persona para que el propietario los revise y firme.

### 6.1 Posicionamiento

**ES:** Miura Panel es un panel ligero en Python (solo biblioteca estándar y `psutil`) para servidores Debian/Ubuntu con systemd, con una vista HTTP de solo lectura restringida por CIDR y una administración HTTPS separada y endurecida, sin tocar firewall, DNS ni router. Su desinstalador es conservador (manifiesto de propiedad y hashes) y sus releases son inmutables con SHA-256. La gestión Docker es opt-in y exige un backup verificado antes de tocar un contenedor; ante una migración de datos fallida prefiere detener el servicio y pedir recuperación manual antes que fingir un rollback de datos inseguro. Es una alternativa honesta para quien quiere un panel directo de unos pocos VPS/homelab sin montar una pila de métricas con base de datos: sin base de datos propia, sin broker y con frontend estático sin build.

**EN:** Miura Panel is a lightweight Python dashboard (standard library plus `psutil`) for Debian/Ubuntu servers with systemd: a read-only HTTP view restricted by CIDR, a separate hardened HTTPS admin, and no changes to firewall, DNS or router configuration. It ships a conservative uninstaller based on an ownership/hash manifest and immutable releases verified by SHA-256. Docker management is opt-in and requires a verified backup before touching a container; if a data migration fails, it stops the service and asks for manual recovery instead of pretending an unsafe data rollback. It is a straightforward option for a handful of VPSs or a homelab without deploying a full metrics stack: no own database, no broker and a static frontend with no build step.

**Pitch de una frase:**
- **ES:** «Panel ligero para Debian/Ubuntu con HTTP de solo lectura, administración HTTPS opcional y actualizaciones Docker que verifican el backup antes de tocar un contenedor».
- **EN:** "A lightweight Debian/Ubuntu panel with read-only HTTP, optional HTTPS admin and Docker updates that verify a backup before touching a container."

### 6.2 Metadatos de GitHub listos para copiar

- **`description` (EN, recomendada, 117 caracteres):** `Lightweight read-only system dashboard for Debian/Ubuntu with optional HTTPS admin and backup-verified Docker updates`
  - `len()` verificado en Python: **117** (≤ 160).
- **`description` alternativa (ES, 130 caracteres):** `Panel ligero para Debian/Ubuntu: métricas HTTP de solo lectura, administración HTTPS opcional y actualizaciones Docker con backups`
  - `len()` verificado: **130** (≤ 160).
- **`topics` (18, todos válidos `^[a-z][a-z0-9-]*$`, sin duplicados; verificado con `re.fullmatch` y `len(set)==18`):**
  `debian`, `ubuntu`, `linux`, `systemd`, `monitoring`, `server-monitoring`, `server-management`, `dashboard`, `sysadmin`, `homelab`, `selfhosted`, `docker`, `docker-compose`, `ssh`, `python`, `devops`, `vps`, `spanish`.
  - Motivo: descubrimiento por plataforma/SO (`debian`, `ubuntu`, `linux`, `systemd`), caso de uso (`monitoring`, `server-monitoring`, `server-management`, `dashboard`, `sysadmin`, `homelab`, `selfhosted`, `vps`), stack (`docker`, `docker-compose`, `ssh`, `python`, `devops`) y público hispanohablante (`spanish`). GitHub admite hasta 20.
- **`homepage`:** recomendar `https://miura.srtgateway.ovh/help/` (página de ayuda oficial en español, HTTP 200 `text/html`, enlazada desde la UI y exigida por `tests/test_v1050_regressions.py:115-117`). No se recomienda poner `https://juanramonvf.github.io/miura-panel/` como homepage porque la verificación del 2026-12-28 mostró que su `<title>` es `Miura Panel update feeds` y solo enlaza el manifiesto `updates/stable.json` (no es una página de presentación/documentación); alternativa válida: `https://github.com/juanramonvf/miura-panel/releases/latest`. Hoy el campo `homepage` en los ajustes del repo está vacío.
- **Labels y Discussions:** crear/revisar `bug`, `enhancement` (usadas por las plantillas), `documentation`, `good first issue` y `help wanted` (para los issues de 6.5), creando solo las que no existan. Activar Discussions es opcional para preguntas/ideas y reducir ruido en issues.
- **Seguridad del repo:** activar Private Vulnerability Reporting, Dependabot alerts y Dependabot security updates (gratuitos en repos públicos); mantener CodeQL (`validate.yml` ya lo ejecuta) y Release immutability activo.
- **Protección de rama `main` (opcional):** exigir PR y check de `Miura CI` antes de mergear da más garantías pero añade fricción al mantenedor en releases urgentes; si se activa, permitir que el propietario haga merge de sus propios PR o excepciones administrativas. Trade-off a decidir por el propietario, no obligatorio para el lanzamiento.
- **`Social preview` (1280×640 px PNG/JPG, < 1 MB, límite de GitHub):** no se ha generado ninguna imagen en esta tarea. Cómo producirla en unos 5 minutos sin inventar nada, usando la Vía A ya verificada:
  1. Arrancar la demo local en loopback con los comandos de la sección «Probar en local sin instalar en el sistema (modo demo)» (Vía A) de `README.md` (datos sintéticos `miura-demo`, IPs de documentación `192.0.2.10`/`203.0.113.20`; nunca datos reales).
  2. Abrir `http://127.0.0.1:8766/` en un navegador con ventana de 1280 px de ancho y capturar el dashboard limpio (o una composición 1280×640 con `sep-logo.png` y una frase corta, por ejemplo «Panel de solo lectura para Debian/Ubuntu · Docker con backups verificados»).
  3. Guardar como PNG/JPG < 1 MB y subirlo en Settings → General → Social preview.
- **Idea para un GIF real de 20–30 s:** arranque de la demo local, vista general, recorrido por las secciones/pestañas de sistema y Docker (solo datos sintéticos) y el comando de instalación de 3 líneas del README al final. Sin enseñar ningún host real.

### 6.3 Plan de publicación/difusión escalonado (respetando las normas de cada comunidad)

1. **Día 0 — técnico (antes de anunciar):** publicar los commits (PR o push del propietario), ver `Miura CI` verde, activar Private Vulnerability Reporting, configurar descripción/topics/homepage/social preview y labels; decidir sobre privacidad histórica (5.1 A5).
2. **Día 1 — preparar escaparate:** captura real de la demo para Social preview; comprobar que README ES/EN, Releases, Pages y ayuda responden; revisar el issue #1 (corrección de botones rotos). Idealmente publicar primero una `v1.0.53` correctiva (o al menos ocultar/deshabilitar los 4 botones con aviso honesto) antes de un empuje fuerte de tráfico, para que nadie se lleve una primera experiencia pulsando un botón roto; si no se hace, asumir que el README lo advierte de forma destacada y mencionarlo en los posts.
3. **Día 1–2 — primera difusión acotada:** comunidades hispanohablantes y subreddits de self-hosting/homelab con los textos de 6.4; revisar las reglas de autopromoción, flair y espaciado entre posts promocionales de cada comunidad; responder preguntas y recoger feedback.
4. **Día +5–7 — segunda oleada:** tras pulir feedback (y opcionalmente publicar `v1.0.53`), enviar `Show HN`, publicar un artículo técnico en Dev.to/blog, solicitar inclusión en `awesome-selfhosted` y compartir en Mastodon/Fediverse.

**Canales concretos y encaje:**

- **Reddit `r/selfhosted`:** encaje self-hosting; comprobar reglas de autopromoción/flair y espaciado entre posts promocionales; publicar con demo local real y responder comentarios.
- **Reddit `r/homelab`:** enfoque homelab con captura real y demo local; leer reglas antes.
- **Reddit `r/debian`:** enfoque técnico Debian/systemd (allowlist fail-closed, instalador autocontenido, updater SHA-256); leer reglas.
- **Foros hispanohablantes de Debian/Ubuntu/Linux:** solo en secciones permitidas de proyectos/software; y comunidades self-hosting en español en Mastodon/Fediverse con 3–5 hashtags moderados (`#SelfHosted`, `#Debian`, `#Homelab`, `#OpenSource`).
- **Hacker News `Show HN`:** cuando el propietario pueda responder comentarios 2–3 horas seguidas; README en inglés ya listo; demo local de 1 minuto; tono técnico sin hype ni lenguaje de marketing.
- **Dev.to / blog técnico:** artículo profundo sobre «cómo diseñé actualizaciones Docker con backups verificados y recuperación manual en vez de rollback de datos ciego» (aporta valor aunque el lector no use Miura).
- **awesome-selfhosted:** solicitud de inclusión tras leer su guía de contribución vigente (GPL-3.0, self-hosted, descripción objetiva en inglés sin marketing ni adjetivos como «best/simple», enlace al repositorio; categoría según su índice actual de monitorización/administración).
- **Evitar:** autopromoción directa en comunidades que la prohíben (muchas listas/foros de sysadmin profesional restringen promoción comercial o de proyectos salvo hilos permitidos); revisar normas antes de publicar.

### 6.4 Textos listos para copiar

**Post ES para foro/Reddit en español**

> **Título:** Miura Panel: panel de solo lectura para Debian/Ubuntu con administración HTTPS opcional y actualizaciones Docker con backup verificado
>
> He desarrollado Miura Panel, un panel ligero en Python (biblioteca estándar y `psutil`) para servidores Debian/Ubuntu con systemd, para VPS y homelabs que quieren visibilidad y administración acotada sin desplegar base de datos ni broker de métricas.
>
> Lo que lo diferencia:
> - Vista HTTP de solo lectura (`www-data`) con allowlist CIDR fail-closed y administración HTTPS separada con sesiones, CSRF y rate limit.
> - Sin base de datos propia: estado en JSON/conf planos y frontend estático sin build.
> - Actualizaciones Docker opt-in que exigen backup verificado antes de tocar un contenedor; si falla una migración de datos, paran y piden recuperación manual.
> - Instalador autocontenido con rollback y desinstalador conservador por manifiesto de hashes; no toca firewall, DNS ni router.
>
> Pruébalo sin instalar nada con la demo local en loopback: https://github.com/juanramonvf/miura-panel#probar-en-local-sin-instalar-en-el-sistema-modo-demo
>
> Transparencia sobre v1.0.52: cuatro botones web (flota, rol principal y comprobar actualización) apuntan a unidades antiguas y fallan de forma segura con aviso; «Actualizar solo este panel» por socket y la CLI de flota funcionan. Corrección priorizada en el roadmap.
>
> Código GPL-3.0 (marca con condiciones propias). Feedback y contribuciones: https://github.com/juanramonvf/miura-panel

**Post EN para `r/selfhosted`**

> **Title:** Miura Panel: a lightweight read-only dashboard for Debian/Ubuntu with optional HTTPS admin and backup-verified Docker updates
>
> I built Miura Panel, a small Python dashboard (stdlib + `psutil`) for Debian/Ubuntu with systemd: VPSs and homelabs that want scoped administration without a metrics database or broker.
>
> What it does differently:
> - Read-only HTTP view (`www-data`) with a fail-closed CIDR allowlist; admin uses a separate HTTPS service with sessions, CSRF and rate limiting.
> - No database: plain JSON/conf state and a static frontend with no build step.
> - Optional Docker updates require a verified backup first; if a data migration fails, they stop and ask for manual recovery instead of starting the previous image.
> - Self-contained installer with rollback and a conservative hash-manifest uninstaller; it never touches firewall, DNS or router.
>
> Try it via the loopback demo: https://github.com/juanramonvf/miura-panel#try-locally-without-installing-on-the-system-demo-mode
>
> Honest note about v1.0.52: four web admin actions (fleet check/update, primary role, update-check) target legacy units not defined by the installer and fail closed; "Update this panel only" and the fleet CLI work. Fix is first on the roadmap.
>
> GPL-3.0. Feedback and PRs welcome: https://github.com/juanramonvf/miura-panel

**Show HN**

- **Título (76 caracteres, ≤ 80; verificado con `len()`):** `Show HN: Miura - Debian/Ubuntu dashboard with backup-verified Docker updates`
- **Primer comentario (tono técnico, EN, 174 palabras):**

> I built Miura Panel, a Python dashboard (stdlib + `psutil`) for Debian/Ubuntu with systemd. I wanted a small panel for VPSs and homelabs without a metrics database or broker: plain JSON/conf state, static frontend, a read-only HTTP view (`www-data`) behind a fail-closed CIDR allowlist, and hardened HTTPS admin (`sep-admin`) that never touches firewall/DNS/router.
>
> For Docker updates, before changing a container it requires a verified backup (sqlite with integrity check, pg_dump, mariadb-dump, or explicit `none` for stateless containers), checks mount coverage, runs one operation at a time and follows `depends_on`/healthchecks. If a data migration fails after recreating a container, it stops and asks for manual recovery instead of starting the previous image — a blind rollback with un-migrated data felt worse than a clear stop.
>
> Try it locally without root: https://github.com/juanramonvf/miura-panel#try-locally-without-installing-on-the-system-demo-mode
>
> Caveat: in v1.0.52, four web admin actions for fleet/role/update-check call legacy units the installer never defines and fail closed; "Update this panel only" and the fleet CLI work. Fix is on the roadmap. GPL-3.0: https://github.com/juanramonvf/miura-panel

**Mensajes cortos para Mastodon/X**

- **ES (251 caracteres, ≤ 280):**
  `Miura Panel: panel ligero en Python para Debian/Ubuntu con systemd. Vista HTTP de solo lectura, admin HTTPS opcional y actualizaciones Docker con backup verificado. Demo local: https://github.com/juanramonvf/miura-panel #SelfHosted #Debian #OpenSource`
- **EN #1 (261 caracteres, ≤ 280):**
  `Miura Panel: lightweight Python dashboard for Debian/Ubuntu with systemd. Read-only HTTP view, optional hardened HTTPS admin and Docker updates that require a verified backup. Local demo: https://github.com/juanramonvf/miura-panel #SelfHosted #Linux #OpenSource`
- **EN #2 (265 caracteres, ≤ 280):**
  `Lightweight Debian/Ubuntu panel: read-only HTTP metrics, optional HTTPS admin, conservative uninstaller. Docker updates verify backups and stop for manual recovery if data migration fails. GPL-3.0: https://github.com/juanramonvf/miura-panel #Debian #Homelab #Docker`

### 6.5 Onboarding de contribuidores: issues listos para crear manualmente

**NO creados en GitHub.** Propuestas para copiar cuando el propietario decida. Labels entre las existentes/sugeridas en 6.2 (crear las que falten).

1. **Fix legacy sudo-based web fleet/role/update-check actions in `admin-web.py`**
   - **Labels:** `bug`, `help wanted` (NO `good first issue`).
   - **Dificultad:** Alta (seguridad/backend).
   - **Cuerpo:**
     > Contexto: en v1.0.52, `admin-web.py` llama a `sudo_exact()` (`admin-web.py:262-264`) desde 4 acciones (`primary` en `:710`, `check`/`update-all`/`update-check` en `:787`, segundo arranque en `:790`) sobre 5 unidades (`server-dashboard-admin-primary.service`, `server-dashboard-admin-secondary.service`, `server-dashboard-admin-fleet-check.service`, `server-dashboard-admin-fleet-update.service`, `server-dashboard-update-check.service`) que no existen en ninguna revisión histórica de `install-spanish-empire-panel.sh`. `sep-admin` no tiene sudoers y la unidad aplica `NoNewPrivileges=true`/`RestrictSUIDSGID=true`; hoy fallan cerradas con HTTP 400 y aviso en la UI, sin escalada de privilegios. Además `except subprocess.CalledProcessError` en `:790-791` no captura el `ValueError` que lanza `sudo_exact`, y `admin-fleet.py:237-241` conserva un `sudo -n systemctl start --no-block server-dashboard-admin-local-update.service`.
     >
     > Objetivo: que todas las acciones visibles de la UI tengan un backend seguro y ejecutable, o se deshabiliten/oculten honestamente con alternativa CLI documentada.
     >
     > Enfoque sugerido:
     > - `update-check` (botón `↻`): lectura local segura de `panel-update.json` en proceso (validar esquema, tamaño, propietario y rutas como hace el módulo) o consulta acotada sin privilegios; existe una propuesta previa no integrada en el commit `6bda95524d4225508527aeddc68dc35285ca39c9` (solo en una ref local de snapshot, no en `origin`) que puede revisarse como referencia, no como código ya probado.
     > - Flota y rol (`check`, `update-all`, `primary`/`secondary`): helper/socket root acotado con `SO_PEERCRED` y opcodes fijos, siguiendo el patrón de `admin-update-trigger.py` y `server-dashboard-admin-update-trigger.socket`, con unidad systemd y permisos explícitos.
     > - Corregir el `except` para capturar también `ValueError`; revisar/eliminar el sudo residual de `admin-fleet.py:237-241`.
     > - Tests: unitarios con mocks sin root y de regresión en prefijo temporal/CI (tests privilegiados solo en CI/VM según `CONTRIBUTING.md`).
     >
     > Qué NO hacer: no añadir reglas sudoers para `sep-admin`; no quitar `NoNewPrivileges` ni `RestrictSUIDSGID`; no tocar los enlaces a `https://miura.srtgateway.ovh/help/` de la UI (los exige `tests/test_v1050_regressions.py:115-117`); no romper alias/unidades/rutas legacy; no reemplazar la release `v1.0.52`.
     >
     > Criterios de aceptación: cada botón habilitado en `admin.html`/`index.html` funciona o está deshabilitado con explicación y alternativa CLI correcta (usuario normal sin `sudo` para `miura-panel-fleet init/add/remove/list/check/update`); ningún camino de `sep-admin` invoca `sudo`; tests unitarios y de prefijo en verde en CI.

2. **Add a troubleshooting and FAQ guide (`docs/troubleshooting.md`)**
   - **Labels:** `good first issue`, `documentation`.
   - **Dificultad:** Baja.
   - **Cuerpo:**
     > Objetivo: crear `docs/troubleshooting.md` (en español; enlazarlo desde `README.md` y `README.en.md`) que recoja problemas ya documentados en el repositorio, sin inventar comportamiento:
     > - Allowlist fail-closed: `DASHBOARD_ALLOWED_NETWORKS` vacía/inválida o listener no-loopback sin allowlist; cómo definir CIDR válidos (loopback/RFC1918/CGNAT) y por qué nunca se amplían solos (`README.md`, `docs/development/v1.0.51-unit-state-rollback.md`).
     > - HTTPS autofirmado: aviso del certificado y recuperación local con `sudo miura-panel-admin-setup --recover`.
     > - `nosuid`: el instalador `--normal`/`--demo` aborta en `chmod 2770` (`install-spanish-empire-panel.sh:1327`, EPERM); usar filesystem sin `nosuid` o la demo directa con `live.py` (Vía A del README); no usar `sudo` ni forzar permisos del host como «solución».
     > - Puerto `8766` ocupado: cambiar `DASHBOARD_PORT` en `/etc/server-dashboard.conf` o en el prefijo de demo.
     > - Estado de unidades: `systemctl status` de las unidades `server-dashboard-*` y dónde mirar logs.
     > - Actualización manual: `miura-panel-update --check` (`sudo` solo para persistir estado) y `sudo miura-panel-update`.
     > - Flota: advertencia de botones web que fallan cerrados en v1.0.52 y workaround por consola (usuario normal sin `sudo` salvo `allow`/`revoke`/`primary`/`secondary`/`docker-*`; lista CLI separada de la web).
     >
     > Qué NO hacer: no tocar `index.html`/`admin.html`, no cambiar URLs de ayuda externas, no prometer funciones no implementadas.
     >
     > Criterios de aceptación: `docs/troubleshooting.md` existe, enlaces relativos desde `README.md` y `README.en.md` funcionan, bloques `sh` pasan `bash -n`, `git diff --check` exit 0.

3. **Add an index of release notes links for v1.0.35–v1.0.47 in `CHANGELOG.md`**
   - **Labels:** `good first issue`, `documentation`.
   - **Dificultad:** Baja.
   - **Cuerpo:**
     > Contexto: `CHANGELOG.md` cubre `v1.0.48`–`v1.0.52` y empieza con una nota general que menciona `RELEASE_NOTES_v1.0.35.md` … `RELEASE_NOTES_v1.0.47.md`. Los 13 archivos existen en la raíz.
     >
     > Objetivo: sustituir la nota general por una lista o tabla de enlaces individuales a `RELEASE_NOTES_v1.0.35.md` … `RELEASE_NOTES_v1.0.47.md`, usando el título o las primeras líneas reales de cada archivo (por ejemplo `# Miura Panel v1.0.35 (candidata)`), sin inventar cambios.
     >
     > Qué NO hacer: no modificar las entradas de `v1.0.48`–`v1.0.52`, no renombrar archivos, no tocar `version.json` ni `index.html`. No hay tests que lean `CHANGELOG.md` (verificado con `grep -rn "CHANGELOG" tests/`).
     >
     > Criterios de aceptación: los 13 enlaces apuntan a archivos existentes y renderizan en GitHub Markdown; `git diff --check` exit 0; sin cambios en código.

4. **Add pure unit tests for `fleet.py` input validation (`get_key` and `validate_host`)**
   - **Labels:** `good first issue` (tests unitarios, sin root).
   - **Dificultad:** Baja/Media.
   - **Cuerpo:**
     > Contexto: `fleet.py` incluye validadores puros sin efectos secundarios de disco: `get_key(pub)` (`fleet.py:258-275`, acepta solo líneas `ssh-ed25519` sin opciones, base64 válido y comentario opcional acotado) y `validate_host(host)` (`fleet.py:290-303`, rechaza vacío, inicio `-`, longitud > 253, `@`, `/`, `:`, `\`; admite IPv4 o nombre DNS con regex). Ambos usan `die()` que imprime `ERROR:` y lanza `SystemExit(1)`.
     >
     > Objetivo: crear `tests/test_fleet_input_validation.py` (stdlib `unittest`, sin `sudo`, sin red ni escritura en disco) cargando `fleet.py` con `importlib.util.spec_from_file_location` como hacen otros tests del repo.
     >
     > Casos sugeridos: clave ed25519 válida con y sin comentario; tipo distinto de `ssh-ed25519`; opciones delante de la clave; control chars; base64 inválido; longitud fuera de rango; comentario inválido; caracteres no permitidos. Hosts: IPv4 válidos, nombres DNS válidos; cadenas vacías, que empiecen por `-`, con `@`, `/`, `:`, `\`, > 253 caracteres y nombres inválidos. Verificar `self.assertRaises(SystemExit)` en los casos de error (y, si se desea, capturar stderr con `redirect_stderr`).
     >
     > Qué NO hacer: no modificar `fleet.py` salvo bug real demostrado; no llamar a `ssh`, `ssh-keygen` ni tocar `~/.ssh`; no usar `sudo`.
     >
     > Criterios de aceptación: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_fleet_input_validation -v` en verde y `python3 -m py_compile tests/test_fleet_input_validation.py` sin errores; `git diff --check` exit 0.

5. **Write an English architecture guide (`docs/architecture.en.md`) with a Mermaid diagram**
   - **Labels:** `good first issue`, `documentation`.
   - **Dificultad:** Baja/Media.
   - **Cuerpo:**
     > Objetivo: crear `docs/architecture.en.md` en inglés con una explicación y un diagrama Mermaid sencillo de cuentas y flujos: `www-data` (`live.py`, HTTP solo lectura), `sep-admin` (`admin-web.py`, HTTPS admin), `sep-fleet` (`fleet-receiver.py`, comando forzado SSH), y `root` (`collect.py`, `docker-action.py`, `update.py`, helpers de socket como `admin-update-trigger.py`), incluyendo sockets Unix relevantes y qué puede escribir cada cuenta. Basarse estrictamente en `AGENTS.md`, `README.en.md` y las unidades de `install-spanish-empire-panel.sh`; enlazarlo desde `README.en.md`.
     >
     > Qué NO hacer: no inventar componentes ni permisos; no incluir imágenes externas ni dependencias nuevas (Mermaid renderiza nativamente en GitHub Markdown); no cambiar código ni documentación funcional existente.
     >
     > Criterios de aceptación: el diagrama Mermaid es válido y coherente con `AGENTS.md` (cuentas, unidades, sockets, `SO_PEERCRED`, `NoNewPrivileges`), el enlace desde `README.en.md` existe, todos los enlaces relativos existen y no se introducen datos privados.

6. **Design (ADR) and implement a sudo-free web fleet/role backend using a root helper socket**
   - **Labels:** `enhancement`, `help wanted` (NO `good first issue`).
   - **Dificultad:** Alta (diseño + backend avanzado).
   - **Cuerpo:**
     > Contexto: ver el issue 1 (enlazarlo cuando exista) y `docs/lanzamiento-2026-12-28.md` sección 5.2. En v1.0.52 las acciones web de flota/rol (`check`, `update-all`, `primary`/rol) usan `sudo_exact()` sobre unidades inexistentes y fallan cerradas. La solución no puede añadir sudoers a `sep-admin` ni quitar `NoNewPrivileges`.
     >
     > Objetivo: primero una propuesta de diseño en `docs/development/` (ADR) aprobada en este issue **antes** de escribir código; después la implementación.
     >
     > El diseño debe cubrir: socket systemd/helper root acotado con `SO_PEERCRED` y opcodes fijos (patrón `admin-update-trigger.py`), como mínimo para `check`, `update-all`, `primary`/`secondary` (validando rol y permisos), auditoría de `admin-fleet.py:237-241` y del `job.json`/locks y sus permisos, y qué acciones quedan deshabilitadas/ocultas hasta tener backend. Analizar amenazas: sin comandos ni argumentos arbitrarios desde HTTP, sin shell, timeouts, límites de tamaño, CSRF/sesión ya existentes, y compatibilidad con la CLI `miura-panel-fleet` y las unidades/rutas legacy.
     >
     > Qué NO hacer: no añadir reglas sudoers para `sep-admin`; no quitar `NoNewPrivileges`/`RestrictSUIDSGID`; no tocar la release `v1.0.52`; no implementar antes de que el diseño esté revisado y aprobado en el issue.
     >
     > Criterios de aceptación: ADR aprobado en el issue; PR posterior con tests unitarios, tests de regresión en prefijo temporal y ejecución en CI privilegiada (ver `CONTRIBUTING.md`); documentación en `docs/development/` y `README.md`/`README.en.md` actualizados si cambia el comportamiento.

### 6.6 Checklist final manual para el propietario (orden de ejecución)

**Pendiente de ejecutar por el propietario — nada de esto se ejecutó en esta tarea.**

1. Revisar estado local: `git status -sb` (limpio), `git log --oneline origin/main..HEAD` (10 commits), `git diff v1.0.52 --stat -- <21 fuentes empaquetables> install-spanish-empire-panel.sh build-installer.sh version.json` (vacío).
2. Revisar la identidad de autor de los 10 commits locales y decidir si se mantiene o se ajusta antes del push (una reescritura local cambia hashes; no tocar el tag `v1.0.52`).
3. Publicar los commits: opción PR (crear rama remota temporal desde local y abrir PR a `main`) o push directo del propietario a `main`, según su política de protección.
4. Comprobar `Miura CI` en verde en `ubuntu-24.04` y `ubuntu-24.04-arm` (incluye tests privilegiados, 10 tests JS con `node` y `package_release.py`).
5. En GitHub Settings: configurar `description` (sección 6.2), 18 `topics`, `homepage` (`https://miura.srtgateway.ovh/help/`) y subir `Social preview` 1280×640 obtenida de la demo real (no hay imagen generada en esta tarea).
6. Activar Private Vulnerability Reporting (Settings → Advanced Security / Security and analysis) y verificar que el enlace `security/advisories/new` funciona.
7. Revisar/crear labels (`bug`, `enhancement`, `documentation`, `good first issue`, `help wanted`) y decidir si se activan Discussions.
8. Activar Dependabot alerts y Dependabot security updates; confirmar CodeQL y Release immutability; valorar opcionalmente protección de rama `main` (PR + `Miura CI`).
9. Crear manualmente los 6 issues de 6.5 (mejor tras el push para que las líneas/rutas correspondan a `main` actualizado).
10. Grabar el `Social preview` (y opcionalmente el GIF de 20–30 s) con la Vía A demo en loopback, sin datos reales.
11. Primera difusión acotada (Día 1–2): `r/selfhosted`, `r/homelab`, foros/comunidades hispanohablantes con los textos de 6.4, revisando normas de autopromoción y respondiendo feedback.
12. Segunda oleada (+5–7 días): `Show HN`, Dev.to/blog técnico, solicitud a `awesome-selfhosted` y Mastodon/Fediverse; idealmente tras publicar `v1.0.53` con la corrección de botones o asumiendo el aviso del README.
13. Si se decide no exponer las referencias históricas listadas en 5.1 A5, editarlas con marcadores genéricos en un commit separado y simple antes de la campaña de difusión (sin reescribir tags ni historia salvo decisión explícita del propietario).
14. Revisar tras los anuncios que README, Releases, Pages (`stable.json`), ayuda y novedades responden correctamente, que los issues nuevos usan bien las plantillas y recoger el feedback para priorizar `v1.0.53`.

## 7. Estado actualizado de lanzamiento (2026-12-28, posterior a la auditoría)

Esta sección deja constancia de los pasos ya ejecutados después de cerrar la auditoría. El texto de las secciones 5 y 6 se conserva sin borrar como registro histórico de lo que estaba pendiente en el momento de la revisión; donde difieran, prevalece esta sección.

- **Publicación del código (ya ejecutado):** el PR #24 está fusionado en `origin/main` (merge commit `770fe872c9f0dae261d4394f5ddb82100a572874`, verificado en el checkout local tras `git fetch origin main`). La rama de la PR se integró con commits recreados respecto a la cadena local previa (`665f6c1` ya no es ancestro por hash), pero el árbol de contenido es idéntico (`git diff --stat 665f6c1 origin/main` dio salida vacía). El checkout canónico local está ahora sincronizado en `main` sobre `origin/main` (más commits locales de documentación posteriores mientras no se publiquen). Esto supera el estado inicial de la auditoría en que todo estaba solo en local sin PR fusionado. La ejecución de `Miura CI` en `main` para `770fe87` terminó en `success` (run de GitHub Actions `52272647918`, https://github.com/juanramonvf/miura-panel/actions/runs/52272647918).
- **Issues y Discussions (ya ejecutado, según el contexto verificado de lanzamiento):** ya están creados en GitHub los **issues #30–#35** (que recogen las 6 propuestas de la sección 6.5) y la **discusión #36**, y **Discussions está habilitado**. Por tanto quedan superadas las menciones históricas de «NO creados en GitHub» (6.5), «valorar/activar Discussions» y el paso manual de crear los 6 issues (6.6). En este mismo commit se han añadido a `README.md` y `README.en.md` enlaces a Issues y Discussions en la barra superior y una llamada breve a estrella y colaboración enlazando `good first issue` (búsqueda filtrada) y el listado de issues. Comprobado además por HTTPS GET público (sin autenticación ni cookies, con redirecciones solo HTTPS): `https://github.com/juanramonvf/miura-panel/issues/30` devolvió HTTP 200 y `https://github.com/juanramonvf/miura-panel/discussions/36` devolvió HTTP 200; en la misma comprobación devolvieron HTTP 200 `https://github.com/juanramonvf/miura-panel/issues`, `https://github.com/juanramonvf/miura-panel/discussions` y la URL exacta de búsqueda `https://github.com/juanramonvf/miura-panel/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22`.
- **Social Preview (generada; pendiente solo de subida manual):** la imagen de Social Preview de 1280×640 **ya está generada** con datos sintéticos de demo, pero queda **pendiente de subida manual** en *Settings → General → Social preview*, porque la API de GitHub no permite subirla mediante automatización. Esto supera las menciones históricas de «no se ha generado ninguna imagen» (5.1, 6.2) y de generarla como paso pendiente (6.6). Tras subirla manualmente conviene comprobar cómo se ve la vista previa al compartir la URL.
- **Ajustes de GitHub (activados y verificados en el proceso de lanzamiento):** están activados y verificados: `description`; los 20 `topics` configurados; `homepage` con valor exacto `https://miura.srtgateway.ovh/help/`; *Private Vulnerability Reporting*; *Vulnerability alerts* (alertas de vulnerabilidades / Dependabot alerts); *Automated security fixes* (correcciones automáticas de seguridad / Dependabot security updates); y *Discussions*.
- **Captura real en el README (ya integrada):** la captura real se ha incorporado en `docs/assets/miura-panel-demo.png` sin edición ni modificación respecto a la captura original (PNG 1280×640, SHA-256 `43b94b7a669a3659019f9638bbd16a2d12fa6319eb7a7469c659428a65e11cc9`, verificado byte a byte con `cmp` y `sha256sum`). Está enlazada con ruta relativa en `README.md` y `README.en.md`, después del bloque de llamada a estrella/colaboración y antes de la sección de seguridad, con texto alternativo y una nota breve de que corresponde a la demo local con datos sintéticos. Esta integración se publica como commit local de documentación sobre `2efbb82` (el commit previo de enlaces a Issues y Discussions), que a su vez va sobre `origin/main` (`770fe87`); ambos forman commits locales posteriores a `770fe87` sin push.
