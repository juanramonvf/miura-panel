# AGENTS.md — Miura Panel

Guía operativa para agentes y colaboradores que trabajen en este repositorio. Léela junto con `CONTEXTO.md` y la documentación citada en él.

## 1. Propósito y ámbito

- **Miura Panel** (antes «Spanish Empire Panel»; se conservan los prefijos `sep`/`spanish-empire-panel` y los nombres de unidades y rutas por compatibilidad) es un panel para servidores Debian/Ubuntu con systemd.
- Ofrece una interfaz web HTTP de **solo lectura** con métricas del sistema (CPU/RAM/discos/SMART, Docker, servicios fallidos, APT, red/VPN, historial) y administración **opcional por HTTPS autenticado** (sesiones, CSRF, same-origin, allowlist, rate limit, recuperación SMTP, gestión de flota SSH, actualización local y gestión Docker opcional).
- El **instalador Bash es autocontenido** y admite los modos `--normal`, `--demo`, `--upgrade` y `--rollback [dir]`. El actualizador descarga por HTTPS un manifiesto JSON, verifica SHA-256 y `bash -n` del instalador. Las releases son inmutables en GitHub Releases y los manifiestos se publican en GitHub Pages (`https://juanramonvf.github.io/miura-panel/updates/stable.json`).
- Licencia **GPL v3** (`LICENSE`). La marca Miura está sujeta a `TRADEMARKS.md` (no cubierta por la GPL; las versiones modificadas deben identificarse como no oficiales).
- **Repositorio canónico en este entorno**: `/srv/opencode-projects/miura-panel`. Antes de tareas delegadas por SpaceBot/OpenCode, respeta las instrucciones globales, este `AGENTS.md` y `CONTEXTO.md`; reutiliza la sesión persistente del proyecto cuando aplique, no envíes mensajes a Telegram ni canales externos y no modifiques la configuración global de modelos o herramientas.

## 2. Stack y arquitectura

### Stack

- **Python 3** (la CI usa Python 3.12 en `ubuntu-24.04` y `ubuntu-24.04-arm`). Única dependencia Python externa en runtime: `psutil` (`sqlite3` es stdlib y solo se usa para backups consistentes de SQLite de contenedores).
- **No existe** `pyproject.toml`, `requirements*.txt`, `package.json`, `Makefile` ni bundler.
- **Bash** con `set -Eeuo pipefail` para instalador y build: `install-spanish-empire-panel.sh` (~2246 líneas) y `build-installer.sh`, que empaqueta una allowlist fija de 21 archivos en un tarball reproducible + base64 y genera sidecar `.sha256`.
- **Frontend estático sin build**: `index.html` (JS/CSS inline; contiene la versión visible e `installedAtLoad`), `admin.html`, `admin-login.html`, `admin-reset.html` y `sep-logo.png` en la raíz del repo, que el instalador copia a `/var/www/server-dashboard/assets/sep-logo.png`.

### Cuentas y separación de privilegios

- `www-data`: servidor web HTTP de solo lectura (`live.py`, puerto `DASHBOARD_PORT`, 8766 por defecto).
- `root`: solo colector (`collect.py`), broker Docker (`docker-action.py`, socket Unix `/run/server-dashboard/docker-action.sock`), updater y helper de trigger (`admin-update-trigger.py`, con `SO_PEERCRED` y opcode fijo `START\n` que solo inicia `server-dashboard-admin-local-update.service`).
- `sep-admin`: administración HTTPS (`admin-web.py`, puerto +1 = 8767 por defecto) y tareas SSH de flota (`admin-fleet.py`).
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
  - `server-dashboard-admin-local-update.service`.
  - `server-dashboard-admin-update-trigger.socket` y `server-dashboard-admin-update-trigger@.service`.
  - Opcionales Docker: `server-dashboard-docker-action.service`, `server-dashboard-docker-updates.service`/`.timer` (instaladas desactivadas por defecto).
  - Legacy gestionadas en rollback/uninstall: `server-dashboard-collect.service`/`.timer`.
- Entrypoints/alias instalados en `/usr/local/sbin`: `miura-panel-update` (y alias `spanish-empire-panel-update`), `miura-panel-admin-setup`, `miura-panel-fleet`, `miura-panel-fleet-docker`, `spanish-empire-panel-fleet-receiver`, `miura-panel-uninstall`, `server-dashboard-collect.py`, `server-dashboard-live.py`, `server-dashboard-admin.py`, `server-dashboard-docker-action.py`, `server-dashboard-docker-updates.py`, `server-dashboard-admin-update-trigger`.

## 3. Estructura del repositorio

| Ruta | Función |
|---|---|
| `install-spanish-empire-panel.sh` | Instalador Bash autocontenido (`--normal`, `--demo`, `--upgrade`, `--rollback`); define unidades, cuentas, permisos y despliegue. |
| `build-installer.sh` | Empaqueta la allowlist fija de 21 archivos en tarball reproducible + base64 y genera sidecar `.sha256`. Sin `MIURA_OUTPUT_DIR` escribe en `dist/`. |
| `live.py` | Servidor HTTP de solo lectura (`www-data`). |
| `collect.py` | Colector de métricas ejecutado por root. |
| `admin-web.py` | Servidor HTTPS de administración (`sep-admin`), sesiones, CSRF, allowlist, rate limit. |
| `admin-setup.py` | Configuración inicial de administración HTTPS y certificados. |
| `admin-fleet.py` | Tareas SSH de flota desde la administración (`sep-admin`). |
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
| `tests/` | 27 `test_*.py` (~236 métodos `test_` en conteo estático) y `tests/integration/systemd_tls_ssh.py`. |
| `scripts/ci/run_unittest.py` | Runner de tests con reporte sanitizado/redacción de secretos. |
| `scripts/release/` | `package_release.py`, `preflight_github_release.py`, `release_draft.py`, `validate_release_workflow_run.py`, `verify_published_release.py`, `build_pages_manifest.py`. |
| `.github/workflows/` | `validate.yml`, `ci.yml`, `release.yml`, `pages-after-release.yml`. |
| `dist/` | Instaladores y manifiestos históricos versionados hasta `v1.0.51` + ejemplos; **no incluye `v1.0.52`**. |
| `artifacts/` | Evidencias históricas `v1.0.47` y `v1.0.48` (`artifacts/e2e-v1.0.47/INFORME.md`, etc.). |
| `RELEASE_NOTES_v1.0.35.md` … `RELEASE_NOTES_v1.0.52.md` | Notas de versión. |
| `CHANGELOG.md` | Solo cubre `v1.0.48`–`v1.0.52`. |
| `README.md` | Instalación, administración diferida, actualización, pruebas, desinstalación, seguridad y Docker. |
| `docs/` | `release-migration.md`, `upgrade-v1.0.34-to-v1.0.44.md`, `development/`, `superpowers/`. |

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

Requiere pasar las rutas del paquete generado porque varios tests buscan por defecto `dist/install-spanish-empire-panel-v1.0.52.sh`, que **no está versionado en `dist/`**:

```sh
export MIURA_INSTALLER_PATH=/tmp/miura-release-package/install-spanish-empire-panel-v1.0.52.sh
export MIURA_MANIFEST_PATH=/tmp/miura-release-package/miura-panel-update-manifest.json
python3 scripts/ci/run_unittest.py --run --start-directory tests --report-file /tmp/miura-test-failures.txt

# Alternativa estándar con las mismas variables exportadas:
python3 -m unittest discover -s tests -v

# Tests focalizados:
python3 -m unittest tests.test_frontend_refresh tests.test_update_fixture -v
```

- `tests/test_frontend_refresh.py` usa `node -e` (`node:vm`): requiere `node` instalado (no declarado en manifiesto de dependencias). Comprueba que `installedAtLoad` de `index.html` coincide con `version.json`.
- Varios tests se omiten (`skipUnless`/`skipTest`) sin root, cuentas/grupos, systemd o instaladores históricos.

### Pruebas privilegiadas e integración

**Solo en CI o entorno aislado desechable; nunca en producción ni en el host de desarrollo sin autorización explícita:**

- CI ejecuta con `sudo` casos de `tests.test_web_service_permissions`, `tests.test_admin_https_bootstrap` (permisos identidad admin y `admin-status`), `tests.test_legacy_symlink_upgrade...test_foreign_owned_referent_is_rejected` y `tests.test_v1051_unit_state_metadata...test_rollback_restores_non_root_owner_and_group`, creando temporalmente cuentas/grupos (`sep-admin`, `miura-ssh-test`) con limpieza `trap` (ver `.github/workflows/validate.yml`).
- Integración systemd/TLS/SSH real: `tests/integration/systemd_tls_ssh.py` (requiere root, systemd activo, `openssl`, `curl`, `ssh`, `ssh-keygen`, `sshd`; crea usuario de prueba, unidades transitorias y claves efímeras en loopback; consulta la cabecera para variables exactas `SUDO_USER`, `MIURA_SSH_TEST_USER`, `MIURA_INSTALLER_PATH`).
- Prueba manual aislada documentada en README: `MIURA_ROOT_PREFIX=/tmp/miura-test-root bash <instalador-generado> --normal` (usa `systemctl --root`, no arranca ni modifica systemd del anfitrión; requiere prefijo temporal y limpieza posterior del `/tmp`).

### CI

`.github/workflows/validate.yml`: matriz nativa x86_64 (`ubuntu-24.04`) y ARM64 (`ubuntu-24.04-arm`), Python 3.12, `psutil`, `openssh-server`, `openssl`, `curl`, `python3-psutil`, `policy-rc.d` para bloquear arranque de servicios, compilación/sintaxis, `package_release.py`, suite completa con `MIURA_INSTALLER_PATH`/`MIURA_MANIFEST_PATH`, regresiones privilegiadas, integración systemd/TLS/SSH y CodeQL `security-extended` (Python). Artefactos de CI `miura-release-package-<arch>` con retención de 2 días.

### Flujo de release (NO ejecutar sin autorización expresa)

- Fuente de verdad de versión: `version.json` y `index.html` (etiqueta `vX.Y.Z` e `installedAtLoad='X.Y.Z'`, comprobado por `tests/test_frontend_refresh.py`); `CHANGELOG.md` y `RELEASE_NOTES_vX.Y.Z.md`.
- Tag anotado `vX.Y.Z` SemVer estricto (`^vX.Y.Z$`) sobre commit en `main` (ancestro de `origin/main`). La CI en tag exige `created == true` y coincidencia exacta con `version.json`.
- Workflows:
  - `ci.yml` (push/PR/dispatch; no publica).
  - `release.yml` (`Miura immutable release`): en tag ejecuta validate y preflight con `IMMUTABILITY_CHECK_TOKEN` verificando Release immutability y que no exista release/borrador previo; crea borrador con assets desde el artefacto x86_64 verificado, publica y exige `immutable == true`. También soporta `workflow_dispatch` de recuperación `publish_release` / `publish_pages_only` con `recovery_guard` restringido a repo oficial, `main`, tag SemVer ancestro, misma versión y diff vacío de entradas empaquetables entre tag y `main`.
  - `pages-after-release.yml` (`workflow_run` success de push de tag): publica manifiestos `stable.json` no descendentes y versionados inmutables en Pages, protegido por el entorno `github-pages`.
- Los scripts de `scripts/release/` solo se invocan en el flujo autorizado/CI (`preflight_github_release.py`, `release_draft.py`, `validate_release_workflow_run.py`, `verify_published_release.py`, `build_pages_manifest.py`).

## 5. Convenciones de código y documentación

- Módulos Python planos en la raíz; varios nombres llevan guiones (`admin-web.py`, `fleet-docker.py`, etc.) y los tests los cargan con `importlib.util.spec_from_file_location`: mantén nombres y entrypoints por compatibilidad.
- El código nuevo reciente usa `from __future__ import annotations`, type hints y docstrings; el código histórico es más compacto: sigue el estilo del archivo que toques, sin reformateos masivos ni refactorizaciones ajenas.
- Identificadores en inglés; mensajes de usuario/UI y documentación de usuario en español. Los comentarios/docstrings pueden estar en inglés en código existente; la documentación del proyecto va en español.
- Bash: `set -Eeuo pipefail`, validaciones fail-closed, comprobación de rutas permitidas, propietarios, modos y enlaces simbólicos/hardlinks (`O_NOFOLLOW`), escrituras atómicas (`temp` + `os.replace`), permisos explícitos y sin `eval` de entrada externa.
- Seguridad como requisito transversal: mínimo privilegio, allowlists en vez de listas negras, fail-closed ante configuración inválida, sin shell/argumentos/comandos arbitrarios desde HTTP/SSH/socket, verificación `SO_PEERCRED` en sockets privilegiados, HTTPS estricto sin credenciales en URL ni redirects fuera de origen aprobado, tamaños máximos en manifiestos/peticiones y redacción de secretos en logs y reportes.
- Compatibilidad heredada obligatoria: conservar alias `miura-panel-update`/`spanish-empire-panel-update`, nombres de unidades `server-dashboard-*`, rutas `/var/www/server-dashboard`, `/etc/server-dashboard.conf`, `/etc/spanish-empire-panel/`, `/var/lib/spanish-empire-panel-admin` y límites del actualizador antiguo (manifiesto ≤ 64 KiB; instalador ≤ 2 MiB por compatibilidad con v1.0.34; URL HTTPS y SHA-256 válidos).
- Toda corrección de bug/regresión debe acompañarse de un test de regresión en `tests/` y, si afecta a comportamiento, operación o seguridad, documentación en `docs/development/` (causa raíz, cambios, seguridad/compatibilidad, validación ejecutada con evidencia real y limitaciones conocidas). Nunca afirmes pruebas no ejecutadas ni inventes evidencia.
- Git (patrón observado, no regla formal escrita previa): trabajo en ramas de desarrollo/candidata o de feature (`development/vX.Y.Z-candidate`, `openclaw/...`) e integración a `main` mediante Pull Request con merge commit. Commits recientes en inglés imperativo/descriptivo (también hay históricos `feat:`/`fix:`/`docs:`). No cambies de rama, no hagas merge ni push salvo que la tarea lo pida expresamente. No hay `CONTRIBUTING.md` ni plantilla de PR.

## 6. Límites y prohibiciones

- **NO producción ni despliegues sin autorización explícita**: prohibido instalar/actualizar/desinstalar en hosts reales, reiniciar o tocar unidades systemd del host, crear/borrar usuarios o grupos reales, modificar sudoers, firewall (`nftables`/`ufw`/`iptables`), router, VPN, DNS, nginx, Docker de producción o servicios comerciales sin autorización expresa de la tarea. Miura por diseño **no toca firewall, DNS ni router**.
- **NO publicar ni hacer `git push`** (ni de ramas ni de tags), crear releases, subir assets, reemplazar tags ni re-subir artefactos de una versión ya publicada (releases inmutables en GitHub), ni tocar GitHub Pages manualmente fuera del flujo oficial. Tampoco cambiar de rama ni hacer merge sin petición expresa.
- **NO ejecutar en el host local** instaladores sin `MIURA_ROOT_PREFIX` en ruta temporal, ni pruebas privilegiadas/integración fuera de entornos aislados autorizados. Las salidas generadas por pruebas van a `/tmp` (preferiblemente `/tmp/opencode/...`), nunca ensuciando `dist/` o `artifacts/` salvo que la tarea pida actualizar evidencias/artefactos versionados.
- **NO leer, imprimir ni escribir secretos**, tokens, contraseñas, claves privadas, cookies o enlaces con credenciales en archivos, salidas, commits o logs (`.gitignore` ya excluye `.env*`, `*.pem`, `*.key`, `*.sqlite*`, etc.). No leer `/etc/spanish-empire-panel/admin.json`, claves SSH ni credenciales de otros servicios.
- **Alcance limitado al repositorio indicado**: no tocar otros proyectos (`/srv/mundopeke/...`, otros `/srv/opencode-projects/*`, Nextcloud, OpenClaw, Codex, Docker/nginx del host) ni worktrees ajenos (hay worktrees bajo `/home/juanra/.openclaw/worktrees/...` marcados `prunable`: no limpiarlos ni tocarlos).
- Tampoco usar `sudo` para pruebas salvo entorno aislado autorizado; no instalar paquetes en el host sin permiso.

## 7. Cómo registrar cambios

- **Cambios normales de código**: tests de regresión + entrada en `CHANGELOG.md` (sección de la versión correspondiente; si aún no existe sección para la próxima versión y la tarea implica preparar release, crearla con el formato `## vX.Y.Z`) + documentación en `docs/development/` cuando proceda. No edites `version.json` ni subas versión salvo que la tarea sea de versionado/release autorizada.
- **Cuando la tarea autorice preparar release `X.Y.Z`**: actualizar de forma consistente `version.json`, `index.html` (`vX.Y.Z` visible e `installedAtLoad`), `CHANGELOG.md`, crear `RELEASE_NOTES_vX.Y.Z.md` (con `vX.Y.Z` en las primeras 5 líneas y resumen de cambios/seguridad/compatibilidad) y la documentación afectada (`README.md` si cambian instalación, URLs o comportamiento; `docs/development/` para diseño). Verificar que no se incumple el límite de 2 MiB del instalador ni la allowlist de 21 archivos de `build-installer.sh` (si se añade un archivo nuevo que deba ir empaquetado, actualizar de forma coherente y autorizada `build-installer.sh` y los tests/manifiestos relacionados).
- **Evidencia real en el resumen final**: comandos ejecutados y resultado (código de salida / nº de tests / omisiones), distinguiendo lo no ejecutado por falta de root, systemd, `node` o red. Los documentos históricos en `docs/development/` o `artifacts/` pueden reflejar estados antiguos («not published», «candidate»): no reescribirlos para falsear historia, pero tampoco citarlos como estado actual.
