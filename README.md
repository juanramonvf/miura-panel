# Miura Panel

Miura Panel presenta información del sistema mediante HTTP de solo lectura y permite configurar el acceso administrativo mediante HTTPS autenticado.

## v1.0.51

Corrige la captura de estado de unidades systemd ausentes u opcionales, como el socket del disparador local en instalaciones antiguas, y distingue correctamente unidades no encontradas, deshabilitadas, estáticas, activas y enmascaradas. Amplía el rollback para restaurar propietarios, grupos, permisos, ACL, atributos extendidos, configuración y estados originales de todas las rutas gestionadas. Explicita `DASHBOARD_ALLOWED_NETWORKS=127.0.0.0/8` al migrar listeners antiguos limitados a loopback, sin ampliar redes ni permisos de flota. Mantiene las garantías de seguridad de v1.0.50.

Refuerza la validación del instalador, las actualizaciones y el rollback, preservando la configuración y el estado de servicios/timers. La actualización y comprobación manual requieren HTTPS con sesión administradora; el panel observa progreso/reconexión y evita recargas completas.

En una instalación nueva normal, el instalador ofrece el asistente de primer arranque: selecciona explícitamente las redes/interfases LAN, WireGuard (`wg*`), ZeroTier (`zt*`) y peers Tailscale descubiertos localmente; no toca el firewall. Docker, interfaces virtuales y loopback no se ofrecen. Cada peer Tailscale se autoriza individualmente (/32), nunca todo el rango CGNAT. Si no puede enumerar interfaces, ofrece introducir CIDR privados explícitos; el valor inicial queda solo en loopback.

Si habilitas HTTPS, el mismo asistente crea la cuenta administradora, configura el certificado y valida el endpoint antes de activar el servicio. Puedes usar un certificado local autofirmado, un PEM existente o Let’s Encrypt. El HTTPS escucha en las interfaces de red, pero aplica la allowlist y exige sesión autenticada. El instalador no abre puertos ni cambia reglas de firewall. Al terminar muestra las URL HTTP y HTTPS exactas; el panel HTTP muestra un enlace a administración HTTPS cuando está activa.

Verifica y ejecuta el instalador autocontenido publicado:

```sh
curl -fLO https://github.com/juanramonvf/miura-panel/releases/download/v1.0.51/install-spanish-empire-panel-v1.0.51.sh
curl -fLO https://github.com/juanramonvf/miura-panel/releases/download/v1.0.51/install-spanish-empire-panel-v1.0.51.sh.sha256
sha256sum -c install-spanish-empire-panel-v1.0.51.sh.sha256
sudo bash install-spanish-empire-panel-v1.0.51.sh --normal
```

La administración puede omitirse y configurarse más adelante desde consola con `sudo miura-panel-admin-setup`. Sin una terminal interactiva, el instalador no solicita credenciales ni activa HTTPS; la vista HTTP mantiene el modo de solo lectura.

El comando de actualización es `sudo miura-panel-update`. Se conserva `spanish-empire-panel-update` por compatibilidad con unidades antiguas.

Las actualizaciones no repiten el asistente ni vuelven a pedir credenciales. Conservan `/etc/server-dashboard.conf`, credenciales (hash/salt), certificados, redes y estado administrativo. Si el primer ingreso de contraseñas no coincide, el asistente lo vuelve a solicitar. `--purge-data` solo elimina `/etc/server-dashboard.conf` si el manifiesto demuestra que Miura lo creó y el hash/propietario/modo siguen intactos; configuración ambigua o modificada queda preservada. Dependencias compartidas y archivos ajenos nunca se eliminan.

## Pruebas aisladas

Para instalar en un prefijo temporal sin iniciar servicios del anfitrión:

```sh
MIURA_ROOT_PREFIX=/tmp/miura-test-root bash dist/install-spanish-empire-panel-v1.0.51.sh --normal
```

En ese modo, el instalador usa `systemctl --root` solo para preparar enlaces de arranque bajo el prefijo. No arranca ni modifica el gestor systemd del anfitrión.

## Desinstalación (builds con manifiesto de propiedad)

En la web oficial puedes copiar el comando de desinstalación verificado y ejecutarlo en la terminal del servidor. `sudo miura-panel-uninstall` detiene y deshabilita las unidades de Miura y elimina únicamente archivos regulares cuyo SHA-256 coincide con el manifiesto de propiedad creado por el instalador. Configuración y datos se conservan, incluidos los JSON de ejecución del dashboard. `sudo miura-panel-uninstall --purge-data` elimina además los directorios de datos Miura y los seis JSON de ejecución enumerados; los datos web solo se borran si son archivos regulares, sin hardlinks, escritura de grupo/otros ni ownership ajeno. La configuración bajo `/etc` se conserva incluso con purge. Paquetes/dependencias y cuentas/grupos del sistema nunca se eliminan automáticamente salvo las cuentas dedicadas registradas como creadas. Una instalación antigua sin manifiesto, o con archivos modificados, se rechaza conservadoramente y requiere copia/inspección manual.

La acción HTTPS local de actualización requiere same-origin, sesión y CSRF. Después envía una petición fija a un socket Unix root-owned accesible solo por `sep-admin`; el helper valida `SO_PEERCRED` y un opcode constante, sin sudo, argumentos HTTP ni `systemctl` general. El helper únicamente puede iniciar `server-dashboard-admin-local-update.service`. El socket y helper mantienen `NoNewPrivileges`, capabilities vacías y rutas/propietario comprobados por el instalador.

La fixture TLS de test está desactivada por defecto. Solo con `DASHBOARD_TEST_UPDATE_FIXTURE_DIR=/var/lib/server-dashboard/test-update-fixture`, bind exactamente `127.0.0.1` y ficheros root-owned se sirven rutas fijas de feed/installer/redirect lento en admin HTTPS (`127.0.0.1:8767`). El updater acepta CA local de test solo con esa configuración exacta; el modo normal exige HTTPS con CA del sistema y no permite URLs arbitrarias ni redirects fuera del origen aprobado.

Requisitos del destino: Debian o Ubuntu con systemd, Python 3, `python3-psutil`, `openssl`, `groupadd` y `useradd`. El instalador no descarga paquetes ni cambia el firewall. La cuenta de servicio `sep-admin` no tiene shell interactiva; HTTP sigue siendo de solo lectura.

## Licencia y marca

Código fuente: GNU GPL v3. Consulta [LICENSE](LICENSE). El nombre y logotipo Miura tienen condiciones independientes en [TRADEMARKS.md](TRADEMARKS.md).
