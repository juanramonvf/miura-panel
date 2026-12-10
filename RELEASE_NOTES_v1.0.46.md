# Miura Panel v1.0.46

## Cambios

- Integra el asistente de acceso en la instalación limpia `--normal`: permite ajustar CIDR IPv4 de LAN/VPN, habilita HTTPS administrativo de forma opcional, crea credenciales y configura/valida TLS antes de arrancar la administración.
- Añade soporte explícito para las redes CGNAT/Tailscale, rechaza redes públicas y conserva loopback para las comprobaciones locales. HTTP de lectura y HTTPS admin aplican la allowlist CIDR; el instalador no modifica firewall ni router.
- Publica en `admin-status.json` únicamente `enabled` y la URL de administración configurada. La interfaz HTTP muestra el enlace HTTPS cuando está habilitado; la URL no se construye a partir de un Host no confiable.
- Muestra URLs HTTP por interfaces IPv4 y la URL HTTPS/certificado al terminar.
- Instala el comando canónico `miura-panel-update` y conserva `spanish-empire-panel-update` para unidades heredadas.
- Las actualizaciones mantienen configuración, redes, credenciales hash/salt, certificados y estado admin; el asistente no vuelve a pedir credenciales durante upgrade.

## Seguridad y compatibilidad

- La administración sigue exigiendo HTTPS, contraseña y sesión autenticada. El certificado local incluye la IP elegida; certificado PEM y Let’s Encrypt requieren que el hostname/IP indicado coincida con el certificado.
- Los CIDR autorizados se limitan a loopback, RFC1918 y CGNAT/Tailscale. El firewall existente sigue bajo control del sistema y del operador.
- El asistente solo se ofrece durante una instalación nueva normal con terminal. En demo, upgrade y ejecuciones sin TTY no se solicitan credenciales; sin TTY la instalación normal conserva el perfil no interactivo seguro.
- Los nombres de comando y unidades existentes se conservan; el nuevo entrypoint updater se registra en backup, rollback y manifiesto de desinstalación.
