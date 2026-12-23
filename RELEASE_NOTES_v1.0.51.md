# Miura Panel v1.0.51

## Cambios

- Corrige la captura del estado de unidades systemd cuando una unidad gestionada no existe en la instalación previa (por ejemplo, el socket del disparador local en versiones antiguas). La consulta usa propiedades estructuradas de systemd (`LoadState`, `UnitFileState`, `ActiveState`) y distingue unidades inexistentes, opcionales, deshabilitadas, estáticas, activas y enmascaradas sin ocultar errores reales. El rollback omite operaciones sobre unidades que no existían.
- Amplía el manifiesto de rollback y la restauración para conservar propietarios, grupos, permisos, marcas de tiempo, ACL y atributos extendidos de todas las rutas respaldadas: árbol web, comandos auxiliares, configuración, unidades systemd y estado persistente. El contenido y los metadatos se verifican antes de aplicarse.
- Las instalaciones antiguas cuyo listener HTTP estaba limitado a loopback reciben una allowlist explícita `127.0.0.0/8` durante la actualización. Los listeners no loopback sin allowlist siguen fallando cerrados y nunca se amplían redes ni permisos de flota automáticamente.
- El desinstalador deja de pasar nombres de plantilla a `systemctl disable --now` y detiene únicamente instancias reales del disparador.
- La migración de la unidad administrativa conserva también ACL y atributos extendidos.
- La recuperación automática ante un fallo posterior a la actualización de configuración ya no sobrescribe el archivo restaurado con la copia auxiliar 0600; conserva contenido, modo, ACL y atributos extendidos originales.
- Añade regresiones automatizadas para unidades ausentes, opcionales, estáticas, activas, deshabilitadas y enmascaradas, conservación de metadatos completos, actualización interrumpida y rollback desde instaladores históricos.

## Seguridad y compatibilidad

- No cambia el diseño de red, firewall, VPN, autenticación ni permisos de flota. No se amplían rangos ni privilegios automáticamente.
- Conserva configuración, credenciales, certificados, preferencias, destinos SSH y estados de servicios/timers existentes.
- Mantiene compatibilidad de restauración con manifiestos v1.0.50 que no incluyen la sección ampliada de metadatos; los backups nuevos se restauran con el instalador v1.0.51.
- El rollback vuelve a aplicar el endurecimiento mínimo de las unidades web/colector manteniendo los propietarios, grupos, permisos, ACL y atributos extendidos originales.
- Validado en entornos aislados x86_64 y ARM64 mediante la matriz CI y pruebas de instalación, actualización, actualización interrumpida, rollback y desinstalación.
