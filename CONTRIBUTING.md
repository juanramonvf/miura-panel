# Contribuir a Miura Panel

Gracias por tu interés en mejorar Miura Panel. Se agradecen los informes de errores reproducibles, las correcciones pequeñas y bien probadas y las propuestas de mejora con un caso de uso claro. Antes de participar, consulta el [Código de Conducta](CODE_OF_CONDUCT.md) y, si has encontrado una vulnerabilidad, sigue el procedimiento privado de [SECURITY.md](SECURITY.md) en lugar de abrir un issue público.

## Flujo de trabajo

- Haz un fork del repositorio y crea una rama corta y con un propósito desde `main` (por ejemplo `fix/...`, `docs/...` o `test/...`).
- Mantén cada cambio acotado a un problema concreto. No mezcles refactorizaciones amplias con correcciones funcionales.
- Envía un Pull Request contra `main` usando la plantilla del repositorio. CI (`Miura CI`) ejecuta la validación en `ubuntu-24.04` (x86_64) y `ubuntu-24.04-arm` (ARM64).
- **No** modifiques `version.json` ni la versión visible de `index.html` en un PR normal, y no crees tags ni publishes releases. El versionado y la publicación son responsabilidad del mantenedor.
- No hagas `push` de tags ni intentes publicar desde PRs o builds candidatas.

## Entorno de desarrollo

Requisitos locales:

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
```

- `requirements.txt` contiene la única dependencia Python de runtime, `psutil` (en Debian/Ubuntu también existe como `python3-psutil`).
- Clona el repositorio con historia git completa (`git clone` normal; **no** uses `--depth 1`). `tests/test_release_artifacts.py` consulta `git show b262303b7c891a667eb6ade550d623ab94558ea1:update.py` para comprobar el contrato del actualizador antiguo `v1.0.34`.
- Para empaquetar y validar instaladores hacen falta `bash`, `sha256sum` y `systemd-analyze`.
- `node` es opcional: las 10 pruebas JavaScript de `tests/test_frontend_refresh.py` se omiten limpiamente si no está instalado; las 3 comprobaciones estáticas de HTML siguen ejecutándose.

## Construir paquete y ejecutar tests

Hay dos modos. Elige según lo que estés tocando:

### Modo 1: paquete propio (recomendado si modificas código o fuentes del payload)

`scripts/release/package_release.py` construye el instalador y el manifiesto a partir de las fuentes actuales. El directorio de salida debe no existir o estar vacío; para `--candidate` la versión debe ser SemVer superior a `version.json` y la salida debe quedar fuera del checkout.

```sh
PYTHONDONTWRITEBYTECODE=1 python3 scripts/release/package_release.py \
  "$(python3 -c 'import json;print(json.load(open("version.json"))["version"])')" \
  /tmp/miura-pkg-local
export MIURA_INSTALLER_PATH=/tmp/miura-pkg-local/install-spanish-empire-panel-v1.0.52.sh
export MIURA_MANIFEST_PATH=/tmp/miura-pkg-local/miura-panel-update-manifest.json
PYTHONDONTWRITEBYTECODE=1 python3 scripts/ci/run_unittest.py --run --start-directory tests \
  --report-file /tmp/miura-test-failures.txt
# Alternativa equivalente sin runner de CI:
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

Sin `MIURA_INSTALLER_PATH`/`MIURA_MANIFEST_PATH`, varios tests comparan el instalador de `dist/` con las fuentes; si has tocado fuentes empaquetables fallarán aunque tu cambio sea correcto. El modo release normal de `package_release.py` ejecuta además `test_demo_install` (`--demo` y `--upgrade` en prefijo temporal), que requiere un sistema de archivos que permita setgid y `systemd-analyze`.

### Modo 2: artefactos fijados en `dist/` (sin variables `MIURA_*`)

Los archivos `dist/install-spanish-empire-panel-v1.0.52.sh` y `dist/miura-panel-update-manifest.v1.0.52.example.json` están versionados. Sin variables `MIURA_*` puedes validar esos artefactos:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v \
  tests.test_release_artifacts.ReleaseArtifactTests.test_sha256_and_legacy_manifest_contract \
  tests.test_release_artifacts.ReleaseArtifactTests.test_payload_archive_is_complete_safe_and_matches_sources
```

Este modo sirve para verificar `dist/`, no para probar cambios en código o fuentes del payload.

## Límites del entorno de pruebas (`nosuid`, `node`, root)

- En sistemas de archivos montados con `nosuid` (habitual en algunos LXC/contenedores) el instalador falla en `chmod 2770 "$PREFS_DIR"` (`install-spanish-empire-panel.sh:1327`) con `EPERM` («Operación no permitida»), también en instaladores históricos. Para `--normal` o `--demo`, incluido `MIURA_ROOT_PREFIX` temporal, hace falta un sistema de archivos que permita setgid. La demo directa con `live.py` sí funciona en `nosuid`.
- Sin `node`, `tests/test_frontend_refresh.py` da 13 pruebas: 3 OK, 10 skipped y 0 fallos.
- Resultados reales registrados en este repositorio: la suite completa sin `MIURA_*` en un host no-root con `nosuid` y sin `node` ejecutó 236 tests con 22 skipped y 85 fallos/errores; los 85 se revisaron uno a uno y correspondían todos a `EPERM` en `chmod 2770`/setgid, sin fallos de otra causa. Un subconjunto reproducible de 96 tests sin dependencia del instalador, setgid o `node` pasó en verde (`OK (skipped=8)`); el comando exacto y los resultados están en [docs/lanzamiento-2026-12-28.md](docs/lanzamiento-2026-12-28.md).
- Los tests privilegiados con `sudo` y la integración `tests/integration/systemd_tls_ssh.py` se ejecutan **solo** en CI o en VMs aisladas desechables. Nunca los ejecutes en producción ni en equipos con datos reales sin autorización explícita.

## Convenciones de código

- Sigue el estilo del archivo que toques; no hagas reformateos masivos ni refactorizaciones ajenas al cambio.
- En código Python nuevo usa `from __future__ import annotations`, type hints y docstrings claros. Varios módulos tienen guiones en el nombre (`admin-web.py`, `fleet-docker.py`, etc.) y los tests los cargan con `importlib.util.spec_from_file_location`: no renombres archivos ni entrypoints.
- Identificadores en inglés; mensajes de usuario y documentación en español.
- Bash: `set -Eeuo pipefail`, validaciones fail-closed, comprobación de rutas permitidas, propietarios, modos y enlaces simbólicos/hardlinks (`O_NOFOLLOW`), escrituras atómicas y permisos explícitos, sin `eval` de entrada externa.
- Frontend estático sin build (`index.html`, `admin*.html`): mantén el JavaScript y CSS inline coherentes con el resto del archivo.

## Reglas no negociables de seguridad y compatibilidad

- Mínimo privilegio: `www-data` (HTTP solo lectura), `sep-admin` (HTTPS administrativo), `sep-fleet` (receptor SSH con comando forzado) y `root` solo en colector/broker/updater. **Nunca** añadas reglas sudoers para `sep-admin` ni quites `NoNewPrivileges` u `RestrictSUIDSGID` para «arreglar» botones web.
- Allowlist CIDR fail-closed; sin shell, comandos o argumentos arbitrarios desde HTTP/SSH/socket; sockets privilegiados con `SO_PEERCRED` y opcode fijo; HTTPS estricto y verificación SHA-256; redacción de secretos en logs y reportes.
- Conserva alias y compatibilidad heredada: `miura-panel-update`/`spanish-empire-panel-update`, nombres de unidades `server-dashboard-*` y rutas `/var/www/server-dashboard`, `/etc/server-dashboard.conf`, `/etc/spanish-empire-panel`, `/var/lib/server-dashboard`, `/var/lib/spanish-empire-panel-admin`.
- El desinstalador es conservador: solo elimina archivos regulares con hash, propietario y modo coincidentes con el manifiesto de propiedad.
- Miura no toca firewall, DNS, router ni configuración VPN, y `--normal` no descarga paquetes.
- Límite de release: instalador ≤ 2 MiB por compatibilidad con el actualizador `v1.0.34` (aunque `update.py` actual permita 8 MiB). Cada archivo individual ≤ 8 MiB.
- Si en una tarea futura autorizada se añade un archivo al payload, actualiza de forma coherente las tres listas: `FILES` en `build-installer.sh`, `ALLOWED` en `scripts/release/package_release.py` y `EXPECTED_PAYLOAD` en `tests/test_release_artifacts.py`, además de sus tests.

## Cómo registrar cambios

- Toda corrección de bug o regresión debe incluir un test de regresión en `tests/`.
- Los cambios de comportamiento, operación o seguridad deben documentarse en `docs/development/` (causa raíz, cambios, seguridad/compatibilidad, validación ejecutada y limitaciones conocidas).
- Añade la entrada en `CHANGELOG.md` bajo una sección `## Unreleased` al principio, sin tocar `version.json`. El mantenedor la renombra a `## vX.Y.Z` al preparar una release.
- En la descripción del PR incluye la evidencia real de pruebas: comando exacto, resultado (OK/fallos/skips) y qué no se ha ejecutado y por qué. No marques pruebas no ejecutadas como pasadas.
- Cuando el mantenedor prepare una release autorizada, deberá actualizar de forma consistente `version.json`, `index.html` (etiqueta visible `vX.Y.Z` e `installedAtLoad`), `CHANGELOG.md`, `RELEASE_NOTES_vX.Y.Z.md` (con `vX.Y.Z` en las primeras 5 líneas) y la documentación afectada.
- Commits claros en inglés imperativo o con prefijos `feat:`, `fix:`, `test:`, `docs:`.
- Para reportar un error usa la plantilla de issue; no pegues contraseñas, tokens, claves privadas, cookies ni configuraciones sin anonimizar. Las vulnerabilidades explotables van por [SECURITY.md](SECURITY.md).
