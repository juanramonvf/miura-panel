# Miura Panel

Miura Panel presenta información del sistema mediante HTTP de solo lectura y permite configurar el acceso administrativo mediante HTTPS autenticado.

## v1.0.45 candidate

En instalaciones limpias `--normal`, el panel HTTP escucha en las interfaces IPv4 para permitir acceso desde la red local; limita los clientes a `127.0.0.0/8`, `10.0.0.0/8`, `172.16.0.0/12` y `192.168.0.0/16`. Configura `DASHBOARD_ALLOWED_NETWORKS` con CIDR más precisos si quieres restringirlo a segmentos concretos. Los clientes fuera de esa lista se rechazan antes de atender HTTP; Miura no abre puertos del firewall.

La administración HTTPS sigue deshabilitada hasta su configuración explícita, usa su propio bind (`DASHBOARD_ADMIN_BIND_IP`, loopback por defecto) y exige credenciales. Configurar el bind HTTP no activa ni amplía la administración HTTPS.

Verifica y ejecuta el instalador autocontenido:

```sh
(cd dist && sha256sum -c install-spanish-empire-panel-v1.0.45.sh.sha256)
sudo ./dist/install-spanish-empire-panel-v1.0.45.sh --normal
```

Al terminar, configura el administrador desde la consola local:

```sh
sudo miura-panel-admin-setup
```

El asistente pide el correo y la contraseña, y después configura el certificado. El certificado local es la opción predeterminada; el navegador mostrará una advertencia que requiere aceptar o importar el certificado. Con la configuración inicial, el panel HTTPS está en `https://127.0.0.1:8767/` y solo es accesible desde el servidor. Para permitir administración remota, configura `DASHBOARD_ADMIN_BIND_IP` con una dirección privada específica y limita su alcance de red; la autenticación HTTPS sigue siendo obligatoria. Miura Panel no abre puertos del firewall.

La unidad administrativa se habilita únicamente después de guardar las credenciales y comprobar que el login HTTPS responde. El instalador no activa administración en modo demo; `DASHBOARD_MODE=demo` se conserva en las actualizaciones. Cambia deliberadamente a modo normal antes de configurar HTTPS.

En una actualización, el asistente reconoce solo el perfil de unidad administrado y los overrides heredados permitidos. Guarda una copia con permisos restringidos antes de migrarlos al perfil actual; los cambios desconocidos se dejan intactos y bloquean la activación. Si falla la comprobación HTTPS, restaura la unidad heredada y las credenciales anteriores.

Si `sep-admin` pertenece al grupo heredado `server-dashboard`, el instalador retira solo esa pertenencia después de crear el respaldo. Conserva cualquier otro miembro del grupo y revierte la pertenencia si falla la actualización. El servicio sigue usando los grupos de lectura y preferencias explícitos de systemd.

```sh
sudo ./install-spanish-empire-panel-v1.0.45.sh --upgrade
sudo ./install-spanish-empire-panel-v1.0.45.sh --rollback
```

Las actualizaciones conservan `/etc/server-dashboard.conf`, las credenciales cifradas mediante hash, los certificados y el estado administrativo. Las copias se guardan bajo `/var/backups/server-dashboard/`. El rollback restaura la unidad de la versión anterior; si esa versión no incluía administración HTTPS, conserva los datos y deja el acceso desactivado.

## Pruebas aisladas

Para instalar en un prefijo temporal sin iniciar servicios del anfitrión:

```sh
MIURA_ROOT_PREFIX=/tmp/miura-test-root bash dist/install-spanish-empire-panel-v1.0.45.sh --normal
```

En ese modo, el instalador usa `systemctl --root` solo para preparar enlaces de arranque bajo el prefijo. No arranca ni modifica el gestor systemd del anfitrión.

## Desinstalación (builds con manifiesto de propiedad)

En la web oficial puedes copiar el comando de desinstalación verificado y ejecutarlo en la terminal del servidor. `sudo miura-panel-uninstall` detiene y deshabilita las unidades de Miura y elimina únicamente archivos regulares cuyo SHA-256 coincide con el manifiesto de propiedad creado por el instalador. Configuración y datos se conservan, incluidos los JSON de ejecución del dashboard. `sudo miura-panel-uninstall --purge-data` elimina además los directorios de datos Miura y los seis JSON de ejecución enumerados; los datos web solo se borran si son archivos regulares, sin hardlinks, escritura de grupo/otros ni ownership ajeno. La configuración bajo `/etc` se conserva incluso con purge. Paquetes/dependencias y cuentas/grupos del sistema nunca se eliminan automáticamente salvo las cuentas dedicadas registradas como creadas. Una instalación antigua sin manifiesto, o con archivos modificados, se rechaza conservadoramente y requiere copia/inspección manual.

La acción HTTPS local de actualización requiere same-origin, sesión y CSRF. Después envía una petición fija a un socket Unix root-owned accesible solo por `sep-admin`; el helper valida `SO_PEERCRED` y un opcode constante, sin sudo, argumentos HTTP ni `systemctl` general. El helper únicamente puede iniciar `server-dashboard-admin-local-update.service`. El socket y helper mantienen `NoNewPrivileges`, capabilities vacías y rutas/propietario comprobados por el instalador.

La fixture TLS de test está desactivada por defecto. Solo con `DASHBOARD_TEST_UPDATE_FIXTURE_DIR=/var/lib/server-dashboard/test-update-fixture`, bind exactamente `127.0.0.1` y ficheros root-owned se sirven rutas fijas de feed/installer/redirect lento en admin HTTPS (`127.0.0.1:8767`). El updater acepta CA local de test solo con esa configuración exacta; el modo normal exige HTTPS con CA del sistema y no permite URLs arbitrarias ni redirects fuera del origen aprobado.

Requisitos del destino: Debian o Ubuntu con systemd, Python 3, `python3-psutil`, `openssl`, `groupadd` y `useradd`. El instalador no descarga paquetes ni cambia el firewall. La cuenta de servicio `sep-admin` no tiene shell interactiva; HTTP sigue siendo de solo lectura.

## Licencia y marca

Código fuente: GNU GPL v3. Consulta [LICENSE](LICENSE). El nombre y logotipo Miura tienen condiciones independientes en [TRADEMARKS.md](TRADEMARKS.md).
