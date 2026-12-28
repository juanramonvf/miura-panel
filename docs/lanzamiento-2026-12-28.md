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
- [ ] **Fase 2:** `requirements`, CI y Dependabot; omisión limpia de tests que requieren `node`; ejecución de la suite de tests.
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

Pendiente (fases 2 a 4).
