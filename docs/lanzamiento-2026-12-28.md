# Auditoría y preparación de lanzamiento público — 2026-12-28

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
- [ ] **Fase 3:** README ES/EN, `CONTRIBUTING`, `SECURITY`, `CODE_OF_CONDUCT`, `ROADMAP`, plantillas de issues/PR y marca.
- [ ] **Fase 4:** saneado de `AGENTS.md`/`CONTEXTO.md`, auditoría priorizada, materiales de lanzamiento/difusión y verificación final.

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
- `https://juanramonvf.github.io/miura-panel/`: HTTP 200, `text/html; charset=utf-8`.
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

- Commit de la fase: `chore(dist): add verified v1.0.52 installer and manifest example` (hash en el historial de git).
- Sin `git push`, sin creación de tags/releases y sin cambios en ajustes de GitHub.

## 4. Resultados de fases siguientes

### Fase 2 — requirements, CI/Dependabot y ejecución de tests

- **Commits de la fase:**
  - `9fd3bb06d281c6590aa9474b15d724fe4ad05882` — `ci: streamline PR validation and declare runtime requirement`.
  - Este commit — `test: skip node-based checks when node is unavailable and record test results` (modifica solo `tests/test_frontend_refresh.py` y este documento).
- **Cambios de CI/dependencias (commit `9fd3bb0`):**
  - Nuevo `requirements.txt` con la única dependencia runtime `psutil`; `.github/workflows/validate.yml` instala con `python -m pip install --disable-pip-version-check -r requirements.txt` (resto del archivo intacto).
  - `.github/workflows/ci.yml` limitado a `push` a `main`, `pull_request` a `main` y `workflow_dispatch`, sin ramas internas ni candidates hardcodeadas.
  - `.github/workflows/release.yml` sin trigger `pull_request`; se conservan `push` de tags `v*`, `workflow_dispatch` y todos los jobs/permisos/scripts (`publish_pages_only`, `path: workflow-source`, `python3 workflow-source/scripts/release/release_draft.py verify`).
  - Nuevo `.github/dependabot.yml` con actualizaciones mensuales de `github-actions` (`open-pull-requests-limit: 5`, sin auto-merge).
  - Validación YAML con `yaml.safe_load` en `ci.yml`, `pages-after-release.yml`, `release.yml`, `validate.yml` y `dependabot.yml`: exit 0. Triggers de `ci.yml` exactos (`push`/`pull_request` a `main` y `workflow_dispatch: None`); `release.yml` sin `pull_request` y con `push` y `workflow_dispatch`. `git diff --check`: exit 0.
- **Omisión limpia sin `node` (este commit):**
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

### Fase 3 — Pendiente

Pendiente (documentación pública, plantillas y marca).

### Fase 4 — Pendiente

Pendiente (saneado de guías, auditoría y materiales de lanzamiento).
