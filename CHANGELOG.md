# Changelog

Las versiones anteriores a v1.0.48 están documentadas en sus notas de versión:

- [v1.0.47](RELEASE_NOTES_v1.0.47.md) (candidate): descubrimiento de redes LAN, WireGuard y ZeroTier en el asistente
- [v1.0.46](RELEASE_NOTES_v1.0.46.md): asistente de acceso en la instalación limpia `--normal`
- [v1.0.45](RELEASE_NOTES_v1.0.45.md): acceso HTTP desde la LAN limitado por `DASHBOARD_ALLOWED_NETWORKS`
- [v1.0.44](RELEASE_NOTES_v1.0.44.md): normalización de la unidad local-update heredada y del backup/rollback
- [v1.0.43](RELEASE_NOTES_v1.0.43.md): desinstalador oficial con manifiesto SHA-256
- [v1.0.42](RELEASE_NOTES_v1.0.42.md): GitHub Pages como feed de actualizaciones por defecto
- [v1.0.41](RELEASE_NOTES_v1.0.41.md): no se ofrecen versiones inferiores o iguales a la instalada
- [v1.0.40](RELEASE_NOTES_v1.0.40.md): migración de `sep-admin` y de las unidades systemd heredadas
- [v1.0.39](RELEASE_NOTES_v1.0.39.md): administración HTTPS inicial
- [v1.0.38](RELEASE_NOTES_v1.0.38.md) (candidata): actualización de métricas y gráficos, y permisos de lectura de los servicios
- [v1.0.37](RELEASE_NOTES_v1.0.37.md) (candidata): permisos de `server-dashboard-live.py` y grupo dedicado para las preferencias
- [v1.0.36](RELEASE_NOTES_v1.0.36.md) (candidata): actualización con el alias heredado `miura-panel-admin-setup`
- [v1.0.35](RELEASE_NOTES_v1.0.35.md) (candidata): instalador autocontenido y copias de seguridad con rollback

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
