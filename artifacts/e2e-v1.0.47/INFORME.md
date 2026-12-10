# Miura Panel v1.0.47 — informe de implementación y E2E

## Alcance e identificación

- Correlación A2A recibida: `project=miura-panel`, `context_id=spacebot-project-miura-panel`, `request_key=ab45518a-7a1d-4df7-a3b2-6e5f937aa189`, `message_id=6073432f-d436-5d00-81bc-501eea49af97`.
- Base consultada: `origin/main` SHA `b53c1951727d10c9d086bc089ea8ab92a96b40f9`; checkout aislado `/srv/programador/projects/miura-panel-v1047-20261210`. Ningún checkout anterior fue editado.
- Instalador v1.0.46 de referencia: SHA-256 `35485c0f12081e0033844e8ec4322b481310aa0ba1e55def7dca2114e878c1fe`.
- Instalador candidato v1.0.47 final: [install-spanish-empire-panel-v1.0.47.sh](../v1.0.47/install-spanish-empire-panel-v1.0.47.sh), SHA-256 `6788c971bed8f4f61b7ea26e50d8c1fb6c8660a03a4e002b54d036307e1026c8`.
- Manifiesto candidato SHA-256 `fbdf5be0638085c1be7bc1a5c7a99c4e7f8cf0f497be47db35e4159884a6fd61`; ambos sidecars pasan `sha256sum -c`.
- No se publicó, etiquetó, subió ni desplegó el candidato.

## Cambios de producto

- Descubrimiento IPv4 de interfaces LAN y `wg*`/`zt*`; enumera peers Tailscale en línea consultando localmente `tailscale status --json` y los ofrece de forma individual como `/32`. Docker, bridges, veth, Podman, CNI, virbr, loopback y dispositivos virtuales irrelevantes quedan excluidos. No autoriza automáticamente `100.64.0.0/10`. Sin fuentes disponibles presenta un fallback explícito de CIDR; el valor no interactivo/por defecto es solo loopback.
- El instalador imprime loopback y los endpoints solo de las interfaces seleccionadas; añade URL HTTPS administrativa completa por red seleccionada y explica acceso a `/configuracion`, login `/login` y funciones administrativas. No altera firewall ni capacidades systemd.
- Un error de coincidencia/longitud de contraseñas reitera ambos prompts hasta obtener una contraseña válida, sin abortar la instalación.
- `miura-uninstall --purge-data` solo borra `/etc/server-dashboard.conf` cuando el manifiesto conserva SHA-256, propietario, grupo y modo del archivo regular creado por el instalador, y todos coinciden. Una configuración de procedencia ambigua/modificada queda preservada; dependencias, cuentas/grupos no registrados y archivos ajenos se preservan.
- La actualización 1.0.46→1.0.47 no ejecutó el asistente ni volvió a pedir credenciales; se conservaron byte por byte configuración, `admin.json`, certificado y clave TLS.

## Reducción de regresiones — RED/GREEN

- RED de TTY reproducido antes del arreglo: una invocación sin terminal seleccionaba erróneamente el modo interactivo por comprobar solo los bits de acceso de `/dev/tty` y terminaba con `/dev/tty: No such device or address`. La prueba nueva de detección de TTY falló antes de implementar el guard `[[ -t 0 ... ]]`.
- GREEN: `test_interactive_wizard_requires_a_real_stdin_tty` pasó. Además, el instalador final se ejecutó nativamente sin TTY, terminó con código 0, no solicitó credenciales ni activó HTTPS y dejó ACL `127.0.0.0/8`.
- Contraseñas: `test_password_mismatch_reprompts_until_matching_passwords` comprueba dos intentos distintos seguidos de coincidencia válida.
- Redes: pruebas fixture cubren LAN, WireGuard, ZeroTier, peers Tailscale `/32`, exclusiones de Docker/virtualización, interfaces no disponibles y selección limitada a lo elegido. No se instalaron VPN ni se modificaron interfaces físicas/rutas.
- Purge: regresiones positiva, negativa y symlink/metadata inválida; además, ambos casos se ejercitaron con systemd nativo más abajo.

## Prueba E2E del producto en la VM

### Backup y baseline

- Antes de ejecutar instaladores se observó que no había servicios/listeners Miura activos, pero sí persistían datos/configuración históricos. Backup privado root-only creado en `/root/miura-panel-v1047-baseline-20261210/baseline.tar` (directorio `0700 root:root`, tar y sidecar `0600 root:root`), SHA-256 `9cacd66c2df6cc719ad29e2a2790f2993bad58aa25dca8e117db753b9404005d`.
- `sha256sum --check` y `tar --compare` se ejecutaron antes de las fases de instalación y tras restaurar.
- Pre/post restauración: `/etc/server-dashboard.conf` SHA-256 `be9e9291be07f5644938a1d9b3afd9f43d83a67fc4028d41f576e3e1e479b66a`; `/usr/local/sbin/miura-panel-uninstall` SHA-256 `5f9eda91afa3c18db0f74c17a65583f301e93e32a71c2a4be37bd81edf585b9d`; `tar --compare` sin diferencias.

### Instalación 1.0.46, administración web y actualización autenticada

- Se instaló la copia exacta 1.0.46 en el sistema nativo con systemd. La allowlist del test fue loopback y se activó TLS local para `127.0.0.1`; listeners HTTP/HTTPS reales fueron `127.0.0.1:8766` y `127.0.0.1:8767` durante la fase de fixture.
- Chromium headless aislado accedió a `https://127.0.0.1:8767/configuracion`; el flujo de login real llevó al usuario a la interfaz administrativa.
- En la UI del panel se creó, editó y eliminó una ficha temporal con destino `127.0.0.1:9`. Se leyó la lista de preferencias real para esperar cada persistencia. No se conectó ni sondeó dicho destino.
- Fixture de actualización restringida a `/var/lib/server-dashboard/test-update-fixture`, CA local y rutas TLS fijas en `127.0.0.1:8767`; el feed sirvió el hash exacto del artefacto candidato final. Desde la UI autenticada se pulsó «Actualizar solo este panel» y se confirmó el diálogo. `server-dashboard-admin-local-update.service`: `Result=success`, `ExecMainStatus=0`; `version.json=1.0.47`.
- Hashes antes/después del upgrade, idénticos:

  | Archivo | SHA-256 antes y después |
  |---|---|
  | `/etc/server-dashboard.conf` | `9d198435628edcc45ba7ae5de1815249ee7206719cb60c0f82bb590f285b8d47` |
  | `/etc/spanish-empire-panel/admin.json` (incluye hash/salt, no contraseña) | `4e9562f4e223b80a78fe094bb79a76e4e44dc1aeeabe7e878647ae6660635f2b` |
  | `/etc/spanish-empire-panel/admin.crt` | `7df0d4842824acc17966badfcd1614e6382fe30ee6ae00f9dd35ec9d3eb7404f` |
  | `/etc/spanish-empire-panel/admin.key` (solo digest) | `a5f1db4d94ebaad5205b9e727873eacc66517597362df281a03ea8cf59d9a9e5` |

- Se volvió a iniciar sesión en `/configuracion` con la misma identidad temporal tras el reinicio del servicio. No se registraron credenciales en el informe. Los comandos `miura-panel-update --check` y `spanish-empire-panel-update --check` devolvieron ambos `current=1.0.47`, `latest=1.0.47`, `status=ok`, `update_available=false`; los ejecutables son byte-identical.

### Desinstalación y propiedad

- `--purge-data` después del upgrade desde 1.0.46 devolvió 0; la configuración de origen ambiguo quedó preservada y un archivo marcador ajeno en web también. `python3-psutil` continuó `install ok installed`.
- Se instaló después el artefacto final 1.0.47 sin terminal; se observó `DASHBOARD_ALLOWED_NETWORKS=127.0.0.0/8`, se activó el servicio web y no se pidió ni activó administración HTTPS. La prueba `--purge-data` devolvió 0, eliminó el archivo de configuración porque su procedencia/hash/mode estaban registrados y preservó otro archivo marcador ajeno. `python3-psutil` siguió instalado.
- Se detuvieron los servicios de prueba, se retiraron listeners 8766/8767 y se restauró el backup verificado. Estado final: servicios Miura `inactive`, unidades `not-found` salvo el desinstalador de baseline, sin listeners en esos puertos y sin fixture/credencial temporal.

## Verificación de código y pruebas

- Suite completa del proyecto: `python3 scripts/ci/run_unittest.py --run --start-directory tests --report-file artifacts/v1.0.47/test-failures.txt` con `MIURA_INSTALLER_PATH` y `MIURA_MANIFEST_PATH` apuntando al candidato final → **154 pruebas, 11 skips, 0 fallos**.
- Build de release: `python3 scripts/release/package_release.py 1.0.47 artifacts/v1.0.47` → paquete autocontenido, checksum, manifest y pruebas demo/systemd verificados; installer de 1,781,334 bytes, menor que el límite heredado de 2 MiB.
- Pruebas focalizadas de primer arranque, redes y uninstall: 34 OK.
- `bash -n install-spanish-empire-panel.sh build-installer.sh`, `python3 -m py_compile network_access.py miura-uninstall.py admin-setup.py tests/test_network_access.py` y `git diff --check` → OK.
- Los 11 skips de la suite son los skips existentes del runner por dependencias/precondiciones de pruebas específicas; no invalidaron los E2E nativos descritos.

## Límites

- No había cliente WireGuard/ZeroTier/Tailscale ni segunda máquina de prueba disponibles; VPN/peer selection se verificó con fixtures locales. No se afirmó conectividad LAN entre equipos.
- No se tocó Oracle, Debian16, producción, GitHub/Pages, secretos externos, firewall, rutas o interfaces existentes. No hubo publicaciones ni despliegues.
- La configuración antigua v1.0.46 no tiene procedencia de propiedad del archivo de configuración; por seguridad su purge lo preserva. Solo una nueva instalación con manifiesto v1.0.47 puede demostrar propiedad para borrarlo.
