# Miura Panel v1.0.47 candidate

- El asistente descubre LAN, WireGuard y ZeroTier y permite seleccionar explícitamente las redes autorizadas; excluye loopback, Docker y dispositivos virtuales irrelevantes.
- Tailscale peers se consultan desde el cliente local y se presentan individualmente como /32. No se autoriza automáticamente 100.64.0.0/10.
- El fallback ante fallo de enumeración es explícito y seguro: CIDR privados introducidos por la persona, o solo loopback.
- Al finalizar se muestran enlaces de acceso correspondientes únicamente a redes seleccionadas. La administración HTTPS sigue autenticada y restringida por ACL.
- El asistente de contraseña reintenta hasta que coincidan las dos entradas y satisfagan las reglas de longitud.
- `uninstall --purge-data` borra la configuración global solo cuando el manifiesto conserva procedencia de creación Miura y sus metadatos/hash no han variado; configuración ambigua/modificada y dependencias compartidas se preservan.
- Las actualizaciones mantienen las credenciales, certificado TLS, configuración de red y no vuelven a solicitar contraseñas.

La release es candidata local sin publicar. Requiere revisión y pruebas de despliegue gestionadas antes de cualquier distribución.
