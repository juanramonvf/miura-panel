#!/usr/bin/env bash
# Self-contained Miura Panel installer. Run from an extracted source tree.
set -Eeuo pipefail
umask 027

APP='server-dashboard'
WEB_REL='var/www/server-dashboard'
BIN_REL='usr/local/sbin'
CONF_REL='etc/server-dashboard.conf'
STATE_REL='var/lib/server-dashboard'
PREFS_REL="$STATE_REL/preferences"
PREFS_FILE_REL="$PREFS_REL/ui.json"
READ_GROUP='server-dashboard-read'
ADMIN_GROUP='sep-admin'
ADMIN_USER='sep-admin'
ADMIN_STATE_REL='var/lib/spanish-empire-panel-admin'
ADMIN_UNIT_REL='etc/systemd/system/server-dashboard-admin.service'
ADMIN_DROPIN_REL='etc/systemd/system/server-dashboard-admin.service.d'
ADMIN_DROPIN_FILE_REL="$ADMIN_DROPIN_REL/miura-preferences.conf"
CREATED_USER=0
CREATED_ADMIN_GROUP=0
CREATED_READ_GROUP=0
CREATED_PREFS_GROUP=0
BACKUP_REL='var/backups/server-dashboard'
LEGACY_ADMIN_ALIAS_REL='usr/local/sbin/miura-panel-admin-setup'
LEGACY_ADMIN_TARGET_REL='usr/local/sbin/spanish-empire-panel-admin-setup'
MODE=''
UPGRADE=0
ROLLBACK=''
ROLLBACK_REQUESTED=0
NETWORK_POLICY=''
ROOT_PREFIX=''
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
PAYLOAD_TMP=''
BACKUP=''
INSTALL_STARTED=0
ROOT_PREFIX_DB_SNAPSHOT=''
ROOT_PREFIX_DB_MUTATED=0
CONF_CREATED=0
CONF_MODIFIED=0
DEFAULT_ALLOWED_NETWORKS='127.0.0.0/8'
ALLOWED_NETWORKS_VALUE="$DEFAULT_ALLOWED_NETWORKS"
SELECTED_ACCESS_ROWS=()
ADMIN_BIND_IP_VALUE='127.0.0.1'
INTERACTIVE=0
[[ -t 0 && -r /dev/tty && -w /dev/tty ]] && INTERACTIVE=1
OLD_WEB=''
OLD_HOLDER=''
snapshot_root_prefix_accounts() {
  [[ -n "$ROOT_PREFIX" ]] || return 0
  ROOT_PREFIX_DB_SNAPSHOT="$(mktemp -d -t miura-root-prefix-accounts.XXXXXX)" ||
    fail 'No se pudo crear la copia privada de las cuentas del root prefix'
  chmod 0700 "$ROOT_PREFIX_DB_SNAPSHOT"
  python3 - "$ROOT_PREFIX" "$ROOT_PREFIX_DB_SNAPSHOT" <<'PY'
import json,os,pathlib,stat,sys
root=pathlib.Path(sys.argv[1]).resolve(strict=True); backup=pathlib.Path(sys.argv[2])
etc=root/'etc'; metadata={'etc':None,'files':{}}
try:
 st=etc.lstat()
 if not stat.S_ISDIR(st.st_mode): raise SystemExit('etc del root prefix no es un directorio seguro')
 metadata['etc']={'uid':st.st_uid,'gid':st.st_gid,'mode':stat.S_IMODE(st.st_mode)}
except FileNotFoundError: pass
if metadata['etc'] is not None:
 for name in ('passwd','group'):
  path=etc/name
  try: st=path.lstat()
  except FileNotFoundError:
   metadata['files'][name]=None; continue
  if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1:
   raise SystemExit(f'etc/{name} del root prefix no es regular y exclusivo')
  fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
  try:
   opened=os.fstat(fd)
   if (opened.st_dev,opened.st_ino)!=(st.st_dev,st.st_ino):
    raise SystemExit(f'etc/{name} cambió durante la copia previa')
   chunks=[]
   while True:
    block=os.read(fd,65536)
    if not block:break
    chunks.append(block)
  finally:os.close(fd)
  target=backup/name
  with target.open('xb') as output:
   output.write(b''.join(chunks));output.flush();os.fsync(output.fileno())
  target.chmod(0o600)
  metadata['files'][name]={'uid':st.st_uid,'gid':st.st_gid,'mode':stat.S_IMODE(st.st_mode)}
(backup/'manifest.json').write_text(json.dumps(metadata)+'\n',encoding='utf-8')
(backup/'manifest.json').chmod(0o600)
PY
}

restore_root_prefix_accounts() {
  [[ -n "$ROOT_PREFIX_DB_SNAPSHOT" && -d "$ROOT_PREFIX_DB_SNAPSHOT" ]] || return 0
  python3 - "$ROOT_PREFIX" "$ROOT_PREFIX_DB_SNAPSHOT" <<'PY'
import json,os,pathlib,stat,sys,tempfile
root=pathlib.Path(sys.argv[1]).resolve(strict=True); backup=pathlib.Path(sys.argv[2])
manifest=backup/'manifest.json'
if manifest.is_symlink() or not manifest.is_file(): raise SystemExit('Copia de cuentas del root prefix inválida')
data=json.loads(manifest.read_text(encoding='utf-8')); etc=root/'etc'
if etc.is_symlink() or (etc.exists() and not etc.is_dir()): raise SystemExit('Rollback de cuentas rechazado: etc inseguro')
if data['etc'] is not None: etc.mkdir(mode=0o755,exist_ok=True)
for name in ('passwd','group'):
 meta=data['files'].get(name); path=etc/name
 if meta is None:
  try: st=path.lstat()
  except FileNotFoundError: continue
  if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1: raise SystemExit(f'Rollback de cuentas rechazado: etc/{name} cambió a archivo inseguro')
  path.unlink(); continue
 source=backup/name
 if source.is_symlink() or not source.is_file() or source.stat().st_nlink!=1:
  raise SystemExit(f'Copia de etc/{name} inválida')
 if path.is_symlink() or (path.exists() and (not path.is_file() or path.stat().st_nlink!=1)):
  raise SystemExit(f'Rollback de cuentas rechazado: etc/{name} inseguro')
 fd,tmp=tempfile.mkstemp(prefix=f'.{name}.restore-',dir=etc)
 try:
  os.fchown(fd,meta['uid'],meta['gid']);os.fchmod(fd,meta['mode'])
  with source.open('rb') as incoming:
   while True:
    block=incoming.read(65536)
    if not block:break
    view=memoryview(block)
    while view:view=view[os.write(fd,view):]
  os.fsync(fd);os.close(fd);fd=-1
  os.replace(tmp,path)
 finally:
  if fd>=0:os.close(fd)
  try:os.unlink(tmp)
  except FileNotFoundError:pass
if data['etc'] is not None:
 st=data['etc']; os.chown(etc,st['uid'],st['gid']);os.chmod(etc,st['mode'])
else:
 try:etc.rmdir()
 except OSError:pass
PY
}

discard_root_prefix_account_snapshot() {
  [[ -z "$ROOT_PREFIX_DB_SNAPSHOT" || ! -d "$ROOT_PREFIX_DB_SNAPSHOT" ]] || rm -rf "$ROOT_PREFIX_DB_SNAPSHOT"
  ROOT_PREFIX_DB_SNAPSHOT=''
}

finish_root_prefix_account_transaction() {
  local status="$1"
  if ((status != 0 && ROOT_PREFIX_DB_MUTATED)); then
    if ! restore_root_prefix_accounts; then
      printf 'ERROR: no se pudo restaurar etc/passwd y etc/group del root prefix; copia privada: %s\n' "$ROOT_PREFIX_DB_SNAPSHOT" >&2
      return 1
    fi
  fi
  discard_root_prefix_account_snapshot
}

cleanup_payload() {
  local status=$?
  trap - EXIT
  finish_root_prefix_account_transaction "$status"
  [[ -z "$PAYLOAD_TMP" ]] || rm -rf "$PAYLOAD_TMP"
  return "$status"
}
trap cleanup_payload EXIT

# A built installer carries its complete source payload after this script.
# When invoked from an extracted repository tree, use that tree directly.
if [[ ! -f "$SCRIPT_DIR/version.json" ]]; then
  MARKER_LINE="$(awk '/^__MIURA_PANEL_SOURCE_ARCHIVE_BELOW__$/ {print NR; exit}' "${BASH_SOURCE[0]}")"
  [[ -n "$MARKER_LINE" ]] || { echo 'ERROR: Falta version.json y no hay carga autocontenida' >&2; exit 1; }
  PAYLOAD_TMP="$(mktemp -d -t miura-panel-source.XXXXXX)"
  tail -n "+$((MARKER_LINE + 1))" "${BASH_SOURCE[0]}" | base64 -d > "$PAYLOAD_TMP/source.tar.gz" || { echo 'ERROR: Carga autocontenida dañada' >&2; exit 1; }
  python3 - "$PAYLOAD_TMP/source.tar.gz" "$PAYLOAD_TMP/source" <<'PY'
import pathlib, shutil, sys, tarfile
allowed = {
    'version.json', 'index.html', 'admin.html', 'admin-login.html', 'admin-reset.html', 'sep-logo.png',
    'collect.py', 'live.py', 'admin-web.py', 'admin-setup.py', 'admin-fleet.py', 'fleet.py', 'upgrade_state.py',
    'fleet-docker.py', 'fleet-receiver.py', 'docker-action.py', 'docker-updates.py', 'update.py', 'miura-uninstall.py', 'admin-update-trigger.py', 'admin-fleet-trigger.py', 'network_access.py',
}
dest = pathlib.Path(sys.argv[2])
with tarfile.open(sys.argv[1], 'r:gz') as bundle:
    members = bundle.getmembers()
    if len(members) > len(allowed) + 1:
        raise SystemExit('Carga autocontenida rechazada: demasiados miembros')
    found = set()
    source_dirs = 0
    for member in members:
        path = pathlib.PurePosixPath(member.name)
        if path.is_absolute() or '..' in path.parts or '\\' in member.name:
            raise SystemExit('Carga autocontenida rechazada: ruta insegura')
        if member.isdir() and member.name.rstrip('/') == 'source':
            source_dirs += 1
            continue
        if not member.isfile() or len(path.parts) != 2 or path.parts[0] != 'source' or path.parts[1] not in allowed:
            raise SystemExit('Carga autocontenida rechazada: archivo no permitido')
        if path.parts[1] in found or member.size > 8 * 1024 * 1024:
            raise SystemExit('Carga autocontenida rechazada: duplicado o archivo demasiado grande')
        found.add(path.parts[1])
    if found != allowed or source_dirs != 1:
        raise SystemExit('Carga autocontenida incompleta')
    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    for member in members:
        path = pathlib.PurePosixPath(member.name)
        if member.isdir():
            continue
        target = dest / path.parts[1]
        with bundle.extractfile(member) as source, target.open('xb') as output:
            shutil.copyfileobj(source, output)
        target.chmod(0o600)
PY
  SCRIPT_DIR="$PAYLOAD_TMP/source"
fi
usage() {
  cat <<'EOF'
Uso:
  sudo ./install-spanish-empire-panel.sh --normal
  sudo ./install-spanish-empire-panel.sh --demo
  sudo ./install-spanish-empire-panel.sh --upgrade
  sudo ./install-spanish-empire-panel.sh --rollback [directorio-copia]

Para pruebas aisladas, define MIURA_ROOT_PREFIX=/ruta/temporal. En ese modo no
se requieren privilegios y no se invoca systemd.
EOF
}

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
while (($#)); do
  case "$1" in
    --normal) [[ -z "$MODE" ]] || fail 'Selecciona un solo modo'; MODE=normal ;;
    --demo) [[ -z "$MODE" ]] || fail 'Selecciona un solo modo'; MODE=demo ;;
    --upgrade) UPGRADE=1 ;;
    --rollback)
      ROLLBACK_REQUESTED=1
      if (($# >= 2)) && [[ "$2" != -* ]]; then ROLLBACK="$2"; shift 2; else shift; fi
      continue
      ;;
    -h|--help) usage; exit 0 ;;
    *) fail "Opción desconocida: $1" ;;
  esac
  shift
done

ROOT_PREFIX="${MIURA_ROOT_PREFIX:-}"
if [[ -z "$ROOT_PREFIX" && $EUID -ne 0 ]]; then fail 'Ejecuta con sudo o define MIURA_ROOT_PREFIX para una prueba aislada'; fi
if [[ -n "$ROOT_PREFIX" ]]; then
  mkdir -p "$ROOT_PREFIX"
  ROOT_PREFIX="$(cd -- "$ROOT_PREFIX" && pwd -P)"
  [[ "$ROOT_PREFIX" != / ]] || fail 'MIURA_ROOT_PREFIX no puede ser /; usa una raíz temporal independiente'
  command -v python3 >/dev/null || fail 'La prueba aislada necesita python3 en el sistema que ejecuta el instalador'
  snapshot_root_prefix_accounts
else
  [[ -x /usr/bin/python3 ]] || fail 'No se encuentra /usr/bin/python3; instala Python 3 antes de continuar'
  /usr/bin/python3 -c 'import psutil' >/dev/null 2>&1 || fail 'Falta psutil para Python 3. Instala el paquete del sistema python3-psutil y vuelve a ejecutar el instalador'
  [[ -f /etc/debian_version ]] || fail 'Esta versión candidata requiere Debian o Ubuntu con systemd'
  command -v systemctl >/dev/null || fail 'No se encuentra systemctl; se requiere Debian/Ubuntu con systemd'
  [[ -d /run/systemd/system ]] || fail 'systemd no está activo; ejecuta el instalador en el sistema anfitrión, no en un contenedor sin systemd'
fi
root_path() { printf '%s/%s' "${ROOT_PREFIX%/}" "${1#/}"; }
assert_safe_path() {
  local rel="${1#/}" current="${ROOT_PREFIX:-}" part
  [[ -n "$current" ]] || current=/
  IFS='/' read -r -a components <<< "$rel"
  for part in "${components[@]}"; do
    [[ -n "$part" ]] || continue
    current="${current%/}/$part"
    [[ ! -L "$current" ]] || fail "Ruta de instalación enlazada; operación cancelada: $current"
    [[ ! -e "$current" || -d "$current" ]] || fail "Se esperaba un directorio de instalación: $current"
  done
}
assert_safe_root_prefix_systemd_wants() {
  [[ -n "$ROOT_PREFIX" ]] || return 0
  # systemctl --root creates/removes entries below these paths. Validate the
  # target directories and every ancestor before it can follow an external
  # symlink or write outside the isolated root.
  assert_safe_path 'etc/systemd/system/multi-user.target.wants'
  assert_safe_path 'etc/systemd/system/timers.target.wants'
}
assert_safe_leaf() {
  [[ ! -L "$1" ]] || fail "No se permite un enlace simbólico en un archivo gestionado: $1"
  [[ ! -e "$1" || -f "$1" ]] || fail "El destino gestionado debe ser un archivo regular: $1"
  if [[ -f "$1" ]] && (( $(stat -c '%h' -- "$1") > 1 )); then fail "No se permite un enlace físico en un archivo gestionado: $1"; fi
}
assert_safe_root_owned_chain() {
  local path="$1" boundary expected_uid owner mode
  boundary="${ROOT_PREFIX:-/}"
  boundary="$(cd -- "$boundary" && pwd -P)"
  expected_uid=0
  [[ -z "$ROOT_PREFIX" ]] || expected_uid="$EUID"
  while [[ ! -e "$path" ]]; do
    [[ "$path" != "$boundary" && "$path" != / ]] || fail "No existe un directorio seguro para el drop-in: $path"
    path="$(dirname -- "$path")"
  done
  [[ -d "$path" && ! -L "$path" ]] || fail "El padre del drop-in debe ser un directorio real: $path"
  while :; do
    owner="$(stat -c '%u' -- "$path")"
    mode="$(stat -c '%a' -- "$path")"
    [[ "$owner" == "$expected_uid" ]] || fail "Un directorio del drop-in no pertenece al propietario esperado: $path"
    (( (8#$mode & 0022) == 0 )) || fail "Un directorio del drop-in permite escritura a grupo u otros: $path"
    [[ "$path" == "$boundary" ]] && break
    [[ "$path" != / ]] || fail 'No se pudo confinar la comprobación del drop-in al root prefix'
    path="$(dirname -- "$path")"
  done
}
assert_safe_legacy_admin_alias() {
  local path="$1" expected_target target_path parent_path expected_uid target_uid root_boundary
  local target_mode target_links parent_uid parent_mode
  expected_target='spanish-empire-panel-admin-setup'
  [[ "$path" == "$(root_path "$LEGACY_ADMIN_ALIAS_REL")" && -L "$path" ]] ||
    fail "Solo se admite el alias heredado conocido de Miura Panel: $path"
  [[ "$(readlink -- "$path")" == "$expected_target" ]] ||
    fail "El alias heredado de administración tiene un destino no permitido: $path"
  target_path="$(root_path "$LEGACY_ADMIN_TARGET_REL")"
  parent_path="$(dirname -- "$path")"
  [[ -f "$target_path" && ! -L "$target_path" ]] ||
    fail "El destino del alias heredado debe ser un archivo regular: $target_path"

  # A normal installation runs as root. In a root-prefix test, the fixture
  # belongs to the test runner, so validate against that isolated owner.
  expected_uid=0
  [[ -z "$ROOT_PREFIX" ]] || expected_uid="$EUID"
  target_uid="$(stat -c '%u' -- "$target_path")"
  target_mode="$(stat -c '%a' -- "$target_path")"
  target_links="$(stat -c '%h' -- "$target_path")"
  [[ "$target_uid" == "$expected_uid" ]] ||
    fail "El destino del alias heredado no pertenece al usuario esperado: $target_path"
  (( (8#$target_mode & 0022) == 0 && (8#$target_mode & 07000) == 0 && (8#$target_mode & 0100) != 0 )) ||
    fail "El destino del alias heredado debe ser ejecutable por su propietario y no escribible por grupo u otros: $target_path"
  root_boundary="${ROOT_PREFIX:-/}"
  root_boundary="$(cd -- "$root_boundary" && pwd -P)"
  while :; do
    parent_uid="$(stat -c '%u' -- "$parent_path")"
    parent_mode="$(stat -c '%a' -- "$parent_path")"
    [[ "$parent_uid" == "$expected_uid" ]] ||
      fail "Un directorio del alias heredado no pertenece al usuario esperado: $parent_path"
    (( (8#$parent_mode & 0022) == 0 )) ||
      fail "Un directorio del alias heredado no puede ser escribible por grupo u otros: $parent_path"
    [[ "$parent_path" == "$root_boundary" ]] && break
    [[ "$parent_path" == / ]] && fail 'No se pudo confinar la comprobación del alias heredado al root prefix'
    parent_path="$(dirname -- "$parent_path")"
  done
  [[ "$target_links" == 1 ]] || fail "No se permite un destino heredado con enlaces físicos: $target_path"
}
assert_safe_legacy_uninstall_alias() {
  local path="$1" target_path expected_uid target_uid target_mode target_links parent_path
  local parent_uid parent_mode root_boundary
  [[ "$path" == "$(root_path usr/local/sbin/miura-panel-uninstall)" && -L "$path" ]] ||
    fail "Solo se admite el alias de desinstalación heredado conocido: $path"
  [[ "$(readlink -- "$path")" == 'uninstall-server-dashboard.sh' ]] ||
    fail 'El alias heredado de desinstalación tiene un destino no permitido'
  target_path="$(root_path usr/local/sbin/uninstall-server-dashboard.sh)"
  [[ -f "$target_path" && ! -L "$target_path" ]] ||
    fail 'El destino del alias heredado de desinstalación debe ser un archivo regular'
  expected_uid=0; [[ -z "$ROOT_PREFIX" ]] || expected_uid="$EUID"
  target_uid="$(stat -c '%u' -- "$target_path")"
  target_mode="$(stat -c '%a' -- "$target_path")"
  target_links="$(stat -c '%h' -- "$target_path")"
  [[ "$target_uid" == "$expected_uid" && "$target_links" == 1 ]] ||
    fail 'El destino del alias heredado de desinstalación no tiene ownership exclusivo esperado'
  (( (8#$target_mode & 0022) == 0 && (8#$target_mode & 07000) == 0 && (8#$target_mode & 0100) != 0 )) ||
    fail 'El destino del alias heredado de desinstalación tiene permisos inseguros'
  parent_path="$(dirname -- "$path")"
  root_boundary="$(cd -- "${ROOT_PREFIX:-/}" && pwd -P)"
  while :; do
    parent_uid="$(stat -c '%u' -- "$parent_path")"
    parent_mode="$(stat -c '%a' -- "$parent_path")"
    [[ "$parent_uid" == "$expected_uid" ]] && (( (8#$parent_mode & 0022) == 0 )) ||
      fail 'Un directorio del alias heredado de desinstalación no es seguro'
    [[ "$parent_path" == "$root_boundary" ]] && break
    [[ "$parent_path" != / ]] || fail 'No se pudo confinar el alias heredado al root prefix'
    parent_path="$(dirname -- "$parent_path")"
  done
}
assert_safe_legacy_update_alias() {
  local path="$1" target_path parent_path expected_uid target_uid target_mode target_links
  local parent_uid parent_mode root_boundary
  [[ "$path" == "$(root_path usr/local/sbin/miura-panel-update)" && -L "$path" ]] || fail 'Alias updater heredado inesperado'
  [[ "$(readlink -- "$path")" == 'spanish-empire-panel-update' ]] || fail 'El symlink heredado del actualizador apunta a un destino no permitido'
  target_path="$(root_path usr/local/sbin/spanish-empire-panel-update)"
  [[ -f "$target_path" && ! -L "$target_path" ]] || fail 'El destino del updater heredado debe ser un archivo regular'
  expected_uid=0; [[ -z "$ROOT_PREFIX" ]] || expected_uid="$EUID"
  target_uid="$(stat -c '%u' -- "$target_path")"; target_mode="$(stat -c '%a' -- "$target_path")"; target_links="$(stat -c '%h' -- "$target_path")"
  [[ "$target_uid" == "$expected_uid" && "$target_links" == 1 ]] || fail 'El destino del updater heredado no tiene owner esperado o tiene hardlinks'
  (( (8#$target_mode & 0022) == 0 && (8#$target_mode & 07000) == 0 && (8#$target_mode & 0100) != 0 )) || fail 'El destino del updater heredado tiene permisos inseguros'
  parent_path="$(dirname -- "$path")"; root_boundary="$(cd -- "${ROOT_PREFIX:-/}" && pwd -P)"
  while :; do
    parent_uid="$(stat -c '%u' -- "$parent_path")"; parent_mode="$(stat -c '%a' -- "$parent_path")"
    [[ "$parent_uid" == "$expected_uid" ]] && (( (8#$parent_mode & 0022) == 0 )) || fail 'Un directorio del symlink updater heredado es inseguro'
    [[ "$parent_path" == "$root_boundary" ]] && break
    [[ "$parent_path" != / ]] || fail 'No se pudo confinar el symlink updater al root prefix'
    parent_path="$(dirname -- "$parent_path")"
  done
}
assert_safe_managed_leaf() {
  local path="$1"
  if [[ "$path" == "$(root_path "$LEGACY_ADMIN_ALIAS_REL")" && -L "$path" ]]; then
    assert_safe_legacy_admin_alias "$path"
  elif [[ "$path" == "$(root_path usr/local/sbin/miura-panel-update)" && -L "$path" ]]; then
    assert_safe_legacy_update_alias "$path"
  elif [[ "$path" == "$(root_path usr/local/sbin/miura-panel-uninstall)" && -L "$path" ]]; then
    assert_safe_legacy_uninstall_alias "$path"
  else
    assert_safe_leaf "$path"
  fi
}

UPDATE_UNIT_REL='etc/systemd/system/server-dashboard-admin-local-update.service'
UPDATE_UNIT_CONTENT='[Unit]
Description=Miura Panel admin-triggered local update
After=network-online.target

[Service]
Type=oneshot
User=root
UMask=0027
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
TimeoutStartSec=1500
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
Environment=MIURA_TEST_UPDATE_CA=/var/lib/server-dashboard/test-update-fixture/ca.pem
ExecStart=/usr/bin/python3 /usr/local/sbin/spanish-empire-panel-update --fleet-apply'
UPDATE_UNIT_OLD_CONTENT='[Unit]
Description=Miura Panel admin-triggered local update
After=network.target

[Service]
Type=oneshot
User=root
UMask=0027
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
Environment=MIURA_TEST_UPDATE_CA=/var/lib/server-dashboard/test-update-fixture/ca.pem
ExecStart=/usr/bin/python3 /usr/local/sbin/spanish-empire-panel-update --fleet-apply'
UPDATE_UNIT_OBSERVED_LEGACY_CONTENT='[Unit]
Description=Actualizar Miura Panel local, solicitado por administrador HTTPS
After=network-online.target

[Service]
Type=oneshot
User=root
ExecStart=/usr/local/sbin/spanish-empire-panel-update --fleet-apply
TimeoutStartSec=1500
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=false'
validate_existing_update_unit() {
  local path existing expected_owner
  path="$(root_path "$UPDATE_UNIT_REL")"
  [[ ! -L "$path" ]] || fail 'El unit local-update es un enlace simbólico'
  [[ ! -e "$path" ]] && return 0
  [[ -f "$path" && "$(stat -c '%h' -- "$path")" == 1 ]] || fail 'El unit local-update no es un archivo regular exclusivo'
  expected_owner=0; [[ -z "$ROOT_PREFIX" ]] || expected_owner="$EUID"
  [[ "$(stat -c '%u:%a' -- "$path")" == "$expected_owner:644" ]] || fail 'Ownership/modo del unit local-update cambió'
  existing="$(cat -- "$path")"
  [[ "$existing" == "$UPDATE_UNIT_CONTENT" || "$existing" == "$UPDATE_UNIT_OLD_CONTENT" ||
     "$existing" == "$UPDATE_UNIT_OBSERVED_LEGACY_CONTENT" ]] || fail 'El unit local-update contiene cambios ajenos'
}

# Check every parent before reading configuration or creating backup/staging
# files. This also confines the root-prefix test harness when its tree is
# pre-populated with attacker-controlled symlinks.
assert_safe_path "$BACKUP_REL"
assert_safe_path "$WEB_REL"
assert_safe_path "$STATE_REL"
assert_safe_path "$ADMIN_STATE_REL"
assert_safe_path "$PREFS_REL"
assert_safe_path "$ADMIN_DROPIN_REL"
assert_safe_path "$BIN_REL"
assert_safe_path 'etc/systemd/system'
assert_safe_path "$(dirname "$CONF_REL")"
assert_safe_leaf "$(root_path "$CONF_REL")"
assert_safe_leaf "$(root_path "$PREFS_FILE_REL")"
assert_safe_leaf "$(root_path "$ADMIN_DROPIN_FILE_REL")"
for rel in \
  usr/local/sbin/server-dashboard-collect.py usr/local/sbin/server-dashboard-live.py \
  usr/local/sbin/server-dashboard-admin.py usr/local/sbin/miura-panel-admin-setup \
  usr/local/sbin/server-dashboard-admin-update-trigger \
  usr/local/sbin/server-dashboard-admin-fleet-trigger \
  usr/local/sbin/sep-admin-fleet.py usr/local/sbin/miura-panel-fleet \
  usr/local/sbin/miura-panel-fleet-docker usr/local/sbin/spanish-empire-panel-fleet-receiver \
  usr/local/sbin/server-dashboard-docker-action.py usr/local/sbin/server-dashboard-docker-updates.py \
  usr/local/sbin/spanish-empire-panel-update \
  var/backups/server-dashboard/latest \
  etc/systemd/system/server-dashboard-web.service \
  etc/systemd/system/server-dashboard-collect.service \
  etc/systemd/system/server-dashboard-collect.timer \
  etc/systemd/system/server-dashboard-collector.service \
  etc/systemd/system/server-dashboard-collector.timer \
  etc/systemd/system/server-dashboard-docker-action.service \
  etc/systemd/system/server-dashboard-docker-updates.service \
  etc/systemd/system/server-dashboard-docker-updates.timer \
  etc/systemd/system/server-dashboard-admin.service \
  etc/systemd/system/server-dashboard-admin-fleet-check.service \
  etc/systemd/system/server-dashboard-admin-fleet-update.service \
  etc/systemd/system/server-dashboard-admin-fleet-trigger.socket \
  'etc/systemd/system/server-dashboard-admin-fleet-trigger@.service' \
  etc/systemd/system/server-dashboard-admin-local-update.service \
  etc/systemd/system/server-dashboard-admin-update-trigger.socket \
  'etc/systemd/system/server-dashboard-admin-update-trigger@.service'; do
  assert_safe_managed_leaf "$(root_path "$rel")"
done
if [[ -L "$(root_path usr/local/sbin/miura-panel-update)" ]]; then
  assert_safe_legacy_update_alias "$(root_path usr/local/sbin/miura-panel-update)"
else
  assert_safe_managed_leaf "$(root_path usr/local/sbin/miura-panel-update)"
fi
assert_safe_managed_leaf "$(root_path usr/local/sbin/miura-panel-uninstall)"
validate_existing_update_unit
if ((UPGRADE)); then
  [[ -f "$(root_path "$CONF_REL")" && -f "$(root_path "$WEB_REL/version.json")" ]] ||
    fail 'No se encuentra una instalación completa; se cancela antes de cualquier cambio'
  NETWORK_POLICY="$(python3 "$SCRIPT_DIR/upgrade_state.py" check-network --root "${ROOT_PREFIX:-/}")" ||
    fail 'No se puede determinar la ACL previa con seguridad; la instalación no se ha modificado'
fi
LEGACY_UNINSTALL_ALIAS_PATH="$(root_path usr/local/sbin/miura-panel-uninstall)"
LEGACY_UNINSTALL_ALIAS=0
if [[ -L "$LEGACY_UNINSTALL_ALIAS_PATH" ]]; then LEGACY_UNINSTALL_ALIAS=1; fi
LEGACY_UPDATE_ALIAS_PATH="$(root_path usr/local/sbin/miura-panel-update)"
LEGACY_UPDATE_ALIAS=0
if [[ -L "$LEGACY_UPDATE_ALIAS_PATH" ]]; then LEGACY_UPDATE_ALIAS=1; fi
ADMIN_UNIT_PRESENT=0
ADMIN_UNIT_MANAGED=0
REMOVE_LEGACY_ADMIN_GROUP=0
if [[ -n "$ROOT_PREFIX" ]]; then
  for candidate in \
    "$(root_path "$ADMIN_UNIT_REL")" \
    "$(root_path usr/lib/systemd/system/server-dashboard-admin.service)" \
    "$(root_path lib/systemd/system/server-dashboard-admin.service)"; do
    if [[ -f "$candidate" ]]; then ADMIN_UNIT_PRESENT=1; break; fi
  done
elif systemctl cat server-dashboard-admin.service >/dev/null 2>&1; then
  ADMIN_UNIT_PRESENT=1
fi
if ((ADMIN_UNIT_PRESENT)); then
  for candidate in \
    "$(root_path "$ADMIN_UNIT_REL")" \
    "$(root_path usr/lib/systemd/system/server-dashboard-admin.service)" \
    "$(root_path lib/systemd/system/server-dashboard-admin.service)"; do
    if [[ -f "$candidate" && ! -L "$candidate" ]] && \
       grep -Fqx 'User=sep-admin' "$candidate" && \
       grep -Fqx 'Group=sep-admin' "$candidate" && \
       { grep -Fqx 'ExecStart=/usr/bin/python3 /usr/local/sbin/server-dashboard-admin.py' "$candidate" || \
         grep -Fqx 'ExecStart=/usr/bin/python3 /var/www/server-dashboard/admin-web.py' "$candidate"; } && \
       grep -Fqx 'ProtectSystem=strict' "$candidate" && \
       grep -Fqx 'ReadWritePaths=/var/lib/server-dashboard/preferences' "$candidate"; then
      ADMIN_UNIT_MANAGED=1
      break
    fi
  done
fi
if ((ADMIN_UNIT_PRESENT)) && [[ -e "$(root_path "$ADMIN_DROPIN_FILE_REL")" ]]; then
  printf '[Service]\nSupplementaryGroups=server-dashboard-prefs\nSupplementaryGroups=%s\nReadWritePaths=/var/lib/server-dashboard/preferences\n' "$READ_GROUP" |
    cmp -s - "$(root_path "$ADMIN_DROPIN_FILE_REL")" ||
    printf '[Service]\nSupplementaryGroups=server-dashboard-prefs\nReadWritePaths=/var/lib/server-dashboard/preferences\n' |
      cmp -s - "$(root_path "$ADMIN_DROPIN_FILE_REL")" ||
    fail 'El drop-in de preferencias de server-dashboard-admin.service contiene cambios no gestionados; no se sobrescribirá'
fi
if ((ADMIN_UNIT_PRESENT)); then
  assert_safe_root_owned_chain "$(root_path "$ADMIN_DROPIN_REL")"
  ADMIN_DROPIN_FILE="$(root_path "$ADMIN_DROPIN_FILE_REL")"
  if [[ -e "$ADMIN_DROPIN_FILE" ]]; then
    expected_dropin_uid=0
    [[ -z "$ROOT_PREFIX" ]] || expected_dropin_uid="$EUID"
    [[ "$(stat -c '%u' -- "$ADMIN_DROPIN_FILE")" == "$expected_dropin_uid" ]] ||
      fail 'El drop-in existente no pertenece al propietario esperado'
    existing_mode="$(stat -c '%a' -- "$ADMIN_DROPIN_FILE")"
    (( (8#$existing_mode & 0022) == 0 )) || fail 'El drop-in existente permite escritura a grupo u otros'
  fi
fi
if [[ -z "$ROOT_PREFIX" ]] && ((ROLLBACK_REQUESTED == 0)) && ! getent group server-dashboard-prefs >/dev/null; then
  command -v groupadd >/dev/null || fail 'Falta groupadd para crear el grupo server-dashboard-prefs'
  groupadd --system server-dashboard-prefs || fail 'No se pudo crear el grupo server-dashboard-prefs'
  CREATED_PREFS_GROUP=1
fi
if [[ -z "$ROOT_PREFIX" ]] && ((ROLLBACK_REQUESTED == 0)) && ! getent group "$READ_GROUP" >/dev/null; then
  command -v groupadd >/dev/null || fail "Falta groupadd para crear el grupo $READ_GROUP"
  groupadd --system "$READ_GROUP" || fail "No se pudo crear el grupo $READ_GROUP"
  CREATED_READ_GROUP=1
fi
if ((ROLLBACK_REQUESTED)); then
  READ_GID="$(getent group "$READ_GROUP" | cut -d: -f3 || true)"
  if [[ -z "$READ_GID" ]]; then READ_GID="$(getent group www-data | cut -d: -f3 || true)"; fi
  READ_GID="${READ_GID:--1}"
elif [[ -z "$ROOT_PREFIX" ]]; then
  PREFS_GROUP_ENTRY="$(getent group server-dashboard-prefs)" || fail 'No se encuentra el grupo server-dashboard-prefs'
  PREFS_GROUP_MEMBERS="${PREFS_GROUP_ENTRY##*:}"
  [[ -z "$PREFS_GROUP_MEMBERS" ]] || fail 'El grupo server-dashboard-prefs debe ser exclusivo y no tener miembros añadidos'
  READ_GROUP_ENTRY="$(getent group "$READ_GROUP")" || fail "No se encuentra el grupo $READ_GROUP"
  READ_GROUP_MEMBERS="${READ_GROUP_ENTRY##*:}"
  [[ -z "$READ_GROUP_MEMBERS" ]] || fail "El grupo $READ_GROUP debe estar vacío; solo se concede por las unidades systemd gestionadas"
  READ_GID="$(cut -d: -f3 <<< "$READ_GROUP_ENTRY")"
  if getent passwd "$ADMIN_USER" >/dev/null && ! getent group "$ADMIN_GROUP" >/dev/null; then
    fail "La cuenta $ADMIN_USER existe sin su grupo $ADMIN_GROUP; revisa esa cuenta antes de instalar"
  fi
  if ! getent group "$ADMIN_GROUP" >/dev/null; then
    command -v groupadd >/dev/null || fail "Falta groupadd para crear el grupo $ADMIN_GROUP"
    groupadd --system "$ADMIN_GROUP" || fail "No se pudo crear el grupo $ADMIN_GROUP"
    CREATED_ADMIN_GROUP=1
  fi
  ADMIN_GROUP_ENTRY="$(getent group "$ADMIN_GROUP")" || fail "No se encuentra el grupo $ADMIN_GROUP"
  ADMIN_GID="$(cut -d: -f3 <<< "$ADMIN_GROUP_ENTRY")"
  ADMIN_GROUP_MEMBERS="${ADMIN_GROUP_ENTRY##*:}"
  [[ -z "$ADMIN_GROUP_MEMBERS" ]] || fail "El grupo $ADMIN_GROUP debe estar vacío; se usa como grupo primario dedicado"
  if ! getent passwd "$ADMIN_USER" >/dev/null; then
    command -v useradd >/dev/null || fail "Falta useradd para crear la cuenta $ADMIN_USER"
    useradd --system --no-create-home --gid "$ADMIN_GROUP" \
      --home-dir "/$ADMIN_STATE_REL" --shell /usr/sbin/nologin "$ADMIN_USER" ||
      fail "No se pudo crear la cuenta de servicio $ADMIN_USER"
    CREATED_USER=1
  fi
  ADMIN_PASSWD_ENTRY="$(getent passwd "$ADMIN_USER")" || fail "No se encuentra la cuenta $ADMIN_USER"
  ADMIN_UID="$(cut -d: -f3 <<< "$ADMIN_PASSWD_ENTRY")"
  ADMIN_USER_GID="$(cut -d: -f4 <<< "$ADMIN_PASSWD_ENTRY")"
  ADMIN_SHELL="$(cut -d: -f7 <<< "$ADMIN_PASSWD_ENTRY")"
  [[ "$ADMIN_USER_GID" == "$ADMIN_GID" ]] || fail "La cuenta $ADMIN_USER no usa su grupo primario dedicado"
  [[ "$ADMIN_SHELL" == /usr/sbin/nologin || "$ADMIN_SHELL" == /bin/false ]] ||
    fail "La cuenta $ADMIN_USER debe tener una shell no interactiva"
  ADMIN_USER_GROUPS="$(id -Gn "$ADMIN_USER")" || fail "No se pudieron comprobar los grupos de $ADMIN_USER"
  read -r -a ADMIN_GROUPS <<< "$ADMIN_USER_GROUPS"
  for membership in "${ADMIN_GROUPS[@]}"; do
    case "$membership" in
      "$ADMIN_GROUP") ;;
      server-dashboard) REMOVE_LEGACY_ADMIN_GROUP=1 ;;
      *) fail "La cuenta $ADMIN_USER pertenece al grupo adicional no reconocido $membership; revísala antes de instalar" ;;
    esac
  done
else
  # Isolated root-prefix runs do not create host groups. Reuse www-data's
  # numeric gid solely inside the fixture so effective traversal can be tested.
  READ_GID="$(getent group "$READ_GROUP" | cut -d: -f3 || true)"
  if [[ -z "$READ_GID" ]]; then READ_GID="$(getent group www-data | cut -d: -f3 || true)"; fi
  ADMIN_GID="$(getent group "$ADMIN_GROUP" | cut -d: -f3 || true)"
  ADMIN_UID="$(getent passwd "$ADMIN_USER" | cut -d: -f3 || true)"
  ADMIN_GID="${ADMIN_GID:-$READ_GID}"
  ADMIN_UID="${ADMIN_UID:-29994}"
  if [[ -n "$ROOT_PREFIX" ]]; then
    ADMIN_GID="${ADMIN_GID:-29994}"
    ADMIN_UID="${ADMIN_UID:-29994}"
    ROOT_PREFIX_DB_MUTATED=1
    ROOT_PREFIX_GROUP_MIGRATION="$(python3 - "$ROOT_PREFIX" "$ADMIN_UID" "$ADMIN_GID" "$ADMIN_USER" "$ADMIN_GROUP" "$ADMIN_STATE_REL" <<'PY'
import os, pathlib, stat, sys
uid=int(sys.argv[2]); gid=int(sys.argv[3])
user,group,home=sys.argv[4:]

def fail(message):
    raise SystemExit(message)

root_arg=pathlib.Path(os.path.abspath(sys.argv[1]))
try:
    root=root_arg.resolve(strict=True)
except OSError as exc:
    fail('No se pudo resolver el root prefix para las cuentas ficticias: '+str(exc))
if root != root_arg or not root.is_dir():
    fail('El root prefix para las cuentas ficticias debe ser un directorio físico')

directory=os.O_RDONLY | getattr(os,'O_DIRECTORY',0) | getattr(os,'O_CLOEXEC',0) | getattr(os,'O_NOFOLLOW',0)
no_follow=getattr(os,'O_NOFOLLOW',0)
if not no_follow or not getattr(os,'O_DIRECTORY',0):
    fail('La plataforma no permite abrir de forma segura los archivos de cuentas del root prefix')
try:
    root_fd=os.open(root, directory)
except OSError as exc:
    fail('No se pudo abrir el root prefix de forma segura: '+str(exc))
etc_fd=None
try:
    try:
        etc_stat=os.stat('etc',dir_fd=root_fd,follow_symlinks=False)
    except FileNotFoundError:
        os.mkdir('etc',0o755,dir_fd=root_fd)
        etc_stat=os.stat('etc',dir_fd=root_fd,follow_symlinks=False)
    if not stat.S_ISDIR(etc_stat.st_mode):
        fail('La ruta etc del root prefix debe ser un directorio regular, no un enlace')
    etc_path=root/'etc'
    if etc_path.resolve(strict=True) != etc_path:
        fail('La ruta etc escapa del root prefix')
    etc_fd=os.open('etc',directory,dir_fd=root_fd)
    opened_etc=os.fstat(etc_fd)
    if not stat.S_ISDIR(opened_etc.st_mode) or (opened_etc.st_dev,opened_etc.st_ino)!=(etc_stat.st_dev,etc_stat.st_ino):
        fail('La ruta etc del root prefix cambió durante la validación')

    # Validate both account databases before opening either one. This prevents
    # a bad group path from being discovered after passwd has already changed.
    databases={}
    for name in ('passwd','group'):
        try:
            st=os.stat(name,dir_fd=etc_fd,follow_symlinks=False)
        except FileNotFoundError:
            databases[name]=(None,[])
            continue
        if not stat.S_ISREG(st.st_mode):
            fail(f'El archivo etc/{name} del root prefix debe ser regular y no simbólico')
        if st.st_nlink != 1:
            fail(f'El archivo etc/{name} del root prefix no puede tener enlaces duros')
        databases[name]=(st,None)

    def read_database(name, expected):
        if expected is None:
            return []
        fd=os.open(name,os.O_RDONLY|no_follow|getattr(os,'O_CLOEXEC',0),dir_fd=etc_fd)
        try:
            opened=os.fstat(fd)
            if (not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1 or
                    (opened.st_dev,opened.st_ino)!=(expected.st_dev,expected.st_ino)):
                fail(f'El archivo etc/{name} del root prefix cambió durante la validación')
            chunks=[]
            while True:
                data=os.read(fd,65536)
                if not data: break
                chunks.append(data)
            return b''.join(chunks).decode('utf-8').splitlines()
        finally:
            os.close(fd)

    passwd_stat,passwd_lines=databases['passwd']
    group_stat,group_lines=databases['group']
    if passwd_lines is None: passwd_lines=read_database('passwd',passwd_stat)
    if group_lines is None: group_lines=read_database('group',group_stat)

    user_rows=[line.split(':') for line in passwd_lines if line.split(':',1)[0]==user]
    passwd_changed=False
    if user_rows:
        if (len(user_rows)!=1 or len(user_rows[0])<7 or not user_rows[0][2].isdigit() or
                not user_rows[0][3].isdigit() or int(user_rows[0][2])!=uid or
                int(user_rows[0][3])!=gid or user_rows[0][6] not in ('/usr/sbin/nologin','/bin/false')):
            fail('La cuenta ficticia sep-admin del root prefix no coincide con el modelo del servicio')
    else:
        if any(len(row:=line.split(':'))>2 and row[2].isdigit() and int(row[2])==uid for line in passwd_lines):
            fail('UID de sep-admin duplicado en el root prefix')
        passwd_lines.append(f'{user}:x:{uid}:{gid}::/{home}:/usr/sbin/nologin')
        passwd_changed=True

    group_rows=[line.split(':') for line in group_lines if line.split(':',1)[0]==group]
    group_changed=False
    legacy_member_present=False
    if group_rows:
        if (len(group_rows)!=1 or len(group_rows[0])<4 or not group_rows[0][2].isdigit() or
                int(group_rows[0][2])!=gid or group_rows[0][3]):
            fail('El grupo ficticio sep-admin del root prefix no coincide con el modelo dedicado')
    else:
        if any(len(row:=line.split(':'))>2 and row[2].isdigit() and int(row[2])==gid for line in group_lines):
            fail('GID de sep-admin duplicado en el root prefix')
        group_lines.append(f'{group}:x:{gid}:')
        group_changed=True

    # Detect the inherited membership during preflight, but defer changing it
    # until the installer backup and failure trap are active.
    legacy_rows=[(index,line.split(':')) for index,line in enumerate(group_lines)
                 if line.split(':',1)[0]=='server-dashboard']
    if len(legacy_rows)>1:
        fail('El grupo server-dashboard está duplicado en el root prefix')
    if legacy_rows:
        index,row=legacy_rows[0]
        if len(row)<4 or not row[2].isdigit():
            fail('El grupo server-dashboard es inválido en el root prefix')
        members=[value for value in row[3].split(',') if value]
        if user in members:
            legacy_member_present=True

    def write_database(name, expected, lines):
        flags=os.O_WRONLY|no_follow|getattr(os,'O_CLOEXEC',0)
        if expected is None:
            flags |= os.O_CREAT|os.O_EXCL
        else:
            current=os.stat(name,dir_fd=etc_fd,follow_symlinks=False)
            if (not stat.S_ISREG(current.st_mode) or current.st_nlink != 1 or
                    (current.st_dev,current.st_ino)!=(expected.st_dev,expected.st_ino)):
                fail(f'El archivo etc/{name} del root prefix cambió antes de escribir')
        fd=os.open(name,flags,0o644,dir_fd=etc_fd)
        try:
            opened=os.fstat(fd)
            if not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1:
                fail(f'El archivo etc/{name} del root prefix dejó de ser regular y exclusivo')
            if expected is not None and (opened.st_dev,opened.st_ino)!=(expected.st_dev,expected.st_ino):
                fail(f'El archivo etc/{name} del root prefix cambió durante la apertura')
            os.ftruncate(fd,0)
            data=('\n'.join(lines)+'\n').encode('utf-8')
            offset=0
            while offset<len(data): offset += os.write(fd,data[offset:])
        finally:
            os.close(fd)

    # No database is written until both paths have passed lstat-like checks,
    # safe opens, and account/group consistency validation.
    if passwd_changed: write_database('passwd',passwd_stat,passwd_lines)
    if group_changed: write_database('group',group_stat,group_lines)
    if legacy_member_present: print('legacy-member-present')
finally:
    if etc_fd is not None: os.close(etc_fd)
    os.close(root_fd)
PY
    )" || fail 'No se pudo validar o migrar la pertenencia de grupo del root prefix'
    [[ "$ROOT_PREFIX_GROUP_MIGRATION" != legacy-member-present ]] || REMOVE_LEGACY_ADMIN_GROUP=1
    if [[ "${MIURA_TEST_FAIL_AFTER_ACCOUNT_DB:-0}" == 1 ]]; then
      fail 'Fallo de prueba después de provisionar las cuentas aisladas'
    fi
  fi
fi
prepare_web_parent() {
  local boundary current_parent parent_uid parent_gid parent_mode
  local -a missing=()
  WEB_PARENT="$(root_path "$(dirname "$WEB_REL")")"
  boundary="${ROOT_PREFIX:-/}"
  boundary="$(cd -- "$boundary" && pwd -P)"
  current_parent="$WEB_PARENT"
  while [[ ! -d "$current_parent" ]]; do
    [[ "$current_parent" != "$boundary" && "$current_parent" != / ]] ||
      fail "No se pudo crear el directorio web accesible: $WEB_PARENT"
    missing+=("$current_parent")
    current_parent="$(dirname -- "$current_parent")"
  done
  for ((index=${#missing[@]}-1; index>=0; index--)); do
    if [[ -z "$ROOT_PREFIX" ]]; then
      install -d -o root -g root -m 0755 "${missing[index]}" ||
        fail "No se pudo crear el directorio web accesible: ${missing[index]}"
    else
      install -d -m 0755 "${missing[index]}" ||
        fail "No se pudo crear el directorio web de la prueba: ${missing[index]}"
    fi
  done
  current_parent="$WEB_PARENT"
  while :; do
    parent_uid="$(stat -c '%u' -- "$current_parent")"
    parent_gid="$(stat -c '%g' -- "$current_parent")"
    parent_mode="$(stat -c '%a' -- "$current_parent")"
    [[ "$parent_uid" == 0 ]] || fail "El directorio padre web no pertenece a root: $current_parent"
    (( (8#$parent_mode & 0022) == 0 )) || fail "El directorio padre web permite escritura no confiable: $current_parent"
    if (( (8#$parent_mode & 0001) == 0 && !(parent_gid == READ_GID && (8#$parent_mode & 0010) != 0) )); then
      fail "www-data y el servicio admin no pueden atravesar el directorio padre web: $current_parent"
    fi
    [[ "$current_parent" == "$boundary" ]] && break
    current_parent="$(dirname -- "$current_parent")"
  done
}
if [[ -z "$ROOT_PREFIX" || "${MIURA_TEST_WEB_PARENT_CHECK:-}" == 1 ]]; then
  prepare_web_parent
fi
WEB="$(root_path "$WEB_REL")"
BIN="$(root_path "$BIN_REL")"
CONF="$(root_path "$CONF_REL")"
STATE="$(root_path "$STATE_REL")"
BACKUPS="$(root_path "$BACKUP_REL")"

if ((ROLLBACK_REQUESTED)); then
  assert_safe_root_prefix_systemd_wants
  [[ -n "$ROLLBACK" ]] || ROLLBACK="$BACKUPS/latest"
  if [[ "$ROLLBACK" == "$BACKUPS/latest" ]]; then
    assert_safe_leaf "$ROLLBACK"
    [[ -f "$ROLLBACK" ]] || fail 'No existe la referencia a la última copia'
    ROLLBACK="$(cat "$ROLLBACK")"
  else
    [[ -d "$ROLLBACK" && ! -L "$ROLLBACK" ]] || fail 'La ruta de rollback debe ser el puntero latest o un directorio de copia'
  fi
  case "$ROLLBACK" in
    "$BACKUPS"/*)
      BACKUP_SUBPATH="${ROLLBACK#"$BACKUPS"/}"
      [[ "$BACKUP_SUBPATH" != .. && "$BACKUP_SUBPATH" != ../* && "$BACKUP_SUBPATH" != */../* && "$BACKUP_SUBPATH" != */.. ]] || fail 'Ruta de copia insegura'
      assert_safe_path "$BACKUP_REL/$BACKUP_SUBPATH"
      ;;
    *) fail 'La copia debe estar dentro del directorio de copias de Miura Panel' ;;
  esac
  ROLLBACK="$(realpath -- "$ROLLBACK")"
  BACKUPS_REAL="$(realpath -- "$BACKUPS")"
  [[ "$ROLLBACK" == "$BACKUPS_REAL"/* ]] || fail 'La copia debe estar dentro del directorio de copias de Miura Panel'
  ARCHIVE="$ROLLBACK/panel-backup.tar.gz"
  assert_safe_leaf "$ARCHIVE"
  [[ -f "$ARCHIVE" ]] || fail 'No existe una copia regular panel-backup.tar.gz'
  python3 "$SCRIPT_DIR/upgrade_state.py" verify --backup "$ROLLBACK" --archive "$ARCHIVE" ||
    fail 'El backup no tiene manifiesto íntegro o no permite restauración completa; no se modificó la instalación'
  python3 - "$ARCHIVE" "${ROOT_PREFIX:-/}" "${READ_GID:--1}" <<'PY'
import os, pathlib, shutil, sys, tarfile, tempfile
import grp
archive = pathlib.Path(sys.argv[1])
root = pathlib.Path(sys.argv[2]).resolve()
read_gid = int(sys.argv[3])
web_rel = pathlib.PurePosixPath('var/www/server-dashboard')
managed = {
    'etc/server-dashboard.conf',
    'etc/systemd/system/server-dashboard-web.service',
    'etc/systemd/system/server-dashboard-collect.service',
    'etc/systemd/system/server-dashboard-collect.timer',
    'etc/systemd/system/server-dashboard-collector.service',
    'etc/systemd/system/server-dashboard-collector.timer',
    'etc/systemd/system/server-dashboard-docker-action.service',
    'etc/systemd/system/server-dashboard-docker-updates.service',
    'etc/systemd/system/server-dashboard-docker-updates.timer',
    'etc/systemd/system/server-dashboard-admin.service',
    'etc/systemd/system/server-dashboard-admin-fleet-check.service',
    'etc/systemd/system/server-dashboard-admin-fleet-update.service',
    'etc/systemd/system/server-dashboard-admin-fleet-trigger.socket',
    'etc/systemd/system/server-dashboard-admin-fleet-trigger@.service',
    'etc/systemd/system/server-dashboard-admin-local-update.service',
    'etc/systemd/system/server-dashboard-admin-update-trigger.socket',
    'etc/systemd/system/server-dashboard-admin-update-trigger@.service',
    'etc/sudoers.d/server-dashboard-admin-update',
    'usr/local/sbin/server-dashboard-collect.py',
    'usr/local/sbin/server-dashboard-live.py',
    'usr/local/sbin/server-dashboard-admin.py',
    'usr/local/sbin/miura-panel-admin-setup',
    'usr/local/sbin/spanish-empire-panel-admin-setup',
    'usr/local/sbin/sep-admin-fleet.py',
    'usr/local/sbin/miura-panel-fleet',
    'usr/local/sbin/miura-panel-fleet-docker',
    'usr/local/sbin/spanish-empire-panel-fleet-receiver',
    'usr/local/sbin/server-dashboard-docker-action.py',
    'usr/local/sbin/server-dashboard-docker-updates.py',
    'usr/local/sbin/miura-panel-update',
    'usr/local/sbin/spanish-empire-panel-update',
    'usr/local/sbin/server-dashboard-admin-update-trigger',
    'usr/local/sbin/server-dashboard-admin-fleet-trigger',
    'usr/local/sbin/miura-panel-uninstall',
    'usr/local/sbin/uninstall-server-dashboard.sh',
}
data_roots = ('etc/spanish-empire-panel', 'var/lib/server-dashboard/preferences',
              'var/lib/spanish-empire-panel-admin')
with tempfile.TemporaryDirectory(prefix='miura-rollback-') as temp_name:
    stage = pathlib.Path(temp_name)
    with tarfile.open(archive, 'r:gz') as tar:
        members = tar.getmembers()
        if len(members) > 10000 or sum(max(0, m.size) for m in members) > 512 * 1024 * 1024:
            raise SystemExit('Copia rechazada: excede los límites de tamaño')
        seen = set()
        for m in members:
            p = pathlib.PurePosixPath(m.name)
            name = str(p)
            if name in seen:
                raise SystemExit('Copia rechazada: miembro duplicado')
            if p.is_absolute() or '..' in p.parts or not name or '\\' in m.name:
                raise SystemExit('Copia rechazada: ruta insegura')
            seen.add(name)
            in_web = p == web_rel or web_rel in p.parents
            in_state = any(name == rel or name.startswith(rel + '/') for rel in data_roots)
            if not in_web and name not in managed and not in_state:
                raise SystemExit('Copia rechazada: contiene una ruta ajena al panel')
            if m.issym():
                allowed_links = {'usr/local/sbin/miura-panel-uninstall': 'uninstall-server-dashboard.sh',
                                 'usr/local/sbin/miura-panel-update': 'spanish-empire-panel-update'}
                if allowed_links.get(name) != m.linkname:
                    raise SystemExit('Copia rechazada: enlace no incluido en el alias legacy allowlist')
                if pathlib.PurePosixPath(m.linkname).is_absolute() or pathlib.PurePosixPath(m.linkname).parts not in (('uninstall-server-dashboard.sh',), ('spanish-empire-panel-update',)):
                    raise SystemExit('Copia rechazada: destino de enlace inseguro')
            elif not (m.isdir() or m.isfile()):
                raise SystemExit('Copia rechazada: no se admiten enlaces ni archivos especiales')
            if m.mode & 0o7000 and not (name == 'var/lib/server-dashboard/preferences' and m.isdir() and (m.mode & 0o7777) == 0o2770):
                raise SystemExit('Copia rechazada: permisos especiales no permitidos')
        alias_entry = next((m for m in members if m.name == 'usr/local/sbin/miura-panel-uninstall'), None)
        if alias_entry is not None and alias_entry.issym():
            if 'usr/local/sbin/uninstall-server-dashboard.sh' not in seen:
                raise SystemExit('Copia rechazada: falta el destino respaldado del alias legacy')
        update_alias = next((m for m in members if m.name == 'usr/local/sbin/miura-panel-update'), None)
        if update_alias is not None and update_alias.issym() and 'usr/local/sbin/spanish-empire-panel-update' not in seen:
            raise SystemExit('Copia rechazada: falta el destino respaldado del updater heredado')
        # Manually extract regular files into a private temporary directory.
        for m in members:
            target = stage.joinpath(*pathlib.PurePosixPath(m.name).parts)
            if m.issym():
                target.parent.mkdir(parents=True, exist_ok=True)
                target.symlink_to(m.linkname)
            elif m.isdir():
                target.mkdir(parents=True, exist_ok=True)
                target.chmod(0o750)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                src = tar.extractfile(m)
                if src is None:
                    raise SystemExit('Copia rechazada: archivo incompleto')
                with src, target.open('xb') as out:
                    shutil.copyfileobj(src, out, length=1024 * 1024)
                target.chmod(0o755 if m.mode & 0o111 else 0o644)
    # The legacy target is not an installer-owned path. Require it to remain
    # byte-for-byte and metadata-identical before changing any installed file.
    if alias_entry is not None and alias_entry.issym():
        saved = stage / 'usr/local/sbin/uninstall-server-dashboard.sh'
        current = root / 'usr/local/sbin/uninstall-server-dashboard.sh'
        saved_member = next(m for m in members if m.name == 'usr/local/sbin/uninstall-server-dashboard.sh')
        if current.is_symlink() or not current.is_file() or current.stat().st_nlink != 1:
            raise SystemExit('Rollback rechazado: destino actual del alias legacy no es regular/exclusivo')
        if (current.read_bytes() != saved.read_bytes() or
                (current.stat().st_uid, current.stat().st_gid, current.stat().st_mode & 0o7777) !=
                (saved_member.uid, saved_member.gid, saved_member.mode & 0o7777)):
            raise SystemExit('Rollback rechazado: destino del alias legacy cambió desde el backup')
    # Replace only panel-owned destinations; mode/config and other tools remain.
    web = root.joinpath(*web_rel.parts)
    if web.is_symlink():
        raise SystemExit('Rollback rechazado: la ruta web instalada es un enlace')
    if web.exists(): shutil.rmtree(web)
    backup_web = stage.joinpath(*web_rel.parts)
    if backup_web.exists():
        web.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(backup_web, web, symlinks=False)
        if os.geteuid() == 0 and read_gid >= 0:
            for path in [web, *web.rglob('*')]:
                os.chown(path, 0, read_gid)
                if path.is_dir(): path.chmod(0o750)
                elif path.is_file(): path.chmod(0o750 if path.stat().st_mode & 0o111 else 0o640)
    for rel in managed:
        if rel == 'usr/local/sbin/uninstall-server-dashboard.sh':
            continue
        # The Spanish command name is included only to restore the validated
        # inherited symlink case. In ordinary installations it may be an
        # independent, unmanaged command, so preserve it when absent from the
        # backup archive.
        if rel == 'usr/local/sbin/spanish-empire-panel-admin-setup' and rel not in seen:
            continue
        dest = root.joinpath(*pathlib.PurePosixPath(rel).parts)
        if dest.is_symlink() or dest.is_file(): dest.unlink()
        elif dest.is_dir(): shutil.rmtree(dest)
        src = stage.joinpath(*pathlib.PurePosixPath(rel).parts)
        if src.is_symlink():
            allowed_links = {'usr/local/sbin/miura-panel-uninstall': 'uninstall-server-dashboard.sh',
                             'usr/local/sbin/miura-panel-update': 'spanish-empire-panel-update'}
            if allowed_links.get(rel) != os.readlink(src):
                raise SystemExit('Rollback rechazado: symlink stage fuera del alias legacy allowlist')
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(os.readlink(src), dest)
        elif src.is_file():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
            mode = src.stat().st_mode & 0o755
            if rel == 'usr/local/sbin/server-dashboard-live.py':
                mode = 0o750
            dest.chmod(mode)
            if os.geteuid() == 0 and read_gid >= 0 and rel in {
                'usr/local/sbin/server-dashboard-live.py',
                'usr/local/sbin/server-dashboard-admin.py',
                'usr/local/sbin/sep-admin-fleet.py',
            }:
                os.chown(dest, 0, read_gid)
                dest.chmod(0o750)
    admin_units = [
        root / 'etc/systemd/system/server-dashboard-admin.service',
        root / 'usr/lib/systemd/system/server-dashboard-admin.service',
        root / 'lib/systemd/system/server-dashboard-admin.service',
    ]
    if not any(path.is_file() and not path.is_symlink() for path in admin_units):
        (root / 'etc/spanish-empire-panel/admin-enabled').unlink(missing_ok=True)
        (root / 'var/www/server-dashboard/admin-status.json').unlink(missing_ok=True)
        enabled = root / 'etc/systemd/system/multi-user.target.wants/server-dashboard-admin.service'
        if enabled.is_symlink() and os.readlink(enabled) in (
                '/etc/systemd/system/server-dashboard-admin.service',
                '../server-dashboard-admin.service'):
            enabled.unlink()
    if os.geteuid() == 0 and read_gid >= 0:
        conf = root / 'etc/server-dashboard.conf'
        if conf.is_file() and not conf.is_symlink():
            os.chown(conf, 0, read_gid)
            conf.chmod(0o640)
    # Keep service sandbox permissions after rolling back to an older backup.
    # The web process still needs its preferences write exception and group;
    # the collector is confined to the two trees it owns as generated output.
    for rel, required in {
        'etc/systemd/system/server-dashboard-web.service': {
            'SupplementaryGroups': 'server-dashboard-prefs server-dashboard-read',
            'ProtectSystem': 'strict',
            'ProtectHome': 'true',
            'ReadWritePaths': '/var/lib/server-dashboard/preferences',
        },
        'etc/systemd/system/server-dashboard-collector.service': {
            'NoNewPrivileges': 'true',
            'PrivateTmp': 'true',
            'ProtectSystem': 'strict',
            'ProtectHome': 'true',
            'ReadWritePaths': '/var/lib/server-dashboard /var/www/server-dashboard',
        },
    }.items():
        unit = root.joinpath(*pathlib.PurePosixPath(rel).parts)
        if unit.is_symlink() or not unit.is_file():
            continue
        lines = unit.read_text(encoding='utf-8').splitlines()
        lines = [line for line in lines if line.split('=', 1)[0] not in required]
        try:
            service_index = lines.index('[Service]')
        except ValueError:
            continue
        lines[service_index + 1:service_index + 1] = [f'{key}={value}' for key, value in required.items()]
        unit.write_text('\n'.join(lines) + '\n', encoding='utf-8')
PY
  if [[ -n "$ROOT_PREFIX" ]]; then
    python3 "$SCRIPT_DIR/upgrade_state.py" restore --root "$ROOT_PREFIX" --backup "$ROLLBACK" --archive "$ARCHIVE" --root-prefix ||
      fail 'No se pudieron restaurar los datos persistentes desde el snapshot validado'
  else
    python3 "$SCRIPT_DIR/upgrade_state.py" restore --root / --backup "$ROLLBACK" --archive "$ARCHIVE" ||
      fail 'No se pudieron restaurar los datos persistentes desde el snapshot validado'
  fi
  # The snapshot restore above restores legacy unit files and config metadata.
  # Reapply only the required runtime hardening afterwards; doing it before
  # restore would silently undo these protections on rollback.
  python3 - "${ROOT_PREFIX:-/}" "${READ_GID:--1}" <<'PY'
import os, pathlib, stat, sys, tempfile
root=pathlib.Path(sys.argv[1]).resolve(strict=True)
read_gid=int(sys.argv[2])
def regular(path, label):
    info=path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise SystemExit(f'Rollback hardening rechaza {label}: no es archivo regular exclusivo')
    return info
def atomic_update(path, content, info):
    fd,tmp=tempfile.mkstemp(prefix='.'+path.name+'.rollback-hardening-',dir=path.parent)
    try:
        os.fchown(fd,info.st_uid,info.st_gid)
        os.fchmod(fd,stat.S_IMODE(info.st_mode))
        data=content.encode('utf-8'); offset=0
        while offset<len(data): offset+=os.write(fd,data[offset:])
        os.fsync(fd); os.close(fd); fd=-1
        current=path.lstat()
        if (current.st_dev,current.st_ino)!=(info.st_dev,info.st_ino):
            raise SystemExit(f'Rollback hardening rechaza cambio concurrente: {path.name}')
        os.replace(tmp,path)
        dfd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try: os.fsync(dfd)
        finally: os.close(dfd)
    finally:
        if fd>=0: os.close(fd)
        try: os.unlink(tmp)
        except FileNotFoundError: pass
conf=root/'etc/server-dashboard.conf'
if conf.exists() or conf.is_symlink():
    regular(conf,'server-dashboard.conf')
required_units={
 'etc/systemd/system/server-dashboard-web.service':{
  'SupplementaryGroups':'server-dashboard-prefs server-dashboard-read',
  'ProtectSystem':'strict','ProtectHome':'true',
  'ReadWritePaths':'/var/lib/server-dashboard/preferences'},
 'etc/systemd/system/server-dashboard-collector.service':{
  'NoNewPrivileges':'true','PrivateTmp':'true','ProtectSystem':'strict',
  'ProtectHome':'true','ReadWritePaths':'/var/lib/server-dashboard /var/www/server-dashboard'},
}
for rel,required in required_units.items():
    path=root.joinpath(*pathlib.PurePosixPath(rel).parts)
    if not path.exists() and not path.is_symlink(): continue
    info=regular(path,rel)
    lines=path.read_text(encoding='utf-8').splitlines()
    lines=[line for line in lines if line.split('=',1)[0] not in required]
    try: service_index=lines.index('[Service]')
    except ValueError: continue
    lines[service_index+1:service_index+1]=[f'{key}={value}' for key,value in required.items()]
    atomic_update(path,'\n'.join(lines)+'\n',info)
PY
  if [[ -n "$ROOT_PREFIX" ]]; then
    python3 "$SCRIPT_DIR/upgrade_state.py" restore-metadata --root "$ROOT_PREFIX" --backup "$ROLLBACK" --root-prefix ||
      fail 'No se pudieron restaurar los propietarios, grupos, permisos, ACL o atributos extendidos'
  else
    python3 "$SCRIPT_DIR/upgrade_state.py" restore-metadata --root / --backup "$ROLLBACK" ||
      fail 'No se pudieron restaurar los propietarios, grupos, permisos, ACL o atributos extendidos'
  fi
  # Compatibility repair for legacy releases whose helper/config/web modes
  # were not readable by the service groups. It is a no-op when restored
  # metadata already satisfies the current service contract, so modern
  # installations keep their exact owner/group/mode/ACL/xattrs.
  python3 - "${ROOT_PREFIX:-/}" "${READ_GID:--1}" <<'PY'
import os, pathlib, stat, sys
root=pathlib.Path(sys.argv[1]).resolve(strict=True)
read_gid=int(sys.argv[2])
if os.geteuid()!=0 or read_gid<0: raise SystemExit(0)
def ensure(path, mode, *, directory=False):
    try: info=path.lstat()
    except FileNotFoundError: return
    if stat.S_ISLNK(info.st_mode): raise SystemExit(f'Rollback rechaza enlace en reparación de acceso: {path}')
    if directory and not stat.S_ISDIR(info.st_mode): raise SystemExit(f'Se esperaba directorio: {path}')
    if not directory and not stat.S_ISREG(info.st_mode): raise SystemExit(f'Se esperaba archivo regular: {path}')
    if (info.st_uid,info.st_gid)!=(0,read_gid): os.chown(path,0,read_gid)
    if stat.S_IMODE(info.st_mode)!=mode: os.chmod(path,mode)
conf=root/'etc/server-dashboard.conf'
if conf.exists() or conf.is_symlink(): ensure(conf,0o640)
web=root/'var/www/server-dashboard'
if web.exists() or web.is_symlink():
    ensure(web,0o750,directory=True)
    for path in sorted(web.rglob('*')):
        ensure(path,0o750 if path.is_dir() else 0o640,directory=path.is_dir())
for rel in ('usr/local/sbin/server-dashboard-live.py',
            'usr/local/sbin/server-dashboard-admin.py',
            'usr/local/sbin/sep-admin-fleet.py'):
    ensure(root.joinpath(*pathlib.PurePosixPath(rel).parts),0o750)
PY
  if [[ -n "$ROOT_PREFIX" && -f "$ROLLBACK/restore-server-dashboard-group-membership" ]]; then
    python3 - "$ROOT_PREFIX" "$ADMIN_USER" <<'PY'
import os,pathlib,stat,sys,tempfile
root=pathlib.Path(sys.argv[1]); user=sys.argv[2]; path=root/'etc/group'
st=path.lstat()
if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1: raise SystemExit('Rollback de grupo rechazado: etc/group no es regular')
fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
try:
 opened=os.fstat(fd)
 if (opened.st_dev,opened.st_ino)!=(st.st_dev,st.st_ino): raise SystemExit('Rollback de grupo rechazado: etc/group cambió')
 with os.fdopen(fd,'r',encoding='utf-8',closefd=False) as stream: lines=stream.read().splitlines()
finally: os.close(fd)
rows=[i for i,line in enumerate(lines) if line.split(':',1)[0]=='server-dashboard']
if len(rows)!=1: raise SystemExit('Rollback de grupo rechazado: grupo server-dashboard ambiguo')
i=rows[0]; row=lines[i].split(':')
if len(row)<4 or not row[2].isdigit(): raise SystemExit('Rollback de grupo rechazado: entrada inválida')
members=[x for x in row[3].split(',') if x]
if user not in members: members.append(user)
row[3]=','.join(members); lines[i]=':'.join(row)
fd,tmp=tempfile.mkstemp(prefix='.group-restore-',dir=path.parent)
try:
 os.fchown(fd,st.st_uid,st.st_gid); os.fchmod(fd,stat.S_IMODE(st.st_mode))
 data=('\n'.join(lines)+'\n').encode(); offset=0
 while offset<len(data): offset+=os.write(fd,data[offset:])
 os.fsync(fd); os.close(fd); fd=-1
 current=path.lstat()
 if (current.st_dev,current.st_ino)!=(st.st_dev,st.st_ino): raise SystemExit('Rollback de grupo rechazado: etc/group cambió antes de restaurar')
 os.replace(tmp,path)
 dfd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY); os.fsync(dfd); os.close(dfd)
finally:
 if fd>=0: os.close(fd)
 try: os.unlink(tmp)
 except FileNotFoundError: pass
PY
  fi
  if [[ -z "$ROOT_PREFIX" && -f "$ROLLBACK/restore-server-dashboard-group-membership" ]]; then
    gpasswd -a "$ADMIN_USER" server-dashboard >/dev/null || fail "No se pudo restaurar la pertenencia heredada de $ADMIN_USER a server-dashboard"
  fi
  if [[ -n "$ROOT_PREFIX" ]]; then
    python3 "$SCRIPT_DIR/upgrade_state.py" restore-unit-state --root "$ROOT_PREFIX" --backup "$ROLLBACK" --root-prefix ||
      fail 'No se pudo restaurar el estado original de las unidades systemd del root prefix'
  else
    python3 "$SCRIPT_DIR/upgrade_state.py" restore-unit-state --root / --backup "$ROLLBACK" ||
      fail 'No se pudo restaurar el estado original de las unidades systemd'
  fi
  printf 'Rollback completado desde %s\n' "$ROLLBACK"
  exit 0
fi

if ((UPGRADE)); then
  [[ -z "$MODE" ]] || fail '--upgrade conserva el modo existente; no combines --upgrade con --normal/--demo'
  [[ -f "$CONF" ]] || fail 'No existe configuración previa; usa --normal o --demo'
  [[ -f "$WEB/version.json" ]] || fail 'No se encuentra una instalación previa; usa --normal o --demo'
else
  [[ -n "$MODE" ]] || { usage >&2; fail 'Indica --normal o --demo en una instalación nueva'; }
  [[ ! -f "$WEB/version.json" ]] || fail 'Ya existe una instalación; usa --upgrade o --rollback'
fi

if [[ -z "$ROOT_PREFIX" && $UPGRADE -eq 0 && "$MODE" == normal && $INTERACTIVE -eq 1 ]]; then
  ADMIN_BIND_IP_VALUE='0.0.0.0'
  printf '\nAcceso de red Miura Panel (no se modifica el firewall).\n' >&2
  mapfile -t ACCESS_ROWS < <(/usr/bin/python3 - "$SCRIPT_DIR" <<'PYACCESS'
import sys
sys.path.insert(0,sys.argv[1])
from network_access import discover_access_candidates
for i,c in enumerate(discover_access_candidates(),1):
 print(f"{i}\t{c.kind}\t{c.iface}\t{c.network}\t{c.address}\t{c.name}")
PYACCESS
)
  SELECTED_ACCESS_ROWS=()
  if ((${#ACCESS_ROWS[@]})); then
    printf 'Elige redes/interfaz que podrán acceder; las demás quedarán fuera de la ACL.\n' >&2
    for row in "${ACCESS_ROWS[@]}"; do IFS=$'\t' read -r n kind iface network address peer <<<"$row"; printf '  %s) %-10s %-16s %s\n' "$n" "$kind" "$iface" "$network${peer:+ · $peer}" >&2; done
    read -r -p 'Números separados por comas; intro = solo loopback: ' ACCESS_SELECTION </dev/tty
    IFS=',' read -r -a ACCESS_NUMBERS <<<"$ACCESS_SELECTION"
    for number in "${ACCESS_NUMBERS[@]}"; do
      number="${number//[[:space:]]/}"
      [[ -z "$number" ]] && continue
      [[ "$number" =~ ^[0-9]+$ ]] || fail 'Selección de red inválida'
      ((number>=1 && number<=${#ACCESS_ROWS[@]})) || fail 'Selección de red fuera de rango'
      row="${ACCESS_ROWS[number-1]}"
      if [[ ! " ${SELECTED_ACCESS_ROWS[*]} " == *" $row "* ]]; then SELECTED_ACCESS_ROWS+=("$row"); fi
    done
    selected_cidrs=""
    for row in "${SELECTED_ACCESS_ROWS[@]}"; do IFS=$'\t' read -r n kind iface network address peer <<<"$row"; selected_cidrs+="${selected_cidrs:+,}$network"; done
    ALLOWED_NETWORKS_INPUT="$selected_cidrs"
  else
    printf 'No se detectaron redes LAN/VPN seguras (iproute2 o interfaces no disponibles).\n' >&2
    read -r -p 'CIDR IPv4 explícitos a autorizar (vacío = solo loopback): ' ALLOWED_NETWORKS_INPUT </dev/tty
  fi
  if ! ALLOWED_NETWORKS_VALUE="$(/usr/bin/python3 - "$ALLOWED_NETWORKS_INPUT" <<'PYNET'
import ipaddress,sys
allowed=tuple(ipaddress.ip_network(v) for v in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','100.64.0.0/10'))
parts=[p.strip() for p in sys.argv[1].split(',') if p.strip()]
if len(parts)>64: raise SystemExit('Especifica hasta 64 redes')
parsed=[ipaddress.ip_network('127.0.0.0/8')]
for part in parts:
 net=ipaddress.ip_network(part,strict=False)
 if net.version!=4 or not any(net.subnet_of(parent) for parent in allowed):
  raise SystemExit('CIDR no permitido; usa LAN/RFC1918, WireGuard/ZeroTier o peers Tailscale')
 if net.overlaps(ipaddress.ip_network('100.64.0.0/10')) and net.prefixlen!=32:
  raise SystemExit('Tailscale debe autorizar peers individuales /32; no uses el rango CGNAT completo')
 if net not in parsed: parsed.append(net)
print(','.join(map(str,parsed)))
PYNET
)"; then fail 'No se pudo validar la lista de redes autorizadas'; fi
fi

VERSION_FILE="$SCRIPT_DIR/version.json"
if [[ ! -f "$VERSION_FILE" ]]; then
  # Version metadata is shipped with the source bundle and never fetched here.
  fail 'Falta version.json en el árbol de fuentes'
fi
VERSION="$(python3 - "$VERSION_FILE" <<'PY'
import json, re, sys
try:
    value = json.load(open(sys.argv[1], encoding='utf-8'))['version']
except Exception as exc:
    raise SystemExit('version.json inválido: '+str(exc))
if not isinstance(value, str) or not re.fullmatch(r'\d+\.\d+\.\d+', value):
    raise SystemExit('versión inválida en version.json')
print(value)
PY
)" || fail 'No se pudo validar version.json'

FILES=(index.html admin.html admin-login.html admin-reset.html sep-logo.png version.json)
for file in "${FILES[@]}"; do [[ -f "$SCRIPT_DIR/$file" ]] || fail "Falta archivo del panel: $file"; done
PY_FILES=(collect.py live.py admin-web.py admin-setup.py admin-update-trigger.py admin-fleet-trigger.py admin-fleet.py fleet.py fleet-docker.py fleet-receiver.py docker-action.py docker-updates.py update.py miura-uninstall.py network_access.py upgrade_state.py)
for file in "${PY_FILES[@]}"; do [[ -f "$SCRIPT_DIR/$file" ]] || fail "Falta archivo de aplicación: $file"; done
mkdir -p "$BACKUPS" "$WEB" "$BIN" "$STATE"
mkdir -p "$(root_path var/lib/miura-panel-status)"
chmod 0755 "$(root_path var/lib/miura-panel-status)"
ADMIN_STATE="$(root_path "$ADMIN_STATE_REL")"
if [[ -z "$ROOT_PREFIX" ]]; then
  if [[ -e "$ADMIN_STATE" && -L "$ADMIN_STATE" ]]; then fail 'El estado administrativo no puede ser un enlace simbólico'; fi
  mkdir -p "$ADMIN_STATE"
  if find "$ADMIN_STATE" -type l -print -quit | grep -q .; then
    fail 'El estado administrativo contiene enlaces simbólicos; no se cambiarán sus permisos'
  fi
  chown -R "$ADMIN_USER:$ADMIN_GROUP" "$ADMIN_STATE"
  find "$ADMIN_STATE" -type d -exec chmod 0700 {} +
  chown "$ADMIN_USER:$ADMIN_GROUP" "$ADMIN_STATE"
  chmod 0700 "$ADMIN_STATE"
else
  mkdir -p "$ADMIN_STATE"
  if (( EUID == 0 )) && getent passwd "$ADMIN_USER" >/dev/null && getent group "$ADMIN_GROUP" >/dev/null; then
    chown -R "$ADMIN_USER:$ADMIN_GROUP" "$ADMIN_STATE"
  fi
  chmod 0700 "$ADMIN_STATE"
fi
find "$ADMIN_STATE" -type f -exec chmod 0600 {} +
PREFS_DIR="$(root_path "$PREFS_REL")"
PREFS_FILE="$(root_path "$PREFS_FILE_REL")"
mkdir -p "$PREFS_DIR"
# The web process can traverse the state root but gets no listing or write
# rights there. Its only persistent writable state is the visual preferences
# subdirectory, owned by a dedicated, non-shared preferences group.
if [[ -z "$ROOT_PREFIX" ]]; then
  chown root:server-dashboard-prefs "$STATE" "$PREFS_DIR"
  [[ ! -f "$PREFS_FILE" ]] || chown root:server-dashboard-prefs "$PREFS_FILE"
elif (( EUID == 0 )) && getent group server-dashboard-prefs >/dev/null; then
  chown root:server-dashboard-prefs "$STATE" "$PREFS_DIR"
  [[ ! -f "$PREFS_FILE" ]] || chown root:server-dashboard-prefs "$PREFS_FILE"
fi
chmod 0710 "$STATE"
chmod 2770 "$PREFS_DIR"
if [[ -f "$PREFS_FILE" ]]; then chmod 0660 "$PREFS_FILE"; fi
python3 - "$WEB" <<'PY'
import os, pathlib, stat, sys
root=pathlib.Path(sys.argv[1])
for parent, dirs, files in os.walk(root, followlinks=False):
    for name in dirs+files:
        path=pathlib.Path(parent)/name
        st=path.lstat(); mode=st.st_mode
        if stat.S_ISLNK(mode) or not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
            raise SystemExit('El árbol web contiene enlaces o archivos especiales; corrígelo antes de actualizar: '+str(path))
        if stat.S_ISREG(mode) and st.st_nlink != 1:
            raise SystemExit('El árbol web contiene archivos con enlaces físicos; corrígelo antes de actualizar: '+str(path))
PY
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP="$(mktemp -d "$BACKUPS/$STAMP.XXXXXX")" || fail 'No se pudo reservar un directorio de copia único'
# The one documented legacy alias is accepted only after the strict check
# above. Snapshot its trusted referent as a regular file under the managed
# alias name so rollback never has to extract a symlink from a backup archive.
LEGACY_ADMIN_ALIAS_PATH="$(root_path "$LEGACY_ADMIN_ALIAS_REL")"
LEGACY_ADMIN_ALIAS_SNAPSHOT=''
if [[ -L "$LEGACY_ADMIN_ALIAS_PATH" ]]; then
  assert_safe_legacy_admin_alias "$LEGACY_ADMIN_ALIAS_PATH"
  LEGACY_ADMIN_ALIAS_SNAPSHOT="$BACKUP/.miura-panel-admin-setup.snapshot"
  cp -p -- "$(root_path "$LEGACY_ADMIN_TARGET_REL")" "$LEGACY_ADMIN_ALIAS_SNAPSHOT" || {
    rm -rf "$BACKUP"
    fail 'No se pudo preparar la copia segura del alias heredado'
  }
fi
# Back up app files, deployed helpers, and service definitions. The config
# (including selected mode) is persistent and is never rewritten on upgrades.
BACKUP_PATHS=(
  "${WEB_REL#/}"
  etc/server-dashboard.conf
  etc/spanish-empire-panel
  var/lib/server-dashboard/preferences
  var/lib/spanish-empire-panel-admin
  etc/systemd/system/server-dashboard-web.service
  etc/systemd/system/server-dashboard-collect.service
  etc/systemd/system/server-dashboard-collect.timer
  etc/systemd/system/server-dashboard-collector.service
  etc/systemd/system/server-dashboard-collector.timer
  etc/systemd/system/server-dashboard-docker-action.service
  etc/systemd/system/server-dashboard-docker-updates.service
  etc/systemd/system/server-dashboard-docker-updates.timer
  etc/systemd/system/server-dashboard-admin.service
  etc/systemd/system/server-dashboard-admin-fleet-check.service
  etc/systemd/system/server-dashboard-admin-fleet-update.service
  etc/systemd/system/server-dashboard-admin-fleet-trigger.socket
  'etc/systemd/system/server-dashboard-admin-fleet-trigger@.service'
  etc/systemd/system/server-dashboard-admin-local-update.service
  etc/systemd/system/server-dashboard-admin-update-trigger.socket
  'etc/systemd/system/server-dashboard-admin-update-trigger@.service'
  etc/sudoers.d/server-dashboard-admin-update
  usr/local/sbin/server-dashboard-collect.py
  usr/local/sbin/server-dashboard-live.py
  usr/local/sbin/server-dashboard-admin.py
  usr/local/sbin/sep-admin-fleet.py
  usr/local/sbin/miura-panel-fleet
  usr/local/sbin/miura-panel-fleet-docker
  usr/local/sbin/spanish-empire-panel-fleet-receiver
  usr/local/sbin/server-dashboard-docker-action.py
  usr/local/sbin/server-dashboard-docker-updates.py
  usr/local/sbin/miura-panel-update
  usr/local/sbin/spanish-empire-panel-update
  usr/local/sbin/server-dashboard-admin-update-trigger
  usr/local/sbin/server-dashboard-admin-fleet-trigger
  usr/local/sbin/miura-panel-uninstall
)
if [[ -z "$LEGACY_ADMIN_ALIAS_SNAPSHOT" ]]; then
  BACKUP_PATHS+=(usr/local/sbin/miura-panel-admin-setup)
else
  # Preserve both legacy entry points' pre-upgrade contents. The symlink
  # itself is snapshotted as a regular alias member below.
  BACKUP_PATHS+=(usr/local/sbin/spanish-empire-panel-admin-setup)
fi
if ((LEGACY_UNINSTALL_ALIAS)); then
  BACKUP_PATHS+=(usr/local/sbin/uninstall-server-dashboard.sh)
fi
chmod 0700 "$BACKUP"
if [[ -z "$ROOT_PREFIX" ]]; then chown root:root "$BACKUP"; fi
if [[ -n "$ROOT_PREFIX" ]]; then
  python3 "$SCRIPT_DIR/upgrade_state.py" capture --root "$ROOT_PREFIX" --backup "$BACKUP" --root-prefix ||
    fail 'No se pudo capturar el estado privado necesario para rollback; instalación cancelada'
else
  python3 "$SCRIPT_DIR/upgrade_state.py" capture --root / --backup "$BACKUP" ||
    fail 'No se pudo capturar el estado privado necesario para rollback; instalación cancelada'
fi
TAR_ARGS=(-czf "$BACKUP/panel-backup.tar.gz" -C "${ROOT_PREFIX:-/}" --acls --xattrs --xattrs-include='*' --ignore-failed-read "${BACKUP_PATHS[@]}")
if [[ -n "$LEGACY_ADMIN_ALIAS_SNAPSHOT" ]]; then
  TAR_ARGS+=(-C "$BACKUP" '--transform=s|^\.miura-panel-admin-setup\.snapshot$|usr/local/sbin/miura-panel-admin-setup|' .miura-panel-admin-setup.snapshot)
fi
tar "${TAR_ARGS[@]}" 2>/dev/null || {
    rm -rf "$BACKUP"
    fail 'No se pudo crear la copia previa; instalación cancelada'
  }
if ! gzip -t "$BACKUP/panel-backup.tar.gz"; then
  rm -rf "$BACKUP"
  fail 'La copia previa no superó la verificación gzip; instalación cancelada'
fi
if ! python3 "$SCRIPT_DIR/upgrade_state.py" seal --backup "$BACKUP" --archive "$BACKUP/panel-backup.tar.gz"; then
  rm -rf "$BACKUP"
  fail 'El backup completo no superó la verificación de integridad; instalación cancelada'
fi
if ! python3 - "$BACKUP/panel-backup.tar.gz" <<'PY'
import pathlib, sys, tarfile
archive = pathlib.Path(sys.argv[1])
web = pathlib.PurePosixPath('var/www/server-dashboard')
managed = {
    'etc/server-dashboard.conf',
    'etc/systemd/system/server-dashboard-web.service',
    'etc/systemd/system/server-dashboard-collect.service',
    'etc/systemd/system/server-dashboard-collect.timer',
    'etc/systemd/system/server-dashboard-collector.service',
    'etc/systemd/system/server-dashboard-collector.timer',
    'etc/systemd/system/server-dashboard-docker-action.service',
    'etc/systemd/system/server-dashboard-docker-updates.service',
    'etc/systemd/system/server-dashboard-docker-updates.timer',
    'etc/systemd/system/server-dashboard-admin.service',
    'etc/systemd/system/server-dashboard-admin-fleet-check.service',
    'etc/systemd/system/server-dashboard-admin-fleet-update.service',
    'etc/systemd/system/server-dashboard-admin-fleet-trigger.socket',
    'etc/systemd/system/server-dashboard-admin-fleet-trigger@.service',
    'etc/systemd/system/server-dashboard-admin-local-update.service',
    'etc/systemd/system/server-dashboard-admin-update-trigger.socket',
    'etc/systemd/system/server-dashboard-admin-update-trigger@.service',
    'etc/sudoers.d/server-dashboard-admin-update',
    'usr/local/sbin/server-dashboard-collect.py', 'usr/local/sbin/server-dashboard-live.py',
    'usr/local/sbin/server-dashboard-admin.py', 'usr/local/sbin/miura-panel-admin-setup',
    'usr/local/sbin/spanish-empire-panel-admin-setup', 'usr/local/sbin/sep-admin-fleet.py',
    'usr/local/sbin/miura-panel-fleet', 'usr/local/sbin/miura-panel-fleet-docker',
    'usr/local/sbin/spanish-empire-panel-fleet-receiver', 'usr/local/sbin/server-dashboard-docker-action.py',
    'usr/local/sbin/server-dashboard-docker-updates.py', 'usr/local/sbin/miura-panel-update',
    'usr/local/sbin/spanish-empire-panel-update',
    'usr/local/sbin/server-dashboard-admin-update-trigger', 'usr/local/sbin/server-dashboard-admin-fleet-trigger',
    'usr/local/sbin/miura-panel-uninstall',
    'usr/local/sbin/uninstall-server-dashboard.sh',
}
data_roots = ('etc/spanish-empire-panel', 'var/lib/server-dashboard/preferences',
              'var/lib/spanish-empire-panel-admin')
with tarfile.open(archive, 'r:gz') as tar:
    members = tar.getmembers()
    if len(members) > 10000 or sum(max(0, m.size) for m in members) > 512 * 1024 * 1024:
        raise SystemExit('Copia generada excede los límites')
    seen = set()
    has_uninstall_alias = False
    for member in members:
        path = pathlib.PurePosixPath(member.name)
        name = str(path)
        if path.is_absolute() or '..' in path.parts or name in seen or not name or '\\' in member.name:
            raise SystemExit('Copia generada contiene una ruta insegura o duplicada')
        seen.add(name)
        in_state = any(name == rel or name.startswith(rel + '/') for rel in data_roots)
        if path != web and web not in path.parents and name not in managed and not in_state:
            raise SystemExit('Copia generada contiene una ruta fuera del allowlist')
        if member.issym():
            allowed_links = {'usr/local/sbin/miura-panel-uninstall': 'uninstall-server-dashboard.sh',
                             'usr/local/sbin/miura-panel-update': 'spanish-empire-panel-update'}
            if allowed_links.get(name) != member.linkname:
                raise SystemExit('Copia generada contiene un enlace no permitido')
            if name == 'usr/local/sbin/miura-panel-uninstall': has_uninstall_alias = True
        elif not (member.isdir() or member.isfile()):
            raise SystemExit('Copia generada contiene un tipo de archivo no permitido')
        if member.mode & 0o7000 and not (name == 'var/lib/server-dashboard/preferences' and member.isdir() and (member.mode & 0o7777) == 0o2770):
            raise SystemExit('Copia generada contiene permisos especiales')
        if member.isfile():
            stream = tar.extractfile(member)
            if stream is None: raise SystemExit('Copia generada contiene un archivo ilegible')
            while stream.read(1024 * 1024): pass
    if has_uninstall_alias and 'usr/local/sbin/uninstall-server-dashboard.sh' not in seen:
        raise SystemExit('Copia generada no incluye el destino del alias heredado')
    update_alias = next((member for member in members if member.name == 'usr/local/sbin/miura-panel-update'), None)
    if update_alias is not None and update_alias.issym() and 'usr/local/sbin/spanish-empire-panel-update' not in seen:
        raise SystemExit('Copia generada no incluye el destino del updater heredado')
PY
then
  rm -rf "$BACKUP"
  fail 'La copia previa no superó la validación de rutas y tipos; instalación cancelada'
fi
if [[ -n "$LEGACY_ADMIN_ALIAS_SNAPSHOT" ]]; then
  rm -f -- "$LEGACY_ADMIN_ALIAS_SNAPSHOT"
fi
if ((REMOVE_LEGACY_ADMIN_GROUP)) && [[ -n "$ROOT_PREFIX" ]]; then
  printf 'sep-admin\n' > "$BACKUP/restore-server-dashboard-group-membership"
  chmod 0600 "$BACKUP/restore-server-dashboard-group-membership"
fi
if [[ -f "$CONF" ]]; then
  cp -p "$CONF" "$BACKUP/server-dashboard.conf"
  chmod 0600 "$BACKUP/server-dashboard.conf"
fi
LATEST_TMP="$(mktemp "$BACKUPS/.latest.XXXXXX")" || fail 'No se pudo preparar el puntero a la copia'
printf '%s\n' "$BACKUP" > "$LATEST_TMP"
mv -fT "$LATEST_TMP" "$BACKUPS/latest"

OLD_MODE=''
if [[ -f "$CONF" ]]; then
  OLD_MODE="$(python3 - "$CONF" <<'PY'
import sys
values=[]
for line in open(sys.argv[1], encoding='utf-8'):
    key, sep, value = line.strip().partition('=')
    if sep and key.strip() == 'DASHBOARD_MODE':
        values.append(value.strip().strip('"').strip("'"))
if len(values)>1: print('__INVALID__')
elif values: print(values[0])
else: print('__MISSING__')
PY
)"
fi
if ((UPGRADE)); then
  if [[ "$OLD_MODE" == __MISSING__ ]]; then
    MODE=normal
  else
    [[ "$OLD_MODE" == normal || "$OLD_MODE" == demo ]] || fail 'DASHBOARD_MODE previo inválido o duplicado; no se cambiará silenciosamente'
    MODE="$OLD_MODE"
  fi
fi

WEB_PARENT="$(dirname "$WEB")"
STAGE="$(mktemp -d "$WEB_PARENT/.server-dashboard.install-stage-$STAMP.XXXXXX")"
chmod 0750 "$STAGE"
INSTALL_STARTED=1
cleanup() {
  local status=$?
  local rollback_ok=0
  trap - EXIT
  if ((status != 0 && INSTALL_STARTED)); then
    if ! MIURA_ROOT_PREFIX="$ROOT_PREFIX" bash "${BASH_SOURCE[0]}" --rollback "$BACKUP" >&2; then
      printf 'ERROR: falló también el rollback automático; copia preservada en %s\n' "$BACKUP" >&2
    else
      rollback_ok=1
    fi
    if ((CONF_CREATED)); then
      rm -f "$CONF"
    elif ((CONF_MODIFIED && rollback_ok == 0)) && [[ -f "$BACKUP/server-dashboard.conf" ]]; then
      CONF_RESTORE="$(mktemp "$(dirname "$CONF")/.server-dashboard.conf.restore.XXXXXX")"
      cp -p "$BACKUP/server-dashboard.conf" "$CONF_RESTORE"
      mv -fT "$CONF_RESTORE" "$CONF"
    fi
  fi
  if [[ -z "$ROOT_PREFIX" ]] && command -v systemctl >/dev/null 2>&1; then
    systemctl start server-dashboard-collect.timer server-dashboard-collector.timer server-dashboard-docker-updates.timer >/dev/null 2>&1 || true
  fi
  [[ -z "$OLD_HOLDER" || ! -e "$OLD_HOLDER" ]] || rm -rf "$OLD_HOLDER"
  rm -rf "$STAGE"
  [[ -z "$PAYLOAD_TMP" ]] || rm -rf "$PAYLOAD_TMP"
  finish_root_prefix_account_transaction "$status"
  return "$status"
}
trap cleanup EXIT
if ((REMOVE_LEGACY_ADMIN_GROUP)); then
  if [[ -z "$ROOT_PREFIX" ]]; then
    getent group server-dashboard >/dev/null || fail 'La cuenta sep-admin declara server-dashboard pero ese grupo no existe'
    printf 'sep-admin\n' > "$BACKUP/restore-server-dashboard-group-membership"
    chmod 0600 "$BACKUP/restore-server-dashboard-group-membership"
    gpasswd -d "$ADMIN_USER" server-dashboard >/dev/null || fail "No se pudo retirar únicamente la pertenencia heredada de $ADMIN_USER a server-dashboard"
    ADMIN_USER_GROUPS="$(id -Gn "$ADMIN_USER")" || fail "No se pudieron verificar los grupos de $ADMIN_USER tras la migración"
    [[ "$ADMIN_USER_GROUPS" == "$ADMIN_GROUP" ]] || fail "La migración de grupos produjo una pertenencia inesperada para $ADMIN_USER"
  else
    python3 - "$ROOT_PREFIX" "$ADMIN_USER" <<'PY'
import os,pathlib,stat,sys,tempfile
root=pathlib.Path(sys.argv[1]).resolve(strict=True); user=sys.argv[2]; path=root/'etc/group'
st=path.lstat()
if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1: raise SystemExit('Migración de grupo rechazada: etc/group no es regular')
fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
try:
 opened=os.fstat(fd)
 if (opened.st_dev,opened.st_ino)!=(st.st_dev,st.st_ino): raise SystemExit('Migración de grupo rechazada: etc/group cambió')
 with os.fdopen(fd,'r',encoding='utf-8',closefd=False) as source: lines=source.read().splitlines()
finally: os.close(fd)
rows=[i for i,line in enumerate(lines) if line.split(':',1)[0]=='server-dashboard']
if len(rows)!=1: raise SystemExit('Migración de grupo rechazada: grupo server-dashboard ambiguo')
i=rows[0]; row=lines[i].split(':')
if len(row)<4 or not row[2].isdigit(): raise SystemExit('Migración de grupo rechazada: entrada inválida')
members=[name for name in row[3].split(',') if name]
if user not in members: raise SystemExit('Migración de grupo rechazada: no existe la pertenencia que se iba a retirar')
row[3]=','.join(name for name in members if name!=user); lines[i]=':'.join(row)
fd,tmp=tempfile.mkstemp(prefix='.group-miura-',dir=path.parent)
try:
 os.fchown(fd,st.st_uid,st.st_gid); os.fchmod(fd,stat.S_IMODE(st.st_mode))
 data=('\n'.join(lines)+'\n').encode(); offset=0
 while offset<len(data): offset+=os.write(fd,data[offset:])
 os.fsync(fd); os.close(fd); fd=-1
 current=path.lstat()
 if (current.st_dev,current.st_ino)!=(st.st_dev,st.st_ino): raise SystemExit('Migración de grupo rechazada: etc/group cambió antes de publicar')
 os.replace(tmp,path)
 dfd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY); os.fsync(dfd); os.close(dfd)
finally:
 if fd>=0: os.close(fd)
 try: os.unlink(tmp)
 except FileNotFoundError: pass
PY
  fi
fi
if [[ "${MIURA_TEST_FAIL_AFTER_ROLLBACK_TRAP:-0}" == 1 ]]; then
  fail 'Fallo de prueba después de activar el rollback'
fi
for file in "${FILES[@]}"; do
  if [[ "$file" == sep-logo.png ]]; then
    mkdir -m 0755 "$STAGE/assets"
    install -m 0644 "$SCRIPT_DIR/$file" "$STAGE/assets/sep-logo.png"
  else
    install -m 0644 "$SCRIPT_DIR/$file" "$STAGE/$file"
  fi
done
# The systemd entrypoints and their admin imports live in the group-readable
# application tree; /usr/local/sbin is intentionally not made searchable.
for file in live.py collect.py admin-web.py admin-fleet.py; do
  install -m 0640 "$SCRIPT_DIR/$file" "$STAGE/$file"
done
if [[ "$MODE" == normal ]]; then
  for file in data.json history.json docker-updates.json panel-update.json fleet-role.json; do
    [[ -f "$WEB/$file" && ! -L "$WEB/$file" ]] && cp -a "$WEB/$file" "$STAGE/$file"
  done
  if [[ -f "$WEB/admin-status.json" && ! -L "$WEB/admin-status.json" ]]; then
    install -m 0640 "$WEB/admin-status.json" "$STAGE/admin-status.json"
  fi
fi
# Publish the complete web tree as one directory swap.
if [[ -z "$ROOT_PREFIX" ]] && command -v systemctl >/dev/null 2>&1; then
  for unit in server-dashboard-collect.timer server-dashboard-collect.service \
              server-dashboard-collector.timer server-dashboard-collector.service \
              server-dashboard-docker-updates.timer server-dashboard-docker-updates.service; do
    systemctl stop "$unit" >/dev/null 2>&1 || true
  done
fi
OLD_HOLDER="$(mktemp -d "$WEB_PARENT/.server-dashboard.swap-$STAMP.XXXXXX")"
OLD_WEB="$OLD_HOLDER/tree"
mv -T "$WEB" "$OLD_WEB"
mv -T "$STAGE" "$WEB"
if [[ -n "$ROOT_PREFIX" && "${MIURA_TEST_FAIL_AFTER_WEB_COMMIT:-0}" == 1 ]]; then
  fail 'Fallo de prueba después del cambio atómico del árbol web'
fi

declare -A ALIASES=(
  [collect.py]=server-dashboard-collect.py [live.py]=server-dashboard-live.py
  [admin-web.py]=server-dashboard-admin.py [admin-setup.py]=miura-panel-admin-setup
  [admin-fleet.py]=sep-admin-fleet.py [fleet.py]=miura-panel-fleet
  [fleet-docker.py]=miura-panel-fleet-docker [fleet-receiver.py]=spanish-empire-panel-fleet-receiver
  [docker-action.py]=server-dashboard-docker-action.py [docker-updates.py]=server-dashboard-docker-updates.py
  [update.py]=miura-panel-update
  [admin-update-trigger.py]=server-dashboard-admin-update-trigger
  [admin-fleet-trigger.py]=server-dashboard-admin-fleet-trigger
  [miura-uninstall.py]=miura-panel-uninstall
)
FLEET_GID=''
if (( EUID == 0 )); then
  FLEET_GID="$(getent group sep-fleet 2>/dev/null | cut -d: -f3 || true)"
  [[ "$FLEET_GID" =~ ^[0-9]+$ ]] || FLEET_GID=''
fi
for src in "${!ALIASES[@]}"; do
  [[ -f "$SCRIPT_DIR/$src" ]] || continue
  if [[ "$src" == update.py && $LEGACY_UPDATE_ALIAS -eq 1 ]]; then
    : # Keep the exact, preflight-validated link; the target is replaced below.
  elif [[ "$src" == admin-setup.py && -n "$LEGACY_ADMIN_ALIAS_SNAPSHOT" ]]; then
    # Keep the documented legacy link and update its referent; both the
    # Miura and Spanish command names remain aliases to the same new program.
    install -m 0750 "$SCRIPT_DIR/$src" "$(root_path "$LEGACY_ADMIN_TARGET_REL")"
  elif [[ "$src" == fleet-receiver.py && -n "$FLEET_GID" ]]; then
    # The restricted SSH account executes this regular helper. Keep its own
    # group so an upgrade does not leave root:root 0750 and break fleet check.
    install -o root -g "$FLEET_GID" -m 0750 "$SCRIPT_DIR/$src" "$BIN/${ALIASES[$src]}"
  elif [[ "$src" == live.py || "$src" == admin-web.py || "$src" == admin-fleet.py || "$src" == update.py ]] &&
       (( EUID == 0 )) && [[ -n "$READ_GID" ]]; then
    install -o root -g "$READ_GID" -m 0750 "$SCRIPT_DIR/$src" "$BIN/${ALIASES[$src]}"
  else
    install -m 0750 "$SCRIPT_DIR/$src" "$BIN/${ALIASES[$src]}"
  fi
done
# Keep the historical name for systemd units shipped by older releases.
if [[ -f "$SCRIPT_DIR/update.py" ]]; then
  if (( EUID == 0 )) && [[ -n "$READ_GID" ]]; then
    install -o root -g "$READ_GID" -m 0750 "$SCRIPT_DIR/update.py" "$BIN/spanish-empire-panel-update"
  else
    install -m 0750 "$SCRIPT_DIR/update.py" "$BIN/spanish-empire-panel-update"
  fi
fi

if [[ ! -f "$CONF" ]]; then
  CONF_CREATED=1
  mkdir -p "$(dirname "$CONF")"
  cat > "$CONF" <<EOF
# Miura Panel configuration. Updates preserve this file.
DASHBOARD_MODE=$MODE
DASHBOARD_HTTP_BIND_IP=0.0.0.0
DASHBOARD_ALLOWED_NETWORKS=$ALLOWED_NETWORKS_VALUE
DASHBOARD_ADMIN_BIND_IP=$ADMIN_BIND_IP_VALUE
# Legacy setting retained for older admin setup tools; the admin service also enforces the CIDR allowlist.
DASHBOARD_BIND_IP=127.0.0.1
DASHBOARD_PORT=8766
DASHBOARD_SMART=1
DASHBOARD_DOCKER_UPDATER=0
DASHBOARD_UPDATE_MANIFEST=https://juanramonvf.github.io/miura-panel/updates/stable.json
EOF
  chmod 0640 "$CONF"
fi

if ((UPGRADE)); then
  CONF_MODIFIED=1
  python3 - "$CONF" "$NETWORK_POLICY" <<'PY'
import os, pathlib, stat, sys, tempfile
path=pathlib.Path(sys.argv[1])
network_policy=sys.argv[2]
original=path.read_bytes()
lines=original.splitlines(keepends=True)
mode_keys=[]; bind_keys=[]; network_keys=[]; admin_bind_keys=[]; http_bind_keys=[]
for index,line in enumerate(lines):
    key, sep, value=line.strip().partition(b'=')
    if sep and key.strip()==b'DASHBOARD_MODE': mode_keys.append(index)
    if sep and key.strip()==b'DASHBOARD_BIND_IP': bind_keys.append(index)
    if sep and key.strip()==b'DASHBOARD_ALLOWED_NETWORKS': network_keys.append(index)
    if sep and key.strip()==b'DASHBOARD_ADMIN_BIND_IP': admin_bind_keys.append(index)
    if sep and key.strip()==b'DASHBOARD_HTTP_BIND_IP': http_bind_keys.append(index)
if any(len(keys)>1 for keys in (mode_keys,bind_keys,network_keys,admin_bind_keys,http_bind_keys)):
    raise SystemExit('La configuración contiene claves de modo o red duplicadas; cancelo')
changed=False
if not mode_keys:
    lines.append((b'' if not original or original.endswith(b'\n') else b'\n')+b'DASHBOARD_MODE=normal\n')
    changed=True
if not network_keys and network_policy == 'loopback-only':
    # The legacy listener was provably bound to loopback only. Make that
    # effective policy explicit without widening it to LAN/VPN ranges.
    if lines and not lines[-1].endswith(b'\n'):
        lines[-1] += b'\n'
    lines.append(b'DASHBOARD_ALLOWED_NETWORKS=127.0.0.0/8\n')
    changed=True
updated=b''.join(lines)
if not changed: raise SystemExit(0)
st=path.stat()
fd,tmp=tempfile.mkstemp(prefix=path.name+'.pending-', dir=path.parent)
try:
    with os.fdopen(fd,'wb') as output:
        output.write(updated); output.flush(); os.fsync(output.fileno())
    os.chown(tmp, st.st_uid, st.st_gid); os.chmod(tmp, stat.S_IMODE(st.st_mode))
    for name in os.listxattr(path):
        os.setxattr(tmp, name, os.getxattr(path, name))
    os.replace(tmp,path)
    dirfd=os.open(path.parent,os.O_RDONLY)
    try: os.fsync(dirfd)
    finally: os.close(dirfd)
finally:
    try: os.unlink(tmp)
    except FileNotFoundError: pass
PY
fi
if (( EUID == 0 )) && [[ -n "$READ_GID" ]]; then chown "root:$READ_GID" "$CONF"; fi
chmod 0640 "$CONF"
if (( EUID == 0 )) && [[ -n "$READ_GID" ]]; then
  chown -R "root:$READ_GID" "$WEB"
  python3 - "$WEB" <<'PY'
import pathlib, sys
root = pathlib.Path(sys.argv[1])
for path in [root, *root.rglob('*')]:
    if path.is_symlink():
        raise SystemExit('El árbol web contiene un enlace simbólico: '+str(path))
    if path.is_dir(): path.chmod(0o750)
    elif path.is_file(): path.chmod(0o640)
    else: raise SystemExit('El árbol web contiene un archivo especial: '+str(path))
PY
else
  chmod 0750 "$WEB"
fi

mkdir -p "$(root_path etc/systemd/system)"
cat > "$(root_path etc/systemd/system/server-dashboard-web.service)" <<'EOF'
[Unit]
Description=Miura Panel read-only web interface
After=network.target

[Service]
Type=simple
User=www-data
Group=www-data
SupplementaryGroups=server-dashboard-prefs server-dashboard-read
ExecStart=/usr/bin/python3 /var/www/server-dashboard/live.py
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
UnsetEnvironment=MIURA_ROOT_PREFIX
ReadWritePaths=/var/lib/server-dashboard/preferences

[Install]
WantedBy=multi-user.target
EOF
cat > "$(root_path etc/systemd/system/server-dashboard-collector.service)" <<'EOF'
[Unit]
Description=Miura Panel system data collector
After=network.target

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /var/www/server-dashboard/collect.py
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/var/lib/server-dashboard /var/www/server-dashboard -/var/lib/miura-panel-status
EOF
cat > "$(root_path etc/systemd/system/server-dashboard-collector.timer)" <<'EOF'
[Unit]
Description=Refresh Miura Panel data every minute

[Timer]
OnBootSec=20s
OnUnitActiveSec=60s
Unit=server-dashboard-collector.service

[Install]
WantedBy=timers.target
EOF
cat > "$(root_path etc/systemd/system/server-dashboard-docker-action.service)" <<'EOF'
[Unit]
Description=Broker restringido para actualizar contenedores desde Miura Panel
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
Group=root
ExecStart=/usr/bin/python3 /usr/local/sbin/server-dashboard-docker-action.py
Restart=on-failure
RestartSec=3
RuntimeDirectory=server-dashboard
RuntimeDirectoryMode=0755
UMask=0007
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
ProtectSystem=strict
ReadWritePaths=/run/server-dashboard /var/lib/server-dashboard /var/www/server-dashboard /var/backups/miura-docker /srv /opt
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6

[Install]
WantedBy=multi-user.target
EOF
cat > "$(root_path etc/systemd/system/server-dashboard-docker-updates.service)" <<'EOF'
[Unit]
Description=Comprobar versiones remotas Docker para Miura Panel
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=root
ExecStart=/usr/bin/python3 /usr/local/sbin/server-dashboard-docker-updates.py
RuntimeDirectory=server-dashboard-docker-updates
RuntimeDirectoryMode=0700
Nice=10
IOSchedulingClass=best-effort
IOSchedulingPriority=7
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
ProtectSystem=strict
ReadWritePaths=/var/www/server-dashboard /run/server-dashboard-docker-updates
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
EOF
cat > "$(root_path etc/systemd/system/server-dashboard-docker-updates.timer)" <<'EOF'
[Unit]
Description=Comprobar actualizaciones Docker cada hora

[Timer]
OnBootSec=3min
OnUnitActiveSec=1h
RandomizedDelaySec=2min
Persistent=true
Unit=server-dashboard-docker-updates.service

[Install]
WantedBy=timers.target
EOF
mkdir -p "$(root_path var/backups/miura-docker)"
chmod 0700 "$(root_path var/backups/miura-docker)"
ADMIN_UNIT_PATH="$(root_path "$ADMIN_UNIT_REL")"
ADMIN_UNIT_CONTENT='[Unit]
Description=Miura Panel authenticated HTTPS administration
After=network.target

[Service]
Type=simple
User=sep-admin
Group=sep-admin
SupplementaryGroups=server-dashboard-read server-dashboard-prefs
WorkingDirectory=/var/www/server-dashboard
ExecStartPre=/usr/bin/test -s /etc/spanish-empire-panel/admin.json
ExecStartPre=/usr/bin/test -s /etc/spanish-empire-panel/admin.crt
ExecStartPre=/usr/bin/test -s /etc/spanish-empire-panel/admin.key
ExecStart=/usr/bin/python3 /var/www/server-dashboard/admin-web.py
Restart=on-failure
RestartSec=3
UMask=0077
NoNewPrivileges=true
RestrictSUIDSGID=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
UnsetEnvironment=MIURA_ROOT_PREFIX
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
StateDirectory=spanish-empire-panel-admin
StateDirectoryMode=0700
ReadWritePaths=/var/lib/server-dashboard/preferences

[Install]
WantedBy=multi-user.target
'
ADMIN_UNIT_OLD_CONTENT="$(sed 's|ExecStart=/usr/bin/python3 /var/www/server-dashboard/admin-web.py|ExecStart=/usr/bin/python3 /usr/local/sbin/server-dashboard-admin.py|' <<<"$ADMIN_UNIT_CONTENT")"
if (( ! ADMIN_UNIT_PRESENT )); then
  printf '%s' "$ADMIN_UNIT_CONTENT" > "$ADMIN_UNIT_PATH"
elif [[ -f "$ADMIN_UNIT_PATH" && ! -L "$ADMIN_UNIT_PATH" ]] && [[ "$(cat "$ADMIN_UNIT_PATH")" == "$ADMIN_UNIT_OLD_CONTENT" ]]; then
  expected_owner=0; [[ -z "$ROOT_PREFIX" ]] || expected_owner="$EUID"
  unit_metadata="$(stat -c '%u:%a:%h' "$ADMIN_UNIT_PATH")"
  IFS=: read -r unit_uid unit_mode unit_links <<< "$unit_metadata"
  [[ "$unit_uid" == "$expected_owner" && ( "$unit_mode" == 640 || "$unit_mode" == 644 ) && "$unit_links" == 1 ]] ||
    fail 'La unidad administrativa anterior no tiene ownership/modo Miura esperado'
  printf '%s' "$ADMIN_UNIT_CONTENT" > "$ADMIN_UNIT_PATH"
  chmod 0644 "$ADMIN_UNIT_PATH"
fi

# The HTTP process asks a fixed root-owned Unix socket helper; it never runs sudo.
UPDATE_UNIT="$(root_path "$UPDATE_UNIT_REL")"
printf '%s\n' "$UPDATE_UNIT_CONTENT" > "$UPDATE_UNIT"
chmod 0644 "$UPDATE_UNIT"
TRIGGER_SOCKET="$(root_path etc/systemd/system/server-dashboard-admin-update-trigger.socket)"
TRIGGER_SOCKET_CONTENT='[Unit]
Description=Miura Panel local update trigger socket

[Socket]
ListenStream=/run/server-dashboard-admin-update/trigger.sock
SocketUser=root
SocketGroup=sep-admin
SocketMode=0660
DirectoryMode=0755
Accept=yes
MaxConnections=1
RemoveOnStop=true

[Install]
WantedBy=multi-user.target'
TRIGGER_SERVICE="$(root_path 'etc/systemd/system/server-dashboard-admin-update-trigger@.service')"
TRIGGER_SERVICE_CONTENT='[Unit]
Description=Miura Panel fixed local update trigger helper

[Service]
Type=oneshot
User=root
Group=root
WorkingDirectory=/
StandardInput=socket
StandardOutput=socket
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
RestrictAddressFamilies=AF_UNIX
RestrictSUIDSGID=true
CapabilityBoundingSet=
AmbientCapabilities=
ExecStart=/usr/bin/python3 /usr/local/sbin/server-dashboard-admin-update-trigger'
for unit_pair in "$TRIGGER_SOCKET:$TRIGGER_SOCKET_CONTENT" "$TRIGGER_SERVICE:$TRIGGER_SERVICE_CONTENT"; do
  unit_path="${unit_pair%%:*}"
  unit_content="${unit_pair#*:}"
  if [[ -L "$unit_path" ]] || { [[ -e "$unit_path" ]] && [[ "$(cat "$unit_path")" != "$unit_content" ]]; }; then
    fail 'El unit del disparador local contiene una colisión ajena'
  fi
  if [[ -e "$unit_path" ]]; then
    expected_owner=0; [[ -z "$ROOT_PREFIX" ]] || expected_owner="$EUID"
    [[ "$(stat -c '%u:%a:%h' "$unit_path")" == "$expected_owner:644:1" ]] ||
      fail 'Ownership/modo del unit de disparador cambió'
  fi
  printf '%s\n' "$unit_content" > "$unit_path"
  chmod 0644 "$unit_path"
done
FLEET_CHECK_UNIT="$(root_path etc/systemd/system/server-dashboard-admin-fleet-check.service)"
FLEET_CHECK_UNIT_CONTENT='[Unit]
Description=Miura Panel fleet check from HTTPS administration
After=network-online.target

[Service]
Type=oneshot
User=sep-admin
Group=sep-admin
SupplementaryGroups=server-dashboard-read server-dashboard-prefs
WorkingDirectory=/var/www/server-dashboard
ExecStart=/usr/bin/python3 /var/www/server-dashboard/admin-fleet.py check
TimeoutStartSec=1800
UMask=0077
NoNewPrivileges=true
RestrictSUIDSGID=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
UnsetEnvironment=MIURA_ROOT_PREFIX
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
StateDirectory=spanish-empire-panel-admin
StateDirectoryMode=0700'
FLEET_UPDATE_UNIT="$(root_path etc/systemd/system/server-dashboard-admin-fleet-update.service)"
FLEET_UPDATE_UNIT_CONTENT='[Unit]
Description=Miura Panel fleet update from HTTPS administration
After=network-online.target

[Service]
Type=oneshot
User=sep-admin
Group=sep-admin
SupplementaryGroups=server-dashboard-read server-dashboard-prefs
WorkingDirectory=/var/www/server-dashboard
ExecStart=/usr/bin/python3 /var/www/server-dashboard/admin-fleet.py update
TimeoutStartSec=7200
UMask=0077
NoNewPrivileges=true
RestrictSUIDSGID=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
UnsetEnvironment=MIURA_ROOT_PREFIX
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
StateDirectory=spanish-empire-panel-admin
StateDirectoryMode=0700'
FLEET_TRIGGER_SOCKET="$(root_path etc/systemd/system/server-dashboard-admin-fleet-trigger.socket)"
FLEET_TRIGGER_SOCKET_CONTENT='[Unit]
Description=Miura Panel fleet trigger socket

[Socket]
ListenStream=/run/server-dashboard-admin-fleet-trigger/trigger.sock
SocketUser=root
SocketGroup=sep-admin
SocketMode=0660
DirectoryMode=0755
Accept=yes
MaxConnections=1
RemoveOnStop=true

[Install]
WantedBy=multi-user.target'
FLEET_TRIGGER_SERVICE="$(root_path 'etc/systemd/system/server-dashboard-admin-fleet-trigger@.service')"
FLEET_TRIGGER_SERVICE_CONTENT='[Unit]
Description=Miura Panel fixed fleet trigger helper

[Service]
Type=oneshot
User=root
Group=root
WorkingDirectory=/
StandardInput=socket
StandardOutput=socket
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
RestrictAddressFamilies=AF_UNIX
RestrictSUIDSGID=true
CapabilityBoundingSet=
AmbientCapabilities=
ExecStart=/usr/bin/python3 /usr/local/sbin/server-dashboard-admin-fleet-trigger'
for unit_pair in "$FLEET_CHECK_UNIT:$FLEET_CHECK_UNIT_CONTENT" \
                 "$FLEET_UPDATE_UNIT:$FLEET_UPDATE_UNIT_CONTENT" \
                 "$FLEET_TRIGGER_SOCKET:$FLEET_TRIGGER_SOCKET_CONTENT" \
                 "$FLEET_TRIGGER_SERVICE:$FLEET_TRIGGER_SERVICE_CONTENT"; do
  unit_path="${unit_pair%%:*}"
  unit_content="${unit_pair#*:}"
  if [[ -L "$unit_path" ]] || { [[ -e "$unit_path" ]] && [[ "$(cat "$unit_path")" != "$unit_content" ]]; }; then
    fail 'El unit de flota contiene una colisión ajena'
  fi
  if [[ -e "$unit_path" ]]; then
    expected_owner=0; [[ -z "$ROOT_PREFIX" ]] || expected_owner="$EUID"
    [[ "$(stat -c '%u:%a:%h' "$unit_path")" == "$expected_owner:644:1" ]] ||
      fail 'Ownership/modo del unit de flota cambió'
  fi
  printf '%s\n' "$unit_content" > "$unit_path"
  chmod 0644 "$unit_path"
done
LEGACY_SUDOERS="$(root_path etc/sudoers.d/server-dashboard-admin-update)"
LEGACY_SUDOERS_LINE='sep-admin ALL=(root) NOPASSWD: /usr/bin/systemctl start --no-block server-dashboard-admin-local-update.service'
if [[ -e "$LEGACY_SUDOERS" || -L "$LEGACY_SUDOERS" ]]; then
  expected_owner=0; [[ -z "$ROOT_PREFIX" ]] || expected_owner="$EUID"
  [[ -f "$LEGACY_SUDOERS" && ! -L "$LEGACY_SUDOERS" && "$(cat "$LEGACY_SUDOERS")" == "$LEGACY_SUDOERS_LINE" &&
     "$(stat -c '%u:%a:%h' "$LEGACY_SUDOERS")" == "$expected_owner:440:1" ]] || fail 'La regla sudoers histórica no coincide exactamente; se conserva y aborta'
  rm -- "$LEGACY_SUDOERS"
fi

if ((ADMIN_UNIT_PRESENT && ! ADMIN_UNIT_MANAGED)); then
  assert_safe_path "$ADMIN_DROPIN_REL"
  ADMIN_DROPIN_DIR="$(root_path "$ADMIN_DROPIN_REL")"
  ADMIN_DROPIN_FILE="$(root_path "$ADMIN_DROPIN_FILE_REL")"
  assert_safe_leaf "$ADMIN_DROPIN_FILE"
  assert_safe_root_owned_chain "$ADMIN_DROPIN_DIR"
  if [[ -e "$ADMIN_DROPIN_FILE" ]]; then
    expected_dropin_uid=0
    [[ -z "$ROOT_PREFIX" ]] || expected_dropin_uid="$EUID"
    [[ "$(stat -c '%u' -- "$ADMIN_DROPIN_FILE")" == "$expected_dropin_uid" ]] ||
      fail 'El drop-in existente no pertenece al propietario esperado'
    existing_mode="$(stat -c '%a' -- "$ADMIN_DROPIN_FILE")"
    (( (8#$existing_mode & 0022) == 0 )) || fail 'El drop-in existente permite escritura a grupo u otros'
  fi
  mkdir -p "$ADMIN_DROPIN_DIR"
  assert_safe_root_owned_chain "$ADMIN_DROPIN_DIR"
  ADMIN_DROPIN_TMP="$(mktemp "$ADMIN_DROPIN_DIR/.miura-preferences.XXXXXX")" || fail 'No se pudo preparar el drop-in seguro'
  if ! printf '[Service]\nSupplementaryGroups=server-dashboard-prefs\nSupplementaryGroups=%s\nReadWritePaths=/var/lib/server-dashboard/preferences\n' "$READ_GROUP" > "$ADMIN_DROPIN_TMP"; then
    rm -f -- "$ADMIN_DROPIN_TMP"
    fail 'No se pudo escribir el drop-in seguro'
  fi
  if [[ -z "$ROOT_PREFIX" ]]; then chown root:root "$ADMIN_DROPIN_DIR" "$ADMIN_DROPIN_TMP"; fi
  chmod 0755 "$ADMIN_DROPIN_DIR"
  chmod 0644 "$ADMIN_DROPIN_TMP"
  mv -fT "$ADMIN_DROPIN_TMP" "$ADMIN_DROPIN_FILE"
fi

DOCKER_UPDATER_ON=0
if [[ -f "$CONF" ]] && command -v docker >/dev/null 2>&1; then
  if /usr/bin/python3 - "$CONF" <<'PYDOCKERFLAG'
import sys
try:
    lines = open(sys.argv[1], encoding='utf-8').read().splitlines()
except OSError:
    raise SystemExit(1)
values = [
    line.split('=', 1)[1].strip().strip('"').strip("'")
    for line in lines
    if line.strip().startswith('DASHBOARD_DOCKER_UPDATER=')
]
raise SystemExit(0 if values == ['1'] else 1)
PYDOCKERFLAG
  then DOCKER_UPDATER_ON=1; fi
fi

if [[ -z "$ROOT_PREFIX" ]] && command -v systemctl >/dev/null; then
  systemctl daemon-reload
  if ((UPGRADE)); then
    python3 "$SCRIPT_DIR/upgrade_state.py" transition-units --root / || fail 'No se pudieron retirar las unidades collector heredadas'
  fi
  systemctl enable --now server-dashboard-web.service server-dashboard-collector.timer
  systemctl restart server-dashboard-web.service
  if [[ "$DOCKER_UPDATER_ON" == 1 ]]; then
    systemctl enable server-dashboard-docker-action.service
    systemctl enable --now server-dashboard-docker-updates.timer
    systemctl restart server-dashboard-docker-action.service
    systemctl is-active --quiet server-dashboard-docker-action.service ||
      fail 'El broker Docker local no permaneció activo'
    systemctl start --no-block server-dashboard-docker-updates.service >/dev/null 2>&1 || true
  else
    systemctl disable --now server-dashboard-docker-action.service >/dev/null 2>&1 || true
    systemctl disable --now server-dashboard-docker-updates.timer >/dev/null 2>&1 || true
  fi
  mkdir -p /var/lib/server-dashboard
  /usr/bin/python3 - "$DOCKER_UPDATER_ON" <<'PYDOCKERSTATUS'
import os, pwd, stat, sys, tempfile
value = sys.argv[1]
directory = '/var/lib/miura-panel-status'
path = os.path.join(directory, 'docker-updater-enabled')
tmp = None
uid = gid = 0
try:
    account = pwd.getpwnam('sep-fleet')
    uid, gid = account.pw_uid, account.pw_gid
except KeyError:
    pass
try:
    try:
        st = os.lstat(directory)
    except FileNotFoundError:
        os.mkdir(directory, 0o755)
        st = os.lstat(directory)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022:
        raise OSError('directorio de estado Docker inseguro')
    os.chmod(directory, 0o755)
    try:
        existing = os.lstat(path)
    except FileNotFoundError:
        existing = None
    if existing is not None and (not stat.S_ISREG(existing.st_mode) or existing.st_nlink != 1):
        raise OSError('indicador de estado Docker no es un archivo regular')
    fd, tmp = tempfile.mkstemp(prefix='.docker-updater.', dir=directory)
    with os.fdopen(fd, 'w', encoding='utf-8') as handle:
        handle.write(value + '\n')
        handle.flush()
        os.fsync(handle.fileno())
    os.chown(tmp, uid, gid)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    tmp = None
except OSError:
    if tmp:
        try:
            os.unlink(tmp)
        except OSError:
            pass
PYDOCKERSTATUS
  if [[ -f /etc/spanish-empire-panel/admin-enabled && -s /etc/spanish-empire-panel/admin.json &&
        -s /etc/spanish-empire-panel/admin.crt && -s /etc/spanish-empire-panel/admin.key ]]; then
    systemctl enable server-dashboard-admin-update-trigger.socket
    systemctl restart server-dashboard-admin-update-trigger.socket
    systemctl enable server-dashboard-admin-fleet-trigger.socket
    systemctl restart server-dashboard-admin-fleet-trigger.socket
    systemctl enable --now server-dashboard-admin.service
    systemctl restart server-dashboard-admin.service
  else
    systemctl disable --now server-dashboard-admin-update-trigger.socket >/dev/null 2>&1 || true
    systemctl disable --now server-dashboard-admin-fleet-trigger.socket >/dev/null 2>&1 || true
    systemctl disable --now server-dashboard-admin.service >/dev/null 2>&1 || true
  fi
elif [[ -n "$ROOT_PREFIX" ]] && command -v systemctl >/dev/null; then
  # --root edits only the isolated filesystem's boot wants links; it never
  # contacts or changes the host system manager.
  assert_safe_root_prefix_systemd_wants
  if ((UPGRADE)); then
    python3 "$SCRIPT_DIR/upgrade_state.py" transition-units --root "$ROOT_PREFIX" --root-prefix || fail 'No se pudieron retirar las unidades collector heredadas'
  fi
  systemctl --root="$ROOT_PREFIX" enable server-dashboard-web.service server-dashboard-collector.timer >/dev/null
  if [[ "$DOCKER_UPDATER_ON" == 1 ]]; then
    systemctl --root="$ROOT_PREFIX" enable server-dashboard-docker-action.service server-dashboard-docker-updates.timer >/dev/null
  fi
  if [[ -f "$(root_path etc/spanish-empire-panel/admin-enabled)" &&
        -s "$(root_path etc/spanish-empire-panel/admin.json)" &&
        -s "$(root_path etc/spanish-empire-panel/admin.crt)" &&
        -s "$(root_path etc/spanish-empire-panel/admin.key)" ]]; then
    systemctl --root="$ROOT_PREFIX" enable server-dashboard-admin.service >/dev/null
    systemctl --root="$ROOT_PREFIX" enable server-dashboard-admin-update-trigger.socket >/dev/null
    systemctl --root="$ROOT_PREFIX" enable server-dashboard-admin-fleet-trigger.socket >/dev/null
  else
    systemctl --root="$ROOT_PREFIX" disable server-dashboard-admin-update-trigger.socket >/dev/null 2>&1 || true
    systemctl --root="$ROOT_PREFIX" disable server-dashboard-admin-fleet-trigger.socket >/dev/null 2>&1 || true
    systemctl --root="$ROOT_PREFIX" disable server-dashboard-admin.service >/dev/null 2>&1 || true
  fi
fi
# Record hashes after the managed filesystem and service units are complete.
if [[ -x "$BIN/miura-panel-uninstall" ]]; then
  MIURA_CREATED_USER="$CREATED_USER" MIURA_CREATED_ADMIN_GROUP="$CREATED_ADMIN_GROUP" \
  MIURA_CREATED_READ_GROUP="$CREATED_READ_GROUP" MIURA_CREATED_PREFS_GROUP="$CREATED_PREFS_GROUP" \
  MIURA_CONF_CREATED="$CONF_CREATED" \
    "$BIN/miura-panel-uninstall" --record
fi
rm -rf "$OLD_HOLDER"
OLD_WEB=''
OLD_HOLDER=''
if [[ -z "$ROOT_PREFIX" && $UPGRADE -eq 0 && "$MODE" == normal ]]; then
  if ((INTERACTIVE)); then
    read -r -p '¿Configurar ahora la administración HTTPS? [S/n] ' ENABLE_ADMIN </dev/tty
    case "${ENABLE_ADMIN,,}" in
      n|no)
        printf 'Administración HTTPS desactivada; HTTP seguirá siendo de solo lectura.\n'
        ;;
      ''|s|si|sí|y|yes)
        if ! "$BIN/miura-panel-admin-setup" </dev/tty; then
          printf 'La instalación HTTP terminó, pero no se pudo activar la administración HTTPS.\n' >&2
          printf 'No se guardó ni activó una configuración administrativa incompleta.\n' >&2
        fi
        ;;
      *)
        printf 'Opción no reconocida; la administración HTTPS permanece desactivada.\n' >&2
        ;;
    esac
  else
    printf 'Sin terminal interactiva: no se solicitaron credenciales ni se activó administración HTTPS.\n'
    printf 'Para configurarla más tarde: sudo miura-panel-admin-setup\n'
  fi
fi
printf 'Miura Panel v%s instalado en modo %s. Copia previa: %s\n' "$VERSION" "$MODE" "$BACKUP"
if [[ "$MODE" == demo ]]; then
  printf 'La administración HTTPS permanece desactivada en modo demo.\n'
fi
if [[ "$MODE" == normal ]]; then
  read -r HTTP_PORT HTTP_BIND ALLOWED_NETWORKS_VALUE <<<"$(/usr/bin/python3 - "$CONF" <<'PYNETCONF'
import sys
cfg = {}
for line in open(sys.argv[1], encoding='utf-8'):
    key, sep, value = line.strip().partition('=')
    if sep:
        cfg[key.strip()] = value.strip().strip('"').strip("'")
print(cfg.get('DASHBOARD_PORT', '8766'), cfg.get('DASHBOARD_HTTP_BIND_IP', cfg.get('DASHBOARD_BIND_IP', '127.0.0.1')), cfg.get('DASHBOARD_ALLOWED_NETWORKS', '127.0.0.0/8'))
PYNETCONF
)"
  printf 'Accesos HTTP de solo lectura:\n  http://127.0.0.1:%s/ (loopback)\n' "$HTTP_PORT"
  printf 'Diagnóstico HTTP: bind=%s:%s · allowlist=%s (los clientes fuera de la allowlist serán rechazados).\n' "$HTTP_BIND" "$HTTP_PORT" "$ALLOWED_NETWORKS_VALUE"
  HTTPS_ADMIN_URL=''
  ADMIN_CONFIGURED=0
  ADMIN_ACTIVE=0
  ADMIN_PORT=8767
  if [[ -s "$(root_path etc/spanish-empire-panel/admin-enabled)" &&
        -s "$(root_path etc/spanish-empire-panel/admin.json)" &&
        -s "$(root_path etc/spanish-empire-panel/admin.crt)" &&
        -s "$(root_path etc/spanish-empire-panel/admin.key)" ]]; then
    ADMIN_CONFIGURED=1
    if [[ -n "$ROOT_PREFIX" ]] || ! command -v systemctl >/dev/null 2>&1 ||
       systemctl is-active --quiet server-dashboard-admin.service; then
      ADMIN_ACTIVE=1
    fi
  fi
  if ((ADMIN_ACTIVE)); then
    ADMIN_PORT="$(/usr/bin/python3 - "$(root_path etc/spanish-empire-panel/admin.json)" <<'PYADMINPORT'
import json, sys
try:
    port = int(json.load(open(sys.argv[1], encoding='utf-8')).get('port', 8767))
except (OSError, ValueError, TypeError):
    port = 8767
print(port if 1 <= port <= 65535 else 8767)
PYADMINPORT
)"
    HTTPS_ADMIN_URL="https://127.0.0.1:${ADMIN_PORT}/configuracion"
    printf '  HTTPS admin (loopback 127.0.0.1): %s\n' "$HTTPS_ADMIN_URL"
  fi
  for row in "${SELECTED_ACCESS_ROWS[@]:-}"; do
    [[ -n "$row" ]] || continue
    IFS=$'\t' read -r n kind iface network address peer <<<"$row"
    [[ -n "$address" ]] || continue
    printf '  HTTP %s (%s %s, ACL %s): http://%s:%s/\n' "$kind" "$iface" "$address" "$network" "$address" "$HTTP_PORT"
    if ((ADMIN_ACTIVE)); then
      admin_host="$address"
      [[ "$address" == *:* ]] && admin_host="[$address]"
      printf '  HTTPS admin %s (%s %s): https://%s:%s/configuracion\n' "$kind" "$iface" "$address" "$admin_host" "$ADMIN_PORT"
    fi
  done
  if ((ADMIN_ACTIVE)); then
    printf 'Administración: abre %s; si no hay sesión, el login /login vuelve a /configuracion. Allí están gestión de cuenta, servidores y actualizaciones. HTTP es solo lectura.\n' "$HTTPS_ADMIN_URL"
  elif ((ADMIN_CONFIGURED)); then
    printf 'HTTPS administrativo está configurado, pero server-dashboard-admin.service no está activo. Revísalo con: sudo systemctl status server-dashboard-admin.service\n'
  else
    printf 'HTTP es solo lectura. Para gestión administrativa activa después HTTPS con sudo miura-panel-admin-setup; la ruta real de acceso será /configuracion y el login redirige desde /login.\n'
  fi
  if ((${#SELECTED_ACCESS_ROWS[@]}==0)); then
    if [[ "$HTTP_BIND" == '127.0.0.1' || "$HTTP_BIND" == 'localhost' || "$HTTP_BIND" == '::1' ]]; then
      printf 'Diagnóstico HTTP: el panel solo escucha en loopback (%s:%s). Para acceso desde red, configura DASHBOARD_HTTP_BIND_IP con una interfaz autorizada y añade su red a DASHBOARD_ALLOWED_NETWORKS.\n' "$HTTP_BIND" "$HTTP_PORT"
    elif [[ "$ALLOWED_NETWORKS_VALUE" != '127.0.0.0/8' ]]; then
      printf 'Diagnóstico HTTP: el bind %s:%s no coincide con ninguna interfaz local detectada o la allowlist (%s) no autoriza al cliente; revisa ambos valores antes de probar desde otra red.\n' "$HTTP_BIND" "$HTTP_PORT" "$ALLOWED_NETWORKS_VALUE"
    fi
  fi
fi
exit 0
