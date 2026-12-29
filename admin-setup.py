#!/usr/bin/env python3
"""Activación/reconfiguración LOCAL del modo administración HTTPS de SEP.

Sin valores por defecto de contraseña. No abre firewall ni modifica el router.
"""
import base64
import errno
import getpass
import grp
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
import pwd
import re
import secrets
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import time
from pathlib import Path


def capture_xattrs(path):
    try:
        names=os.listxattr(path,follow_symlinks=False)
    except OSError as exc:
        if exc.errno in (errno.ENOTSUP,getattr(errno,'EOPNOTSUPP',errno.ENOTSUP)):
            return []
        raise
    result=[]
    for name in sorted(names):
        try:
            value=os.getxattr(path,name,follow_symlinks=False)
        except OSError as exc:
            if exc.errno==errno.ENODATA:
                continue
            raise
        result.append([name,base64.b64encode(value).decode('ascii')])
    return result


def restore_xattrs(path,attrs):
    if attrs is None:
        return
    if not isinstance(attrs,list):
        die('Manifiesto de rollback con atributos extendidos inválidos')
    for item in attrs:
        if not isinstance(item,list) or len(item)!=2 or not isinstance(item[0],str) or not item[0] or not isinstance(item[1],str):
            die('Manifiesto de rollback con atributos extendidos inválidos')
        try:
            value=base64.b64decode(item[1].encode('ascii'),validate=True)
            os.setxattr(path,item[0],value,follow_symlinks=False)
        except (OSError,ValueError,UnicodeEncodeError):
            die('No se pudieron restaurar los atributos extendidos del rollback')

ROOT_PREFIX=Path(os.environ['MIURA_ROOT_PREFIX']).resolve() if os.environ.get('MIURA_ROOT_PREFIX') else None
if ROOT_PREFIX == Path('/'):
    raise SystemExit('MIURA_ROOT_PREFIX no puede ser /; usa una raíz temporal aislada')
def rooted(path):
    path=Path(path)
    return ROOT_PREFIX / str(path).lstrip('/') if ROOT_PREFIX else path

ROOT=rooted('/etc/spanish-empire-panel')
STATE=rooted('/var/lib/spanish-empire-panel-admin')
CONF=rooted('/etc/server-dashboard.conf')
MARK=ROOT/'admin-enabled'
ADMIN=ROOT/'admin.json'
CERT=ROOT/'admin.crt'
KEY=ROOT/'admin.key'
SERVICE='server-dashboard-admin.service'
UPDATE_TRIGGER_SOCKET='server-dashboard-admin-update-trigger.socket'
FLEET_TRIGGER_SOCKET='server-dashboard-admin-fleet-trigger.socket'
WEB=rooted('/var/www/server-dashboard')
STATUS=WEB/'admin-status.json'
STATUS_MODE=0o640
ADMIN_UNIT=rooted('/etc/systemd/system/server-dashboard-admin.service')
ADMIN_UNIT_FALLBACKS=(
    rooted('/usr/lib/systemd/system/server-dashboard-admin.service'),
    rooted('/lib/systemd/system/server-dashboard-admin.service'),
)
ADMIN_DROPIN_DIRS=(
    rooted('/etc/systemd/system/server-dashboard-admin.service.d'),
    rooted('/run/systemd/system/server-dashboard-admin.service.d'),
    rooted('/usr/lib/systemd/system/server-dashboard-admin.service.d'),
    rooted('/lib/systemd/system/server-dashboard-admin.service.d'),
)
ACCOUNT_STATE=STATE/'account.json'


def die(s):
    raise SystemExit('ERROR: '+s)


def run(*cmd,timeout=90):
    subprocess.run(cmd,check=True,timeout=timeout)


def validate_admin_unit(path):
    try:
        lines=Path(path).read_text(encoding='utf-8').splitlines()
    except (OSError,UnicodeError):
        die('No se pudo leer server-dashboard-admin.service de forma segura')
    expected_service_lines=[
        'Type=simple',
        'User=sep-admin',
        'Group=sep-admin',
        'SupplementaryGroups=server-dashboard-read server-dashboard-prefs',
        'WorkingDirectory=/var/www/server-dashboard',
        'ExecStartPre=/usr/bin/test -s /etc/spanish-empire-panel/admin.json',
        'ExecStartPre=/usr/bin/test -s /etc/spanish-empire-panel/admin.crt',
        'ExecStartPre=/usr/bin/test -s /etc/spanish-empire-panel/admin.key',
        'ExecStart=/usr/bin/python3 /var/www/server-dashboard/admin-web.py',
        'Restart=on-failure',
        'RestartSec=3',
        'UMask=0077',
        'NoNewPrivileges=true',
        'RestrictSUIDSGID=true',
        'PrivateTmp=true',
        'ProtectSystem=strict',
        'ProtectHome=true',
        'RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6',
        'UnsetEnvironment=MIURA_ROOT_PREFIX',
        'ProtectKernelTunables=true',
        'ProtectKernelModules=true',
        'ProtectControlGroups=true',
        'StateDirectory=spanish-empire-panel-admin',
        'StateDirectoryMode=0700',
        'ReadWritePaths=/var/lib/server-dashboard/preferences',
    ]
    service_lines=[]
    service_sections=0
    in_service=False
    for line in lines:
        if line.strip().startswith('['):
            in_service=line.strip()=='[Service]'
            service_sections+=int(in_service)
            continue
        if in_service and line.strip() and not line.lstrip().startswith('#'):
            service_lines.append(line.strip())
    if service_sections!=1 or service_lines!=expected_service_lines:
        die('La unidad administrativa existente no coincide exactamente con el perfil seguro requerido; no se activarán credenciales')
    for directory in ADMIN_DROPIN_DIRS:
        if directory.is_symlink():
            die(f'No se permite un directorio de overrides administrativo enlazado: {directory}')
        if directory.exists():
            if not directory.is_dir() or any(directory.iterdir()):
                die(f'No se permiten overrides de la unidad administrativa: {directory}')


def canonical_admin_unit():
    return '''[Unit]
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
'''


# Full unit observed on OMV7 v1.0.38. Match it as a whole before replacing it.
OMV7_V1038_ADMIN_UNIT = '''[Unit]
Description=Miura Panel Configuración HTTPS autenticada
After=network-online.target server-dashboard-web.service
Wants=network-online.target
ConditionPathExists=/etc/spanish-empire-panel/admin-enabled

[Service]
Type=simple
User=sep-admin
Group=sep-admin
SupplementaryGroups=server-dashboard
WorkingDirectory=/var/www/server-dashboard
ExecStart=/usr/bin/python3 /usr/local/sbin/sep-admin-web.py
Restart=on-failure
RestartSec=3
UMask=0077
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictSUIDSGID=false
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
ReadWritePaths=/var/lib/spanish-empire-panel-admin /var/lib/server-dashboard/preferences
NoNewPrivileges=false

[Install]
WantedBy=multi-user.target
'''


def normalize_recognized_legacy_unit(text):
    """Return the current unit only for complete recognized profiles."""
    canonical=canonical_admin_unit()
    if text==canonical:
        return canonical
    # Exact pre-entrypoint-fix v1.0.39+ unit (before the additional SUID/SGID restriction) and
    # the exact marker-gated bootstrap variant shipped in early candidates.
    # These are complete-string matches, so no other omitted/extra setting is
    # accepted through this compatibility path.
    v1039=canonical.replace('RestrictSUIDSGID=true\n','').replace(
        'RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6\n','')
    bootstrap_variants={
        canonical.replace('After=network.target\n',
            'After=network.target\nConditionPathExists=/etc/spanish-empire-panel/admin-enabled\n'),
        v1039,
        v1039.replace('After=network.target\n',
            'After=network.target\nConditionPathExists=/etc/spanish-empire-panel/admin-enabled\n'),
    }
    # The former packaged unit launched a helper under /usr/local/sbin. On
    # systems where that parent is intentionally root-only, sep-admin cannot
    # read it. Recognize only the exact old canonical profiles, then migrate
    # to the readable application-tree entrypoint.
    old_entrypoint=canonical.replace(
        'ExecStart=/usr/bin/python3 /var/www/server-dashboard/admin-web.py\n',
        'ExecStart=/usr/bin/python3 /usr/local/sbin/server-dashboard-admin.py\n')
    old_v1039=old_entrypoint.replace('RestrictSUIDSGID=true\n','').replace(
        'RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6\n','')
    bootstrap_variants.update({old_entrypoint, old_v1039,
        old_entrypoint.replace('After=network.target\n',
            'After=network.target\nConditionPathExists=/etc/spanish-empire-panel/admin-enabled\n'),
        old_v1039.replace('After=network.target\n',
            'After=network.target\nConditionPathExists=/etc/spanish-empire-panel/admin-enabled\n')})
    if text in bootstrap_variants:
        return canonical

    return canonical if text==OMV7_V1038_ADMIN_UNIT else None


def known_legacy_dropin(text):
    section=None
    directives=[]
    for raw in text.splitlines():
        line=raw.strip()
        if not line or line.startswith('#'):continue
        if line.startswith('[') and line.endswith(']'):
            section=line[1:-1]
            if section not in ('Service','Unit'):return False
            continue
        if section is None or '=' not in line:return False
        key,value=line.split('=',1)
        directives.append((section,key.strip(),value.strip()))
    if not directives:return False
    unit=[(k,v) for s,k,v in directives if s=='Unit']
    service=[(k,v) for s,k,v in directives if s=='Service']
    if unit and unit != [('ConditionPathExists','/etc/spanish-empire-panel/admin-enabled')]:return False
    allowed_service={
        ('SupplementaryGroups','server-dashboard-prefs'),
        ('SupplementaryGroups','server-dashboard-read'),
        ('ExecStartPre','/usr/bin/test -f /etc/spanish-empire-panel/admin-enabled'),
        ('ReadWritePaths','/var/lib/server-dashboard/preferences'),
    }
    if any((k,v) not in allowed_service for k,v in service):return False
    groups=[v for k,v in service if k=='SupplementaryGroups']
    writes=[v for k,v in service if k=='ReadWritePaths']
    prechecks=[v for k,v in service if k=='ExecStartPre']
    if len(set(groups))!=len(groups) or len(writes)>1:return False
    if len(prechecks)>1:return False
    if writes and writes!=['/var/lib/server-dashboard/preferences']:return False
    return bool(unit or groups or writes or prechecks)


def validate_systemd_directory(directory, expected_uid):
    boundary=ROOT_PREFIX if ROOT_PREFIX else Path('/')
    try:relative=Path(directory).relative_to(boundary)
    except ValueError:die(f'La ruta de systemd sale de la raíz permitida: {directory}')
    current=boundary
    for component in relative.parts:
        candidate=current/component
        try:st=candidate.lstat()
        except OSError:die(f'Falta un directorio systemd seguro: {candidate}')
        if stat.S_ISLNK(st.st_mode):
            # Debian may expose the legacy /lib hierarchy as /lib -> usr/lib.
            if (candidate==boundary/'lib' and os.readlink(candidate) in ('usr/lib','/usr/lib')
                    and candidate.resolve(strict=True)==boundary/'usr/lib'):
                current=boundary/'usr/lib'
                continue
            die(f'No se permite un enlace en la ruta systemd: {candidate}')
        if not stat.S_ISDIR(st.st_mode) or st.st_uid!=expected_uid or st.st_mode&0o022:
            die(f'La ruta de systemd no es segura: {candidate}')
        current=candidate


def migrate_admin_unit():
    """Back up and normalize recognized legacy unit fragments; fail closed otherwise."""
    unit=find_admin_unit()
    if unit is None:
        die('Falta server-dashboard-admin.service; reinstala Miura Panel')
    try:
        st=unit.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1:
            die('La unidad administrativa existente no es un archivo regular seguro')
        expected_uid=os.geteuid() if ROOT_PREFIX else 0
        validate_systemd_directory(unit.parent,expected_uid)
        validate_systemd_directory(ADMIN_UNIT.parent,expected_uid)
        for directory in ADMIN_DROPIN_DIRS:
            if directory.is_symlink():die(f'Override administrativo inseguro: {directory}')
            if directory.exists():
                if not directory.is_dir():
                    die(f'Override administrativo inseguro: {directory}')
                validate_systemd_directory(directory,expected_uid)
        fd=os.open(unit,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
        try:
            opened=os.fstat(fd)
            if (not stat.S_ISREG(opened.st_mode) or opened.st_nlink!=1 or
                    (opened.st_dev,opened.st_ino)!=(st.st_dev,st.st_ino)):
                die('La unidad administrativa cambió durante la validación')
            with os.fdopen(fd,'r',encoding='utf-8',closefd=False) as source:text=source.read()
        finally:os.close(fd)
        if text==canonical_admin_unit() and not any(
                directory.exists() and any(directory.iterdir()) for directory in ADMIN_DROPIN_DIRS):
            return None
        if st.st_uid!=expected_uid or st.st_mode&0o022:
            die('La unidad administrativa existente no es un archivo regular seguro')
    except (OSError,UnicodeError):
        die('No se pudo leer server-dashboard-admin.service de forma segura')
    if normalize_recognized_legacy_unit(text) is None:
        die('La unidad administrativa contiene configuración desconocida; no se sobrescribirá')
    if unit!=ADMIN_UNIT and (ADMIN_UNIT.exists() or ADMIN_UNIT.is_symlink()):
        die('Ya existe un override administrativo en /etc; no se sobrescribirá')

    recognized=[]
    seen_dropins=set()
    for directory in ADMIN_DROPIN_DIRS:
        if directory.is_symlink():die(f'Override administrativo inseguro: {directory}')
        if not directory.exists():
            continue
        if not directory.is_dir():
            die(f'Override administrativo inseguro: {directory}')
        for path in sorted(directory.iterdir()):
            pst=path.stat(follow_symlinks=False) if not path.is_symlink() else None
            if path.is_symlink() or not path.is_file() or pst.st_uid!=expected_uid or pst.st_nlink!=1 or pst.st_mode&0o022:
                die(f'Override administrativo inseguro: {path} (owner={pst.st_uid if pst else "symlink"}, esperado={expected_uid}, mode={oct(stat.S_IMODE(pst.st_mode)) if pst else "n/a"})')
            resolved=path.resolve(strict=True)
            if resolved in seen_dropins:continue
            seen_dropins.add(resolved)
            try:
                fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
                with os.fdopen(fd,'r',encoding='utf-8') as source: body=source.read().strip().splitlines()
            except (OSError,UnicodeError): die(f'No se pudo validar el override: {path}')
            if not known_legacy_dropin('\n'.join(body)):
                die(f'Override administrativo desconocido; no se sobrescribirá: {path}')
            recognized.append(path)
    if text==canonical_admin_unit() and not recognized:
        return None

    # The service owns STATE. Keep rollback data under the setup directory,
    # which the service can read but cannot modify.
    validate_systemd_directory(ROOT.parent,expected_uid)
    ROOT.mkdir(mode=0o750,exist_ok=True)
    validate_systemd_directory(ROOT,expected_uid)
    backup_root=ROOT/'unit-migrations'
    backup_root.mkdir(mode=0o700,exist_ok=True)
    validate_systemd_directory(backup_root,expected_uid)
    stamp=time.strftime('%Y%m%dT%H%M%S',time.gmtime())+'-'+secrets.token_hex(4)
    backup=backup_root/stamp
    backup.mkdir(mode=0o700)
    paths=[unit,*recognized]
    metadata=[]
    for path in paths:
        original=path.stat()
        relative=path.relative_to(ROOT_PREFIX) if ROOT_PREFIX and path.is_relative_to(ROOT_PREFIX) else Path(str(path).lstrip('/'))
        target=backup/('files'/relative)
        target.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        shutil.copyfile(path,target,follow_symlinks=False)
        target.chmod(0o600)
        metadata.append({
            'path':str(path),'backup':str(target),'present':True,
            'mode':stat.S_IMODE(original.st_mode),'uid':original.st_uid,'gid':original.st_gid,
            'atime_ns':original.st_atime_ns,'mtime_ns':original.st_mtime_ns,
            'attrs':capture_xattrs(path),
        })
    if ADMIN_UNIT not in paths:
        metadata.append({'path':str(ADMIN_UNIT),'present':False})
    atomic_write(backup/'manifest.json',(json.dumps(metadata)+'\n').encode())
    try:
        atomic_write(ADMIN_UNIT,canonical_admin_unit().encode())
        for path in recognized:path.unlink()
        # Retain empty directories so rollback preserves their metadata.
        if not ROOT_PREFIX:
            run('/usr/bin/systemctl','daemon-reload')
    except BaseException:
        try:restore_admin_unit_migration(backup)
        except (OSError,SystemExit):
            print('ERROR: rollback de la unidad incompleto; copia en '+str(backup),file=sys.stderr)
        raise
    return backup


def restore_admin_unit_migration(backup):
    if not backup:return
    try:items=json.loads((Path(backup)/'manifest.json').read_text(encoding='utf-8'))
    except (OSError,ValueError):die('No se puede validar la copia de la unidad para rollback')
    # Validate every destination before restoring any file.
    for item in items:
        dest=Path(item['path'])
        src=Path(item['backup']) if item.get('present') else None
        if (src is not None and (not src.is_file() or src.is_symlink())) or dest.is_symlink():
            die('Rollback rechazado: copia o destino de unidad inseguro')
    for item in items:
        dest=Path(item['path'])
        if not item.get('present'):
            if dest.exists():dest.unlink()
            continue
        src=Path(item['backup'])
        dest.parent.mkdir(parents=True,exist_ok=True)
        tmp=dest.with_name(dest.name+'.restore-'+secrets.token_hex(4))
        shutil.copyfile(src,tmp)
        if 'uid' in item and 'gid' in item:
            temporary=tmp.stat()
            if (temporary.st_uid,temporary.st_gid)!=(item['uid'],item['gid']):
                os.chown(tmp,item['uid'],item['gid'])
        tmp.chmod(int(item['mode']))
        if 'atime_ns' in item and 'mtime_ns' in item:
            os.utime(tmp,ns=(item['atime_ns'],item['mtime_ns']))
        restore_xattrs(tmp,item.get('attrs',[]))
        os.replace(tmp,dest)
    if not ROOT_PREFIX:run('/usr/bin/systemctl','daemon-reload')


def find_admin_unit():
    for path in (ADMIN_UNIT,*ADMIN_UNIT_FALLBACKS):
        if path.is_symlink():
            die(f'La unidad administrativa no puede ser un enlace simbólico: {path}')
        if path.is_file():
            return path
    return None


def ensure_prerequisites(skip_unit=False):
    unit_path=find_admin_unit()
    if ROOT_PREFIX:
        if unit_path is None and not skip_unit:
            die('Falta la unidad administrativa en la raíz aislada; instala primero Miura Panel')
        if unit_path is not None and not skip_unit:validate_admin_unit(unit_path)
        try:
            admin_group=grp.getgrnam('sep-admin')
            account=__import__('pwd').getpwnam('sep-admin')
            return admin_group.gr_gid,account.pw_uid
        except KeyError:
            return os.getgid(),os.getuid()
    try:
        admin_group=grp.getgrnam('sep-admin')
    except KeyError:
        die('Falta el grupo de servicio sep-admin. Reinstala Miura Panel v1.0.42 para provisionarlo')
    try:
        account=__import__('pwd').getpwnam('sep-admin')
    except KeyError:
        die('Falta la cuenta de servicio sep-admin. Reinstala Miura Panel v1.0.42 para provisionarla')
    if account.pw_gid != admin_group.gr_gid or account.pw_shell not in ('/usr/sbin/nologin','/bin/false'):
        die('La cuenta sep-admin no tiene la configuración dedicada esperada; revisa el sistema')
    if admin_group.gr_mem:
        die('El grupo sep-admin tiene miembros adicionales; revisa el sistema antes de activar HTTPS')
    if unit_path is None and not skip_unit:
        die('Falta server-dashboard-admin.service; reinstala Miura Panel v1.0.42')
    if skip_unit:return admin_group.gr_gid,account.pw_uid
    st=unit_path.stat()
    if st.st_uid!=0 or st.st_mode&0o022:
        die('server-dashboard-admin.service debe pertenecer a root y no permitir escritura a grupo u otros')
    validate_admin_unit(unit_path)
    return admin_group.gr_gid,account.pw_uid


def check_https_ready(bind,port,attempts=30):
    target='127.0.0.1' if bind in ('0.0.0.0','::') else bind
    context=ssl._create_unverified_context()
    try:expected_cert=ssl.PEM_cert_to_DER_cert(CERT.read_text(encoding='ascii'))
    except (OSError,ValueError) as exc:raise RuntimeError(f'No se pudo leer el certificado instalado: {exc}') from None
    last=None
    for _ in range(attempts):
        connection=None
        try:
            class PeerHTTPSConnection(http.client.HTTPSConnection):
                def connect(self):
                    super().connect()
                    self.peer_cert=self.sock.getpeercert(binary_form=True)
            connection=PeerHTTPSConnection(target,port,context=context,timeout=1)
            connection.request('GET','/login',headers={'Connection':'close'})
            response=connection.getresponse()
            response.read()
            if response.status==200 and hmac.compare_digest(connection.peer_cert,expected_cert):
                return True
            last=f'HTTP {response.status} o certificado TLS inesperado'
        except (OSError,ValueError,TimeoutError,http.client.HTTPException) as exc:
            last=str(exc)
        finally:
            if connection is not None:connection.close()
        time.sleep(0.25)
    raise RuntimeError(f'No se pudo validar HTTPS en {target}:{port}/login con el certificado configurado: {last or "sin respuesta"}')


def activate_admin(bind,port):
    """Enable only after the configured credentials and TLS endpoint work."""
    if ROOT_PREFIX:
        check_https_ready(bind,port)
        run('/usr/bin/systemctl','--root',str(ROOT_PREFIX),'enable',SERVICE,timeout=30)
        run('/usr/bin/systemctl','--root',str(ROOT_PREFIX),'enable',UPDATE_TRIGGER_SOCKET,timeout=30)
        run('/usr/bin/systemctl','--root',str(ROOT_PREFIX),'enable',FLEET_TRIGGER_SOCKET,timeout=30)
        return
    run('/usr/bin/systemctl','daemon-reload')
    run('/usr/bin/systemctl','enable',UPDATE_TRIGGER_SOCKET)
    run('/usr/bin/systemctl','restart',UPDATE_TRIGGER_SOCKET)
    run('/usr/bin/systemctl','enable',FLEET_TRIGGER_SOCKET)
    run('/usr/bin/systemctl','restart',FLEET_TRIGGER_SOCKET)
    run('/usr/bin/systemctl','restart' if MARK.exists() else 'start',SERVICE)
    try:
        check_https_ready(bind,port)
        run('/usr/bin/systemctl','enable',SERVICE)
    except Exception:
        run('/usr/bin/systemctl','disable','--now',SERVICE)
        run('/usr/bin/systemctl','disable','--now',UPDATE_TRIGGER_SOCKET)
        run('/usr/bin/systemctl','disable','--now',FLEET_TRIGGER_SOCKET)
        raise


def complete_activation(auth=None,bind=None,gid=None):
    if auth is None:
        try:auth=json.loads(ADMIN.read_text(encoding='utf-8'))
        except (OSError,ValueError):auth={}
    if bind is None:
        current_config=config()
        bind=current_config.get('DASHBOARD_ADMIN_BIND_IP',current_config.get('DASHBOARD_BIND_IP','127.0.0.1'))
    port=auth.get('port')
    if port is None:
        try:port=int(config().get('DASHBOARD_PORT','8766'))+1
        except (OSError,TypeError,ValueError):port=8767
    try:port=int(port)
    except (TypeError,ValueError):port=8767
    can_chown=(os.getuid()==0 and not ROOT_PREFIX)
    if can_chown:
        atomic_write(MARK,b'enabled\n',0,0,read_only=True)
    else:
        atomic_write(MARK,b'enabled\n',read_only=True)
    host=auth.get('domain') or (bind if bind!='0.0.0.0' else '127.0.0.1')
    url_host=f'[{host}]' if ':' in host else host
    status={'enabled':True,'url':f"https://{url_host}:{port}/configuracion"}
    write_admin_status((json.dumps(status,separators=(',',':'))+'\n').encode())


def current_service_state():
    if ROOT_PREFIX:
        enabled=ROOT_PREFIX/'etc/systemd/system/multi-user.target.wants'/SERVICE
        return False,enabled.is_symlink()
    def active(property_name):
        result=subprocess.run(['/usr/bin/systemctl','show',SERVICE,
                               f'--property={property_name}','--value'],
                              capture_output=True,text=True,timeout=10,check=False)
        return result.returncode==0 and (result.stdout or '').strip() in ('active','enabled','enabled-runtime')
    return active('ActiveState'),active('UnitFileState')


def restore_service_state(was_active,was_enabled):
    if ROOT_PREFIX:
        operation='enable' if was_enabled else 'disable'
        subprocess.run(['/usr/bin/systemctl','--root',str(ROOT_PREFIX),operation,SERVICE],
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False)
        return
    operation='enable' if was_enabled else 'disable'
    subprocess.run(['/usr/bin/systemctl',operation,SERVICE],
                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False)
    operation='restart' if was_active else 'stop'
    subprocess.run(['/usr/bin/systemctl',operation,SERVICE],
                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False)


def atomic_write(path,data,uid=None,gid=None,read_only=False,*,mode=None):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.pending-'+secrets.token_hex(5))
    try:
        fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'wb') as out:
            out.write(data);out.flush()
            if uid is not None and gid is not None:
                os.fchown(out.fileno(),uid,gid)
            os.fchmod(out.fileno(),mode if mode is not None else (0o400 if read_only else 0o600))
            os.fsync(out.fileno())
        os.replace(tmp,path)
    finally:
        try:tmp.unlink()
        except FileNotFoundError:pass


def status_read_gid():
    try:
        return grp.getgrnam('server-dashboard-read').gr_gid
    except KeyError:
        die('Falta el grupo server-dashboard-read. Reinstala Miura Panel para provisionarlo')


def write_admin_status(data):
    if ROOT_PREFIX or os.getuid()!=0:
        atomic_write(STATUS,data,mode=STATUS_MODE)
    else:
        atomic_write(STATUS,data,0,status_read_gid(),mode=STATUS_MODE)


def ensure_managed_file_paths():
    """Reject aliases/special files before reading or replacing privileged state."""
    for path in (ADMIN,CERT,KEY,MARK,STATUS,ACCOUNT_STATE):
        try:
            st=path.lstat()
        except FileNotFoundError:
            continue
        if path.is_symlink() or not path.is_file():
            die(f'Archivo administrativo inseguro (se requiere archivo regular sin enlaces): {path}')
        if st.st_nlink != 1:
            die(f'Archivo administrativo inseguro (no se permiten hardlinks): {path}')


def normalize_managed_file_permissions(uid,gid):
    if ROOT_PREFIX or os.getuid()!=0:
        return
    policies=(
        (ADMIN,uid,gid,0o400),(CERT,uid,gid,0o400),(KEY,uid,gid,0o400),
        (ACCOUNT_STATE,uid,gid,0o600),(MARK,0,0,0o400),
        (STATUS,0,status_read_gid(),STATUS_MODE),
    )
    opened=[]
    try:
        # Validate and snapshot every descriptor before changing any metadata.
        # NONBLOCK prevents an attacker-controlled FIFO replacement from
        # hanging this privileged setup path; NOFOLLOW rejects symlinks.
        for path,file_uid,file_gid,mode in policies:
            try:
                fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
            except FileNotFoundError:
                continue
            st=os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1:
                os.close(fd)
                die(f'Archivo administrativo inseguro; no se cambiarán sus permisos: {path}')
            opened.append((fd,st,file_uid,file_gid,mode))
        for fd,st,file_uid,file_gid,mode in opened:
            os.fchown(fd,file_uid,file_gid)
            os.fchmod(fd,mode)
    except BaseException:
        # If normalization fails partway through, restore original ownership
        # and mode through the already-validated open descriptors.
        for fd,st,_file_uid,_file_gid,_mode in reversed(opened):
            try:
                os.fchown(fd,st.st_uid,st.st_gid)
                os.fchmod(fd,stat.S_IMODE(st.st_mode))
            except OSError:
                pass
        raise
    finally:
        for fd,_st,_file_uid,_file_gid,_mode in opened:
            os.close(fd)


def config():
    data={}
    for line in CONF.read_text().splitlines():
        if line.strip().startswith('#') or '=' not in line:continue
        k,v=line.split('=',1)
        data[k.strip()]=v.strip().strip('"').strip("'")
    return data


def yes(prompt):
    return input(prompt+' [s/N]: ').strip().lower() in ('s','si','sí')


def prompt_new_password():
    while True:
        password=getpass.getpass('Nueva contraseña (mínimo 12 caracteres): ')
        again=getpass.getpass('Repite la contraseña: ')
        if len(password)>=12 and len(password)<=128 and password==again:
            return password
        print('Las contraseñas no coinciden o su longitud no es válida; inténtalo de nuevo.')


def cert_same_key(cert,key):
    try:
        a=subprocess.check_output(['openssl','x509','-in',str(cert),'-pubkey','-noout'],timeout=6)
        b=subprocess.check_output(['openssl','pkey','-in',str(key),'-pubout'],timeout=6,stderr=subprocess.DEVNULL)
    except (OSError,subprocess.CalledProcessError,subprocess.TimeoutExpired):return False
    return a.strip()==b.strip()


def persist_cert(cert,key):
    if not cert_same_key(cert,key):die('La clave privada no corresponde al certificado')
    # Copia atómica; nunca exponer privada al servidor HTTP público.
    gid,uid=ensure_prerequisites()
    for path,target in ((cert,CERT),(key,KEY)):
        can_chown=(os.getuid()==0 and not ROOT_PREFIX)
        atomic_write(target,Path(path).read_bytes(),uid if can_chown else None,
                     gid if can_chown else None,read_only=True)


def generate_selfsigned(host):
    print('Certificado local: el navegador solicitará confiar en él la primera vez.')
    if host=='0.0.0.0':
        host=input('IP real que utilizarás en el navegador: ').strip()
    try:ipaddress.IPv4Address(host)
    except ValueError:die('Se necesita una IPv4 válida para el certificado local')
    tempcrt=ROOT/'local-temp.crt';tempkey=ROOT/'local-temp.key'
    try:
        subprocess.run(['openssl','req','-x509','-newkey','rsa:3072','-nodes',
            '-keyout',str(tempkey),'-out',str(tempcrt),'-days','365','-sha256',
            '-subj','/CN='+host,'-addext','subjectAltName=IP:'+host],
            check=True,timeout=90,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        persist_cert(tempcrt,tempkey)
    finally:
        tempcrt.unlink(missing_ok=True);tempkey.unlink(missing_ok=True)
    return host


def use_existing():
    cert=Path(input('Ruta ABSOLUTA del certificado PEM/cadena: ').strip())
    key=Path(input('Ruta ABSOLUTA de la clave privada PEM: ').strip())
    if not (cert.is_absolute() and key.is_absolute() and cert.is_file() and key.is_file()):
        die('Faltan archivos de certificado/clave')
    persist_cert(cert,key)
    domain=input('Hostname DNS o IPv4 incluido en el certificado para la URL HTTPS: ').strip().lower()
    if not domain:
        die('Indica el hostname o IPv4 exacto del certificado para mostrar la URL de administración')
    try:
        if ipaddress.ip_address(domain).version != 4:
            die('El certificado debe identificar una IPv4 o un nombre DNS válido')
    except ValueError:
        if not re.fullmatch(r'(?=.{1,253}$)[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?',domain):
            die('Hostname DNS inválido')
    return domain


def letsencrypt():
    if ROOT_PREFIX:
        die('Let’s Encrypt no se ejecuta dentro de una raíz aislada; prueba con certificado local')
    print('Let\'s Encrypt HTTP-01: exige dominio real apuntando a este servidor y TCP/80 accesible temporalmente.')
    print('No se abrirán puertos en router/firewall automáticamente.')
    domain=input('Dominio completo (ej.: sep.midominio.es): ').strip().lower()
    if not re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]{1,250}[a-z0-9])?',domain) or '.' not in domain:
        die('Dominio inválido')
    email=input('Email para notificaciones de Let\'s Encrypt: ').strip()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email):die('Email inválido')
    if not shutil.which('certbot'):
        print('Se instalará únicamente certbot desde los repositorios de Debian/Ubuntu.')
        if not yes('¿Permitir instalar certbot?'):die('Cancelado')
        run('apt-get','update',timeout=180)
        run('apt-get','install','-y','--no-install-recommends','certbot',timeout=180)
    # Reusar un certificado ya obtenido sin intentar abrir el puerto 80.
    path=Path('/etc/letsencrypt/live')/domain
    if not (path/'fullchain.pem').exists():
        print('Confirma que 80/TCP está libre, accesible externamente y que el dominio resuelve a este equipo.')
        if not yes('¿Solicitar certificado mediante desafío HTTP-01?'):die('Cancelado')
        with socket.socket() as s:
            try:s.bind(('0.0.0.0',80))
            except OSError:die('TCP/80 ya está ocupado; usa certificado existente/validación DNS externa')
        run('certbot','certonly','--standalone','--preferred-challenges','http',
            '--non-interactive','--agree-tos','--email',email,'-d',domain,timeout=300)
    persist_cert(path/'fullchain.pem',path/'privkey.pem')
    try:run('systemctl','enable','--now','certbot.timer',timeout=15)
    except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
        print('AVISO: confirma la renovación periódica de certbot en este equipo.')
    # Hook renovación: se ejecuta por certbot como root, solo copia el par firmado.
    hook=Path('/etc/letsencrypt/renewal-hooks/deploy/spanish-empire-panel.sh')
    hook.parent.mkdir(parents=True,exist_ok=True)
    hook.write_text('#!/bin/sh\nset -eu\n'
       f'[ "${{RENEWED_LINEAGE:-}}" = "/etc/letsencrypt/live/{domain}" ] || exit 0\n'
       f'install -o sep-admin -g sep-admin -m 0400 "${{RENEWED_LINEAGE}}/fullchain.pem" "{CERT}"\n'
       f'install -o sep-admin -g sep-admin -m 0400 "${{RENEWED_LINEAGE}}/privkey.pem" "{KEY}"\n'
       f'/usr/bin/systemctl restart {SERVICE}\n')
    hook.chmod(0o700)
    return domain


def snapshot(path):
    path=Path(path)
    if not path.is_file() or path.is_symlink():return None
    st=path.stat()
    return (path.read_bytes(),st.st_mode&0o777,st.st_uid,st.st_gid)


def restore_snapshot(path,value,gid=None,uid=None):
    path=Path(path)
    if value is None:
        path.unlink(missing_ok=True)
        return
    data=value[0]
    can_chown=(os.getuid()==0 and not ROOT_PREFIX)
    read_only=True
    if path in (ADMIN,CERT,KEY,ACCOUNT_STATE):
        owner_uid,owner_gid=uid,gid
        read_only=path!=ACCOUNT_STATE
    elif path==STATUS:
        write_admin_status(data)
        return
    else:
        owner_uid,owner_gid=0,0
    atomic_write(path,data,owner_uid if can_chown else None,
                 owner_gid if can_chown else None,read_only=read_only)


def _is_ipv4(value):
    try:
        return ipaddress.ip_address(value).version == 4
    except ValueError:
        return False


def main():
    if os.geteuid() and not ROOT_PREFIX:die('Ejecuta: sudo miura-panel-admin-setup')
    if CONF.is_symlink() or not CONF.is_file():die('Instala Miura Panel antes de activar administración')
    if not shutil.which('openssl'):die('Falta openssl, necesario para TLS')
    if not ROOT_PREFIX and not shutil.which('systemctl'):die('Falta systemctl; se requiere systemd')
    cfg=config()
    mode=cfg.get('DASHBOARD_MODE','normal').strip().lower()
    if mode!='normal':
        die('La administración HTTPS requiere DASHBOARD_MODE=normal. El asistente no cambia el modo demo ni corrige una configuración no válida')
    try:port=int(cfg.get('DASHBOARD_PORT','8766'))+1
    except ValueError:die('DASHBOARD_PORT no es válido')
    if not 1<=port<=65535:die('Puerto de administración inválido')
    bind=cfg.get('DASHBOARD_ADMIN_BIND_IP',cfg.get('DASHBOARD_BIND_IP','127.0.0.1'))
    if bind!='0.0.0.0':
        try:ipaddress.IPv4Address(bind)
        except ValueError:die('DASHBOARD_ADMIN_BIND_IP debe ser una IPv4 o 0.0.0.0')
    gid,uid=ensure_prerequisites(skip_unit=True)
    for directory in (ROOT,STATE,WEB):
        if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
            die(f'Ruta administrativa insegura: {directory}')
    ensure_managed_file_paths()
    normalize_managed_file_permissions(uid,gid)
    ROOT.mkdir(parents=True,exist_ok=True)
    if os.getuid()==0 and not ROOT_PREFIX:os.chown(ROOT,0,gid)
    ROOT.chmod(0o750)
    print(f'\nMiura Panel — administración HTTPS en {bind}:{port}')
    print('HTTP seguirá siendo solo lectura; el acceso administrativo exige HTTPS y credenciales.')
    print('El HTTPS administrativo exige credenciales y restringe los clientes a los CIDR permitidos.')
    print('Miura no abre puertos del firewall; el acceso remoto depende también del firewall existente.')
    if not MARK.exists():
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as test_socket:
            try:test_socket.bind((bind,port))
            except OSError as exc:die(f'El puerto {bind}:{port} no está disponible: {exc}')
    if MARK.exists() and not yes('Administración existente. ¿Reconfigurar credenciales o certificado?'):
        print('Sin cambios.');return

    tracked=[ADMIN,CERT,KEY,MARK,STATUS,ACCOUNT_STATE]
    before={path:snapshot(path) for path in tracked}
    was_marked=MARK.exists()
    was_active,was_enabled=current_service_state()
    change_credentials = not ADMIN.is_file() or yes('¿Cambiar correo o contraseña? (N conserva las actuales)')
    migration_backup=None
    try:
        migration_backup=migrate_admin_unit()
        gid,uid=ensure_prerequisites()
        if not change_credentials:
            auth=json.loads(ADMIN.read_text())
        else:
            username=input('Correo electrónico del administrador: ').strip().lower()
            again_email=input('Repite el correo electrónico: ').strip().lower()
            if username != again_email:die('Los correos electrónicos no coinciden')
            if len(username)>254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',username):die('Introduce un correo electrónico válido')
            password=prompt_new_password()
            salt=secrets.token_hex(24)
            hashed=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),510000).hex()
            old=json.loads(ADMIN.read_text()) if ADMIN.is_file() else {}
            auth={'username':username,'hash':hashed,'salt':salt,'port':port,'domain':old.get('domain','')}
            del password
        print('\nCERTIFICADO HTTPS:')
        print('  1) Certificado local automático (acceso local por defecto; el navegador pedirá confiar en él)')
        print('  2) Let’s Encrypt (dominio público y TCP/80 accesible durante la validación)')
        print('  3) Certificado PEM existente')
        if CERT.is_file() and KEY.is_file() and yes('¿Conservar certificado actual?'):
            domain=auth.get('domain','')
        else:
            method=input('Elige 1, 2 o 3 [1]: ').strip() or '1'
            if method=='1':domain=generate_selfsigned(bind)
            elif method=='2':domain=letsencrypt()
            elif method=='3':domain=use_existing()
            else:die('Opción inválida')
        if not cert_same_key(CERT,KEY):die('No se pudo verificar el certificado final')
        if not domain:
            domain=bind if bind!='0.0.0.0' else '127.0.0.1'
        check_option='-checkip' if _is_ipv4(domain) else '-checkhost'
        checked=subprocess.run(['/usr/bin/openssl','x509','-noout',check_option,domain,'-in',str(CERT)],
                               capture_output=True,text=True,timeout=15,check=False)
        if checked.returncode:
            die('El certificado no es válido para la dirección elegida: '+domain)
        auth['domain']=domain;auth['port']=port
        can_chown=(os.getuid()==0 and not ROOT_PREFIX)
        atomic_write(ADMIN,(json.dumps(auth,ensure_ascii=False,indent=2)+'\n').encode(),
                     uid if can_chown else None,gid if can_chown else None,read_only=True)
        STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
        if can_chown:os.chown(STATE,uid,gid)
        STATE.chmod(0o700)
        if change_credentials or not ACCOUNT_STATE.exists():
            account_state={'email':auth['username'],'hash':auth['hash'],'salt':auth['salt']}
            atomic_write(ACCOUNT_STATE,(json.dumps(account_state)+'\n').encode(),
                         uid if can_chown else None,gid if can_chown else None)
        if ROOT_PREFIX:
            print('Credenciales y certificado preparados en la raíz aislada; no se ha iniciado ni habilitado systemd.')
            return
        activate_admin(bind,port)
        complete_activation(auth,bind,gid)
        if not ROOT_PREFIX:
            run('/usr/bin/systemctl','restart','server-dashboard-web.service')
        host=domain or (bind if bind!='0.0.0.0' else 'IP-del-servidor')
        print(f'CONFIGURACIÓN HTTPS ACTIVADA: https://{host}:{port}/configuracion')
        print('Inicia sesión con el correo y la contraseña configurados.')
        print('Huella SHA256 del certificado (compruébala antes de confiar en él):')
        run('openssl','x509','-noout','-fingerprint','-sha256','-in',str(CERT))
        print('Autoriza solo dispositivos de confianza; Miura no cambia el firewall.')
    except BaseException:
        if not ROOT_PREFIX:
            subprocess.run(['/usr/bin/systemctl','disable','--now',SERVICE],
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False)
        for path,value in before.items():
            try:restore_snapshot(path,value,gid,uid)
            except OSError:pass
        if migration_backup:
            try:restore_admin_unit_migration(migration_backup)
            except (OSError,SystemExit):
                print('ERROR: no se pudo restaurar automáticamente la unidad heredada; copia en '+str(migration_backup),file=sys.stderr)
        restore_service_state(was_active,was_enabled)
        if was_marked and not ROOT_PREFIX:
            subprocess.run(['/usr/bin/systemctl','restart','server-dashboard-web.service'],
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False)
        raise

def recover_locally():
    # Recuperación sin SMTP: requiere acceso root local/SSH, nunca por HTTP.
    if os.geteuid():die('Se requiere sudo para recuperar la cuenta')
    if not ADMIN.is_file() or not MARK.exists():die('No existe cuenta administradora activa')
    gid,uid=ensure_prerequisites()
    state_account=STATE/'account.json'
    old=json.loads(ADMIN.read_text(encoding='utf-8'))
    try:old_account=json.loads(state_account.read_text(encoding='utf-8'))
    except (OSError,ValueError):old_account={'email':old['username'],'salt':old['salt'],'hash':old['hash']}
    current=old_account.get('email','')
    print('Recuperación local SEP: no cambia el certificado ni el puerto')
    email=input(f'Correo electrónico [{current}]: ').strip().lower() or current
    again_email=input('Repite el correo electrónico: ').strip().lower()
    if email!=again_email:die('Los correos electrónicos no coinciden')
    print('Correo introducido: '+email)
    if not yes('¿Confirmas que es correcto?'):die('Correo no confirmado')
    if len(email)>254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email):die('Correo inválido')
    password=getpass.getpass('Nueva contraseña (mínimo 12 caracteres): ')
    check=getpass.getpass('Repite la contraseña: ')
    if len(password)<12 or len(password)>128 or password!=check:die('Contraseña inválida')
    salt=secrets.token_hex(24)
    digest=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),510000).hex()
    # Mantener en sincronía el respaldo de root y la cuenta efectiva.
    old.update(username=email,salt=salt,hash=digest)
    tmp=ADMIN.with_name('admin.json.recover-tmp')
    atomic_write(tmp,(json.dumps(old,ensure_ascii=False,indent=2)+'\n').encode(),
                 None if ROOT_PREFIX else uid,None if ROOT_PREFIX else gid,read_only=True)
    st={'email':email,'hash':digest,'salt':salt}
    tmp=STATE/'account.json.recover-tmp'
    atomic_write(tmp,(json.dumps(st)+'\n').encode(),
                 None if ROOT_PREFIX else uid,None if ROOT_PREFIX else gid)
    (STATE/'password-reset.json').unlink(missing_ok=True)
    (STATE/'pending-email-change.json').unlink(missing_ok=True)
    if not ROOT_PREFIX:run('/usr/bin/systemctl','restart',SERVICE)
    print('Credenciales recuperadas. Sesiones anteriores cerradas.')


if __name__=='__main__':
    if len(sys.argv)==2 and sys.argv[1]=='--recover':recover_locally()
    elif len(sys.argv)==1:main()
    else:die('Uso: sudo miura-panel-admin-setup [--recover]')
