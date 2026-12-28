# Solución de problemas

Problemas conocidos de Miura Panel v1.0.52 y cómo resolverlos. La guía general está en el [README](../README.md).

- [El panel no arranca o rechaza las conexiones](#el-panel-no-arranca-o-rechaza-las-conexiones)
- [El navegador avisa del certificado HTTPS](#el-navegador-avisa-del-certificado-https)
- [He perdido el acceso a la administración](#he-perdido-el-acceso-a-la-administración)
- [El instalador falla en `chmod 2770`](#el-instalador-falla-en-chmod-2770)
- [El puerto 8766 está ocupado](#el-puerto-8766-está-ocupado)
- [Estado de las unidades y logs](#estado-de-las-unidades-y-logs)
- [Actualización manual](#actualización-manual)
- [Los botones de flota dan error](#los-botones-de-flota-dan-error)

## El panel no arranca o rechaza las conexiones

`DASHBOARD_ALLOWED_NETWORKS`, en `/etc/server-dashboard.conf`, indica qué redes pueden entrar. Si está vacía o contiene algo no válido, el panel deniega el acceso HTTP y termina con este mensaje:

```text
DASHBOARD_ALLOWED_NETWORKS no es válida; acceso HTTP denegado
```

La lista usa CIDR IPv4 separados por comas, 64 como máximo. Solo se admiten redes dentro de estos rangos:

| Rango | Uso |
|---|---|
| `127.0.0.0/8` | Loopback, siempre incluido |
| `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16` | Redes privadas (RFC1918) |
| `100.64.0.0/10` | CGNAT y Tailscale |

Una sola red fuera de estos rangos invalida toda la lista. Ejemplo para una LAN y un equipo de Tailscale:

```text
DASHBOARD_ALLOWED_NETWORKS=192.168.1.0/24,100.64.0.10/32
```

Después reinicia el servicio web:

```sh
sudo systemctl restart server-dashboard-web.service
```

Si el panel solo responde en el propio equipo, revisa también `DASHBOARD_BIND_IP`. Con `127.0.0.1` escucha solo en loopback.

El panel nunca amplía la lista por su cuenta, porque eso abriría el acceso a redes que nadie ha autorizado. En una actualización ocurre lo siguiente:

- Si el panel escuchaba solo en loopback y no tenía lista, recibe `127.0.0.0/8`.
- Si escuchaba en otra dirección y no tiene una lista válida, el servicio no arranca hasta que la configures.

Más detalles en [v1.0.51-unit-state-rollback.md](development/v1.0.51-unit-state-rollback.md).

## El navegador avisa del certificado HTTPS

El aviso es normal con el certificado autofirmado local, porque ninguna autoridad reconocida por el navegador lo ha firmado. Antes de aceptarlo, comprueba que la dirección es la de tu servidor.

Para evitar el aviso, usa un certificado PEM propio o Let's Encrypt. Se eligen en el asistente:

```sh
sudo miura-panel-admin-setup
```

## He perdido el acceso a la administración

En el propio servidor, o por SSH, ejecuta:

```sh
sudo miura-panel-admin-setup --recover
```

El comando pide el correo y una contraseña nueva de 12 caracteres como mínimo. Cierra las sesiones anteriores y no cambia ni el certificado ni el puerto. Solo funciona si ya existe una cuenta administradora activa.

## El instalador falla en `chmod 2770`

**Síntoma:** `--normal` o `--demo` se detienen con «Operación no permitida» (`EPERM`).

**Causa:** el sistema de archivos está montado con `nosuid`, algo común en algunos LXC y contenedores, y no permite el bit setgid.

**Solución:** instala en un sistema de archivos sin `nosuid`. Si solo quieres probar el panel, usa la demo directa con `live.py`, que sí funciona con `nosuid`: es la [Vía A del README](../README.md#vía-a-demo-directa-con-livepy-sin-instalador-solo-loopback).

No uses `sudo` ni cambies permisos del anfitrión para saltarte este error.

## El puerto 8766 está ocupado

Mira qué proceso lo usa:

```sh
sudo ss -ltnp 'sport = :8766'
```

Para usar otro puerto, cambia `DASHBOARD_PORT` en `/etc/server-dashboard.conf` y reinicia el servicio:

```sh
sudo systemctl restart server-dashboard-web.service
```

En la demo, cambia el valor en `"$DEMO_ROOT/etc/server-dashboard.conf"` antes de arrancar `live.py`.

La administración HTTPS guarda su propio puerto al configurarse. Si ya la tenías activa, cambiar `DASHBOARD_PORT` no lo mueve. No elijas para HTTP el puerto que ya usa HTTPS, `8767` por defecto.

## Estado de las unidades y logs

Lista las unidades de Miura, incluidas las paradas:

```sh
systemctl list-units --all 'server-dashboard-*'
```

| Unidad | Función |
|---|---|
| `server-dashboard-web.service` | Vista HTTP de solo lectura |
| `server-dashboard-collector.timer` | Lanza el colector cada 60 segundos |
| `server-dashboard-collector.service` | Recoge los datos y termina |
| `server-dashboard-admin.service` | Administración HTTPS, si está configurada |
| `server-dashboard-docker-action.service`, `server-dashboard-docker-updates.timer` | Gestión Docker, desactivada por defecto |

Es normal ver `server-dashboard-collector.service` como inactiva entre dos ejecuciones. Si una unidad falla, mira su estado y sus últimos mensajes:

```sh
sudo systemctl status server-dashboard-web.service
sudo journalctl -u server-dashboard-web.service -n 50 --no-pager
```

Quita contraseñas, direcciones y nombres de equipos antes de pegar un log en un issue.

## Actualización manual

Comprueba si hay una versión nueva, sin instalarla:

```sh
miura-panel-update --check
```

Con `sudo`, el mismo comando guarda además el resultado en disco. Para actualizar, con confirmación previa:

```sh
sudo miura-panel-update
```

La actualización conserva la configuración, los certificados y las credenciales.

## Los botones de flota dan error

En v1.0.52 estas acciones de la web fallan con un error HTTP 400 y no cambian nada en el sistema:

- «Comprobar todos»
- «Actualizar todos»
- «★ Designar como principal» y «Quitar rol principal»
- El botón `↻` de la cabecera

La corrección está prevista en el [ROADMAP](../ROADMAP.md). No des permisos sudoers a `sep-admin` ni quites `NoNewPrivileges`.

Mientras tanto, usa la consola con tu usuario normal, sin `sudo`:

```sh
miura-panel-fleet list
miura-panel-fleet check
miura-panel-fleet update
```

Las operaciones `allow`, `revoke`, `primary`, `secondary` y `docker-*` sí necesitan `sudo`, por ejemplo:

```sh
sudo miura-panel-fleet primary
```

La consola y la web tienen listas de destinos y claves SSH distintas. Un equipo añadido en la web no aparece en `miura-panel-fleet list`. Para añadirlo en la consola, sigue la [puesta en marcha de la CLI](../README.md#flota-ssh-y-acciones-web-estado-en-v1052).
