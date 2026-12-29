# AGENTS.md — Miura Panel

Guía operativa para agentes y colaboradores que trabajen en este repositorio. Léela junto con `CONTEXTO.md` y la documentación citada en él.

## 1. Propósito y ámbito

- **Miura Panel** (antes «Spanish Empire Panel»; se conservan los prefijos `sep`/`spanish-empire-panel` y los nombres de unidades y rutas por compatibilidad) es un panel para servidores Debian/Ubuntu con systemd.
- Ofrece una interfaz web HTTP de **solo lectura** con métricas del sistema (CPU/RAM/discos/SMART, Docker, servicios fallidos, APT, red/VPN, historial) y administración **opcional por HTTPS autenticado** (sesiones, CSRF, same-origin, allowlist, rate limit, recuperación SMTP, gestión de flota SSH, actualización local y gestión Docker opcional).
- El **instalador Bash es autocontenido** y admite los modos `--normal`, `--demo`, `--upgrade` y `--rollback [dir]`. El actualizador descarga por HTTPS un manifiesto JSON, verifica SHA-256 y `bash -n` del instalador. Las releases son inmutables en GitHub Releases y los manifiestos se publican en GitHub Pages (`https://juanramonvf.github.io/miura-panel/updates/stable.json`).
- Licencia **GPL v3** (`LICENSE`). La marca Miura está sujeta a `TRADEMARKS.md` (no cubierta por la GPL; las versiones modificadas deben identificarse como no oficiales).
- **Raíz del proyecto**: trabaja siempre sobre la raíz de este clon del repositorio (ruta canónica del proyecto en cada entorno). Respeta las instrucciones globales que apliquen, este `AGENTS.md`, `CONTEXTO.md` y `CONTRIBUTING.md`. Cuando una orquestación asigne una sesión persistente al proyecto, reutilízala; en tareas automatizadas no envíes mensajes a canales externos de mensajería ni modifiques la configuración global de modelos o herramientas.

## 2. Stack y arquitectura

### Stack

- **Python 3** (la CI usa Python 3.12 en `ubuntu-24.04` y `ubuntu-24.04-arm`). Única dependencia Python externa en runtime: `psutil` (declarada en `requirements.txt`; `sqlite3` es stdlib y solo se usa para backups consistentes de SQLite de contenedores).
- **No existe** `pyproject.toml`, `package.json`, `Makefile` ni bundler. `requirements.txt` solo contiene `psutil` y se instala con `python3 -m pip install -r requirements.txt` (recomendado en `.venv/`).
- **Bash** con `set -Eeuo pipefail` para instalador y build: `install-spanish-empire-panel.sh` (~2380 líneas) y `build-installer.sh`, que empaqueta una allowlist fija de 22 archivos (21 previos + `admin-fleet-trigger.py`; estado de la rama del issue #35 sobre `v1.0.54` publicado) en un tarball reproducible + base64 y genera sidecar `.sha256`.
- **Frontend estático sin build**: `index.html` (JS/CSS inline; contiene la versión visible e `installedAtLoad`), `admin.html`, `admin-login.html`, `admin-reset.html` y `sep-logo.png` en la raíz del repo, que el instalador copia a `/var/www/server-dashboard/assets/sep-logo.png`.

### Cuentas y separación de privilegios

- `www-data`: servidor web HTTP de solo lectura (`live.py`, puerto `DASHBOARD_PORT`, 8766 por defecto).
- `root`: solo colector (`collect.py`), broker Docker (`docker-action.py`, socket Unix `/run/server-dashboard/docker-action.sock`), updater y helpers de socket (`admin-update-trigger.py`, con `SO_PEERCRED` y opcode fijo `START\n` que solo inicia `server-dashboard-admin-local-update.service`; y `admin-fleet-trigger.py`, con `euid==0`, `SO_PEERCRED` uid de `sep-admin` y opcodes exactos `CHECK\n`/`UPDATE\n` que solo inician `server-dashboard-admin-fleet-check.service` o `server-dashboard-admin-fleet-update.service`).
- `sep-admin`: administración HTTPS (`admin-web.py`, puerto +1 = 8767 por defecto), tareas SSH de flota (`admin-fleet.py`) y ejecución de las unidades oneshot de lote web `check`/`update` (sin `sudo`, con `NoNewPrivileges=true` y `RestrictSUIDSGID=true`).
- `sep-fleet`: sin shell, con comando forzado SSH (`fleet-receiver.py` / `spanish-empire-panel-fleet-receiver`) y wrapper sudoers limitado (`fleet-docker.py`).

### Estado y persistencia

- Estado en archivos JSON/conf planos, sin base de datos propia ni broker de mensajes:
  - `/etc/server-dashboard.conf` (configuración `DASHBOARD_*`).
  - `/var/www/server-dashboard/` (`version.json`, `data.json`, `history.json`, `docker-updates.json`, `panel-update.json`, `admin-status.json`, etc.).
  - `/var/lib/server-dashboard/`, `/var/lib/spanish-empire-panel-admin/`, `/etc/spanish-empire-panel/` (`admin.json` con hash/salt PBKDF2-SHA256 de 510000 iteraciones, certificados, `docker-backups.json`), `/var/lib/miura-panel-status/`.
  - Backups en `/var/backups/server-dashboard/` y `/var/backups/miura-docker/`.
- Trabajos con ficheros JSON + locks (`fcntl` / locks en memoria), timers systemd (colector cada 60 s, Docker updates cada 1 h) y unidades oneshot.

### Integraciones externas

`systemd`/`systemctl` (`--root` en pruebas con `MIURA_ROOT_PREFIX`), `psutil`, APT (`apt list`, `apt-get -s upgrade`; `certbot` solo con consentimiento), `openssl`, Docker/Compose/`skopeo` opcionales, OpenSSH (`StrictHostKeyChecking=yes`, `known_hosts`, claves ed25519), SMTP (`smtplib`), HTTPS a GitHub Releases/Pages, `tailscale status --json` opcional y `smartctl` opcional (`DASHBOARD_SMART=0` lo desactiva).

### Unidades systemd y entrypoints

- Unidades principales definidas en `install-spanish-empire-panel.sh`:
  - `server-dashboard-web.service`, `server-dashboard-collector.service`/`.timer`.
  - `server-dashboard-admin.service` (no habilitada por defecto).
  - `server-dashboard-admin-fleet-check.service` y `server-dashboard-admin-fleet-update.service` (oneshot como `sep-admin`, sin `[Install]`, lanzadas bajo demanda por el helper root; `TimeoutStartSec=1800`/`7200`).
  - `server-dashboard-admin-fleet-trigger.socket` y `server-dashboard-admin-fleet-trigger@.service` (socket `/run/server-dashboard-admin-fleet-trigger/trigger.sock` `0660 root:sep-admin`; plantilla root con `NoNewPrivileges=true`, `RestrictSUIDSGID=true`, `SO_PEERCRED` en el helper; nueva en la rama del issue #35).
  - `server-dashboard-admin-local-update.service`.
  - `server-dashboard-admin-update-trigger.socket` y `server-dashboard-admin-update-trigger@.service`.
  - Opcionales Docker: `server-dashboard-docker-action.service`, `server-dashboard-docker-updates.service`/`.timer` (instaladas desactivadas por defecto).
  - Legacy gestionadas en rollback/uninstall: `server-dashboard-collect.service`/`.timer`.
- Entrypoints/alias instalados en `/usr/local/sbin`: `miura-panel-update` (y alias `spanish-empire-panel-update`), `miura-panel-admin-setup`, `miura-panel-fleet`, `miura-panel-fleet-docker`, `spanish-empire-panel-fleet-receiver`, `miura-panel-uninstall`, `server-dashboard-collect.py`, `server-dashboard-live.py`, `server-dashboard-admin.py`, `server-dashboard-docker-action.py`, `server-dashboard-docker-updates.py`, `server-dashboard-admin-update-trigger`, `server-dashboard-admin-fleet-trigger` (`0750 root:root`, solo en `/usr/local/sbin`, no va al webroot).

## 3. Estructura del repositorio

| Ruta | Función |
|---|---|
| `install-spanish-empire-panel.sh` | Instalador Bash autocontenido (`--normal`, `--demo`, `--upgrade`, `--rollback`); define unidades, cuentas, permisos y despliegue. |
| `build-installer.sh` | Empaqueta la allowlist fija de 22 archivos en tarball reproducible + base64 y genera sidecar `.sha256`. Sin `MIURA_OUTPUT_DIR` escribe en `dist/`. |
| `live.py` | Servidor HTTP de solo lectura (`www-data`). |
| `collect.py` | Colector de métricas ejecutado por root. |
| `admin-web.py` | Servidor HTTPS de administración (`sep-admin`), sesiones, CSRF, allowlist, rate limit. |
| `admin-setup.py` | Configuración inicial de administración HTTPS y certificados. |
| `admin-fleet.py` | Tareas SSH de flota desde la administración (`sep-admin`), `job.json`/historial/locks y reconciliación con `job.lock` (`0600`). |
| `admin-fleet-trigger.py` | Helper root de socket para lotes web de flota (`SO_PEERCRED` uid `sep-admin`, opcodes fijos `CHECK\n`/`UPDATE\n`); alias `server-dashboard-admin-fleet-trigger` en `/usr/local/sbin` (solo en la rama del issue #35). |
| `fleet.py` | CLI de flota (`miura-panel-fleet`), gestión de sudoers/allowlist. |
| `fleet-docker.py` | Wrapper sudoers limitado para operaciones Docker de flota. |
| `fleet-receiver.py` | Receptor SSH con comando forzado (`sep-fleet`). |
| `docker-action.py` | Broker Docker por socket Unix (`root`). |
| `docker-updates.py` | Comprobador/actualizador Docker (timer opcional). |
| `update.py` | Actualizador HTTPS con manifiesto JSON, SHA-256 y `bash -n`. |
| `upgrade_state.py` | Estado de upgrades/rollback: snapshot sellado, metadatos, unidades gestionadas. |
| `network_access.py` | Política de red/allowlist CIDR fail-closed. |
| `miura-uninstall.py` | Desinstalador conservador por manifiesto de propiedad/hashes. |
| `admin-update-trigger.py` | Helper de trigger con `SO_PEERCRED` y opcode fijo `START\n`. |
| `version.json` | Fuente de verdad de la versión (`{"version": "X.Y.Z"}`). |
| `index.html`, `admin.html`, `admin-login.html`, `admin-reset.html`, `sep-logo.png` | Frontend estático sin build. |
| `tests/` | 31 `test_*.py` (296 métodos `test_` en conteo estático) y `tests/integration/systemd_tls_ssh.py`. Incluye `tests/test_admin_fleet_web_actions.py` (32 tests del issue #35: helper root, socket, unidades, reconciliación y UI). |
| `scripts/ci/run_unittest.py` | Runner de tests con reporte sanitizado/redacción de secretos. |
| `scripts/release/` | `package_release.py`, `preflight_github_release.py`, `release_draft.py`, `validate_release_workflow_run.py`, `verify_published_release.py`, `build_pages_manifest.py`. |
| `.github/` | Workflows (`validate.yml`, `ci.yml`, `release.yml`, `pages-after-release.yml`), `dependabot.yml`, `ISSUE_TEMPLATE/` (`bug_report.yml`, `feature_request.yml`, `config.yml`) y `pull_request_template.md`. |
| `dist/` | Instaladores y manifiestos históricos versionados hasta `v1.0.51` + ejemplos; incluye `install-spanish-empire-panel-v1.0.52.sh` (+`.sha256`) y `miura-panel-update-manifest.v1.0.52.example.json` (+`.sha256`), verificados byte a byte con el release oficial `v1.0.52`, los 4 artefactos de `v1.0.53` (`install-spanish-empire-panel-v1.0.53.sh` +`.sha256`, `miura-panel-update-manifest.v1.0.53.example.json` +`.sha256`), verificados byte a byte con el asset oficial publicado en GitHub Releases `v1.0.53` (instalador SHA-256 `00b5a6dbdc4bf00b70fd4f7024c9f3ba792714b7fda92019cb8071691a91fa3a`), y los 4 artefactos de `v1.0.54` (`install-spanish-empire-panel-v1.0.54.sh` +`.sha256`, `miura-panel-update-manifest.v1.0.54.example.json` +`.sha256`), correspondientes a la release publicada `v1.0.54` (instalador `1846928` bytes, SHA-256 `5497fa4c20a9116e32999884aba61432d0cac3239936a4527628e83f604f8677`). Este PR sobre `v1.0.54` no modifica `dist/`. Ejemplos de manifiesto: genérico `miura-panel-update-manifest.example.json` (`v1.0.35`), `.v1.0.36`–`.v1.0.50` y `.v1.0.52`–`.v1.0.54` (no hay ejemplo `.v1.0.51`). |
| `artifacts/` | Evidencias históricas `v1.0.47` y `v1.0.48` (`artifacts/e2e-v1.0.47/INFORME.md`, etc.). |
| `RELEASE_NOTES_v1.0.35.md` … `RELEASE_NOTES_v1.0.54.md` | Notas de versión. |
| `CHANGELOG.md` | Cubre `v1.0.48`–`v1.0.54`, con nota que enlaza las notas de versión anteriores (`v1.0.35`–`v1.0.47`). |
| `README.md`, `README.en.md` | Guía completa en español e inglés: instalación, demo local, administración diferida, actualización, pruebas, desinstalación, seguridad y Docker. |
| `CONTRIBUTING.md` | Flujo de contribución, entorno, dos modos de tests, límites del entorno y reglas de seguridad/compatibilidad. |
| `SECURITY.md` | Modelo de seguridad y reporte privado de vulnerabilidades (ES/EN). |
| `CODE_OF_CONDUCT.md` | Normas de convivencia del proyecto. |
| `ROADMAP.md` | Prioridades propuestas sin fechas ni compromisos (incluye la corrección publicada de acciones web de flota y la deuda de diseño del issue #35). |
| `requirements.txt` | Única dependencia Python externa: `psutil`. |
| `docs/` | `release-migration.md`, `upgrade-v1.0.34-to-v1.0.44.md`, `development/`, `superpowers/`, `lanzamiento-2026-12-28.md`. |

## 4. Comandos de desarrollo, validación, pruebas y release

No hay linter, formateador ni type checker configurado en el proyecto: no inventes `ruff`, `black`, `shellcheck` o `mypy` como comandos del proyecto.

### Validaciones estáticas usadas en CI/docs

```sh
python3 -m py_compile <archivos modificados>     # o python3 -m compileall -q . (genera __pycache__ ignorado por git)
for file in ./*.sh; do bash -n "$file"; done
git diff --check
```

### Empaquetado (en directorio temporal FUERA del checkout)

Recomendado para no ensuciar `dist/`:

```sh
python3 scripts/release/package_release.py \
  "$(python3 -c 'import json;print(json.load(open("version.json"))["version"])')" \
  /tmp/miura-release-package
```

- El directorio de salida debe no existir o estar vacío. Genera `install-spanish-empire-panel-v<ver>.sh`, `.sha256`, `miura-panel-update-manifest.json` (+ `.sha256`) y `RELEASE_NOTES.md`.
- Exige `RELEASE_NOTES_v<ver>.md` mencionando `v<ver>` en las primeras 5 líneas, instalador ≤ 2 MiB (compatibilidad con el actualizador v1.0.34) y cada archivo ≤ 8 MiB.
- Verifica sidecar SHA-256, `bash -n`, payload byte a byte con la fuente y allowlist exacta, versión embebida, instalaciones `--demo` y `--upgrade` aisladas con `MIURA_ROOT_PREFIX` temporal y `systemd-analyze verify`.
- Solo build sin validación completa: `MIURA_OUTPUT_DIR=/tmp/miura-build bash build-installer.sh` (sin `MIURA_OUTPUT_DIR` escribe en `dist/`; no usarlo así en pruebas locales).
- Candidatos: `python3 scripts/release/package_release.py <versión_superior> <dir_fuera_del_checkout> --candidate` (genera `candidate.json`); nunca publicar desde candidatas.

### Suite de tests

Entorno: `python3 -m venv .venv && . .venv/bin/activate && python3 -m pip install -r requirements.txt` (`psutil`); hace falta historia git completa (sin `--depth 1`, porque `tests/test_release_artifacts.py` consulta `git show b262303b7c891a667eb6ade550d623ab94558ea1:update.py`); `bash`, `sha256sum` y `systemd-analyze` para empaquetado. `node` es opcional en local: `tests/test_frontend_refresh.py` usa `require_node()` y omite limpiamente **solo** las 10 pruebas JavaScript cuando falta `node`; los 3 tests estáticos de HTML se ejecutan siempre.

Hay dos modos de ejecución:

1. **Modo paquete propio (recomendado si modificas código o fuentes del payload)**: empaqueta con `package_release.py` en un directorio temporal vacío fuera del checkout y exporta las rutas del paquete generado; así `test_payload_archive...` compara contra tu código actual y no contra el instalador fijado de `dist/`:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 scripts/release/package_release.py \
  "$(python3 -c 'import json;print(json.load(open("version.json"))["version"])')" \
  /tmp/miura-release-package
export MIURA_INSTALLER_PATH=/tmp/miura-release-package/install-spanish-empire-panel-v1.0.54.sh
export MIURA_MANIFEST_PATH=/tmp/miura-release-package/miura-panel-update-manifest.json
PYTHONDONTWRITEBYTECODE=1 python3 scripts/ci/run_unittest.py --run --start-directory tests --report-file /tmp/miura-test-failures.txt
# Alternativa estándar con las mismas variables exportadas:
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
# Tests focalizados:
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_frontend_refresh tests.test_update_fixture -v
```

2. **Modo artefactos fijados en `dist/` (sin variables `MIURA_*`)**: los tests localizan `dist/install-spanish-empire-panel-v1.0.54.sh` y `dist/miura-panel-update-manifest.v1.0.54.example.json`. Es útil para validar los artefactos publicados fijados en `dist/`, pero **no** para probar fuentes modificadas sin exportar `MIURA_*` (fallaría aunque el cambio sea correcto):

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v \
  tests.test_release_artifacts.ReleaseArtifactTests.test_sha256_and_legacy_manifest_contract \
  tests.test_release_artifacts.ReleaseArtifactTests.test_payload_archive_is_complete_safe_and_matches_sources
```

- En sistemas de archivos montados con `nosuid` (común en LXC/contenedores) el instalador aborta en `chmod 2770` (`install-spanish-empire-panel.sh:1327`, `EPERM`) y los tests del instalador fallan por entorno. **Nunca** lo «soluciones» con `sudo`, modificando permisos del host ni falsificando `chmod`: usa una VM/runner con filesystem sin `nosuid` o el subconjunto de tests no-instalador documentado en `docs/lanzamiento-2026-12-28.md`.
- Varios tests se omiten (`skipUnless`/`skipTest`) sin root, cuentas/grupos, systemd o instaladores históricos.

### Pruebas privilegiadas e integración

**Solo en CI o entorno aislado desechable (VM); nunca en producción ni en el host de desarrollo sin autorización explícita:**

- CI ejecuta con `sudo` casos de `tests.test_web_service_permissions`, `tests.test_admin_https_bootstrap` (permisos identidad admin y `admin-status`), `tests.test_legacy_symlink_upgrade...test_foreign_owned_referent_is_rejected` y `tests.test_v1051_unit_state_metadata...test_rollback_restores_non_root_owner_and_group`, creando temporalmente cuentas/grupos (`sep-admin`, `miura-ssh-test`) con limpieza `trap` (ver `.github/workflows/validate.yml`).
- Integración systemd/TLS/SSH real: `tests/integration/systemd_tls_ssh.py` (requiere root, systemd activo, `openssl`, `curl`, `ssh`, `ssh-keygen`, `sshd`; crea usuario de prueba, unidades transitorias y claves efímeras en loopback; consulta la cabecera para variables exactas `SUDO_USER`, `MIURA_SSH_TEST_USER`, `MIURA_INSTALLER_PATH`).
- Prueba manual aislada documentada en README: `MIURA_ROOT_PREFIX=/tmp/miura-test-root bash <instalador-generado> --normal` (usa `systemctl --root`, no arranca ni modifica systemd del anfitrión; requiere prefijo temporal y limpieza posterior del `/tmp`).

### CI

- `.github/workflows/validate.yml`: matriz nativa x86_64 (`ubuntu-24.04`) y ARM64 (`ubuntu-24.04-arm`), Python 3.12, instalación con `python -m pip install --disable-pip-version-check -r requirements.txt` (`psutil`), `openssh-server`, `openssl`, `curl`, `python3-psutil`, `policy-rc.d` para bloquear arranque de servicios, compilación/sintaxis, `package_release.py`, suite completa con `MIURA_INSTALLER_PATH`/`MIURA_MANIFEST_PATH`, regresiones privilegiadas, integración systemd/TLS/SSH y CodeQL `security-extended` (Python). Artefactos de CI `miura-release-package-<arch>` con retención de 2 días.
- `.github/workflows/ci.yml` (`Miura CI`): se dispara en `push` y `pull_request` a `main` y en `workflow_dispatch`; delega en `validate.yml`.
- `.github/workflows/release.yml` (`Miura immutable release`): **no** se dispara en `pull_request` (evita duplicar la matriz/CodeQL en cada PR); solo en `push` de tags `v*` y en `workflow_dispatch` de recuperación (`publish_release` / `publish_pages_only`).
- `.github/dependabot.yml`: PRs mensuales de `github-actions` agrupados en un único PR (límite 5, sin auto-merge) para evitar desajustes entre acciones relacionadas como `codeql-action/init` y `analyze`. Mantén el pinning de actions por SHA: nunca pongas tags sin SHA para actions nuevas.
- `.github/workflows/pages-after-release.yml` (`workflow_run` success de push de tag): publica manifiestos `stable.json` no descendentes y versionados inmutables en Pages, protegido por el entorno `github-pages`.

### Flujo de release (NO ejecutar sin autorización expresa)

- Fuente de verdad de versión: `version.json` y `index.html` (etiqueta `vX.Y.Z` e `installedAtLoad='X.Y.Z'`, comprobado por `tests/test_frontend_refresh.py`); `CHANGELOG.md` y `RELEASE_NOTES_vX.Y.Z.md`.
- Tag anotado `vX.Y.Z` SemVer estricto (`^vX.Y.Z$`) sobre commit en `main` (ancestro de `origin/main`). La CI en tag exige `created == true` y coincidencia exacta con `version.json`.
- `release.yml`: en tag ejecuta validate y preflight con `IMMUTABILITY_CHECK_TOKEN` verificando Release immutability y que no exista release/borrador previo; crea borrador con assets desde el artefacto x86_64 verificado, publica y exige `immutable == true`. También soporta `workflow_dispatch` de recuperación con `recovery_guard` restringido a repo oficial, `main`, tag SemVer ancestro, misma versión y diff vacío de entradas empaquetables entre tag y `main`.
- Los scripts de `scripts/release/` solo se invocan en el flujo autorizado/CI (`preflight_github_release.py`, `release_draft.py`, `validate_release_workflow_run.py`, `verify_published_release.py`, `build_pages_manifest.py`).

## 5. Convenciones de código y documentación

- Módulos Python planos en la raíz; varios nombres llevan guiones (`admin-web.py`, `fleet-docker.py`, etc.) y los tests los cargan con `importlib.util.spec_from_file_location`: mantén nombres y entrypoints por compatibilidad.
- El código nuevo reciente usa `from __future__ import annotations`, type hints y docstrings; el código histórico es más compacto: sigue el estilo del archivo que toques, sin reformateos masivos ni refactorizaciones ajenas.
- Identificadores en inglés; mensajes de usuario/UI y documentación de usuario en español. Los comentarios/docstrings pueden estar en inglés en código existente; la documentación del proyecto va en español (con `README.en.md` como guía completa en inglés).
- Bash: `set -Eeuo pipefail`, validaciones fail-closed, comprobación de rutas permitidas, propietarios, modos y enlaces simbólicos/hardlinks (`O_NOFOLLOW`), escrituras atómicas (`temp` + `os.replace`), permisos explícitos y sin `eval` de entrada externa.
- Seguridad como requisito transversal: mínimo privilegio, allowlists en vez de listas negras, fail-closed ante configuración inválida, sin shell/argumentos/comandos arbitrarios desde HTTP/SSH/socket, verificación `SO_PEERCRED` en sockets privilegiados, HTTPS estricto sin credenciales en URL ni redirects fuera de origen aprobado, tamaños máximos en manifiestos/peticiones y redacción de secretos en logs y reportes. Las sesiones persistentes en `StateDirectory` (`sessions.json` `0600` atómico) no guardan tokens de sesión ni CSRF en claro (solo digest SHA-256 y caducidad; CSRF por HMAC con clave `0600`), y cualquier cambio futuro en sesiones debe conservar la revocación persistida, la poda/límite de 1000 sesiones y la doble guarda CSRF (`allowed_origin` + `X-SEP-CSRF`).
- Compatibilidad heredada obligatoria: conservar alias `miura-panel-update`/`spanish-empire-panel-update`, nombres de unidades `server-dashboard-*`, rutas `/var/www/server-dashboard`, `/etc/server-dashboard.conf`, `/etc/spanish-empire-panel/`, `/var/lib/spanish-empire-panel-admin` y límites del actualizador antiguo (manifiesto ≤ 64 KiB; instalador ≤ 2 MiB por compatibilidad con v1.0.34; URL HTTPS y SHA-256 válidos).
- Toda corrección de bug/regresión debe acompañarse de un test de regresión en `tests/` y, si afecta a comportamiento, operación o seguridad, documentación en `docs/development/` (causa raíz, cambios, seguridad/compatibilidad, validación ejecutada con evidencia real y limitaciones conocidas). Nunca afirmes pruebas no ejecutadas ni inventes evidencia.
- Git: trabajo en ramas de feature/fix (`feat/...`, `fix/...`, `docs/...`, o ramas `development/vX.Y.Z-candidate` al preparar candidatas) e integración a `main` mediante Pull Request con merge commit (ver `CONTRIBUTING.md`). Commits recientes en inglés imperativo/descriptivo (también hay históricos `feat:`/`fix:`/`docs:`). No cambies de rama, no hagas merge ni push salvo que la tarea lo pida expresamente.

## 6. Límites y prohibiciones

- **NO producción ni despliegues sin autorización explícita**: prohibido instalar/actualizar/desinstalar en hosts reales, reiniciar o tocar unidades systemd del host, crear/borrar usuarios o grupos reales, modificar sudoers, firewall (`nftables`/`ufw`/`iptables`), router, VPN, DNS, nginx, Docker de producción o servicios comerciales sin autorización expresa de la tarea. Miura por diseño **no toca firewall, DNS ni router**.
- **NO publicar ni hacer `git push`** (ni de ramas ni de tags), crear releases, subir assets, reemplazar tags ni re-subir artefactos de una versión ya publicada (releases inmutables en GitHub), ni tocar GitHub Pages manualmente fuera del flujo oficial. Tampoco cambiar de rama ni hacer merge sin petición expresa. Un tag/release publicado **nunca** se reemplaza.
- **NO modificar** `install-spanish-empire-panel.sh`, `build-installer.sh` ni las 22 fuentes empaquetables (`admin-fleet-trigger.py` es el fichero 22 en esta rama) salvo tarea de código o versionado autorizada: preserva la integridad respecto a las releases publicadas `v1.0.53` (`dist/install-spanish-empire-panel-v1.0.53.sh` es byte a byte el asset oficial, SHA-256 `00b5a6dbdc4bf00b70fd4f7024c9f3ba792714b7fda92019cb8071691a91fa3a`) y `v1.0.52` (`dist/install-spanish-empire-panel-v1.0.52.sh` es byte a byte el artefacto oficial), y mantén `dist/` sin cambios en PRs de código sobre `v1.0.54` publicado (los 4 artefactos de `v1.0.54` en `dist/` corresponden a la release publicada; un PR normal no reescribe `dist/`). Si en una tarea futura autorizada se añade o retira un archivo del payload, actualiza de forma coherente las tres listas: `FILES` en `build-installer.sh`, `ALLOWED` en `scripts/release/package_release.py` y `EXPECTED_PAYLOAD` en `tests/test_release_artifacts.py`, además de sus tests.
- **NO conceder sudoers a `sep-admin` ni quitar `NoNewPrivileges`** (ni `RestrictSUIDSGID`) como solución a acciones web: no hay `sudo` en `admin-web.py` ni en `admin-fleet.py`. En el estado de esta rama (issue #35, sobre `v1.0.54` publicado), `check` y `update-all` pasan por el socket root fijo `server-dashboard-admin-fleet-trigger` con `SO_PEERCRED`, opcodes constantes `CHECK\n`/`UPDATE\n` y dos unidades oneshot como `sep-admin` con hardening; `admin-web.py` no conoce nombres de unidades ni usa `systemctl`/`subprocess` para estas acciones. `primary` (cambio de rol) sigue rechazado con HTTP 400 y solo por consola salvo decisión futura documentada en el issue #35. `update-local`/`update-check` funcionan sin privilegios. Tampoco se usa `sudo` en pruebas salvo entorno aislado autorizado.
- **NO ejecutar en el host local** instaladores sin `MIURA_ROOT_PREFIX` en ruta temporal, ni pruebas privilegiadas/integración fuera de entornos aislados autorizados. Las salidas generadas por pruebas van a `/tmp` (subdirectorio temporal propio fuera del checkout, p. ej. `/tmp/miura-...`), nunca ensuciando `dist/` o `artifacts/` salvo que la tarea pida actualizar evidencias/artefactos versionados.
- **NO leer, imprimir ni escribir secretos**, tokens, contraseñas, claves privadas, cookies o enlaces con credenciales en archivos, salidas, commits o logs (`.gitignore` ya excluye `.env*`, `*.pem`, `*.key`, `*.sqlite*`, etc.). No leer `/etc/spanish-empire-panel/admin.json`, claves SSH ni credenciales de otros servicios.
- **Alcance limitado al repositorio indicado**: no tocar otros proyectos del mismo servidor, servicios del sistema (proxy web, contenedores, DNS, almacenamiento en red, orquestadores de agentes ni servicios comerciales) ni worktrees ubicados fuera de este clon (incluidos worktrees antiguos marcados `prunable`: no limpiarlos ni tocarlos sin autorización explícita del propietario).
- Tampoco usar `sudo` para pruebas salvo entorno aislado autorizado; no instalar paquetes en el host sin permiso.

## 7. Cómo registrar cambios

- **Cambios normales (PR)**: tests de regresión en `tests/` + entrada en `CHANGELOG.md` bajo una sección `## Unreleased` al principio (sin tocar `version.json` ni la versión visible de `index.html`; el mantenedor la renombra a `## vX.Y.Z` al preparar release) + documentación en `docs/development/` si afecta a comportamiento, operación o seguridad (causa raíz, cambios, seguridad/compatibilidad, validación ejecutada y limitaciones conocidas). Sigue `CONTRIBUTING.md`.
- **Cuando la tarea autorice preparar release `X.Y.Z`**: renombrar/crear la sección `## vX.Y.Z` en `CHANGELOG.md` y actualizar de forma consistente `version.json`, `index.html` (`vX.Y.Z` visible e `installedAtLoad`), `RELEASE_NOTES_vX.Y.Z.md` (con `vX.Y.Z` en las primeras 5 líneas y resumen de cambios/seguridad/compatibilidad) y la documentación afectada (`README.md` y `README.en.md` si cambian instalación, URLs o comportamiento; `docs/development/` para diseño). Sincronizar `dist/` **solo** si la release lo decide explícitamente, construyendo desde las fuentes exactas del tag/commit de release y verificando su SHA-256 contra los artefactos oficiales. Verificar que no se incumple el límite de 2 MiB del instalador ni la allowlist de 22 archivos de `build-installer.sh` (en esta rama; 21 en `v1.0.54` publicado).
- **Evidencia real en el resumen final**: comandos ejecutados y resultado (código de salida / nº de tests / omisiones), distinguiendo lo no ejecutado por falta de root, systemd, `node` o red. Los documentos históricos en `docs/development/` o `artifacts/` pueden reflejar estados antiguos («not published», «candidate»): no reescribirlos para falsear historia, pero tampoco citarlos como estado actual.
