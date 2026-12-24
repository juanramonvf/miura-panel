# Miura Panel

Miura Panel presenta información del sistema mediante HTTP de solo lectura y permite configurar el acceso administrativo mediante HTTPS autenticado.

## v1.0.52

Añade gestión Docker opcional y robusta: unidades oficiales del broker restringido y del actualizador instaladas desactivadas por defecto, activación local y remota explícitas, soporte de `environment_file` y archivos de entorno externos, comprobaciones de registro con timeouts y reintentos acotados, backups previos verificados obligatorios (`sqlite`, `postgres`, `mariadb` o `none` con confirmación), detección de cambios mayores/digests/etiquetas variables, orden por dependencias, healthchecks, rollback de compose/imagen/estado y resultados por operación. El instalador corrige el namespace del broker tras el swap web, evita el fallo transitorio del colector y muestra correctamente el estado HTTPS administrativo y diagnósticos de bind/allowlist.

Refuerza la validación del instalador, las actualizaciones y el rollback, preservando la configuración y el estado de servicios/timers. La actualización y comprobación manual requieren HTTPS con sesión administradora; el panel observa progreso/reconexión y evita recargas completas.

En una instalación nueva normal, el instalador ofrece el asistente de primer arranque: selecciona explícitamente las redes/interfases LAN, WireGuard (`wg*`), ZeroTier (`zt*`) y peers Tailscale descubiertos localmente; no toca el firewall. Docker, interfaces virtuales y loopback no se ofrecen. Cada peer Tailscale se autoriza individualmente (/32), nunca todo el rango CGNAT. Si no puede enumerar interfaces, ofrece introducir CIDR privados explícitos; el valor inicial queda solo en loopback.

Si habilitas HTTPS, el mismo asistente crea la cuenta administradora, configura el certificado y valida el endpoint antes de activar el servicio. Puedes usar un certificado local autofirmado, un PEM existente o Let’s Encrypt. El HTTPS escucha en las interfaces de red, pero aplica la allowlist y exige sesión autenticada. El instalador no abre puertos ni cambia reglas de firewall. Al terminar muestra las URL HTTP y HTTPS exactas; el panel HTTP muestra un enlace a administración HTTPS cuando está activa.

Verifica y ejecuta el instalador autocontenido publicado:

```sh
curl -fLO https://github.com/juanramonvf/miura-panel/releases/download/v1.0.52/install-spanish-empire-panel-v1.0.52.sh
curl -fLO https://github.com/juanramonvf/miura-panel/releases/download/v1.0.52/install-spanish-empire-panel-v1.0.52.sh.sha256
sha256sum -c install-spanish-empire-panel-v1.0.52.sh.sha256
sudo bash install-spanish-empire-panel-v1.0.52.sh --normal
```

La administración puede omitirse y configurarse más adelante desde consola con `sudo miura-panel-admin-setup`. Sin una terminal interactiva, el instalador no solicita credenciales ni activa HTTPS; la vista HTTP mantiene el modo de solo lectura.

El comando de actualización es `sudo miura-panel-update`. Se conserva `spanish-empire-panel-update` por compatibilidad con unidades antiguas.

Las actualizaciones no repiten el asistente ni vuelven a pedir credenciales. Conservan `/etc/server-dashboard.conf`, credenciales (hash/salt), certificados, redes y estado administrativo. Si el primer ingreso de contraseñas no coincide, el asistente lo vuelve a solicitar. `--purge-data` solo elimina `/etc/server-dashboard.conf` si el manifiesto demuestra que Miura lo creó y el hash/propietario/modo siguen intactos; configuración ambigua o modificada queda preservada. Dependencias compartidas y archivos ajenos nunca se eliminan.

## Pruebas aisladas

Para instalar en un prefijo temporal sin iniciar servicios del anfitrión:

```sh
MIURA_ROOT_PREFIX=/tmp/miura-test-root bash dist/install-spanish-empire-panel-v1.0.52.sh --normal
```

En ese modo, el instalador usa `systemctl --root` solo para preparar enlaces de arranque bajo el prefijo. No arranca ni modifica el gestor systemd del anfitrión.

## Desinstalación (builds con manifiesto de propiedad)

En la web oficial puedes copiar el comando de desinstalación verificado y ejecutarlo en la terminal del servidor. `sudo miura-panel-uninstall` detiene y deshabilita las unidades de Miura y elimina únicamente archivos regulares cuyo SHA-256 coincide con el manifiesto de propiedad creado por el instalador. Configuración y datos se conservan, incluidos los JSON de ejecución del dashboard. `sudo miura-panel-uninstall --purge-data` elimina además los directorios de datos Miura y los seis JSON de ejecución enumerados; los datos web solo se borran si son archivos regulares, sin hardlinks, escritura de grupo/otros ni ownership ajeno. La configuración bajo `/etc` se conserva incluso con purge. Paquetes/dependencias y cuentas/grupos del sistema nunca se eliminan automáticamente salvo las cuentas dedicadas registradas como creadas. Una instalación antigua sin manifiesto, o con archivos modificados, se rechaza conservadoramente y requiere copia/inspección manual.

La acción HTTPS local de actualización requiere same-origin, sesión y CSRF. Después envía una petición fija a un socket Unix root-owned accesible solo por `sep-admin`; el helper valida `SO_PEERCRED` y un opcode constante, sin sudo, argumentos HTTP ni `systemctl` general. El helper únicamente puede iniciar `server-dashboard-admin-local-update.service`. El socket y helper mantienen `NoNewPrivileges`, capabilities vacías y rutas/propietario comprobados por el instalador.

La fixture TLS de test está desactivada por defecto. Solo con `DASHBOARD_TEST_UPDATE_FIXTURE_DIR=/var/lib/server-dashboard/test-update-fixture`, bind exactamente `127.0.0.1` y ficheros root-owned se sirven rutas fijas de feed/installer/redirect lento en admin HTTPS (`127.0.0.1:8767`). El updater acepta CA local de test solo con esa configuración exacta; el modo normal exige HTTPS con CA del sistema y no permite URLs arbitrarias ni redirects fuera del origen aprobado.

Requisitos del destino: Debian o Ubuntu con systemd, Python 3, `python3-psutil`, `openssl`, `groupadd` y `useradd`. El instalador no descarga paquetes ni cambia el firewall. La cuenta de servicio `sep-admin` no tiene shell interactiva; HTTP sigue siendo de solo lectura.

## Gestión Docker local, remota y backups

El instalador incluye las unidades `server-dashboard-docker-action.service`, `server-dashboard-docker-updates.service` y `server-dashboard-docker-updates.timer`, desactivadas por defecto. La gestión Docker es opcional y no se activa en equipos sin Docker:

- Activación local explícita: `sudo miura-panel-fleet docker-local-enable` (fija `DASHBOARD_DOCKER_UPDATER=1`, arranca el broker y el actualizador). Desactivación: `sudo miura-panel-fleet docker-local-disable`.
- Autorización remota independiente por destino: `sudo miura-panel-fleet docker-enable`; revocación: `sudo miura-panel-fleet docker-disable`. El permiso solo permite al usuario SSH forzado `sep-fleet` ejecutar el broker JSON restringido; no concede shell ni root general.
- Tras cada actualización del árbol web, el instalador reinicia el broker para renovar su namespace systemd y pausa brevemente colector/actualizador para evitar escrituras durante el intercambio. El colector reintenta escrituras atómicas transitorias.

Antes de modificar un contenedor, el broker exige una estrategia de backup verificada en `/etc/spanish-empire-panel/docker-backups.json` (propiedad root, modo 0600 recomendado). Ejemplo:

```json
{
  "containers": {
    "navidrome": {"strategy": "sqlite", "path": "/srv/navidrome/data/navidrome.db"},
    "espocrm-db": {
      "strategy": "mariadb", "container": "espocrm-db",
      "database": "espocrm", "user": "espocrm", "password_env": "MARIADB_PASSWORD"
    },
    "immich_server": {
      "strategy": "postgres", "container": "immich_postgres",
      "database": "immich", "user": "postgres", "password_env": "POSTGRES_PASSWORD"
    },
    "stateless-example": {"strategy": "none", "acknowledge": true}
  }
}
```

Las copias se guardan en `/var/backups/miura-docker` con manifiesto SHA-256, datos de restauración y cobertura comprobada contra los montajes reales, incluyendo una instantánea de los archivos Compose y de entorno utilizados. `none` exige `acknowledge=true` explícito y solo se acepta si el contenedor no tiene montajes persistentes con escritura. SQLite exige que la base esté en un montaje persistente y que no haya otros archivos/montajes no cubiertos; PostgreSQL/MariaDB solo se aceptan si el contenedor objetivo no tiene datos persistentes locales sin cubrir. Sin estrategia fiable o cobertura verificada la actualización queda bloqueada. Si falla una actualización con datos persistentes tras recrear el contenedor, no se arranca automáticamente la versión anterior: se detiene el servicio, se conserva el backup verificado y se muestra «Recuperación manual requerida» con instrucciones y marcador `/var/lib/server-dashboard/docker-recovery/<contenedor>.json`. Los cambios mayores, las imágenes fijadas por digest, las versiones gestionadas por variables y los contenedores detenidos no se actualizan en lote. Las operaciones muestran resultados por contenedor, esperan healthchecks y nunca declaran rollback exitoso si los datos no se han recuperado.

Para varias tomas de entorno externas se respetan los `--env-file` declarados por Compose (`com.docker.compose.project.environment_file`), validando que estén dentro de `DASHBOARD_COMPOSE_ROOTS`. `docker probe` distingue actualizador desactivado, permiso insuficiente, Docker ausente, broker ausente y falta de autorización remota.

## Licencia y marca

Código fuente: GNU GPL v3. Consulta [LICENSE](LICENSE). El nombre y logotipo Miura tienen condiciones independientes en [TRADEMARKS.md](TRADEMARKS.md).
