# Miura Panel

[![Miura CI](https://github.com/juanramonvf/miura-panel/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/juanramonvf/miura-panel/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/juanramonvf/miura-panel)](https://github.com/juanramonvf/miura-panel/releases/latest)
[![Licencia: GPL v3](https://img.shields.io/badge/Licencia-GPLv3-blue.svg)](LICENSE)

[English](README.en.md) · [Releases](https://github.com/juanramonvf/miura-panel/releases) · [Issues](https://github.com/juanramonvf/miura-panel/issues) · [Discussions](https://github.com/juanramonvf/miura-panel/discussions) · [Changelog](CHANGELOG.md) · [Contribuir](CONTRIBUTING.md) · [Seguridad](SECURITY.md) · [Roadmap](ROADMAP.md)

> **English summary:** Miura Panel is a monitoring and optional remote administration dashboard for Debian/Ubuntu servers with systemd. Read the complete [English guide](README.en.md).

## Qué es Miura Panel

Miura Panel es un panel ligero para servidores Debian/Ubuntu con systemd: VPS, homelabs y máquinas de pequeña infraestructura que quieren visibilidad y administración acotada sin montar bases de datos ni brokers propios. Todo el estado vive en archivos JSON y de configuración.

- **Vista HTTP de solo lectura** (`live.py`, usuario `www-data`, puerto `DASHBOARD_PORT`, 8766 por defecto): CPU, RAM, temperaturas, carga, discos y SMART (`smartctl` opcional; `DASHBOARD_SMART=0` lo desactiva), estado Docker e imágenes actualizables, servicios systemd fallidos, actualizaciones APT (`apt list`/`apt-get -s upgrade`), red/IP/VPN y clima/IP pública con caché, historial de 7 días (`history.json`) y preferencias visuales (`/api/preferences`, JSON same-origin; en modo demo las escrituras devuelven 403).
- **Administración HTTPS opcional** (`admin-web.py`, usuario `sep-admin`, puerto `DASHBOARD_PORT+1`, 8767 por defecto): sesiones, CSRF, allowlist y control de actualización del propio panel y de flota/Docker según el estado documentado más abajo.
- **Gestión Docker opcional** con backups verificados obligatorios y recuperación manual ante migraciones de datos fallidas.
- **Gestión SSH de flota opcional** con receptor de comando forzado y permisos mínimos.
- **Sin base de datos propia ni broker de mensajes**: colector por timer systemd cada 60 s, archivos JSON/conf planos y locks.
- **Ayuda oficial enlazada desde la interfaz**: guía en <https://miura.srtgateway.ovh/help/> y novedades en <https://miura.srtgateway.ovh/news/>. La URL pública <https://juanramonvf.github.io/miura-panel/> es la página de feeds de actualización (`Miura Panel update feeds`), que enlaza el manifiesto estable `updates/stable.json`.

> Si Miura Panel te resulta útil, dejar una [estrella en GitHub](https://github.com/juanramonvf/miura-panel) ayuda a que más gente lo encuentre. Para colaborar, tienes las tareas etiquetadas como [good first issue](https://github.com/juanramonvf/miura-panel/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22) y la lista completa de [issues](https://github.com/juanramonvf/miura-panel/issues).

![Interfaz de Miura Panel en modo demo local con métricas del sistema](docs/assets/miura-panel-demo.png)

*Captura real de la demo local en modo demostración: los datos mostrados son 100 % sintéticos (sin datos reales del equipo).*

## Seguridad por diseño y lo que NO hace

- **Separación de privilegios**: `www-data` sirve HTTP de solo lectura; `sep-admin` (sin shell, `/usr/sbin/nologin`) ejecuta la administración HTTPS; `sep-fleet` (sin shell) atiende SSH con comando forzado; `root` queda acotado al colector (`server-dashboard-collector.timer`, `OnUnitActiveSec=60s`, oneshot con `ProtectSystem=strict`), broker Docker, updater y helpers de socket.
- **Allowlist de red fail-closed**: `DASHBOARD_ALLOWED_NETWORKS` admite solo loopback `127.0.0.0/8`, RFC1918 `10/8`, `172.16/12`, `192.168/16` y CGNAT/Tailscale `100.64.0.0/10`, con loopback siempre incluido. Una lista vacía, inválida o con redes no autorizadas hace que `parse_allowed_networks` devuelva `()` (fail-closed); en upgrades o listeners no-loopback sin allowlist válida no se arranca el servicio.
- **Admin HTTPS endurecido**: contraseña PBKDF2-SHA256 con 510.000 iteraciones (`admin.json` en `/etc/spanish-empire-panel/`), sesiones persistentes en `StateDirectory`, cookie `sep_adm_<puerto>`, CSRF `X-SEP-CSRF`, comprobación `allowed_origin`/same-origin, cabeceras HSTS/CSP, rate limit, recuperación/cambio de correo por SMTP (`smtplib`) y recuperación local con `sudo miura-panel-admin-setup --recover`. La unidad aplica `NoNewPrivileges=true`, `RestrictSUIDSGID=true`, `ProtectSystem=strict` y `UMask=0077`.
- **Certificados**: autofirmado local con `openssl`, PEM existente o Let's Encrypt con `certbot` (solo puede instalar `certbot` vía apt con consentimiento explícito del operador en `admin-setup`).
- **Flota SSH con mínimo privilegio**: `sep-fleet` usa comando forzado `restrict,command=".../spanish-empire-panel-fleet-receiver"` que solo acepta `check`, `update`, `docker-probe` y `docker`. El `sudoers` escrito por `fleet.py` es solo para `sep-fleet` (`--fleet-apply`, `--check` del updater y wrapper `miura-panel-fleet-docker` con JSON por stdin ≤ 4096 bytes y acciones allowlist `probe/list/update_one/update_group/update_all/status`).
- **El instalador NO crea reglas sudoers para `sep-admin`**. Solo elimina la regla legacy acotada de `server-dashboard-admin-local-update.service` si coincide exactamente (permiso `440`, sin hardlinks, contenido exacto); si difiere, aborta sin tocar.
- **Actualización local desde la web** («Actualizar solo este panel»): same-origin, sesión y CSRF; el backend usa el socket Unix `/run/server-dashboard-admin-update/trigger.sock` (grupo `sep-admin`, modo `0660`, `Accept=yes`, `MaxConnections=1`). El helper `admin-update-trigger.py` valida `SO_PEERCRED` (UID de `sep-admin`), lee exactamente `START\n` y solo inicia `server-dashboard-admin-local-update.service`. Sin sudo, conservando `NoNewPrivileges` y capabilities vacías.
- **Límites deliberados**: Miura **no** toca firewall (`nftables`/`ufw`/`iptables`), DNS, router ni configuración VPN. En instalación `--normal` no descarga paquetes (`python3-psutil` y `openssl` deben estar presentes previamente).
- **Desinstalador conservador**: usa el manifiesto de propiedad `/var/lib/server-dashboard/miura-owned.json` y solo elimina archivos regulares con hash, propietario y modo coincidentes.
- **Releases inmutables**: GitHub Releases con SHA-256 y manifiestos Pages no descendentes en <https://juanramonvf.github.io/miura-panel/updates/stable.json> (feed de actualización que sirve la última release publicada, actualmente `v1.0.54`).
- **Fixture TLS de test desactivada por defecto**: solo con `DASHBOARD_TEST_UPDATE_FIXTURE_DIR=/var/lib/server-dashboard/test-update-fixture`, bind exactamente `127.0.0.1` y ficheros root-owned se sirven rutas fijas de feed/installer/redirect lento en admin HTTPS (`127.0.0.1:8767`). El updater acepta CA local de test solo con esa configuración exacta; el modo normal exige HTTPS con CA del sistema y no permite URLs arbitrarias ni redirects fuera del origen aprobado.

### Sesión HTTPS y duración configurada

- La sesión administrativa sobrevive a recargas (`F5`), a la navegación de vuelta desde otro equipo del selector y a los reinicios del servicio o del proceso.
- La duración se configura desde Configuración con `session_hours` (`1`, `4`, `12`, `24` o `168` horas; 12 por defecto). La caducidad es absoluta desde el inicio de sesión: al expirar o cerrar sesión se invalida de verdad en el servidor. Cambiar el ajuste se aplica a las sesiones nuevas y no alarga ni vuelve eternas las ya abiertas.
- La cookie se llama `sep_adm_<puerto>` (específica de cada instancia, para evitar colisiones entre paneles del mismo host en puertos distintos), es host-only (sin `Domain`) y usa `Secure`, `HttpOnly` (no accesible desde JavaScript), `Path=/`, `Max-Age` coherente con la caducidad y `SameSite=Lax`. `Lax` permite volver desde otro equipo; las escrituras `POST` exigen origen válido (`Origin`/`Host`/`Sec-Fetch-Site`) y el token CSRF `X-SEP-CSRF`.
- El almacén vive en `/var/lib/spanish-empire-panel-admin/sessions.json` (`0600` dentro del directorio `0700` de `sep-admin`), con escritura atómica y sin tokens de sesión ni CSRF en claro en disco: solo digests SHA-256 del token y caducidad, con CSRF derivado por HMAC-SHA256 a partir de una clave MAC protegida. Al arrancar se podan las sesiones caducadas, se limita el almacén a 1000 sesiones y un fichero corrupto o inseguro falla cerrado sin tumbar el servicio. Las revocaciones (cerrar sesión, cerrar todas, cambiar contraseña o recuperar contraseña) se persisten.
- **Al actualizar desde `v1.0.53` o anterior** hay que iniciar sesión una vez: las sesiones previas estaban en memoria y usaban la cookie antigua `sep_adm`, por lo que no se migran. A partir de ese inicio de sesión, la persistencia es completa hasta la caducidad o revocación.

## Requisitos

Destino:

- Debian o Ubuntu con systemd activo, `groupadd` y `useradd`.
- Python 3, `python3-psutil` y `openssl` (instalación `--normal` no descarga paquetes; si faltan: `sudo apt install python3-psutil openssl`).
- Sistema de archivos que permita `chmod 2770`/bit setgid. En sistemas montados con `nosuid` (común en algunos LXC/contenedores) `install-spanish-empire-panel.sh:1327` devuelve `EPERM` («Operación no permitida») y el instalador `--normal`/`--demo` aborta, también con instaladores históricos. La demo directa con `live.py` sí funciona en `nosuid`.
- Opcionales: `smartctl` (SMART), Docker/Compose y `skopeo` (gestión Docker), `certbot` (Let's Encrypt con consentimiento), OpenSSH (`ssh`/`scp`, destino de flota), `tailscale` (`tailscale status --json` para descubrir peers `/32`).

Desarrollo:

- Python 3 con `psutil` (`requirements.txt`).
- Clon git con historia completa (sin `--depth 1`: los tests consultan el commit `b262303...` de `v1.0.34`).
- `bash`, `sha256sum`, `systemd-analyze` para empaquetado.
- `node` opcional para las pruebas JavaScript de `tests/test_frontend_refresh.py` (se omiten limpiamente si falta).

## Instalación rápida (v1.0.54)

Instalador autocontenido de `v1.0.54` preparado en esta rama local (`1846928` bytes, < 2 MiB; SHA-256 `5497fa4c20a9116e32999884aba61432d0cac3239936a4527628e83f604f8677`):

```sh
curl -fLO https://github.com/juanramonvf/miura-panel/releases/download/v1.0.54/install-spanish-empire-panel-v1.0.54.sh
curl -fLO https://github.com/juanramonvf/miura-panel/releases/download/v1.0.54/install-spanish-empire-panel-v1.0.54.sh.sha256
sha256sum -c install-spanish-empire-panel-v1.0.54.sh.sha256
sudo bash install-spanish-empire-panel-v1.0.54.sh --normal
```

> **Estado de la versión:** la última release publicada es **`v1.0.54`** (`version.json` sigue en `1.0.54` y `dist/` conserva los 4 artefactos de `v1.0.54` sin cambios en este PR). El backend de lotes web `check`/`update-all` descrito en la sección de flota está en la rama/PR del issue #35, pendiente de revisión del ADR, CI y merge; no forma parte de `v1.0.54` publicado. En `v1.0.54` publicado esos botones siguen deshabilitados y el backend devuelve HTTP 400.

En una instalación nueva interactiva con TTY, `--normal` ofrece un asistente de primer arranque: parte de loopback y permite elegir explícitamente candidatos LAN, WireGuard (`wg*`), ZeroTier (`zt*`) y peers individuales Tailscale (`/32`, mediante `tailscale status --json`); nunca ofrece CGNAT completo ni Docker/virtuales, y permite introducir CIDR manuales como alternativa. Opcionalmente configura HTTPS (certificado local autofirmado, PEM existente o Let's Encrypt) creando la cuenta administradora y validando el endpoint antes de activar `server-dashboard-admin.service`; al terminar muestra las URL exactas. Sin TTY (o si se omite), el instalador no pide credenciales ni activa HTTPS y la administración puede configurarse después con `sudo miura-panel-admin-setup` (recuperación local: `--recover`).

- Vista HTTP: `http://<IP>:8766/`.
- Administración HTTPS (si está activa): `https://<IP>:8767/`.
- Puertos configurables con `DASHBOARD_PORT` (admin en `DASHBOARD_PORT+1`).
- Alias y rutas conservados: `miura-panel-update`/`spanish-empire-panel-update`, `miura-panel-admin-setup` (y alias legacy `spanish-empire-panel-admin-setup` si existía), `/var/www/server-dashboard`, `/etc/server-dashboard.conf`, `/etc/spanish-empire-panel`, `/var/lib/server-dashboard`, `/var/lib/spanish-empire-panel-admin`.

## Probar en local sin instalar en el sistema (modo demo)

### Vía A: demo directa con `live.py` (sin instalador, solo loopback)

Funciona también en sistemas `nosuid` y fue verificada en puerto libre y en `8766`. Requiere `python3-psutil` porque `live.py` importa `psutil` al cargarse, aunque los datos demo son 100 % sintéticos y embebidos (`hostname` `miura-demo`, IPs de documentación `192.0.2.10`/`203.0.113.20`).

```sh
# Ejecutar desde la raíz del repositorio clonado
DEMO_ROOT="$(mktemp -d /tmp/miura-demo.XXXXXX)"
mkdir -p "$DEMO_ROOT/etc" "$DEMO_ROOT/var/www/server-dashboard/assets"
cp index.html "$DEMO_ROOT/var/www/server-dashboard/"
cp sep-logo.png "$DEMO_ROOT/var/www/server-dashboard/assets/sep-logo.png"
printf 'DASHBOARD_MODE=demo\nDASHBOARD_HTTP_BIND_IP=127.0.0.1\nDASHBOARD_ALLOWED_NETWORKS=127.0.0.0/8\nDASHBOARD_PORT=8766\n' \
  > "$DEMO_ROOT/etc/server-dashboard.conf"
MIURA_ROOT_PREFIX="$DEMO_ROOT" python3 live.py
```

Abre `http://127.0.0.1:8766/` (verás el banner `MODO DEMOSTRACIÓN`). Si el puerto está ocupado, edita `DASHBOARD_PORT` en `"$DEMO_ROOT/etc/server-dashboard.conf"` antes de arrancar. `/admin.html` y `*.py` responden 404 y `POST /api/preferences` devuelve 403 por ser de solo lectura. Para parar pulsa `Ctrl+C` y limpia únicamente la ruta temporal que hayas creado:

```sh
rm -rf -- "$DEMO_ROOT"
```

### Vía B: instalador aislado con `MIURA_ROOT_PREFIX`

El artefacto `dist/install-spanish-empire-panel-v1.0.54.sh` está versionado en el repositorio:

```sh
MIURA_ROOT_PREFIX=/tmp/miura-test-root bash dist/install-spanish-empire-panel-v1.0.54.sh --normal
# o --demo
```

En este modo el instalador usa `systemctl --root` solo para preparar enlaces de arranque bajo el prefijo, sin arrancar ni modificar el systemd del anfitrión. Requiere un sistema de archivos que no sea `nosuid` (por `chmod 2770` en `var/lib/server-dashboard/preferences`). Tras parar los procesos asociados al prefijo, elimina solo tu directorio temporal: `rm -rf -- /tmp/miura-test-root`.

## Actualización

- Aplicar: `sudo miura-panel-update` (también existe el alias `spanish-empire-panel-update`).
- Comprobar sin aplicar: `miura-panel-update --check` (imprime JSON con el estado; solo escribe estado en disco si se ejecuta como root: `sudo miura-panel-update --check`). `--fleet-apply` es interno para flota/unidad de actualización; sin argumentos aplica con confirmación.
- Las actualizaciones conservan `/etc/server-dashboard.conf`, certificados, credenciales (hash/salt), redes y estado de unidades; no repiten el asistente ni piden credenciales.
- Contrato: manifiesto JSON por HTTPS (máximo 64 KiB, `MAX_MANIFEST = 65536`, claves `version`, `installer`, `sha256`) y verificación de SHA-256 y `bash -n` antes de ejecutar el instalador. No se admiten credenciales en URL ni redirects fuera del origen aprobado.
- **Límite de tamaño**: `update.py` actual admite hasta 8 MiB (`MAX_INSTALLER`), pero la política de release (`package_release.py`, `MAX_LEGACY_INSTALLER`) exige instalador ≤ 2 MiB para mantener compatibilidad con paneles que aún usan el actualizador v1.0.34 (cuyo límite real era 2 MiB). Ver [docs/release-migration.md](docs/release-migration.md), [RELEASE_NOTES_v1.0.54.md](RELEASE_NOTES_v1.0.54.md) y [RELEASE_NOTES_v1.0.53.md](RELEASE_NOTES_v1.0.53.md).

## Desinstalación

`sudo miura-panel-uninstall` detiene y deshabilita las unidades de Miura y elimina solo archivos regulares cuyo SHA-256, propietario y modo coinciden con el manifiesto de propiedad generado por el instalador.

- Sin `--purge-data` conserva `/etc/server-dashboard.conf` y los datos.
- Con `sudo miura-panel-uninstall --purge-data` elimina además los directorios de datos de Miura y los JSON de ejecución previstos (`PURGE_DATA`). `/etc/server-dashboard.conf` se elimina **únicamente** mediante `remove_owned_config` si existe la entrada `config` en el manifiesto y coinciden huella `sha256` y metadatos `uid`/`gid`/`mode`; si la configuración fue modificada o no tiene huella exacta, se conserva.
- Nunca elimina paquetes ni cuentas/grupos del sistema, salvo cuentas dedicadas registradas como creadas que sigan cumpliendo condiciones estrictas. Una instalación sin manifiesto o con archivos ajenos/modificados se rechaza conservadoramente y requiere copia/inspección manual.
- El instalador también soporta `--upgrade` (requiere instalación previa y no se combina con `--normal`/`--demo`) y `--rollback [dir]`.

## Gestión Docker local, remota y backups

El instalador incluye las unidades `server-dashboard-docker-action.service`, `server-dashboard-docker-updates.service` y `server-dashboard-docker-updates.timer`, desactivadas por defecto. La gestión Docker es opcional y no se activa en equipos sin Docker:

- Activación local explícita: `sudo miura-panel-fleet docker-local-enable` (fija `DASHBOARD_DOCKER_UPDATER=1`, arranca el broker y el actualizador). Desactivación: `sudo miura-panel-fleet docker-local-disable`.
- Autorización remota independiente por destino: `sudo miura-panel-fleet docker-enable`; revocación: `sudo miura-panel-fleet docker-disable`. Solo permite al usuario SSH forzado `sep-fleet` ejecutar el broker JSON restringido; no concede shell ni root general.
- Tras cada actualización del árbol web, el instalador reinicia el broker para renovar su namespace systemd y pausa brevemente colector/actualizador para evitar escrituras durante el intercambio; el colector reintenta escrituras atómicas transitorias.
- El broker serializa una operación a la vez. Antes de modificar un contenedor exige una estrategia de backup verificada en `/etc/spanish-empire-panel/docker-backups.json` (propiedad root, modo `0600` recomendado). Ejemplo:

```json
{
  "containers": {
    "miapp-db": {"strategy": "sqlite", "path": "/srv/miapp/data/miapp.db"},
    "miapp-mariadb": {
      "strategy": "mariadb", "container": "miapp-mariadb",
      "database": "miapp", "user": "miapp", "password_env": "MARIADB_PASSWORD"
    },
    "miapp-postgres": {
      "strategy": "postgres", "container": "miapp-postgres",
      "database": "miapp", "user": "postgres", "password_env": "POSTGRES_PASSWORD"
    },
    "stateless-example": {"strategy": "none", "acknowledge": true}
  }
}
```

- Las copias se guardan en `/var/backups/miura-docker` con manifiesto SHA-256, datos de restauración y cobertura comprobada contra los montajes reales, incluyendo instantánea de archivos Compose y de entorno. Reglas estrictas: `sqlite` exige base en montaje persistente y no otros archivos/montajes sin cubrir (verificación con `sqlite3` API y `PRAGMA integrity_check`); `postgres` usa `pg_dump`; `mariadb` usa `mariadb-dump`; `none` exige `acknowledge=true` y solo se acepta sin montajes persistentes con escritura. Sin estrategia fiable o cobertura verificada, la actualización se bloquea.
- Actualización ordenada por `depends_on`, espera de healthchecks (`DASHBOARD_DOCKER_HEALTH_TIMEOUT`, 180 s por defecto) y comprobación de registro con timeouts (`DASHBOARD_DOCKER_CHECK_TIMEOUT`, 180 s) mediante `docker inspect`/`skopeo` con backoff.
- Rollback de Compose/imagen/estado, pero si falla una migración de datos persistentes tras recrear el contenedor **no** se arranca la imagen anterior: se detiene el servicio, se conserva el backup verificado y se deja «Recuperación manual requerida» con instrucciones y marcador `/var/lib/server-dashboard/docker-recovery/<contenedor>.json`.
- Exclusiones de actualización en lote: cambios mayores, imágenes fijadas por digest, versiones gestionadas por variables y contenedores detenidos.
- Archivos de entorno externos: se respetan los `--env-file` declarados por Compose (`com.docker.compose.project.environment_file`) validando que queden dentro de `DASHBOARD_COMPOSE_ROOTS` (por defecto `/srv`).
- `docker probe` distingue actualizador desactivado, permiso insuficiente, Docker ausente, broker ausente y falta de autorización remota.

Limitaciones documentadas (`docs/development/v1.0.52-docker-robustness.md`): `ReadWritePaths` por defecto abarca `/srv` y `/opt` (otras raíces Compose requieren drop-in systemd); solo existen las 4 estrategias de backup indicadas; las migraciones de datos que fallan tras recrear requieren recuperación manual; la matriz ARM64/Debian 12 depende de los runners y entornos disponibles.

## Flota SSH y acciones web

La última release publicada es **`v1.0.54`**. En esa release los botones «Comprobar todos» y «Actualizar todos» siguen deshabilitados y el backend rechaza `check`, `update-all` y `primary` con HTTP 400. **El backend de lotes web descrito a continuación está implementado en la rama/PR del issue #35, pendiente de revisión del ADR, CI y merge; todavía no está publicado en `v1.0.54`.**

En la administración HTTPS, la gestión de destinos/claves y escaneo de huella SSH y el Docker remoto (`docker-remote` con allowlist de operaciones y confirmación) siguen disponibles como antes y vinculados a los destinos del estado de `sep-admin`:

- **«Actualizar solo este panel» (`update-local`)**: funciona con sesión HTTPS, CSRF y same-origin mediante el socket Unix fijo con `SO_PEERCRED` (sin `sudo`).
- **Botón `↻` de comprobar nueva versión (`update-check`)**: funciona desde la web sin `sudo` ni `systemctl`; ejecuta en proceso la comprobación HTTPS acotada del actualizador oficial (`update.py` `check()`) y sirve el estado actualizado por `GET /panel-update.json` a sesión e invitado HTTPS según la allowlist pública existente. El resultado se guarda en modo `0600` en el `StateDirectory` de `sep-admin`.
- **«Comprobar todos» y «Actualizar todos» (rama/PR issue #35, sin publicar aún)**: actúan sobre la **lista web de equipos autorizados de esta página** (estado de `sep-admin`, `targets.json`), no sobre la lista personal de la CLI. Usan un socket Unix local fijo (`/run/server-dashboard-admin-fleet-trigger/trigger.sock`, `0660 root:sep-admin`) con un helper root acotado (`admin-fleet-trigger.py`) que valida `euid==0` y `SO_PEERCRED` con el UID de `sep-admin`, lee un máximo de 16 bytes y solo acepta los opcodes exactos `CHECK\n`/`UPDATE\n` para arrancar las unidades fijas `server-dashboard-admin-fleet-check.service` (timeout 1800 s) y `server-dashboard-admin-fleet-update.service` (timeout 7200 s). Ambas unidades oneshot corren como `sep-admin` con `NoNewPrivileges=true`, `RestrictSUIDSGID=true`, `ProtectSystem=strict`, `ProtectHome=true` y `StateDirectory=spanish-empire-panel-admin`; no usan `sudo`, `sudoers`, shell ni comandos/argumentos recibidos desde HTTP.
- **Progreso, historial y límites**: `admin-fleet.py` escribe `job.json`/`job-history.json` de forma atómica (`0600`) bajo `job.lock` (`flock`, `0600`, `O_NOFOLLOW`); la UI muestra el progreso y el historial en vivo y `GET /api/admin/job` reconcilia a `error` un trabajo en `running` cuyo lock ya no está tomado (proceso interrumpido). `check`/`update-all` exigen sesión HTTPS, `allowed_origin`, `X-SEP-CSRF` y JSON ≤ 4096 bytes; aplican un cooldown de 10 s y comprueban `job_in_progress()` bajo lock. `update-all` requiere que este panel sea `principal`, comprueba primero todos los destinos y solo actualiza si están accesibles, y al final actualiza este panel si tiene versión pendiente.
- **Rol principal (`★ Designar como principal` / `Quitar rol principal`)**: sigue siendo **solo por consola** con `sudo miura-panel-fleet primary` o `sudo miura-panel-fleet secondary`; el backend mantiene `primary` rechazado con HTTP 400, los botones de rol siguen deshabilitados y el helper root no tiene opcode de rol. En la UI, «Actualizar todos» aparece deshabilitado con explicación si este nodo no es principal.
- **Sin cambios de privilegios**: `sep-admin` sigue sin reglas sudoers y se mantienen `NoNewPrivileges=true`, `RestrictSUIDSGID=true`, `ProtectSystem=strict` y la allowlist IPv4 fail-closed. Si la comprobación de versión falla, la cabecera muestra el error real en lugar de «está al día».

**Convivencia de las dos listas (no se sincronizan):**

| Aspecto | Lista web (`sep-admin`) | Lista CLI por usuario (`fleet.py`) |
|---|---|---|
| Almacén | `/var/lib/spanish-empire-panel-admin/targets.json` | `~/.config/spanish-empire-panel/fleet.json` |
| Clave/huellas | `id_ed25519` y `known_hosts` en el estado de `sep-admin` | `~/.ssh/sep_fleet_ed25519` y `~/.ssh/known_hosts` del usuario |
| Uso | Botones web, `job.json` e historial web | `miura-panel-fleet check|update` en consola, usuario normal sin `sudo` |
| Alta | «Equipos autorizados» en la UI | `miura-panel-fleet init/add/remove` |

Un equipo añadido solo por la web no aparece en `miura-panel-fleet list` y viceversa. Lo que sí comparten es la designación global de rol (`/var/www/server-dashboard/fleet-role.json`, solo modificable con `sudo miura-panel-fleet primary|secondary`) y el socket fijo de actualización local del panel (`server-dashboard-admin-update-trigger.socket`, `START\n`) cuando el lote web actualiza el panel principal al final.

El diseño, modelo de amenazas y validación están en [docs/development/issue-35-fleet-web-actions-adr.md](docs/development/issue-35-fleet-web-actions-adr.md) y el seguimiento en [ROADMAP.md](ROADMAP.md) (issue #35). **No añadas permisos sudoers a `sep-admin` ni quites `NoNewPrivileges`.**

Alternativas verificadas por consola:

| Objetivo | Quién lo ejecuta | Comando |
|---|---|---|
| Inicializar clave y lista de destinos de la CLI | Usuario normal, **sin `sudo`** | `miura-panel-fleet init` |
| Listar destinos | Usuario normal, **sin `sudo`** | `miura-panel-fleet list` |
| Añadir/eliminar destino | Usuario normal, **sin `sudo`** | `miura-panel-fleet add "<nombre>" <host> [--port 22]` / `miura-panel-fleet remove <nombre>` |
| Comprobar flota (síncrono) | Usuario normal, **sin `sudo`** | `miura-panel-fleet check` |
| Actualizar flota (síncrono) | Usuario normal, **sin `sudo`**; confirmación interactiva `[s/N]`; el paso final de actualización de este equipo invoca el updater con `sudo` y requiere permiso `sudo` local | `miura-panel-fleet update` |
| Autorizar/revocar clave o rol principal | En cada destino / local **con `sudo`** | `sudo miura-panel-fleet allow '<clave pública ed25519>'` / `sudo miura-panel-fleet revoke '<clave>'`; `sudo miura-panel-fleet primary` / `sudo miura-panel-fleet secondary` (gestionan `fleet-role.json`; no habilitan API web) |
| Activación Docker opcional | Con `sudo` | `sudo miura-panel-fleet docker-local-enable` / `sudo miura-panel-fleet docker-local-disable`, `sudo miura-panel-fleet docker-enable` / `sudo miura-panel-fleet docker-disable` |
| Comprobar actualización del panel | Cualquier usuario en consola; con `sudo` guarda además el estado | `miura-panel-update --check` / `sudo miura-panel-update --check` |
| Aplicar actualización del panel | Con `sudo` | `sudo miura-panel-update` |

**Puesta en marcha de la CLI de flota (independiente de la web)**

1. En el equipo gestor, como tu usuario normal y **sin `sudo`** (requiere `openssh-client`): `miura-panel-fleet init`. Genera la clave `~/.ssh/sep_fleet_ed25519` y la lista de destinos en `~/.config/spanish-empire-panel/fleet.json` (permisos `0700`/`0600`) e imprime la orden `sudo miura-panel-fleet allow '<clave pública>'`.
2. En cada servidor destino, una sola vez y con `sudo`: `sudo miura-panel-fleet allow '<clave pública ed25519>'` (crea el usuario `sep-fleet`, su `authorized_keys` con `restrict,command=".../spanish-empire-panel-fleet-receiver"` y el `sudoers` validado con `visudo -cf`).
3. En el equipo gestor, con tu usuario normal: verifica la huella SSH del destino y añádela a tu `~/.ssh/known_hosts` (la CLI usa `StrictHostKeyChecking=yes` y no añade claves automáticamente). Opcionalmente, si este panel es el principal, ejecuta con `sudo`: `sudo miura-panel-fleet primary` (escribe el `fleet-role.json` global; no habilita API web). Para retirarlo: `sudo miura-panel-fleet secondary`.
4. En el equipo gestor, con tu usuario normal: `miura-panel-fleet add "<nombre>" <host> [--port 22]` (valida la conexión SSH antes de guardar; máximo 100 destinos), `miura-panel-fleet list`, `miura-panel-fleet check` y `miura-panel-fleet update` (interactivo).

Nota: la lista de destinos y la clave SSH de la CLI viven en el home del usuario que la ejecuta y son **independientes** de los destinos y la clave que gestiona la interfaz web (estado de `sep-admin`). Un equipo añadido solo por la web no aparece en `miura-panel-fleet list` hasta configurar el alta de la CLI.

## Desarrollo y tests

```sh
python3 -m venv .venv && . .venv/bin/activate
python3 -m pip install -r requirements.txt
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

Para probar cambios de código, construye un paquete propio y exporta `MIURA_INSTALLER_PATH`/`MIURA_MANIFEST_PATH` antes de lanzar los tests (detalles y comandos exactos en [CONTRIBUTING.md](CONTRIBUTING.md)). En entornos con `nosuid`, la suite completa falla en `chmod 2770`/setgid aunque el código sea correcto; sin `node` se omiten limpiamente las pruebas JS. Los resultados reales medidos aquí y un subconjunto reproducible en verde están en [docs/lanzamiento-2026-12-28.md](docs/lanzamiento-2026-12-28.md). Las regresiones de `v1.0.53` (acciones web sin `sudo`, socket de actualización local, UI deshabilitada y validación de entradas de `fleet.py`) están en `tests/test_admin_actions_v1053.py`, `tests/test_update_fixture.py` y `tests/test_fleet_input_validation.py`; el detalle de la validación está en [docs/development/v1.0.53-admin-web-actions.md](docs/development/v1.0.53-admin-web-actions.md). Las regresiones de `v1.0.54` (sesión persistente, cookie por instancia, CSRF y revocaciones) están en `tests/test_session_persistence_v1054.py` y [docs/development/v1.0.54-session-persistence.md](docs/development/v1.0.54-session-persistence.md). Las pruebas del backend de lotes web del issue #35 (helper root, socket, unidades systemd, reconciliación de `job.json`, límites y UI) están en `tests/test_admin_fleet_web_actions.py` (32 tests) y el ADR en [docs/development/issue-35-fleet-web-actions-adr.md](docs/development/issue-35-fleet-web-actions-adr.md); el payload de release contiene ahora 22 ficheros con `admin-fleet-trigger.py`. Los tests privilegiados con `sudo` y la integración systemd/TLS/SSH se ejecutan solo en CI o VMs desechables.

## Documentación

| Documento | Contenido |
|---|---|
| [README.en.md](README.en.md) | Guía completa en inglés. |
| [ROADMAP.md](ROADMAP.md) | Prioridades propuestas sin fechas ni compromisos. |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Flujo de contribución, entorno, tests y reglas de seguridad. |
| [SECURITY.md](SECURITY.md) | Modelo de seguridad y reporte privado de vulnerabilidades (ES/EN). |
| [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) | Normas de convivencia del proyecto. |
| [CHANGELOG.md](CHANGELOG.md) | Cambios por versión. |
| [RELEASE_NOTES_v1.0.54.md](RELEASE_NOTES_v1.0.54.md) | Notas de versión de `v1.0.54`. |
| [RELEASE_NOTES_v1.0.53.md](RELEASE_NOTES_v1.0.53.md) | Notas de versión de `v1.0.53`. |
| [docs/release-migration.md](docs/release-migration.md) | Contrato de actualización y migración de releases. |
| [docs/development/issue-35-fleet-web-actions-adr.md](docs/development/issue-35-fleet-web-actions-adr.md) | ADR, modelo de amenazas y validación de lotes web de flota (issue #35, rama/PR sin publicar). |
| [docs/development/v1.0.54-session-persistence.md](docs/development/v1.0.54-session-persistence.md) | Diseño, seguridad y validación de la sesión persistente de v1.0.54. |
| [docs/development/v1.0.53-admin-web-actions.md](docs/development/v1.0.53-admin-web-actions.md) | Diseño, seguridad y validación de las acciones web de v1.0.53. |
| [docs/development/v1.0.52-docker-robustness.md](docs/development/v1.0.52-docker-robustness.md) | Diseño y limitaciones Docker de v1.0.52. |
| [docs/development/v1.0.51-unit-state-rollback.md](docs/development/v1.0.51-unit-state-rollback.md) | Estado de unidades y rollback en v1.0.51. |
| [AGENTS.md](AGENTS.md) | Guía operativa del repositorio, también para agentes de IA. |
| [docs/lanzamiento-2026-12-28.md](docs/lanzamiento-2026-12-28.md) | Auditoría de preparación de lanzamiento y resultados de pruebas. |
| [Ayuda oficial](https://miura.srtgateway.ovh/help/) · [Novedades](https://miura.srtgateway.ovh/news/) · [Releases](https://github.com/juanramonvf/miura-panel/releases) | Recursos públicos en línea. |

## Licencia y marca

Código fuente bajo GNU GPL v3: consulta [LICENSE](LICENSE). El nombre y el logotipo Miura tienen condiciones independientes en [TRADEMARKS.md](TRADEMARKS.md); las versiones modificadas deben identificarse como no oficiales.
