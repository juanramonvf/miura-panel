# Changelog

## v1.0.49

- Hardening de preflight de actualización, validación de propiedad/enlaces y restauración de rollback; la política de red falla cerrada y no amplía CIDR.
- Preservación y verificación de configuración, secretos locales, preferencias y estados de unidades/timers al restaurar.
- Cobertura de desinstalación para allowlists, conservación por defecto, purga estricta y rechazo de enlaces/propiedad ambigua.
- Validación del instalador autocontenido, SHA-256 y regresiones nativas x86_64/ARM64, incluidos permisos, systemd, TLS y SSH estricto.

## v1.0.48

- Restauración del estado de versión en la cabecera y actualización manual/automática con seguimiento de progreso y rollback.
