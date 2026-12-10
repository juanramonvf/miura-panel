# Diseño: asistente de primer arranque

## Objetivo
Una instalación nueva normal configura desde el mismo comando el alcance de red HTTP, permite habilitar opcionalmente la administración HTTPS, crea credenciales y certificado y termina con URLs utilizables. Las actualizaciones conservan configuración y estado sin interacción.

## Diseño
- En una instalación nueva normal con terminal, el instalador pregunta los CIDR autorizados. El default es loopback y RFC1918; la lista puede ampliarse con CIDR CGNAT/Tailscale. Se validan como IPv4 y no se modifica firewall. Sin TTY se mantiene el default seguro.
- El admin HTTPS, cuando se activa, escucha en interfaces disponibles y filtra peers mediante los mismos CIDR autorizados que HTTP; login y TLS existentes se mantienen obligatorios. Se incluye hostname/IP de certificado en el status público para presentar un enlace HTTPS configurado, no derivado de un Host recibido.
- El instalador normal ofrece ejecutar ahora el asistente admin integrado. Este reutiliza creación de cuenta, certificado local/PEM/ACME, validación de HTTPS y activación transaccional. En demo y upgrade no se pregunta. Si se declina, la instalación no tiene admin habilitado.
- admin-status.json solo publica enabled y URL. La UI HTTP la muestra cuando la función está habilitada.
- Se instalan dos entrypoints del updater desde el mismo código: miura-panel-update canónico y spanish-empire-panel-update por compatibilidad con unidades históricas. Ambos quedan en backup/manifiesto/uninstall.
- El output final enumera URLs HTTP de direcciones IPv4 del host; el bootstrap admin imprime URL HTTPS y su certificado/huella.

## Seguridad y compatibilidad
No se abre ni altera firewall, no se cambian hosts externos ni redes; CIDR limita HTTP y HTTPS en aplicación. Contraseñas permanecen solo como hash/salt en archivos protegidos. --upgrade y --rollback no disparan el wizard. Los aliases heredados siguen disponibles.
