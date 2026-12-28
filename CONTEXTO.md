# CONTEXTO.md — Miura Panel

Estado y contexto verificado del proyecto en el momento de redactar este documento. Distingue hechos comprobados de observaciones estáticas y verificaciones no realizadas.

## 1. Fecha y método de verificación

- **Verificado el 2026-12-28** mediante inspección local de git y del código, ejecución local de build/tests/demo (registrados en `docs/lanzamiento-2026-12-28.md`) y peticiones HTTPS GET públicas de solo lectura (sin autenticación y sin modificar GitHub).
- **No** se hizo `git fetch` ni `git push`: el `origin/main` mencionado es la ref local cacheada. Las consultas HTTPS públicas (`releases`, Pages, sitios oficiales) no modificaron ningún estado remoto.
- Metadatos de GitHub confirmados por el propietario el 2026-12-28: repositorio público, release `v1.0.52` publicada, descripción existente, **sin `topics` ni `homepage`** configurados en los ajustes del repo, 0 estrellas, issues habilitadas y licencia detectada GPL-3.0.

## 2. Estado actual del repositorio y versiones/releases

- Rama `main`. `origin/main` local: `e4f46c771aeb4f8414d96d2c391cac1ed330d125` (tag anotado `v1.0.52`, cuyo `^{commit}` es `e4f46c771aeb4f8414d96d2c391cac1ed330d125`, creado el 2026-12-24).
- Antes de esta preparación existía un commit local sobre `e4f46c7`: `7a90179ee871828d698aef474a4807c978771027` (`docs: add AGENTS.md and CONTEXTO.md project guidance`).
- **Commits locales de preparación de lanzamiento sobre `7a90179`** (todos locales, **sin push**; el propietario decide cuándo y cómo publicarlos en `origin/main`):
  - `a7e1bbe` — `docs: add public launch readiness checkpoint baseline`.
  - `ee3302d` — `chore(dist): add verified v1.0.52 installer and manifest example`.
  - `9fd3bb0` — `ci: streamline PR validation and declare runtime requirement`.
  - `29eb47a` — `test: skip node-based checks when node is unavailable and record test results`.
  - `95c89c8` — `docs: add community, security, conduct and roadmap guides`.
  - `4faa0ce` — `chore(github): add issue and pull request templates`.
  - `7c639ea` — `docs: restructure README with verified quickstart and add English guide`.
  - `4760b257347fc79b1f2a72a2fb5bc807de558e0d` — `docs: correct fleet CLI commands and per-user scope in README`.
  - Al cerrar esta tarea hay **un commit local adicional de documentación de cierre** por encima de los anteriores (`AGENTS.md`, `CONTEXTO.md`, `CHANGELOG.md` y `docs/lanzamiento-2026-12-28.md`). En total, 10 commits locales por delante de `origin/main` (8 previos + los 2 de esta Fase 4), sin publicar.
- **Identidad de autor git** de estos commits locales: la configurada localmente en el entorno (nombre `OpenCode`, con correo local no asociado a una cuenta de GitHub). Nota para el propietario: antes del push puede mantenerla o ajustar la identidad de autor con herramientas git locales (por ejemplo `git rebase`/`--reset-author`); hacerlo cambia los hashes de los commits. No se ha reescrito historia en esta tarea.
- Versión `1.0.52` en `version.json`, `index.html` (`v1.0.52` e `installedAtLoad='1.0.52'`), `README.md`, `README.en.md`, `CHANGELOG.md` y `RELEASE_NOTES_v1.0.52.md`. Tags locales `v1.0.35` … `v1.0.52`.
- **Estado de release/feed/sitios públicos verificado por red de solo lectura el 2026-12-28:**
  - `.sha256` oficial del instalador en GitHub Releases `v1.0.52` descargado y coincidente: `8c1c8c296df773f089df0b7e3184f638556a388aafd5b8bfb159db4d5afbc219` (tamaño `1844051` bytes). El instalador construido localmente desde las fuentes idénticas a `v1.0.52` es byte a byte el mismo.
  - `https://juanramonvf.github.io/miura-panel/updates/stable.json` sirve `version: "1.0.52"`, la URL de GitHub Releases `v1.0.52` y el **mismo** `sha256` (manifiesto idéntico en claves y valores al generado localmente). No se comprobó por API de GitHub el flag `immutable` del objeto Release: solo se verificaron el asset `.sha256` y el feed de Pages por HTTPS público.
  - `https://miura.srtgateway.ovh/help/` y `https://miura.srtgateway.ovh/news/` responden HTTP 200 `text/html` (ayuda y novedades enlazadas desde la UI).
  - `https://juanramonvf.github.io/miura-panel/` responde HTTP 200 `text/html`; su `<title>` es `Miura Panel update feeds` y su contenido enlaza el manifiesto estable `updates/stable.json` (es una página de feeds de actualización, no una landing comercial).
- Ramas/worktrees locales: existen ramas locales de trabajo antiguas y refs locales de snapshot ajenas a `main` (algunas con commits no integrados) y worktrees externos al clon marcados `prunable`; no se han tocado ni limpiado.
- Runtime/dependencias: Python 3 (CI 3.12), `psutil` en `requirements.txt` (única dependencia externa), Bash, frontend HTML/JS vanilla sin build; herramientas de sistema `systemd`, `openssl`, `python3-psutil`; `node` opcional para los tests JS de frontend (`tests/test_frontend_refresh.py` omite limpiamente 10 pruebas si falta); opcionales `docker`, `skopeo`, `certbot`, `smartctl`, `wg`, `tailscale`, `sshd`.

## 3. Qué incluye v1.0.52

Resumen verificado de `README.md`, `README.en.md`, `CHANGELOG.md` y `RELEASE_NOTES_v1.0.52.md`:

- **Gestión Docker opcional robusta**:
  - Unidades del broker/comprobador instaladas desactivadas por defecto; activación local/remota explícita con `miura-panel-fleet docker-local-enable|docker-local-disable|docker-enable|docker-disable` (requieren `sudo`).
  - Soporte de `environment_file` y entornos externos; timeouts/reintentos acotados (`DASHBOARD_DOCKER_CHECK_TIMEOUT` 180 s, healthcheck `DASHBOARD_DOCKER_HEALTH_TIMEOUT` 180 s).
  - Backups previos verificados obligatorios (`sqlite` con `PRAGMA integrity_check`, `postgres` con `pg_dump`, `mariadb` con `mariadb-dump`, `none` solo con `acknowledge=true`), con manifiesto SHA-256 y verificación de cobertura de montajes.
  - Detección de cambios mayores, digests y etiquetas variables; orden por `depends_on`; rollback de compose/imagen/estado.
  - Recuperación manual obligatoria tras migración de datos fallida (`/var/lib/server-dashboard/docker-recovery/<contenedor>.json`); no se arranca la imagen previa tras una migración de datos fallida.
  - `docker probe` y estado indicador con permisos restringidos (owner-only para `sep-fleet`).
- **Primer arranque y red**:
  - Asistente con allowlist CIDR (LAN, `wg*`, `zt*`, peers Tailscale `/32`; nunca CGNAT completo ni Docker/virtuales/loopback salvo loopback explícito; `DASHBOARD_ALLOWED_NETWORKS` solo loopback/RFC1918/CGNAT).
  - HTTPS opcional con certificado local/PEM/Let's Encrypt; sin tocar firewall.
- **Endurecimiento reciente de upgrades/rollback (v1.0.49–v1.0.52)**:
  - Preflight y validación de propiedad/enlaces; snapshot sellado con metadatos completos (owner/grupo/modo/timestamps/ACL/xattrs) y estados de unidades systemd (presentes, ausentes, opcionales y plantillas `@`).
  - Cleanup seguro de rollback automático; allowlist loopback `127.0.0.0/8` en upgrades; desinstalador conservador por manifiesto de propiedad/hashes.
  - Fixture TLS de actualización desactivado por defecto y estrictamente limitado a `127.0.0.1` con `DASHBOARD_TEST_UPDATE_FIXTURE_DIR=/var/lib/server-dashboard/test-update-fixture`.
- **Actualización local desde la web** («Actualizar solo este panel»): funciona por socket Unix con `SO_PEERCRED` y opcode fijo (`admin-update-trigger.py`), sin sudo y conservando `NoNewPrivileges`.

## 4. Decisiones arquitectónicas y de producto vigentes

1. **HTTP solo lectura / admin solo HTTPS autenticada**: la interfaz HTTP (`live.py`, `www-data`) es de solo lectura; toda administración pasa por HTTPS (`admin-web.py`, `sep-admin`) con sesión, CSRF, same-origin y allowlist.
2. **Red fail-closed sin tocar firewall/DNS/router**: allowlist CIDR explícita; los upgrades no amplían rangos; listeners no-loopback sin allowlist abortan.
3. **Mínimo privilegio y acciones fijas**: `www-data`, `sep-admin` y `sep-fleet` con comando forzado; root solo en broker/updater/helpers con socket Unix, `SO_PEERCRED` y opcode fijo; sin sudo general.
4. **Instalador autocontenido reproducible + releases inmutables en GitHub y manifiestos Pages no descendentes**: límite de 2 MiB del instalador por compatibilidad con v1.0.34. Matiz: `update.py` actual tiene `MAX_INSTALLER = 8 * 1024 * 1024` (8 MiB), pero la política de release (`package_release.py`, `MAX_LEGACY_INSTALLER`) mantiene el instalador ≤ 2 MiB por compatibilidad con paneles que aún usan el actualizador v1.0.34; el manifiesto está limitado a 64 KiB (`MAX_MANIFEST = 65536`) en ambos.
5. **Upgrades/rollback transaccionales y silenciosos**: sin wizard ni credenciales; snapshot sellado con metadatos completos y swap atómico.
6. **Compatibilidad heredada explícita**: prefijos `sep`/`spanish-empire-panel`/`server-dashboard`, alias de CLI y unidades legacy; migración solo de perfiles conocidos y nunca borrado de recursos ajenos/compartidos.
7. **Docker opt-in con backup verificado obligatorio**: una operación a la vez, healthcheck y recuperación manual tras fallo de migración de datos (no auto-arrancar la imagen previa tras una migración fallida).
8. **Desinstalación conservadora por manifiesto de propiedad y hashes**: `--purge-data` estricto; `/etc` se conserva salvo huella y metadatos exactos (`remove_owned_config`); no borra paquetes ni cuentas salvo las dedicadas registradas.
9. **Estado en JSON/conf planos y modo demo**: sin base de datos propia ni broker; el modo demo usa datos sintéticos embebidos de solo lectura.

## 5. Pendientes verificados de CONTEXTO anterior: resolución y estado real

### 5.1 Unidades/sudoers de `admin-web.py` — **CONFIRMADO** (problema funcional real alcanzable desde la UI en parte del panel; **NO** es escalada de privilegios)

- `update-local` («Actualizar solo este panel») **sí** está migrado y funciona por diseño vía socket (`admin-web.py:266-275,786`, `admin-update-trigger.py`, `install-spanish-empire-panel.sh:402-419,1941-1995`): `SO_PEERCRED` + `START\n` + arranque de `server-dashboard-admin-local-update.service`.
- `sudo_exact` (`admin-web.py:262-264`) ejecuta `/usr/bin/sudo -n` con 3 puntos de llamada (`:710` para `primary`/rol, `:787` para `check`/`update-all`/`update-check`, `:790` para el segundo arranque de `server-dashboard-update-check.service` en `check`). Esos 4 endpoints (`primary` con `enable` true/false, `check`, `update-all`, `update-check`) apuntan a 5 unidades (`server-dashboard-admin-primary.service`, `server-dashboard-admin-secondary.service`, `server-dashboard-admin-fleet-check.service`, `server-dashboard-admin-fleet-update.service`, `server-dashboard-update-check.service`) que **no aparecen definidas en ninguna revisión histórica de `install-spanish-empire-panel.sh` del repo**.
- Causa histórica probada con git (`git log --all -S` y `git rev-list --all -- install-spanish-empire-panel.sh`): `admin-web.py` ya las traía desde el commit inicial de importación `b43da67` (2026-10-09), anterior al primer instalador autocontenido del repo (`4376f34`, 2026-11-02). Por tanto no son unidades que el instalador actual «borrara»: es **código legacy heredado anterior al instalador autocontenido**, parcialmente migrado en v1.0.43 (`beeb5e6`, 2026-11-29) cuando solo `update-local` pasó a socket y se eliminó la regla sudoers legacy acotada (`install-spanish-empire-panel.sh:1996-2003`; ver `tests/test_miura_uninstall.py:16-24` y `RELEASE_NOTES_v1.0.43.md`).
- Por qué es un problema **real** y no código muerto inalcanzable: hay botones visibles en la interfaz que llaman a esos endpoints (`admin.html` «★ Designar como principal»/«Quitar rol principal», «Comprobar todos», «Actualizar todos» habilitado si rol principal; e `index.html` botón `↻` visible con sesión HTTPS). Al pulsarlos en una instalación estándar: `sep-admin` no tiene sudoers y la unidad `server-dashboard-admin.service` tiene `NoNewPrivileges=true` y `RestrictSUIDSGID=true` (`install-spanish-empire-panel.sh:1911-1912`), por lo que `sudo -n` falla, `sudo_exact` lanza `ValueError` y `do_POST` responde HTTP 400 JSON mostrando un aviso de error (`admin.html` `batchNotice` / `index.html` `showSepUpdateNotice`). No hay fallback a `admin-fleet.py` desde `admin-web.py`, `job.json` no avanza y no se modifica el sistema. Conclusión estática de código + historial (no ejecutada sobre una instancia real levantada en esta tarea).
- Seguridad: **no** hay escalada ni bypass (falla cerrado; argumentos de `sudo_exact` fijos sin input de usuario; sin shell). Detalles técnicos asociados documentados para futura corrección:
  - `except subprocess.CalledProcessError` en `admin-web.py:790-791` nunca captura el `ValueError` que lanza `sudo_exact`.
  - `admin-fleet.py:237-241` conserva otra llamada `sudo -n systemctl start --no-block server-dashboard-admin-local-update.service` en el flujo de `admin-fleet.py` (camino usado por las unidades de flota web inexistentes; distinto de la CLI `miura-panel-fleet`, que usa `fleet.py`).
  - `upgrade_state.py:22-27` incluye `etc/sudoers.d/server-dashboard-admin-update` en `PERSISTENT_PATHS` (backup/restore de snapshots antiguos que pudiera restaurar la regla estrecha antigua en un rollback, aunque `NoNewPrivileges` sigue impidiendo su uso desde el servicio admin actual).
  - Existe además un commit no integrado en `main` (`6bda95524d4225508527aeddc68dc35285ca39c9`, 2026-12-11, presente solo en una ref local de snapshot y no en ramas públicas de `origin`) que reemplaza `update-check` por lectura en proceso `read_update_status()` y añade `tests/test_update_check_nnp.py`; no se ha integrado ni ejecutado en esta tarea.
- Alternativas por consola documentadas en `README.md` y `README.en.md` con el usuario correcto (verificado en `fleet.py`):
  - CLI `miura-panel-fleet` por usuario **sin `sudo`** para `init`/`add`/`remove`/`list`/`check`/`update` (`ensure_user_mode()`/`require_initialized()` abortan con uid 0; clave en `~/.ssh/sep_fleet_ed25519` y destinos en `~/.config/spanish-empire-panel/fleet.json` del usuario).
  - `sudo` solo para `allow`/`revoke`/`primary`/`secondary`/`docker-*` (llaman a `root_only()`).
  - La lista y la clave de la CLI son **independientes** de los destinos y la clave de la interfaz web (`admin-fleet.py` usa el estado de `sep-admin`: `TARGETS = STATE / 'targets.json'` y `KEY = STATE / 'id_ed25519'` en `/var/lib/spanish-empire-panel-admin`).
- Decisión en esta preparación: **no** cambiar `admin-web.py` ni privilegios/unidades (restricción de no tocar seguridad sin evidencia de ejecución y conservar el instalador idéntico a `v1.0.52`); corrección priorizada para la próxima versión en `ROADMAP.md` y en las recomendaciones de `docs/lanzamiento-2026-12-28.md`. **Nunca** añadir sudoers a `sep-admin` ni quitar `NoNewPrivileges`.

### 5.2 Instalador v1.0.52 en `dist/` y estado de tests — **RESUELTO** en repo; limitación `nosuid` del host documentada

- Añadidos y commiteados en `dist/` los 4 archivos de `v1.0.52` (commit `ee3302d`): instalador (idéntico SHA-256 al oficial), `.sha256`, `miura-panel-update-manifest.v1.0.52.example.json` (idéntico al `stable.json` de Pages) y su `.sha256`. `dist/miura-panel-update-manifest.example.json` genérico sigue en `v1.0.35` a propósito (compatibilidad con tests que documentan el fallback para checkouts sin release preparada; explicado en `tests/test_release_artifacts.py:103-107`).
- Sin variables `MIURA_*`, los tests ya localizan el instalador y el manifiesto `v1.0.52` en `dist/`; verificados en verde `test_sha256_and_legacy_manifest_contract` y `test_payload_archive_is_complete_safe_and_matches_sources` (`2 tests OK`). Al modificar código empaquetado hay que exportar `MIURA_INSTALLER_PATH`/`MIURA_MANIFEST_PATH` de un build nuevo en temporal (igual que CI) para que los tests prueben el código modificado y no el instalador fijado de `dist/`.
- `requirements.txt` añadido (`psutil`) y usado en `validate.yml`; CI en PRs ya no duplica `validate.yml` (`release.yml` sin `pull_request`); Dependabot mensual de `github-actions`. Los tests de frontend hacen skip limpio de los 10 tests JS sin `node` (3 estáticos OK).
- Suite completa en este host no-root (`uid 994`) con `nosuid` en todos los montajes escribibles: 236 tests -> 22 skipped y 85 fallos/errores (`81 failures, 4 errors`), de los que **85/85** se verificaron individualmente como `EPERM` de `chmod 2770`/setgid en `nosuid` (incluidos 2 del instalador histórico v1.0.39, que usa el mismo `chmod 2770`), **0 fallos de otra causa**. Subconjunto reproducible de tests sin instalador/setgid/node: **96 tests, `OK (skipped=8)`** (comando completo en `docs/lanzamiento-2026-12-28.md`). Pendiente tras publicar commits: ver la ejecución en verde de `Miura CI` en GitHub Actions (`ubuntu-24.04`/`ubuntu-24.04-arm` sin `nosuid`, con `sudo`, `node` y `package_release.py` completo).
- Se verificó además en ejecución la **demo directa con `live.py`** en modo demo (Vía A del README) en puerto efímero y en `8766` (datos sintéticos, 404 admin/`.py`, 403 escritura, parada limpia sin procesos residuales y sin tocar el servicio systemd real del host, que estaba `active` antes y después). La vía `--demo` del instalador no pudo completarse aquí por `nosuid` (documentado en README).

### 5.3 Otras correcciones documentales resueltas

- Contradicción del README sobre `--purge-data` y `/etc/server-dashboard.conf` corregida según `miura-uninstall.py:90-96,272-277` (`remove_owned_config` solo borra si la huella `sha256` y `uid`/`gid`/`mode` coinciden; si difiere, conserva).
- Límite 2 MiB vs 8 MiB aclarado en README/README.en (`update.py` admite 8 MiB; la política de release mantiene ≤ 2 MiB por compatibilidad con el actualizador v1.0.34).
- Comandos CLI de flota corregidos al usuario correcto en `README.md` y `README.en.md` (sin `sudo` salvo subcomandos `root_only`), con puesta en marcha de la CLI y nota de independencia respecto a la lista de la web.

## 6. Pendientes reales restantes y limitaciones vigentes

### Pendientes de publicación/adopción externos al código (solo propietario)

- Push/PR de los commits locales a `origin/main` y comprobación de `Miura CI` en GitHub Actions (x86_64 y ARM64).
- Activar Private Vulnerability Reporting para que el enlace `https://github.com/juanramonvf/miura-panel/security/advisories/new` de `SECURITY.md` y `config.yml` esté disponible.
- Ajustar `description`, `topics`, `homepage` y `Social preview` (materiales listos en `docs/lanzamiento-2026-12-28.md` sección 6).
- Revisar labels `bug`/`enhancement` (usadas por las plantillas) y, opcionalmente, activar Discussions.
- Revisar la identidad de autor de los commits locales (`OpenCode` con correo local) antes del push.
- Decisión consciente sobre referencias históricas ya públicas en `origin/main` en documentos antiguos/evidencias (`docs/development/`, `docs/upgrade-v1.0.34-to-v1.0.44.md`, `artifacts/`): detallado con `archivo:línea` y categoría, sin copiar valores privados, en `docs/lanzamiento-2026-12-28.md`.

### Corrección funcional prioritaria para la próxima versión (`v1.0.53` propuesta en `ROADMAP.md`)

- Resolver las 4 acciones web de `admin-web.py` (`check`, `update-all`, `primary`/rol, `update-check`) sin sudoers para `sep-admin` ni quitar `NoNewPrivileges` (lectura local segura de `panel-update.json` o socket/helper root acotado con `SO_PEERCRED` y opcode fijo).
- Corregir el `except subprocess.CalledProcessError` que no captura el `ValueError` real (`admin-web.py:790-791`).
- Revisar el sudo residual en `admin-fleet.py:237-241` y la limpieza opcional de la entrada legacy en `upgrade_state.PERSISTENT_PATHS` (solo en tarea de código/release nueva; nunca reemplazando `v1.0.52`).
- Añadir tests de regresión en prefijo temporal/CI que verifiquen que todo botón habilitado tiene backend ejecutable.

### Limitaciones documentadas vigentes

- **Docker** (`docs/development/v1.0.52-docker-robustness.md`): `ReadWritePaths` por defecto cubre `/srv` y `/opt` (otras raíces Compose requieren drop-in systemd); solo existen las 4 estrategias de backup (`sqlite`, `postgres`, `mariadb`, `none`); las migraciones de datos fallidas tras recrear requieren recuperación manual; la matriz ARM64/Debian 12 depende de runners/entornos disponibles.
- **v1.0.34**: no hay instalador original auténtico para probar byte a byte (sí snapshot privado del estado desplegado y fixtures desde v1.0.35; ver `RELEASE_NOTES_v1.0.44.md`, `docs/development/upgrade-hardening-and-ci-audit.md` y `docs/development/v1.0.50-upgrade-regressions.md`). El límite de 2 MiB del instalador sigue vigente.
- **Sudoers personalizados de flota** que solo permiten `--check` no se amplían solos: requieren revisión y `sudo miura-panel-fleet allow '<clave>'` (`docs/development/v1.0.51-unit-state-rollback.md`).
- **Allowlist fail-closed** en instalaciones antiguas con listener no-loopback y sin `DASHBOARD_ALLOWED_NETWORKS`: el operador debe definir CIDR explícitos; nunca se infieren ni se amplían rangos automáticamente.
- **`nosuid` en LXC/contenedores**: el instalador `--normal`/`--demo` aborta en `chmod 2770` (`install-spanish-empire-panel.sh:1327`, `EPERM`); la demo directa con `live.py` (Vía A del README) sí funciona. No debe «solucionarse» con `sudo` ni forzando permisos del host.
- **`CHANGELOG.md`** cubre desde `v1.0.48`; se añadió una nota enlazando `RELEASE_NOTES_v1.0.35.md` … `v1.0.47.md`.
- **Documentos históricos** de `docs/development/` o `RELEASE_NOTES` pueden reflejar estados superados («not published», «candidate»): no tomarlos como estado vigente ni reescribirlos para falsear historia.
- **Sin linters/formateadores** configurados; **Dependabot** solo está configurado para `github-actions` (no `pip`, porque `psutil` va sin versión fijada).
- **Dependencias externas**: `miura.srtgateway.ovh` (ayuda/novedades de la UI, hoy 200 OK), GitHub Pages (`stable.json` hoy `1.0.52`) y `raw.githubusercontent.com/homarr-labs/dashboard-icons` (iconos de terceros en `index.html`). Los backups Docker en `/var/backups/miura-docker` están en el mismo host: se recomienda copia externa periódica como buena práctica del operador.

## 7. Referencias a documentación existente

| Ruta | Contenido |
|---|---|
| `README.md` | Guía completa en español: presentación, seguridad, requisitos, instalación rápida, demo local (Vía A/B), actualización, desinstalación, Docker, estado de flota, desarrollo y licencia. |
| `README.en.md` | Guía completa en inglés con la misma estructura y contenidos. |
| `CONTRIBUTING.md` | Flujo de PR, entorno, dos modos de tests (`MIURA_*` vs `dist/`), límites del entorno y reglas no negociables. |
| `SECURITY.md` | Modelo de seguridad, alcance y reporte privado de vulnerabilidades (ES/EN). |
| `CODE_OF_CONDUCT.md` | Normas de convivencia del proyecto. |
| `ROADMAP.md` | Prioridades propuestas sin fechas ni compromisos, incluida la corrección de acciones web de flota. |
| `requirements.txt` | Única dependencia Python externa (`psutil`). |
| `CHANGELOG.md`, `RELEASE_NOTES_v1.0.35.md` … `RELEASE_NOTES_v1.0.52.md`, `version.json` | Historial, notas de versión (especialmente `RELEASE_NOTES_v1.0.52.md`) y versión fuente de verdad. |
| `TRADEMARKS.md` | Política de marca Miura (independiente de la GPL). |
| `AGENTS.md` | Guía operativa del repositorio para colaboradores y agentes de IA. |
| `docs/lanzamiento-2026-12-28.md` | Auditoría de preparación de lanzamiento, resultados reales de build/tests/demo y materiales de difusión (secciones 5 y 6). |
| `docs/release-migration.md` | Contrato del actualizador v1.0.34 (HTTPS/SHA-256/límites), migración a GitHub Releases/Pages, Release immutability, `IMMUTABILITY_CHECK_TOKEN`, `workflow_run` y recuperación `publish_pages_only`; contiene partes históricas de la migración inicial. |
| `docs/upgrade-v1.0.34-to-v1.0.44.md` | Runbook histórico de upgrade/rollback con preflight, sidecars y `--rollback`. |
| `docs/development/v1.0.52-docker-robustness.md` | Diseño, permisos, backups, flujo y limitaciones conocidas Docker actuales. |
| `docs/development/v1.0.51-unit-state-rollback.md` | Estados systemd, `metadata_records`, ACL/xattrs, allowlist loopback y sudoers de flota. |
| `docs/development/v1.0.50-upgrade-regressions.md` | Regresiones v1.0.49 corregidas en v1.0.50 y evidencia de publicación de v1.0.50. |
| `docs/development/upgrade-hardening-and-ci-audit.md` | Auditoría histórica v1.0.49 / PR #19, matriz CI, proveniencia de fixtures y estado histórico ya superado. |
| `docs/superpowers/specs/2026-12-10-first-run-setup.md`, `docs/superpowers/plans/2026-12-10-first-run-setup.md` | Especificación y plan históricos del asistente de primer arranque. |
| `.github/workflows/validate.yml`, `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `.github/workflows/pages-after-release.yml` | Gates de CI/CD y publicación real. |
| `.github/dependabot.yml` | Actualizaciones mensuales de `github-actions` (límite 5, sin auto-merge). |
| `.github/ISSUE_TEMPLATE/`, `.github/pull_request_template.md` | Plantillas de issues (bug, feature, config) y de Pull Request. |
| `scripts/release/package_release.py` y resto de `scripts/release/` | Reglas exactas de empaquetado y verificación de releases/Pages. |
| `scripts/ci/run_unittest.py` | Runner de tests con reporte sanitizado. |
| `tests/integration/systemd_tls_ssh.py` | Prueba de integración systemd/TLS/SSH en entorno aislado. |
| `LICENSE`, `TRADEMARKS.md` | GPL v3 y política de marca Miura. |
| `artifacts/e2e-v1.0.47/INFORME.md`, `artifacts/v1.0.47/`, `artifacts/v1.0.48/` | Evidencias históricas de candidatos. |

Para instrucciones operativas, límites y convenciones de cambio, consulta `AGENTS.md` y `CONTRIBUTING.md`.
