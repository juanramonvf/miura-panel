# Miura Panel v1.0.45

## Cambios

- En instalaciones limpias en modo normal, HTTP escucha en las interfaces IPv4 para permitir acceso a la LAN y limita las conexiones a loopback y redes RFC1918 configuradas.
- Añade `DASHBOARD_ALLOWED_NETWORKS` como lista explícita de redes IPv4 CIDR; una lista inválida o vacía deniega el acceso.
- Separa el bind del panel HTTP (`DASHBOARD_HTTP_BIND_IP`) del bind de administración HTTPS (`DASHBOARD_ADMIN_BIND_IP`). La administración permanece desactivada hasta su configuración autenticada y queda en loopback por defecto.
- Los upgrades ya no reescriben `DASHBOARD_BIND_IP=0.0.0.0`; respetan literalmente la configuración existente y aceptan las nuevas claves separadas.
- Actualiza la versión visible y añade regresiones de instalación limpia, allowlist, fail-closed y conservación de configuración.

## Seguridad y compatibilidad

- Miura no modifica reglas de firewall ni expone por sí solo puertos a Internet. Un cliente de origen fuera de la allowlist se rechaza antes de atender la petición.
- En configuraciones antiguas, `DASHBOARD_HTTP_BIND_IP` tiene prioridad si existe; si no, se conserva la semántica legacy de `DASHBOARD_BIND_IP`. `DASHBOARD_ALLOWED_NETWORKS` ausente usa loopback y RFC1918.
- Las instalaciones nuevas mantienen HTTPS administrativo opcional, loopback-only por defecto y con autenticación obligatoria.
- Las actualizaciones conservan `/etc/server-dashboard.conf`, incluidos los binds y redes configurados.