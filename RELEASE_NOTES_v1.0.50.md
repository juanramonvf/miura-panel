# Miura Panel v1.0.50

## Cambios

- Corrige la captura y restauración del estado de unidades systemd plantilla: deja de consultar `is-active` sobre nombres como `server-dashboard-admin-update-trigger@.service`, que systemd rechaza; la unidad se registra como inactiva y el rollback no intenta operaciones de instancia sobre la plantilla.
- El instalador conserva el grupo `sep-fleet` del receptor SSH restringido cuando esa cuenta existe, en lugar de volver a `root:root 0750` y dejar sin servicio las comprobaciones y actualizaciones de flota.
- El gestor de flota carga el actualizador actual desde `/usr/local/sbin/spanish-empire-panel-update` y mantiene como respaldo la ruta histórica `/var/www/server-dashboard/update.py`.
- La interfaz usa los enlaces oficiales de ayuda y novedades en `https://miura.srtgateway.ovh/`; deja de depender de `sep.mundopeke.es`.
- Añade regresiones para los tres defectos de actualización, la ruta del actualizador y los enlaces de la interfaz.

## Seguridad y compatibilidad

- No cambia el diseño de red, firewall, VPN ni autenticación. El preflight sigue fallando cerrado si falta una allowlist explícita en un listener no loopback.
- Conserva la configuración, credenciales/certificados, preferencias, destinos SSH y unidades/timers existentes; el receptor de flota mantiene el grupo `sep-fleet` cuando la cuenta existe.
- Corrige la compatibilidad del rollback con versiones anteriores y con la unidad plantilla de actualización.
- Validado con CI nativa x86_64/ARM64, CodeQL y pruebas aisladas de instalación, actualización, rollback y desinstalación.
