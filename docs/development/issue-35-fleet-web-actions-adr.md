# ADR — Lotes web de flota (`check` y `update-all`) mediante socket root fijo (issue #35)

## Estado

**Propuesto para revisión y aprobación del propietario en el issue #35 y en el PR de la rama `openclaw/miura-issue35-fleet-web`.** Implementado en esa rama por directriz explícita del propietario de 2026-12-29 para `check` y `update-all`, de modo que el ADR y el código concreto probado se revisen juntos. **No fusionar antes de la aprobación del diseño en el issue #35.** El PR referencia `Refs #35` (no `Closes #35`) porque la decisión sobre el cambio de rol `primary`/`secondary` sigue abierta.

- Rama base: `origin/main` = `cc3dbd0329a9b78a203bad9c30b4f0b80da9e26f` (release publicada `v1.0.54`).
- Implementación de código y tests: commit `03bf2aaba906114781654f762c6f8fd58a83f6a4` (`feat(admin): run fleet web check and update via fixed root socket`).
- `version.json` sigue en `1.0.54`; no se ha modificado `index.html`, `dist/`, tags ni releases.

## Contexto

- En `v1.0.52`, `admin-web.py` llamaba a `sudo_exact('/usr/bin/systemctl', 'start', '--no-block', ...)` para acciones de flota y rol sobre cinco unidades que el instalador no definía. `sep-admin` no tiene sudoers y `server-dashboard-admin.service` aplica `NoNewPrivileges=true` y `RestrictSUIDSGID=true`, así que esas rutas fallaban cerradas con HTTP 400 (issue #30).
- En `v1.0.53` se eliminó `sudo_exact`, se sustituyó en `admin-fleet.py` el `sudo -n systemctl` residual (antiguo `admin-fleet.py:237-241`) por `trigger_local_update()` contra el socket fijo `server-dashboard-admin-update-trigger.socket` (`START\n` → `OK\n`) y se bloquearon explícitamente `check`, `update-all` y `primary` con HTTP 400 y botones deshabilitados en la UI.
- En `v1.0.54` (última release publicada) se añadieron sesiones HTTPS persistentes y cookies por instancia; los botones `check`/`update-all` seguían deshabilitados y el backend devolvía HTTP 400.
- El issue #35 dejó abierta la decisión: retirar formalmente esas vistas o ofrecer lotes con un helper/socket root fijo, `SO_PEERCRED`, opcodes constantes y unidades definidas en el instalador, con `job.json` funcional, sin sudoers para `sep-admin`, sin quitar `NoNewPrivileges`/`RestrictSUIDSGID` y aclarando la convivencia de las dos listas de destinos.

## Decisión y alcance

1. **Se exponen `check` y `update-all`** desde la administración HTTPS sobre la **lista web** de destinos de `sep-admin`, mediante un socket Unix local fijo, un helper root acotado y dos unidades oneshot fijas definidas en el instalador. La UI reactiva los botones «Comprobar todos» y «Actualizar todos»; `update-all` exige el rol principal.
2. **No se expone `primary`/`secondary`** desde la web: el rol es una decisión global del nodo que raramente cambia, exige privilegios de administrador local y merece un diseño aparte. `primary` sigue rechazado con HTTP 400 (`Usa en consola: sudo miura-panel-fleet primary o sudo miura-panel-fleet secondary`), los botones de rol siguen deshabilitados con nota de consola y el helper root **no tiene opcode de rol**. La CLI `sudo miura-panel-fleet primary|secondary` sigue siendo la única vía.
3. **Sin `sudo`, sin sudoers nuevos para `sep-admin`** y sin rebajar privilegios de ninguna unidad (`NoNewPrivileges=true`, `RestrictSUIDSGID=true`, `ProtectSystem=strict` se mantienen).
4. **Aclaración explícita de listas**: los lotes web usan la lista web de `sep-admin`; la CLI por usuario usa su propia lista y clave en el home. No se sincronizan ni migran entre sí (detalle abajo).

## Arquitectura y contrato exacto

### Componentes añadidos

| Componente | Ruta / nombre | Contrato de seguridad |
|---|---|---|
| Socket systemd | `server-dashboard-admin-fleet-trigger.socket` | `ListenStream=/run/server-dashboard-admin-fleet-trigger/trigger.sock`, `SocketUser=root`, `SocketGroup=sep-admin`, `SocketMode=0660`, `DirectoryMode=0755`, `Accept=yes`, `MaxConnections=1`, `RemoveOnStop=true`, `WantedBy=multi-user.target`. |
| Plantilla systemd | `server-dashboard-admin-fleet-trigger@.service` | `Type=oneshot`, `User=root`, `Group=root`, `WorkingDirectory=/`, `StandardInput=socket`, `StandardOutput=socket`, `UMask=0077`, `NoNewPrivileges=true`, `PrivateTmp=true`, `ProtectSystem=strict`, `ProtectHome=true`, `RestrictAddressFamilies=AF_UNIX`, `RestrictSUIDSGID=true`, `CapabilityBoundingSet=` vacío, `AmbientCapabilities=` vacío, `ExecStart=/usr/bin/python3 /usr/local/sbin/server-dashboard-admin-fleet-trigger`. Sin `[Install]`. |
| Helper root | `admin-fleet-trigger.py` → `/usr/local/sbin/server-dashboard-admin-fleet-trigger` | Fichero 22 del payload; instalado `0750 root:root` (no va al webroot `/var/www/server-dashboard`). Exige `os.geteuid()==0` (si no, rc 2 sin abrir socket); obtiene `pwd.getpwnam("sep-admin").pw_uid`; `socket.fromfd(0, AF_UNIX, SOCK_STREAM)` con timeout de peer 5 s; lee como máximo 16 bytes (`MAX_REQUEST=16`); `SO_PEERCRED` con `struct.unpack("3i", ...)` y exige `uid == expected_uid`; comparación exacta de bytes sin `.strip()`: `b"CHECK\n"` → `server-dashboard-admin-fleet-check.service`, `b"UPDATE\n"` → `server-dashboard-admin-fleet-update.service`; cualquier otro contenido, UID incorrecto, timeout o error → `ERROR\n` y rc 1 **sin invocar `systemctl`**. Ejecuta `subprocess.run(["/usr/bin/systemctl", "start", "--no-block", unit], stdin=DEVNULL, stdout=DEVNULL, stderr=DEVNULL, timeout=12, check=False)`; nunca `shell=True`, nunca `sudo`, nunca interpola entrada en `unit` ni imprime el `request` crudo. Solo `OK\n`/rc 0 si `returncode==0`. |
| Unidad lote check | `server-dashboard-admin-fleet-check.service` | Oneshot fijo `ExecStart=/usr/bin/python3 /var/www/server-dashboard/admin-fleet.py check`, `User=sep-admin`, `Group=sep-admin`, `SupplementaryGroups=server-dashboard-read server-dashboard-prefs`, `WorkingDirectory=/var/www/server-dashboard`, `TimeoutStartSec=1800`, `UMask=0077`, `NoNewPrivileges=true`, `RestrictSUIDSGID=true`, `PrivateTmp=true`, `ProtectSystem=strict`, `ProtectHome=true`, `RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6`, `UnsetEnvironment=MIURA_ROOT_PREFIX`, `ProtectKernelTunables/Modules/ControlGroups=true`, `StateDirectory=spanish-empire-panel-admin`, `StateDirectoryMode=0700`, sin `[Install]`. |
| Unidad lote update | `server-dashboard-admin-fleet-update.service` | Igual que la anterior con `ExecStart=/usr/bin/python3 /var/www/server-dashboard/admin-fleet.py update` y `TimeoutStartSec=7200` (finitos, nunca 0). |

**Por qué las unidades de lote corren como `sep-admin` y no como root:** las claves SSH (`id_ed25519`, `known_hosts`), `targets.json`, `job.json`, `job-history.json` y `job.lock` viven en `/var/lib/spanish-empire-panel-admin`, propiedad de `sep-admin`; `admin-web.py` (también `sep-admin`) debe leer `job.json`/`job-history.json` y actualizar la reconciliación sin errores de ownership, y el rol principal se lee de `/var/www/server-dashboard/fleet-role.json`. El root solo se usa para el arranque fijo de systemd; la operación SSH y de estado se ejecuta con la cuenta dedicada sin shell y con hardening.

**Por qué `admin-web.py` no conoce nombres de unidades:** solo usa la constante `FLEET_TRIGGER_SOCKET='/run/server-dashboard-admin-fleet-trigger/trigger.sock'`, la allowlist `FLEET_ACTION_REQUESTS={'check': b'CHECK\n', 'update-all': b'UPDATE\n'}` y `trigger_fleet_action(action)`. No contiene los nombres `server-dashboard-admin-fleet-check.service`, `server-dashboard-admin-fleet-update.service`, `server-dashboard-admin-primary.service`, `server-dashboard-admin-secondary.service` ni `server-dashboard-update-check.service`, ni `sudo_exact`/`'/usr/bin/sudo'`, lo que mantiene las pruebas estáticas existentes.

### Flujo web completo

1. Petición `POST /api/admin/check` o `/api/admin/update-all` con cookie de sesión `sep_adm_<puerto>` (`Secure`, `HttpOnly`, `SameSite=Lax`), `allowed_origin` (`Origin`/`Host`/`Sec-Fetch-Site`), cabecera `X-SEP-CSRF` válida y cuerpo JSON objeto ≤ 4096 bytes (`_request_body()`; el contenido extra se ignora).
2. Si `action == 'update-all'`, `role()` debe ser `True` (lee `fleet-role.json`; si no es principal, HTTP 400 `Este panel no está designado como principal. Usa en consola: sudo miura-panel-fleet primary`).
3. Bajo `lock`: cooldown de 10 s con `time.monotonic()` (`last_fleet_launch`; error `Ya se ha solicitado otra operación de flota; espera unos segundos`) y comprobación de trabajo activo con `fleet.job_in_progress()` (`Ya hay una operación de flota en curso`).
4. `trigger_fleet_action(action)`: valida `action` contra la allowlist (si no, `ValueError('Acción de flota no permitida')` sin abrir socket), socket AF_UNIX con `settimeout(5)`, `connect(FLEET_TRIGGER_SOCKET)`, `sendall(opcode)`, `shutdown(SHUT_WR)`, `recv(32)`; solo `b'OK\n'` es éxito; `OSError`/timeout se traduce a `ValueError('No se pudo contactar con el servicio local de flota')` sin rutas ni `errno`.
5. El socket systemd acepta (`Accept=yes`, `MaxConnections=1`, modo `0660 root:sep-admin`) y lanza la plantilla `server-dashboard-admin-fleet-trigger@.service` como root, que ejecuta el helper con el socket en stdin/stdout.
6. El helper valida `euid==0`, `SO_PEERCRED` uid de `sep-admin`, opcode exacto y llama a `systemctl start --no-block` sobre la unidad fija `...-fleet-check.service` o `...-fleet-update.service`.
7. `systemd` arranca la unidad oneshot como `sep-admin`; `admin-fleet.py run('check'|'update')` toma `job.lock` con `flock(LOCK_EX|LOCK_NB)`, escribe `job.json`/`job-history.json` de forma atómica y ejecuta las comprobaciones/actualizaciones SSH.
8. La respuesta HTTP 200 es `{"ok": true, "started": "check"|"update-all", ...}`; el frontend reutiliza `lastRunId`/`initialRunId`/`awaitingRun` y consulta `GET /api/admin/job` para progreso e historial; si en 18 s no aparece un lote nuevo, avisa de que no se obtuvo confirmación.

### `job.json`, locks y reconciliación (auditoría issue #35)

- `admin-fleet.py` escribe `job.json` y `job-history.json` con `tempfile.mkstemp` en `STATE`, `fsync`, `chmod 0600` y `os.replace` atómico; el directorio de estado es `0700` de `sep-admin`.
- `job.lock` se abre con `LOCK.open('a+')` y se fuerza `fchmod 0600`; el lock es `flock` no bloqueante (`LOCK_EX|LOCK_NB`). `job_in_progress()` abre un descriptor nuevo (`O_RDWR|O_CREAT|O_NOFOLLOW`, `0600`), fuerza `0600`, prueba `LOCK_EX|LOCK_NB` y libera/cierra siempre; un lock tomado devuelve `True`.
- Orden garantizado: el `write_job` final se ejecuta dentro del bloque `with LOCK` antes de soltar `flock`. Por tanto, `job.json` con `state == 'running'` y `job_in_progress() == False` implica que el proceso murió o fue matado (por ejemplo por `TimeoutStartSec`).
- `GET /api/admin/job` reconcilia ese caso a `state='error'`, `phase='finished'`, `finished` numérico, `failed_phase` con la fase anterior, items en `queued`/`checking`/`updating`/`verifying` marcados `error` con mensaje de interrupción y entrada en `job-history.json` (`fleet.add_event` + `fleet.save_history`, con `try/except OSError`). No toca un job vivo con lock tomado, conserva items ya terminados (`updated`/`pending`/`error`), mantiene la reconciliación existente de `local_pending` y normaliza un `job.json` JSON válido pero no-objeto (lista/entero) a `{'state':'idle'}`.
- El frontend muestra el progreso y el historial de esa misma fuente (`GET /api/admin/job`), con botones deshabilitados mientras hay operación en curso y `#updateAll` deshabilitado si este nodo no es `principal`.

## Modelo de amenazas

| Amenaza | Superficie / vector | Mitigación implementada | Pruebas / verificación |
|---|---|---|---|
| Comando, unidad o argumento arbitrario desde HTTP | Cuerpo JSON de `check`/`update-all` con `unit`/`command`/`host`/`action` inyectados | El cuerpo solo se valida como objeto JSON ≤ 4096; la acción sale exclusivamente del path y de una allowlist de 2 entradas; `admin-web.py` no contiene nombres de unidades ni ejecuta `subprocess`; el helper solo admite dos opcodes exactos y `systemctl` usa argv fijo sin `shell`. | `test_injected_http_body_does_not_change_fixed_action`, `test_http_check_and_update_all_start_fixed_actions_without_subprocess_or_unit_status`, `test_invalid_payloads_are_rejected_without_systemctl`, `test_helper_source_is_fixed_and_minimal`. |
| Proceso local no autorizado (otro usuario no `sep-admin`) | Conexión al socket Unix o envío de opcodes falsos | DAC del socket `0660 root:sep-admin` + directorio `0755`; helper exige `euid==0` y `SO_PEERCRED` con UID exacto de `sep-admin`; cualquier discrepancia devuelve `ERROR\n`/rc 1 sin `systemctl`. | `test_wrong_peer_uid_is_rejected_for_both_opcodes`, `test_peer_timeout_is_rejected_without_systemctl`, `test_non_root_invocation_returns_2_without_socket_or_systemctl`. |
| Slowloris / conexión colgada / payload gigante en el socket | Cliente `sep-admin` que no cierra o envía basura | `PEER_TIMEOUT=5.0` en el helper, lectura acotada `MAX_REQUEST=16` (se corta al superar 16 o al primer EOF), `Accept=yes` + `MaxConnections=1`, helper oneshot acotado, `systemctl` timeout 12 s, sin echo del `request`. | `test_peer_timeout_is_rejected_without_systemctl`, `test_invalid_payloads_are_rejected_without_systemctl` (incluye `b'A'*64`), `test_trigger_socket_and_template_match_fixed_least_privilege_profile`. |
| CSRF / sesión robada / origen externo | Navegador de terceros o petición sin sesión | Doble guarda de servidor `allowed_origin` + `X-SEP-CSRF` sobre sesión `sep_adm_<puerto>` `HttpOnly`/`Secure`/`SameSite=Lax`; sin cookie 401, sin/con CSRF erróneo u `Origin` externo o `Sec-Fetch-Site: cross-site` 403; modo demo 404. | `test_http_security_guards_apply_to_check_and_update_all` y regresiones de `tests/test_admin_actions_v1053.py` y `tests/test_session_persistence_v1054.py`. |
| Abuso por clic repetido, ráfagas o dos operaciones simultáneas | Múltiples POST legítimos o maliciosos con sesión válida | Cooldown de 10 s bajo `lock` (`time.monotonic`), comprobación `fleet.job_in_progress()` con `flock` no bloqueante, `systemctl start` idempotente sobre oneshot activo y `MaxConnections=1`; `job.lock` serializa ejecuciones. | `test_job_in_progress_and_cooldown_limit_abuse`, `test_job_lock_real_flock_detection_and_private_permissions`. |
| Denegación por acumulación de destinos u operaciones largas | Lista web grande o SSH lento | Lista máxima 100 destinos con `safe_target`; SSH no interactivo (`BatchMode=yes`, `IdentitiesOnly=yes`, `StrictHostKeyChecking=yes`, `ConnectTimeout=8`, `NumberOfPasswordPrompts=0`) con timeouts 40/1200 s; `TimeoutStartSec` finito 1800/7200 (nunca 0); `flock` + reconciliación de jobs interrumpidos evita bloqueos permanentes. | `test_get_job_reconciles_interrupted_running_job_on_disk`, `test_get_job_keeps_live_running_job_untouched_when_lock_held`, tests de `admin-fleet.py` en `test_admin_actions_v1053.py`. |
| Manipulación de `job.json`/`job.lock` por terceros | Archivos symlink o permisos laxos en el estado | Directorio `STATE` `0700` de `sep-admin`; `job.json`/`job-history.json`/`job.lock` `0600` con escritura atómica; `job_in_progress()` abre con `O_NOFOLLOW`; el contenido se lee del estado propio de `sep-admin`; JSON no-objeto se normaliza sin `AttributeError`. | `test_job_lock_real_flock_detection_and_private_permissions`, `test_get_job_normalizes_non_object_json_without_attribute_error`. |
| Fuga de secretos en logs/estado/respuestas | Errores del helper o `job.json` | El helper imprime solo `OK`/`ERROR` y nunca el `request`; `job.json`/`job-history.json` solo guardan nombres, hosts, estados, versiones y mensajes truncados (600/700 caracteres), sin claves privadas ni tokens; `admin-web.py` devuelve errores limpios sin rutas/errno; el sanitizer de CI redacta cookies `sep_adm_<puerto>`. | `test_trigger_fleet_action_socket_protocol_and_errors`, `test_valid_opcodes_start_only_fixed_fleet_units`, pruebas de sanitizer en `tests/test_session_persistence_v1054.py`. |

## Convivencia de las dos listas de destinos

| Aspecto | Lista web (`sep-admin`) | Lista CLI por usuario (`fleet.py`) |
|---|---|---|
| Almacén | `/var/lib/spanish-empire-panel-admin/targets.json` (JSON `[{name,host,port}]`) | `~/.config/spanish-empire-panel/fleet.json` (`{"targets":[...]}`) del usuario que ejecuta la CLI |
| Clave y huellas | `id_ed25519` / `known_hosts` en el estado de `sep-admin` | `~/.ssh/sep_fleet_ed25519` y `~/.ssh/known_hosts` del usuario |
| Quién la gestiona | Alta/baja y escaneo desde la web (`add`/`remove`/`scan` en `admin-web.py`) | `miura-panel-fleet init/add/remove/list` como usuario normal sin `sudo` |
| Acciones web | Botones «Comprobar todos» / «Actualizar todos», `job.json` y `job-history.json` usan **solo** esta lista | No alimenta los botones web |
| Acciones CLI | No alimenta `miura-panel-fleet list/check/update` | `miura-panel-fleet check|update` sincrónicos como usuario normal sin `sudo` |
| Sincronización | Ninguna; no se migran ni copian entre sí | Ninguna |

**Qué sí comparten:** la designación de rol del nodo en `/var/www/server-dashboard/fleet-role.json`, modificable solo por consola con `sudo miura-panel-fleet primary|secondary` (los lotes web `update-all` la leen; no la cambian), y el socket fijo de actualización local del propio panel (`server-dashboard-admin-update-trigger.socket`, opcode `START\n` → `OK\n`, sin cambios) que `admin-fleet.py update` usa al final para actualizar el panel principal si tiene versión pendiente.

**Flujo práctico para usar la web:** añadir equipos en «Equipos autorizados» (la UI valida y guarda `targets.json`), generar/ver la clave pública en «Acceso SSH restringido» y autorizarla en cada destino; después pulsar «Comprobar todos» o (si el nodo es `principal`) «Actualizar todos». **Flujo CLI independiente:** `miura-panel-fleet init` en el equipo gestor con el usuario normal, autorizar su propia clave con `sudo miura-panel-fleet allow` en cada destino y usar `miura-panel-fleet add/list/check/update`. Un destino añadido solo en la web no aparece en la CLI hasta darlo de alta allí, y viceversa.

## Compatibilidad, upgrade, rollback y desinstalación

- **Payload**: `admin-fleet-trigger.py` es el fichero 22 de la allowlist; actualizado de forma coherente en `build-installer.sh` (`FILES`), `scripts/release/package_release.py` (`ALLOWED` y validaciones de `test_demo_install`) y `tests/test_release_artifacts.py` (`EXPECTED_PAYLOAD`). El helper se instala solo en `/usr/local/sbin` vía `ALIASES`; no se copia al webroot.
- **Instalador**: las 4 unidades se escriben con validación de colisión (symlink, contenido ajeno, owner/modo/hardlink), respaldo en `BACKUP_PATHS`, allowlist `managed` de verificación de backup y rollback, y `assert_safe_managed_leaf` en preflight. En `--upgrade` desde `v1.0.54` las 4 unidades/helper no existían y se crean; en reinstalación sobre sí mismas solo se acepta el contenido propio esperado. El socket se habilita/reinicia o deshabilita junto al de update-local en `systemctl` real y en `systemctl --root` con `MIURA_ROOT_PREFIX`.
- **`admin-setup.py`**: activa/deshabilita `server-dashboard-admin-fleet-trigger.socket` junto al de update-local, incluyendo el retorno anticipado en root-prefix.
- **`upgrade_state.py`**: las 4 unidades se añaden a `MANAGED_UNITS` (opcionales/requeridas según la lista existente), el helper a `BACKUP_PATHS` y el socket de flota a `restart_units` en la restauración live; `restore_unit_states` no pasa plantillas `@` a `systemctl`. Al hacer rollback a un snapshot de `v1.0.54`, `restore_persistent_state` y el bucle `managed` del instalador eliminan las unidades/helper nuevos ausentes del snapshot y `restore_unit_states` limpia enlaces `wants` colgantes de forma segura.
- **`miura-uninstall.py`**: 4 unidades en `UNITS`, alias en `ALIASES` (y por tanto en `OWNED_PATHS`); `_stop_trigger_instances()` lista ambos patrones `server-dashboard-admin-update-trigger@*.service` y `server-dashboard-admin-fleet-trigger@*.service` y solo detiene nombres que cumplen `server-dashboard-admin-(?:update|fleet)-trigger@[A-Za-z0-9_.-]+\.service`, nunca plantillas ni nombres sospechosos.
- **Sudoers**: cero reglas nuevas para `sep-admin`. La única referencia `LEGACY_SUDOERS` del instalador sigue siendo la eliminación exacta de la regla histórica de `v1.0.53` cuando coincide; no se añade ninguna.

## Validación ejecutada en este host

Comandos y resultados reales del árbol equivalente al commit de código (host sin `root`, sin `node` y con todos los sistemas de ficheros escribibles montados `nosuid`):

- **Build temporal (no es artefacto de `dist/`):** `MIURA_OUTPUT_DIR=/tmp/miura-i35-build-final bash build-installer.sh` → instalador de `1854330` bytes (< 2 MiB), SHA-256 `2b8726f6c5ebc34db4fe3b84e9fea92f67cea7c216aa0f4e98a66bc00fb15520`; `sha256sum -c` de instalador y manifiesto de prueba OK; `bash -n` OK; `package_release.verify_installer(..., "1.0.54", ROOT)` OK (allowlist de 22 ficheros byte a byte con fuentes, sidecar y versión embebida).
- **Módulo nuevo:** `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_admin_fleet_web_actions -v` → `Ran 32 tests in 0.573s`, `OK`.
- **Batería focalizada verde (sin tests de instalador `nosuid`):**
  ```sh
  PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
    tests.test_admin_fleet_web_actions \
    tests.test_admin_actions_v1053 \
    tests.test_update_fixture \
    tests.test_miura_uninstall \
    tests.test_v1050_regressions \
    tests.test_upgrade_state_safety.UpgradeNetworkPolicyTests \
    tests.test_service_entrypoints \
    tests.test_fleet_input_validation \
    tests.test_frontend_refresh \
    tests.test_session_persistence_v1054 \
    tests.test_admin_https_bootstrap.AdminHttpsBootstrapTests.test_password_mismatch_reprompts_until_matching_passwords \
    tests.test_admin_https_bootstrap.AdminHttpsBootstrapTests.test_transient_https_unit_cleanup_on_startup_failure \
    -v
  ```
  → `Ran 118 tests in 12.900s`, `OK (skipped=10)` (los 10 skips son exclusivamente JavaScript de `test_frontend_refresh.py` por falta de `node`; `tests.test_miura_uninstall` completo no ejecuta instalador y pasa íntegro; de `test_upgrade_state_safety` se ejecuta `UpgradeNetworkPolicyTests` porque `RollbackStateTests` hace `chmod 2770` en su fixture).
- **Contratos de artefactos** con `MIURA_INSTALLER_PATH=/tmp/miura-i35-build-final/install-spanish-empire-panel-v1.0.54.sh` y `MIURA_MANIFEST_PATH=/tmp/miura-i35-build-final/miura-panel-update-manifest.json`: `tests.test_release_artifacts.ReleaseArtifactTests.test_sha256_and_legacy_manifest_contract` y `...test_payload_archive_is_complete_safe_and_matches_sources` → `Ran 2 tests in 0.071s`, `OK`.
- **Verificación de unidades:** `tests.test_admin_fleet_web_actions.InstallerFleetUnitsTests.test_four_fleet_units_verify_with_systemd_analyze` ejecuta `systemd-analyze verify` sobre las 4 unidades extraídas del instalador → OK (rc 0 sin errores en las unidades nuevas); el test de perfiles comprueba directivas de hardening, timeouts finitos y ausencia de sudoers nuevos.
- **Suite completa oficial** con `scripts/ci/run_unittest.py --run --start-directory tests` y `MIURA_INSTALLER_PATH`/`MIURA_MANIFEST_PATH` del build temporal: `296 tests, 79 failures, 4 errors, 22 skipped`; análisis automático de los 83 bloques del reporte: 100 % clasificados como `nosuid` (`chmod 2770`/`Operación no permitida`/`PermissionError` en instaladores y fixture `RollbackStateTests`, más los 2 errores de `test_release_artifacts` con `install-spanish-empire-panel-v1.0.39.sh --demo` cuyo stderr `chmod ... Operación no permitida` se reprodujo aparte); 0 fallos de otra causa.
- **Estática e integridad**: `ast.parse` de todos los `.py` modificados/creados, `bash -n` de `./*.sh` y del instalador temporal, `git diff --check` OK; enlaces relativos Markdown comprobados; `version.json`, `index.html` y `dist/` sin cambios frente a `origin/main`; `git diff --quiet origin/main -- version.json index.html dist/` OK.

## Limitaciones y trabajo no ejecutado en este host

- **`nosuid` en todos los sistemas de ficheros escribibles** (`/tmp`, `/var/tmp`, `/dev/shm`, `$HOME`, `/srv/opencode-projects` son `nosuid`): no se pudo ejecutar `package_release.py` completo con `test_demo_install` (`--demo`/`--upgrade` + `chmod 2770`), ni los tests de instalador/root-prefix de la suite completa. Esos 83 bloques están clasificados exclusivamente como `nosuid`; falta su validación real en CI GitHub (matriz x86_64/ARM64) y/o VM sin `nosuid`.
- **Sin `node`**: se omiten las 10 pruebas JavaScript de `tests/test_frontend_refresh.py`; los 3 checks estáticos de HTML y los tests estáticos de `admin.html` sí se ejecutaron.
- **Sin systemd real ni `sudo`**: no se probó la activación real del socket por systemd, el arranque de las unidades oneshot como `sep-admin` ni la integración TLS/SSH real; las pruebas de este host usan `systemd-analyze verify`, sockets `socketpair`/mocks y prefijos temporales. Pendiente de CI y de una prueba aislada en VM desechable.
- **Sin `gh` autenticado ni remoto con credenciales**: no se creó PR remoto ni push; el cuerpo de PR y los pasos de publicación quedan fuera del repo.
- **Verificación manual sugerida al revisor en VM aislada:** instalar con el instalador generado en VM con `systemd` activo, confirmar que `systemctl status server-dashboard-admin-fleet-trigger.socket` está activo y `multi-user.target.wants` contiene el socket, crear un destino de prueba en la UI, ejecutar «Comprobar todos» y verificar `journalctl -u server-dashboard-admin-fleet-check.service` y `job.json`/historial; repetir con «Actualizar todos» en un nodo principal y comprobar que sin rol principal el backend responde 400 y la UI mantiene `#updateAll` deshabilitado. Comprobar que `primary` sigue respondiendo 400 desde la web y que no existe ninguna regla sudoers nueva para `sep-admin`.
