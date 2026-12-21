# Miura Panel v1.0.49

## Cambios

- Endurece el preflight de actualización: conserva las allowlists explícitas de red y falla de forma cerrada ante políticas ausentes, duplicadas, inválidas o desconocidas; no amplía rangos automáticamente.
- Refuerza la validación del estado de propiedad y de los enlaces del actualizador heredado antes de modificar la instalación.
- Sella y verifica los respaldos de rollback, preservando configuración, credenciales/certificados, preferencias, destinos SSH y unidades/timers gestionados; rechaza archivos, enlaces, propietarios o modos inesperados antes de restaurar.
- Conserva la desinstalación conservadora: por defecto mantiene configuración y datos, y `--purge-data` sigue limitado a rutas allowlisted y archivos de propiedad verificada.
- Amplía la validación nativa x86_64/ARM64 para el instalador exacto, regresiones privilegiadas y pruebas aisladas de systemd, TLS y SSH estricto.

## Seguridad y compatibilidad

- El instalador sigue siendo autocontenido, con SHA-256 verificado; no descarga paquetes ni cambia el firewall.
- La observación de revisión CodeQL sobre permisos del harness SSH está obsoleta tras fijar el directorio temporal a `0700` y las claves/authorized_keys a `0600`; el CodeQL del PR pasó después de ese cambio. No se suprimió ni se debilitó ninguna regla; el check se volverá a ejecutar sobre el commit final v1.0.49 antes de fusionar.
- La actualización de una instalación con listener no-loopback sin allowlist requiere que el operador determine y autorice explícitamente los CIDR existentes antes de continuar; no se infieren rangos amplios.
