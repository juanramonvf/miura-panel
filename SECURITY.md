# Seguridad en Miura Panel

## Modelo de seguridad resumido

- **Superficie HTTP de solo lectura** servida por `live.py` como `www-data` en `DASHBOARD_PORT` (8766 por defecto). El acceso se restringe con una allowlist IPv4 fail-closed (`DASHBOARD_ALLOWED_NETWORKS`): loopback siempre incluido y solo redes loopback `127.0.0.0/8`, RFC1918 `10/8`, `172.16/12`, `192.168/16` y CGNAT/Tailscale `100.64.0.0/10`. Una lista vacía, inválida o con redes no autorizadas queda vacía (fail-closed); los listeners no loopback sin allowlist válida no arrancan.
- **Administración HTTPS opcional** con `admin-web.py` como `sep-admin` (sin shell, `NoNewPrivileges=true`, `RestrictSUIDSGID=true`, `ProtectSystem=strict`, `UMask=0077`) en `DASHBOARD_PORT+1` (8767 por defecto). Contraseña con PBKDF2-SHA256 y 510.000 iteraciones, sesiones en memoria con cookie `sep_adm`, CSRF `X-SEP-CSRF`, comprobación `allowed_origin`/same-origin, cabeceras HSTS/CSP, rate limit y recuperación por SMTP. Configuración diferida por consola con `sudo miura-panel-admin-setup`.
- **Flota SSH** con `sep-fleet` sin shell, comando forzado `spanish-empire-panel-fleet-receiver` que solo acepta `check`, `update`, `docker-probe` y `docker`, y sudoers acotado para ese usuario (actualizador y wrapper Docker con JSON ≤ 4096 bytes y acciones allowlist). El instalador no crea reglas sudoers para `sep-admin`.
- **Actualización local web** mediante socket Unix propiedad de root accesible solo por `sep-admin` (grupo, modo `0660`), helper que valida `SO_PEERCRED` (UID de `sep-admin`), lee exactamente `START\n` y solo inicia `server-dashboard-admin-local-update.service`.
- **Límites deliberados**: Miura no modifica firewall (`nftables`/`ufw`/`iptables`), DNS, router ni VPN; `--normal` no descarga paquetes; la desinstalación usa un manifiesto de propiedad conservador.

## Versiones soportadas

La versión soportada en la práctica es la última release publicada en GitHub Releases, actualmente **v1.0.53** (release inmutable publicada el 2026-12-29). Se recomienda mantener el panel actualizado con `miura-panel-update`, que usa el feed estable <https://juanramonvf.github.io/miura-panel/updates/stable.json> (sirviendo `v1.0.53`). Las correcciones de seguridad se publican sobre la versión vigente; no hay garantía de backports a versiones anteriores ni un SLA fijo de horas.

## Cómo reportar una vulnerabilidad de forma privada

1. Usa **GitHub Private Vulnerability Reporting**: <https://github.com/juanramonvf/miura-panel/security/advisories/new> (también disponible en la pestaña *Security → Advisories → Report a vulnerability* del repositorio).
2. **No** abras un issue público con detalles explotables ni publiques exploits antes de que haya un parche o plan acordado.
3. Si el formulario privado no estuviera disponible, contacta primero de forma privada con el mantenedor mediante los canales privados indicados en su perfil público de GitHub (<https://github.com/juanramonvf>) y pide un canal seguro antes de enviar detalles o pruebas de concepto. No publiques los detalles mientras tanto.

Incluye en el reporte:

- Componente afectado, versión de Miura (salida de `version.json` o paquete instalado), distribución Debian/Ubuntu y arquitectura.
- Pasos de reproducción en una VM o laboratorio propio.
- Impacto concreto observado o razonado.
- Propuesta de mitigación o parche si la tienes (opcional).

**No incluyas nunca** contraseñas reales, claves privadas, tokens, cookies, contenido de `admin.json` real, claves SSH ni configuraciones sin anonimizar que contengan secretos.

### Plazos y coordinación

El reporte se revisa lo antes posible, sin prometer un SLA artificial. La divulgación será coordinada tras publicar un parche/release o según un plan acordado contigo. Se pide investigación de buena fe en laboratorio o VM propios, sin ataques a terceros ni pruebas de denegación de servicio. Dentro de ese alcance razonable, no se tomarán acciones adversas contra quien reporte de buena fe.

### Comportamiento esperado o fuera de alcance

- Los datos del modo demo son 100 % sintéticos y ficticios; no son un fallo de privacidad.
- El aviso de certificado autofirmado local es esperado si no se importa la CA en el cliente.
- Por diseño, las métricas HTTP son accesibles desde los CIDR permitidos; el panel está pensado para redes privadas/Tailscale, no para exposición directa a Internet.
- El puerto HTTP escucha por defecto en loopback hasta que el asistente autoriza redes concretas.
- En la release publicada `v1.0.53` ya no existe `sudo_exact` ni llamadas a `sudo` en `admin-web.py` ni en `admin-fleet.py`. Las acciones web de lotes de flota y cambio de rol (`check`, `update-all`, `primary`) se rechazan explícitamente en el backend con HTTP 400 sin invocar `sudo` ni `systemctl`, y sus botones aparecen deshabilitados con explicación y alternativa CLI en [README.md](README.md). La comprobación manual (`update-check`) usa una consulta HTTPS acotada en proceso mediante `update.py` `check()` y escribe el resultado con modo `0600` solo en el `StateDirectory` de `sep-admin`; no escribe en `/var/www` ni usa privilegios. `update-local` mantiene el socket Unix fijo con `SO_PEERCRED`. **Como regla general de hardening del proyecto, no deben «arreglarse» estas limitaciones añadiendo permisos sudoers a `sep-admin` ni quitando `NoNewPrivileges`.** Si detectas una forma de que esas rutas deriven en escalada de privilegios o ejecución arbitraria, es un hallazgo de seguridad válido: repórtalo en privado.

## Reporting a vulnerability (English)

**Supported versions:** in practice, the latest GitHub Releases publication, currently **v1.0.53** (immutable release published on 2026-12-29). Please update with `miura-panel-update`, which uses the stable feed <https://juanramonvf.github.io/miura-panel/updates/stable.json> (serving `v1.0.53`); security fixes are published for the current release line without guaranteed backports or a fixed response SLA.

**How to report privately:** use GitHub Private Vulnerability Reporting at <https://github.com/juanramonvf/miura-panel/security/advisories/new> (*Security → Advisories → Report a vulnerability*). Do **not** open a public issue containing exploitable details or publish a proof of concept before a fix or disclosure plan is agreed. If the private form is unavailable, contact the maintainer privately through the private channels listed on the public GitHub profile <https://github.com/juanramonvf> and ask for a secure channel before sharing details.

Please include the affected component, Miura version (`version.json` or installed package), Debian/Ubuntu version and architecture, reproduction steps in your own VM/lab, concrete impact, and an optional mitigation. Never include real passwords, private keys, tokens, cookies, real `admin.json` contents, SSH keys or unsanitised configuration files with secrets.

Reports are reviewed as soon as possible without an artificial SLA. Disclosure is coordinated after a patch/release or according to an agreed plan. Good-faith research must stay within your own lab/VM, avoid attacks on third parties and avoid denial-of-service testing. Demo-mode data is fictional and expected; an untrusted self-signed certificate warning is expected unless you import the local CA; HTTP metrics are intentionally reachable from the configured private CIDRs. In the published `v1.0.53` release, `sudo_exact` no longer exists and neither `admin-web.py` nor `admin-fleet.py` calls `sudo`. Web fleet batch and role actions (`check`, `update-all`, `primary`) are explicitly rejected with HTTP 400 without invoking `sudo` or `systemctl`, and their buttons are disabled with an explanation and CLI alternative in [README.md](README.md). The manual check (`update-check`) runs a bounded HTTPS check in process through `update.py` `check()` and stores its result with mode `0600` only inside the `sep-admin` `StateDirectory`; it does not write to `/var/www` or use privileges. `update-local` keeps the fixed Unix socket with `SO_PEERCRED`. **As a general hardening rule for the project, do not "fix" these limitations by adding sudoers rules for `sep-admin` or removing `NoNewPrivileges`.** Any privilege-escalation or arbitrary-execution path derived from those routes is a valid security report: send it privately.
