# Miura Panel v1.0.52

## Cambios

- Gestión Docker opcional y oficial: el instalador incluye las unidades del broker restringido y del actualizador, desactivadas por defecto; la activación local explícita (`sudo miura-panel-fleet docker-local-enable`) y la autorización remota independiente (`docker-enable`) evitan conceder root general, shell o acceso arbitrario al socket. Las unidades se reinician tras el intercambio atómico del árbol web para evitar namespaces obsoletos, y el colector no se ejecuta durante el intercambio.
- Compose robusto: se respetan `com.docker.compose.project.environment_file`, múltiples archivos `-f`, variables y archivos de entorno externos, validando que las rutas estén dentro de `DASHBOARD_COMPOSE_ROOTS`.
- Comprobaciones de registro acotadas: timeout por petición y por tanda, reintentos breves con backoff ante 429 o fallos de conectividad y degradación sin bloquear el panel.
- Actualizaciones Docker más seguras: backup previo obligatorio y verificado (`sqlite`, `postgres`, `mariadb` o `none` con acknowledge explícito), manifiesto SHA-256, comprobación de espacio, bloqueo cuando no existe estrategia fiable, detección de cambios mayores y de una misma etiqueta con digest nuevo, contenedores detenidos sin arrancarlos, orden por dependencias Compose, una sola operación simultánea, espera de healthcheck, rollback de compose/imagen/estado y resultados reales por operación.
- Estado remoto fiable: `docker-probe` diferencia actualizador desactivado, falta de autorización, permisos insuficientes, broker ausente, Docker ausente y errores reales. Se añaden `docker-local-enable`, `docker-local-disable` y marcadores de estado no secretos; `docker-disable` revoca la autorización remota.
- Auditoría de instalación nueva y seguridad: el socket del broker usa el grupo existente `server-dashboard-read` (sin depender del grupo heredado `server-dashboard`), `allow` deja el receptor ejecutable por `sep-fleet` con grupo propio, el indicador de estado no secreto queda en `/var/lib/miura-panel-status/` con propietario `sep-fleet` y modo `0600`, y se rechazan `.env` simbólicos, etiquetas Compose inválidas, rutas fuera de raíz e identificadores de backup con forma de opción.
- Rollback seguro de migraciones de datos: si falla una actualización con estrategia `sqlite`, `postgres` o `mariadb` después de recrear el contenedor, se detiene el servicio y no se arranca automáticamente la imagen anterior sobre una base posiblemente incompatible. Se muestra «Recuperación manual requerida» con backup verificado, instrucciones de restauración y marcador de bloqueo; el rollback no se declara exitoso sin datos recuperados. La cobertura de cada estrategia se valida contra los montajes persistentes reales.
- Mensajes corregidos: el instalador ya no indica que HTTPS administrativo está desactivado cuando el servicio está activo; añade diagnóstico cuando el bind o la allowlist impiden el acceso esperado y ayuda contextual sobre backups, migraciones, rollback y administración remota.

## Seguridad y compatibilidad

- Sin cambios en VPN, firewall, SSH, NordVPN, Grants ni permisos ajenos. La administración Docker sigue siendo opcional y restringida.
- Las instalaciones sin Docker funcionan igual; las unidades Docker quedan desactivadas si Docker no está instalado o `DASHBOARD_DOCKER_UPDATER` no es `1`.
- Las actualizaciones de contenedores sin estrategia de backup fiable quedan bloqueadas con un motivo visible; la restauración de datos no se automatiza cuando no puede garantizarse.
- Conserva el comportamiento de instalación, actualización, rollback y desinstalación con permisos, ACL y xattrs.
