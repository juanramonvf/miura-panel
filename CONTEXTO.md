# CONTEXTO.md — Miura Panel

Estado y contexto verificado del proyecto en el momento de redactar este documento. Distingue hechos comprobados de observaciones estáticas y verificaciones no realizadas.

## 1. Fecha y método de verificación

- **Verificado el 2026-12-27** mediante inspección local de solo lectura (git local y archivos del repositorio).
- **No** se hizo `git fetch` ni consultas a la API de GitHub/Pages: el estado remoto (`origin/main`, releases publicadas en GitHub y Pages) **no está verificado por red**; solo se conocen refs locales cacheadas y documentación.
- **No** se ejecutó la suite de tests en esta incorporación.

## 2. Estado actual del repositorio y versiones/releases

- Rama `main`. `HEAD` base de esta incorporación: `e4f46c771aeb4f8414d96d2c391cac1ed330d125` (`Merge pull request #23: v1.0.52 Docker robustness, backups and manual recovery`, 2026-12-24 12:42:01 +0100). Coincidía con `origin/main` cacheado (`0` ahead / `0` behind frente a la ref local).
- Tag anotado `v1.0.52` (`v1.0.52^{commit}` = `e4f46c7`, creado el 2026-12-24). Tags locales existentes: `v1.0.35` … `v1.0.52`. `git describe --tags` devolvía `v1.0.52`.
- Antes de crear `AGENTS.md` y `CONTEXTO.md` (2026-12-27), ninguno de los dos existía y el working tree estaba limpio (`git status --short` vacío). Su incorporación parte de esa base (`e4f46c7`) y se limita a estos dos documentos, sin cambios de código, dependencias, configuración ni versiones y sin push.
- Versión del proyecto: `1.0.52` en `version.json`, `index.html` (`v1.0.52` e `installedAtLoad='1.0.52'`), `README.md`, `CHANGELOG.md` y `RELEASE_NOTES_v1.0.52.md`.
- `README.md` documenta la instalación de la release `v1.0.52` desde `https://github.com/juanramonvf/miura-panel/releases/download/v1.0.52/...`. El informe `docs/development/v1.0.50-upgrade-regressions.md` constata la publicación de v1.0.50 el 2026-12-23 con CI x86_64/ARM64/CodeQL. Las releases posteriores v1.0.51 (tag 2026-12-23, merge `10a5e89`) y v1.0.52 tienen tag y release notes, pero **no se ha verificado por red** su publicación en GitHub ni el manifiesto `stable.json` de Pages en esta fecha.
- Runtime/dependencias: Python 3 (CI 3.12), `psutil` (externa), Bash, frontend HTML/JS vanilla sin build; herramientas de sistema `systemd`, `openssl`, `python3-psutil`; `node` requerido para tests de frontend sin manifiesto de dependencias; opcionales `docker`, `skopeo`, `certbot`, `smartctl`, `wg`, `tailscale`, `sshd`.
- Ramas/worktrees locales: existen varias ramas locales `openclaw/*` además de `main` (p. ej. `openclaw/miura-upgrade-hardening-ci` estaba `[ahead 3, behind 22]` respecto a `origin/main` cacheado) y worktrees en `/home/juanra/.openclaw/worktrees/...` marcados `prunable`. No se tocaron.

## 3. Qué incluye v1.0.52

Resumen verificado de `README.md`, `CHANGELOG.md` y `RELEASE_NOTES_v1.0.52.md`:

- **Gestión Docker opcional robusta**:
  - Unidades del broker/comprobador instaladas desactivadas por defecto; activación local/remota explícita con `miura-panel-fleet docker-local-enable|docker-local-disable|docker-enable|docker-disable`.
  - Soporte de `environment_file` y entornos externos; timeouts/reintentos acotados (`DASHBOARD_DOCKER_CHECK_TIMEOUT` 180 s, healthcheck `DASHBOARD_DOCKER_HEALTH_TIMEOUT` 180 s).
  - Backups previos verificados obligatorios (`sqlite` con `PRAGMA integrity_check`, `postgres` con `pg_dump`, `mariadb` con `mariadb-dump`, `none` solo con `acknowledge=true`), con manifiesto SHA-256 y verificación de cobertura de montajes.
  - Detección de cambios mayores, digests y etiquetas variables; orden por `depends_on`; rollback de compose/imagen/estado.
  - Recuperación manual obligatoria tras migración de datos fallida (`/var/lib/server-dashboard/docker-recovery/<contenedor>.json`).
  - `docker probe` y estado indicador con permisos restringidos (owner-only para `sep-fleet`).
- **Primer arranque y red**:
  - Asistente con allowlist CIDR (LAN, `wg*`, `zt*`, peers Tailscale `/32`; nunca CGNAT completo ni Docker/virtuales/loopback salvo loopback explícito; `DASHBOARD_ALLOWED_NETWORKS` solo loopback/RFC1918/CGNAT).
  - HTTPS opcional con certificado local/PEM/Let's Encrypt; sin tocar firewall.
- **Endurecimiento reciente de upgrades/rollback (v1.0.49–v1.0.52)**:
  - Preflight y validación de propiedad/enlaces; snapshot sellado con metadatos completos (owner/grupo/modo/timestamps/ACL/xattrs) y estados de unidades systemd (presentes, ausentes, opcionales y plantillas `@`).
  - Cleanup seguro de rollback automático; allowlist loopback `127.0.0.0/8` en upgrades; desinstalador conservador por manifiesto de propiedad/hashes.
  - Fixture TLS de actualización desactivado por defecto y estrictamente limitado a `127.0.0.1` con `DASHBOARD_TEST_UPDATE_FIXTURE_DIR=/var/lib/server-dashboard/test-update-fixture`.

## 4. Decisiones arquitectónicas y de producto vigentes

1. **HTTP solo lectura / admin solo HTTPS autenticada**: la interfaz HTTP (`live.py`, `www-data`) es de solo lectura; toda administración pasa por HTTPS (`admin-web.py`, `sep-admin`) con sesión, CSRF, same-origin y allowlist.
2. **Red fail-closed sin tocar firewall/DNS/router**: allowlist CIDR explícita; los upgrades no amplían rangos; listeners no-loopback sin allowlist abortan.
3. **Mínimo privilegio y acciones fijas**: `www-data`, `sep-admin` y `sep-fleet` con comando forzado; root solo en broker/updater/helpers con socket Unix, `SO_PEERCRED` y opcode fijo; sin sudo general.
4. **Instalador autocontenido reproducible + releases inmutables en GitHub y manifiestos Pages no descendentes**: límite de 2 MiB del instalador por compatibilidad con v1.0.34.
5. **Upgrades/rollback transaccionales y silenciosos**: sin wizard ni credenciales; snapshot sellado con metadatos completos y swap atómico.
6. **Compatibilidad heredada explícita**: prefijos `sep`/`spanish-empire-panel`/`server-dashboard`, alias de CLI y unidades legacy; migración solo de perfiles conocidos y nunca borrado de recursos ajenos/compartidos.
7. **Docker opt-in con backup verificado obligatorio**: una operación a la vez, healthcheck y recuperación manual tras fallo de migración de datos (no auto-arrancar la imagen previa tras una migración fallida).
8. **Desinstalación conservadora por manifiesto de propiedad y hashes**: `--purge-data` estricto; `/etc` se conserva; no borra paquetes ni cuentas salvo las dedicadas registradas.
9. **Estado en JSON/conf planos y modo demo**: sin base de datos propia ni broker; el modo demo usa datos ficticios sin tocar datos reales.

## 5. Pendientes reales, limitaciones conocidas y observaciones

### Limitaciones documentadas (`docs/development/v1.0.52-docker-robustness.md:69-75`)

- Las unidades Docker usan `ReadWritePaths=/srv /opt` por defecto; raíces Compose fuera de esas rutas requieren drop-in de systemd.
- Los backups automáticos solo cubren `sqlite`, `postgres`, `mariadb` y `none`; otros volúmenes/estrategias requieren soporte en código o quedan manuales/bloqueados.
- Las migraciones de datos fallidas no se revierten solas: el servicio queda detenido y exige recuperación manual.
- La matriz ARM64/Debian 12 depende de los runners/entornos disponibles.

### Pendientes de compatibilidad/operación documentados

- **Upgrade desde v1.0.34**: no existe instalador original auténtico v1.0.34 para probar byte a byte (sí snapshot privado del estado desplegado v1.0.34 y fixtures desde v1.0.35; ver `RELEASE_NOTES_v1.0.44.md`, `docs/development/upgrade-hardening-and-ci-audit.md` y `docs/development/v1.0.50-upgrade-regressions.md`). El límite de 2 MiB del instalador sigue vigente por compatibilidad con el actualizador v1.0.34.
- **Sudoers personalizados de flota** que solo permiten `--check` no se amplían solos: requieren revisión y `sudo miura-panel-fleet allow '<clave>'` (`docs/development/v1.0.51-unit-state-rollback.md`).
- **Instalaciones antiguas con listener no-loopback y sin `DASHBOARD_ALLOWED_NETWORKS`** fallan cerradas: el operador debe autorizar explícitamente los CIDR existentes (caso Madrid citado en la auditoría: no se autorizó aplicar allowlist en producción).

### Discrepancias/observaciones verificadas estáticamente en el repo (no probadas en ejecución)

- `admin-web.py` referencia las unidades `server-dashboard-admin-fleet-check.service`, `server-dashboard-admin-fleet-update.service`, `server-dashboard-update-check.service`, `server-dashboard-admin-primary.service` y `server-dashboard-admin-secondary.service` (en torno a las líneas 710 y 775–790) que **no** están definidas en `install-spanish-empire-panel.sh`, `admin-setup.py` ni `upgrade_state.MANAGED_UNITS`. Además `sudo_exact()` usa `sudo -n` sin que el instalador actual escriba reglas sudoers para `sep-admin` (solo `fleet.py` las escribe para `sep-fleet`). Podría afectar a acciones de flota/cambio de rol desde la UI admin, pero **no se ha probado en ejecución ni confirmado si es código heredado en desuso**. Investigar antes de tocar y no afirmar que está roto en producción sin evidencia.
- `dist/` llega hasta `v1.0.51` y **no** contiene `install-spanish-empire-panel-v1.0.52.sh`, aunque `README.md` (hacia la línea 35) y varios tests usan por defecto `dist/install-spanish-empire-panel-v1.0.52.sh`. Para ejecutar la suite completa en local hay que empaquetar en un directorio temporal con `scripts/release/package_release.py` y exportar `MIURA_INSTALLER_PATH` (y `MIURA_MANIFEST_PATH`), o decidir de forma autorizada si se versiona el artefacto o cómo se ajusta la documentación.

### Verificaciones no realizadas / deuda de cobertura

- No hay manifiesto de dependencias Python/Node (`requirements*.txt`, `pyproject.toml`, `package.json` ausentes); `node`, necesario para los tests de frontend, no se instala explícitamente en `validate.yml` (depende de la imagen del runner).
- Los tests privilegiados y la integración systemd/TLS/SSH se omiten sin root/cuentas/systemd; su cobertura real depende de la CI nativa. No se ejecutaron tests en esta tarea.
- `CHANGELOG.md` solo cubre `v1.0.48`–`v1.0.52` (`v1.0.35`–`v1.0.47` están en `RELEASE_NOTES_v1.0.*.md`). Algunos documentos de `docs/development/` (p. ej. `upgrade-hardening-and-ci-audit.md`, con «not published» de v1.0.49) y `RELEASE_NOTES` marcadas «candidate» reflejan fases históricas superadas: no tomarlos como estado vigente.
- Ramas locales `openclaw/*` antiguas y worktrees `prunable` pendientes de limpieza por su propietario (no tocar desde tareas de Miura sin autorización).
- No hay marcadores `TODO`/`FIXME` explícitos en el código según la búsqueda realizada.

## 6. Referencias a documentación existente

| Ruta | Contenido |
|---|---|
| `README.md` | Instalación, administración diferida, actualización, pruebas aisladas, desinstalación, seguridad local/TLS, gestión Docker y licencia. |
| `CHANGELOG.md`, `RELEASE_NOTES_v1.0.35.md` … `RELEASE_NOTES_v1.0.52.md`, `version.json` | Historial y notas de versión (especialmente `RELEASE_NOTES_v1.0.52.md`); versión fuente de verdad. |
| `docs/release-migration.md` | Contrato del actualizador v1.0.34 (HTTPS/SHA-256/límites), migración a GitHub Releases/Pages, Release immutability, `IMMUTABILITY_CHECK_TOKEN`, `workflow_run` y recuperación `publish_pages_only`; contiene partes históricas de la migración inicial. |
| `docs/upgrade-v1.0.34-to-v1.0.44.md` | Runbook histórico de upgrade/rollback con preflight, sidecars y `--rollback`. |
| `docs/development/v1.0.52-docker-robustness.md` | Diseño, permisos, backups, flujo y limitaciones conocidas Docker actuales. |
| `docs/development/v1.0.51-unit-state-rollback.md` | Estados systemd, `metadata_records`, ACL/xattrs, allowlist loopback y sudoers de flota. |
| `docs/development/v1.0.50-upgrade-regressions.md` | Regresiones v1.0.49 corregidas en v1.0.50 y evidencia de publicación de v1.0.50. |
| `docs/development/upgrade-hardening-and-ci-audit.md` | Auditoría histórica v1.0.49 / PR #19, matriz CI, proveniencia de fixtures y estado histórico ya superado. |
| `docs/superpowers/specs/2026-12-10-first-run-setup.md`, `docs/superpowers/plans/2026-12-10-first-run-setup.md` | Especificación y plan históricos del asistente de primer arranque. |
| `.github/workflows/validate.yml`, `ci.yml`, `release.yml`, `pages-after-release.yml` | Gates de CI/CD y publicación real. |
| `scripts/release/package_release.py` y resto de `scripts/release/` | Reglas exactas de empaquetado y verificación de releases/Pages. |
| `scripts/ci/run_unittest.py` | Runner de tests con reporte sanitizado. |
| `tests/integration/systemd_tls_ssh.py` | Prueba de integración systemd/TLS/SSH en entorno aislado. |
| `LICENSE`, `TRADEMARKS.md` | GPL v3 y política de marca Miura. |
| `artifacts/e2e-v1.0.47/INFORME.md`, `artifacts/v1.0.47/`, `artifacts/v1.0.48/` | Evidencias históricas de candidatos. |

Para instrucciones operativas, límites y convenciones de cambio, consulta `AGENTS.md`.
