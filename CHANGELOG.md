# Changelog

> Las versiones anteriores a v1.0.48 están documentadas en las notas de versión `RELEASE_NOTES_v1.0.35.md` … `RELEASE_NOTES_v1.0.47.md`.

## Unreleased

- **Lotes web de flota (`check` y `update-all`, issue #35)**: estos botones dejan de estar deshabilitados y ejecutan sobre la lista web de equipos autorizados de `sep-admin` mediante un socket Unix local fijo (`/run/server-dashboard-admin-fleet-trigger/trigger.sock`, `0660 root:sep-admin`) y un helper root acotado (`admin-fleet-trigger.py`, alias `server-dashboard-admin-fleet-trigger`) con `SO_PEERCRED` uid `sep-admin`, opcodes constantes `CHECK\n`/`UPDATE\n`, lectura máxima de 16 bytes y timeout de peer. El helper solo inicia por argv fijo `server-dashboard-admin-fleet-check.service` o `server-dashboard-admin-fleet-update.service`; no acepta comandos, unidades ni argumentos desde HTTP y no usa shell ni `sudo`.
- **Unidades systemd nuevas**: `server-dashboard-admin-fleet-check.service` (`TimeoutStartSec=1800`) y `server-dashboard-admin-fleet-update.service` (`TimeoutStartSec=7200`) son oneshot ejecutadas como `sep-admin` con `NoNewPrivileges=true`, `RestrictSUIDSGID=true`, `ProtectSystem=strict`, `ProtectHome=true`, `StateDirectory=spanish-empire-panel-admin` y `UnsetEnvironment=MIURA_ROOT_PREFIX`; el socket y la plantilla `server-dashboard-admin-fleet-trigger@.service` se ejecutan como root con capacidades acotadas y sin `[Install]` en los servicios de lote. El instalador las crea, valida, respalda, habilita/deshabilita el socket junto al de actualización local y las incluye en rollback y desinstalación.
- **Seguridad y límites de las acciones web**: `POST /api/admin/check` y `/api/admin/update-all` mantienen sesión HTTPS, `allowed_origin`, `X-SEP-CSRF`, JSON ≤ 4096 bytes, cooldown de 10 s (`time.monotonic`), comprobación del lock `job.lock` con `flock` no bloqueante (`0600`, `O_NOFOLLOW`) y comprobación de rol para `update-all`; `admin-web.py` no conoce nombres de unidades ni invoca `subprocess` para estas acciones. `GET /api/admin/job` reconcilia a `error` un `job.json` en `running` si el lock no está tomado (proceso interrumpido) y normaliza JSON válido no-objeto a `estado idle`, sin tocar trabajos vivos ni `local_pending`.
- **Cambio de rol y convivencia de listas**: `primary`/`secondary` siguen rechazados con HTTP 400 desde la web y se gestionan solo por consola (`sudo miura-panel-fleet primary|secondary`). Se documenta que los lotes web usan la lista y claves de `sep-admin` (`targets.json`, `id_ed25519`, `known_hosts`), independientes de la lista y clave de la CLI por usuario (`~/.config/spanish-empire-panel/fleet.json`, `~/.ssh/sep_fleet_ed25519`).
- **Compatibilidad y privilegios**: sin sudoers nuevos para `sep-admin` ni cambios en `NoNewPrivileges`/`RestrictSUIDSGID`; payload de 22 ficheros con `admin-fleet-trigger.py`; tests nuevos en `tests/test_admin_fleet_web_actions.py` y ADR en `docs/development/issue-35-fleet-web-actions-adr.md`.

## v1.0.54

- Sesiones HTTPS persistentes que sobreviven a recargas (`F5`), cambios de servidor/origen y reinicios del servicio o proceso, respetando la duración configurada `session_hours` (1, 4, 12, 24 o 168 horas; caducidad absoluta desde el inicio de sesión y `Max-Age` de cookie coherente).
- Almacén de sesiones persistido en el `StateDirectory` (`sessions.json` con modo `0600` y escritura atómica): guarda digests SHA-256 del token y la caducidad, y deriva el CSRF por HMAC-SHA256 con una clave aleatoria protegida `0600`; ni el token de sesión ni el CSRF se guardan en claro en disco. La carga se valida al arrancar, poda las sesiones caducadas, limita el almacén a 1000 sesiones y falla cerrado ante un fichero corrupto o inseguro sin tumbar el servicio.
- Cookies de sesión aisladas por instancia (`sep_adm_<puerto>`) para evitar que paneles en el mismo host y puertos distintos se sobrescriban o borren la sesión al hacer logout; cookie host-only con `Secure`, `HttpOnly`, `Path=/` y `SameSite=Lax` para permitir la navegación de retorno desde otro equipo/origen sin renunciar a las guardas CSRF (`Origin`/`Sec-Fetch-Site` y `X-SEP-CSRF` obligatorios en cada POST).
- Revocaciones persistentes tras reinicio al cerrar sesión, cerrar todas las sesiones, cambiar contraseña o correo y recuperar/resetear la contraseña; sanitizer de reportes CI actualizado para redactar también cookies `sep_adm_<puerto>` y nueva cobertura con pruebas sobre HTTPS real y `CookieJar` que incluyen un reinicio real del proceso del servicio.
- Nota de actualización: al venir de `v1.0.53` o anterior hay que iniciar sesión una vez tras actualizar porque cambian el nombre de cookie y el almacén (antes en memoria); después la sesión persiste hasta su caducidad o revocación.

## v1.0.53

- El botón `↻` de comprobación de actualización desde la cabecera funciona en proceso, sin `sudo` ni `systemctl`: ejecuta la comprobación HTTPS acotada del actualizador oficial (`update.py` `check()`) y sirve el estado actualizado por `GET /panel-update.json` a sesión e invitado HTTPS de la allowlist pública.
- La comprobación y actualización por lotes de flota y el cambio de rol principal desde la web quedan deshabilitados en la interfaz con explicación y alternativa CLI; el backend rechaza esas peticiones con HTTP 400 y mensaje explícito sin invocar `sudo` ni `systemctl` (corrige el fallo documentado del issue #30).
- Eliminado `sudo_exact` de `admin-web.py` y el `sudo -n systemctl` residual de `admin-fleet.py`; este último usa ahora el socket fijo de actualización local ya existente (`SO_PEERCRED` + `START\n`). La acción `update-local` conserva su flujo seguro.
- La cabecera muestra el error real cuando la comprobación de versión devuelve `status: error`, en lugar de indicar que el panel está al día.
- El diagnóstico final del instalador usa `DASHBOARD_HTTP_BIND_IP` (con respaldo de solo lectura para la clave legacy) y Dependabot agrupa las actualizaciones de `github-actions` para evitar desajustes entre `init` y `analyze`.
- Nuevas pruebas unitarias para la validación de claves públicas y nombres de host en `fleet.py`, sin conexiones SSH, y regresiones de las acciones web, el socket de actualización local y la interfaz de `v1.0.53`.
- Corregida la carga del módulo actualizador en `admin-web.py` para la disposición real del instalador: `update.py` no se copia a `/var/www/server-dashboard`, por lo que se carga desde `/usr/local/sbin/miura-panel-update` o `/usr/local/sbin/spanish-empire-panel-update` con `SourceFileLoader` (y confinado a `MIURA_ROOT_PREFIX` en pruebas), manteniendo el respaldo junto a `admin-web.py`/árbol web. Nuevas regresiones realistas sin `WEB/update.py` en `tests/test_admin_actions_v1053.py`.

## v1.0.52

- Gestión Docker opcional con unidades oficiales para el broker restringido y el actualizador de versiones; el instalador las instala desactivadas y solo las activa mediante el opt-in local existente (`DASHBOARD_DOCKER_UPDATER=1` y `miura-panel-fleet docker-local-enable`). El reinicio coordinado tras el intercambio atómico del árbol web elimina el namespace obsoleto del broker y el fallo transitorio del colector.
- Soporte de `com.docker.compose.project.environment_file`: los archivos de entorno externos, múltiples archivos Compose y variables se validan dentro de raíces autorizadas y se pasan a Compose.
- Comprobación de versiones acotada: timeouts por petición y por tanda, reintentos breves ante 429/errores transitorios, backoff y degradación a última información conocida sin bloquear el panel.
- Actualizaciones con backup previo obligatorio y verificable: estrategias `sqlite`, `postgres`, `mariadb` y `none` (con confirmación explícita), manifiesto SHA-256, comprobación de espacio y bloqueo claro si no hay estrategia fiable. No se restauran datos automáticamente sin garantía.
- Detección de cambios mayores, imágenes republicadas bajo la misma etiqueta, digest fijados, configuraciones variables y contenedores detenidos. Orden por dependencias Compose, una sola operación simultánea, healthchecks con espera acotada, rollback de compose/imagen/estado y resultados por operación.
- `docker-probe` distingue actualizador desactivado, falta de autorización remota, permisos insuficientes, componentes ausentes, Docker ausente y errores del broker; nuevos comandos `docker-local-enable`/`docker-local-disable` y marcadores legibles para el receptor.
- Correcciones de auditoría real: socket `root:server-dashboard-read`, receptor `root:sep-fleet 0750` al ejecutar `allow`, indicador de estado no secreto propiedad de `sep-fleet` y modo `0600` dentro de `/var/lib/miura-panel-status/` (directorio root), y rechazo de `.env` simbólico, etiquetas Compose inválidas, rutas fuera de raíz e identificadores de base de datos con prefijo de opción.
- Rollback de datos seguro: las actualizaciones con estrategia de datos que fallan tras recrear el contenedor detienen el servicio y no arrancan la imagen anterior; se marca `manual_recovery`/«Recuperación manual requerida» con backup, instrucciones y marcador. Se valida la cobertura real de la estrategia frente a montajes persistentes y nunca se declara exitoso un rollback con datos sin recuperar.
- Mensaje del instalador sobre HTTPS administrativo corregido para reflejar el servicio real; diagnóstico claro de bind/allowlist y ayuda contextual de backups, migraciones, rollback y Docker remoto.

## v1.0.51

- Corregida la captura de estado de unidades systemd inexistentes u opcionales: se consulta `LoadState`/`UnitFileState`/`ActiveState` mediante `systemctl show`, se distinguen `not-found`, `disabled`, `static`, activas y `masked`, y no se ocultan errores reales de systemd. El rollback omite operaciones sobre unidades que no existían.
- Ampliado el manifiesto y el rollback para conservar propietarios, grupos, permisos, marcas de tiempo, ACL y atributos extendidos de todas las rutas respaldadas (web, helpers, configuración, unidades y estado). La restauración verifica contenido y metadatos antes de aplicarlos.
- Las instalaciones antiguas con listener limitado a loopback reciben una allowlist explícita `127.0.0.0/8` durante la actualización; los listeners no loopback sin allowlist siguen fallando cerrados sin ampliar redes.
- El desinstalador deja de pasar nombres de plantilla a `systemctl disable --now`; detiene solo instancias reales del disparador.
- La migración de unidades de administración conserva también ACL y atributos extendidos.
- El cleanup de un rollback automático ya exitoso deja de sobrescribir `/etc/server-dashboard.conf` con la copia auxiliar 0600, conservando contenido, modo, ACL y xattrs restaurados.
- Regresiones automatizadas para unidades ausentes/opcionales/estáticas/enmascaradas, metadatos completos, actualización interrumpida y rollback desde instaladores históricos.

## v1.0.50

- Corregida la captura/rollback de la unidad plantilla `server-dashboard-admin-update-trigger@.service`, que fallaba al consultar `is-active` sobre la plantilla.
- El instalador conserva el grupo `sep-fleet` del receptor SSH de flota cuando existe.
- El gestor de flota carga el actualizador actual desde `/usr/local/sbin/spanish-empire-panel-update` con respaldo en la ruta histórica.
- La interfaz enlaza a la ayuda y novedades oficiales, sin depender de `sep.mundopeke.es`.
- Regresiones añadidas para estos defectos.

## v1.0.49

- Hardening de preflight de actualización, validación de propiedad/enlaces y restauración de rollback; la política de red falla cerrada y no amplía CIDR.
- Preservación y verificación de configuración, secretos locales, preferencias y estados de unidades/timers al restaurar.
- Cobertura de desinstalación para allowlists, conservación por defecto, purga estricta y rechazo de enlaces/propiedad ambigua.
- Validación del instalador autocontenido, SHA-256 y regresiones nativas x86_64/ARM64, incluidos permisos, systemd, TLS y SSH estricto.

## v1.0.48

- Restauración del estado de versión en la cabecera y actualización manual/automática con seguimiento de progreso y rollback.
