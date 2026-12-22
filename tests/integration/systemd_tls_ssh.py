#!/usr/bin/env python3
"""Run isolated real systemd, HTTPS, and strict-host-key SSH smoke tests.

Requires root, a running systemd system manager, openssl, curl, ssh, ssh-keygen,
and sshd. It writes all keys/certificates under a private temporary directory,
binds both services to loopback only, and tears down its transient units.
"""
from __future__ import annotations
import os
import pathlib
import pwd
import json
import shutil
import socket
import subprocess
import tempfile
import time
import uuid


def run(args, *, check=True, **kwargs):
    timeout = kwargs.pop("timeout", 30)
    return subprocess.run(args, check=check, text=True, capture_output=True, timeout=timeout, **kwargs)


def wait_port(port, unit, timeout=20):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        active = run(["systemctl", "show", "--property=ActiveState", "--value", unit], check=False)
        if active.returncode == 0 and active.stdout.strip() == "failed":
            logs = run(["journalctl", "-u", unit, "--no-pager", "-n", "30"], check=False)
            raise RuntimeError(f"transient unit {unit} failed:\n{logs.stdout}\n{logs.stderr}")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                return
        except OSError:
            time.sleep(0.2)
    raise TimeoutError(f"service {unit} did not open loopback port {port}")


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main():
    if os.geteuid() != 0:
        raise SystemExit("run this integration test with sudo/root")
    for binary in ("systemd-run", "systemctl", "journalctl", "openssl", "curl", "ssh", "ssh-keygen", "sshd", "bash"):
        if not shutil.which(binary):
            raise SystemExit(f"missing required binary: {binary}")
    manager = run(["systemctl", "is-system-running"], check=False)
    if manager.returncode not in (0, 1) or manager.stdout.strip() not in ("running", "degraded"):
        raise SystemExit("a running systemd system manager is required; refusing to substitute mocks")

    work = pathlib.Path(tempfile.mkdtemp(prefix="miura-systemd-it-"))
    os.chmod(work, 0o700)
    units = []
    auth_dir = None
    token = uuid.uuid4().hex[:12]
    try:
        # Install and run the actual bundled Miura HTTP entry point under systemd
        # in a private root-prefix; its bind and ACL are loopback-only.
        installer = os.environ.get("MIURA_INSTALLER_PATH")
        if not installer or not pathlib.Path(installer).is_file():
            raise SystemExit("MIURA_INSTALLER_PATH must identify the exact candidate package")
        prefix = work / "rootfs"
        install_env = os.environ.copy(); install_env["MIURA_ROOT_PREFIX"] = str(prefix)
        run(["bash", installer, "--demo"], env=install_env, timeout=180)
        config = prefix / "etc/server-dashboard.conf"
        lines = [line for line in config.read_text(encoding="utf-8").splitlines()
                 if not line.startswith(("DASHBOARD_HTTP_BIND_IP=", "DASHBOARD_BIND_IP=",
                                         "DASHBOARD_PORT=", "DASHBOARD_ALLOWED_NETWORKS="))]
        miura_port = free_port()
        lines.extend(("DASHBOARD_HTTP_BIND_IP=127.0.0.1", "DASHBOARD_PORT=" + str(miura_port),
                      "DASHBOARD_ALLOWED_NETWORKS=127.0.0.1/32"))
        config.write_text("\n".join(lines) + "\n", encoding="utf-8")
        miura_unit = f"miura-it-panel-{token}.service"; units.append(miura_unit)
        live = prefix / "usr/local/sbin/server-dashboard-live.py"
        run(["systemd-run", "--quiet", "--no-block", f"--unit={miura_unit}",
             "--property=Type=exec", "--property=NoNewPrivileges=yes",
             "--property=RuntimeMaxSec=90s", f"--property=Environment=MIURA_ROOT_PREFIX={prefix}",
             "/usr/bin/python3", str(live)])
        wait_port(miura_port, miura_unit)
        mode = run(["curl", "--fail", "--silent", "--show-error", f"http://127.0.0.1:{miura_port}/api/mode"])
        if json.loads(mode.stdout).get("mode") != "demo":
            raise AssertionError("the real Miura runtime did not serve its isolated demo mode")
        print("PASS: actual Miura Panel HTTP entry point runs under a transient systemd unit on loopback")

        # Real HTTPS process supervised by systemd; the certificate is ephemeral.
        cert, key = work / "server.crt", work / "server.key"
        run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
             "-keyout", str(key), "-out", str(cert), "-subj", "/CN=localhost",
             "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1"])
        key.chmod(0o600)
        tls_port = free_port()
        (work / "https_server.py").write_text('''import http.server,ssl,sys
class Handler(http.server.BaseHTTPRequestHandler):
 def do_GET(self):
  body=b"MIURA_TLS_OK\\n"; self.send_response(200); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
 def log_message(self,*args): pass
server=http.server.HTTPServer(("127.0.0.1",int(sys.argv[1])),Handler)
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(sys.argv[2],sys.argv[3])
server.socket=ctx.wrap_socket(server.socket,server_side=True); server.serve_forever()
''', encoding="utf-8")
        tls_unit = f"miura-it-tls-{token}.service"; units.append(tls_unit)
        run(["systemd-run", "--quiet", "--no-block", f"--unit={tls_unit}", "--property=Type=exec",
             "--property=NoNewPrivileges=yes", "--property=RuntimeMaxSec=90s", "/usr/bin/python3",
             str(work / "https_server.py"), str(tls_port), str(cert), str(key)])
        wait_port(tls_port, tls_unit)
        https = run(["curl", "--fail", "--silent", "--show-error", "--cacert", str(cert),
                     f"https://localhost:{tls_port}/"])
        if "MIURA_TLS_OK" not in https.stdout:
            raise AssertionError("the real TLS endpoint did not return expected HTTP content")

        # OpenSSH daemon with a one-off key and exact known_hosts pin, loopback only.
        sshd = shutil.which("sshd") or "/usr/sbin/sshd"
        pathlib.Path("/run/sshd").mkdir(mode=0o755, parents=True, exist_ok=True)
        # CI supplies a disposable local account; developer runs default to
        # the invoking sudo user. Never create or alter an account here.
        login_user = os.environ.get("MIURA_SSH_TEST_USER") or os.environ.get("SUDO_USER")
        if not login_user or login_user == "root":
            raise SystemExit("run via sudo from a non-root account so SSH can test an unlocked local identity")
        account = pwd.getpwnam(login_user)
        if account.pw_shell in ("/usr/sbin/nologin", "/sbin/nologin", "/bin/false"):
            raise SystemExit("the invoking account has no usable login shell")
        host_key, client_key = work / "host_ed25519", work / "client_ed25519"
        run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(host_key)])
        run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(client_key)])
        auth_dir = pathlib.Path(tempfile.mkdtemp(prefix="miura-ssh-authorized-"))
        os.chown(auth_dir, account.pw_uid, account.pw_gid)
        os.chmod(auth_dir, 0o700)
        authorized = auth_dir / "authorized_keys"
        authorized.write_bytes(pathlib.Path(str(client_key) + ".pub").read_bytes())
        os.chown(authorized, account.pw_uid, account.pw_gid)
        authorized.chmod(0o600)
        ssh_port = free_port()
        config = work / "sshd_config"
        config.write_text(f"""Port {ssh_port}
ListenAddress 127.0.0.1
HostKey {host_key}
PidFile {work / 'sshd.pid'}
AuthorizedKeysFile {authorized}
PermitRootLogin no
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
UsePAM no
StrictModes no
AllowUsers {login_user}
LogLevel DEBUG3
""", encoding="utf-8")
        run([sshd, "-t", "-f", str(config)])
        ssh_unit = f"miura-it-sshd-{token}.service"; units.append(ssh_unit)
        run(["systemd-run", "--quiet", "--no-block", f"--unit={ssh_unit}", "--property=Type=exec",
             "--property=NoNewPrivileges=yes", "--property=RuntimeMaxSec=90s", sshd, "-D", "-e", "-f", str(config)])
        wait_port(ssh_port, ssh_unit)
        host_pub = run(["ssh-keygen", "-y", "-f", str(host_key)]).stdout.strip()
        known = work / "known_hosts"
        known.write_text(f"[127.0.0.1]:{ssh_port} {host_pub}\n", encoding="utf-8")
        known.chmod(0o600)
        ssh_result = run(["ssh", "-vvv", "-T", "-p", str(ssh_port), "-i", str(client_key),
                          "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
                          "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={known}",
                          "-o", "ConnectTimeout=5", f"{login_user}@127.0.0.1", "printf MIURA_SSH_OK"], check=False)
        if ssh_result.returncode or "MIURA_SSH_OK" not in ssh_result.stdout:
            logs = run(["journalctl", "-u", ssh_unit, "--no-pager", "-n", "40"], check=False)
            raise AssertionError(f"strict-host-key SSH failed ({ssh_result.returncode}):\n{ssh_result.stdout}\n{ssh_result.stderr}\n{logs.stdout}")
        print("PASS: systemd transient units supervised real loopback TLS and pinned-key SSH services")
    finally:
        for unit in reversed(units):
            run(["systemctl", "stop", unit], check=False)
            run(["systemctl", "reset-failed", unit], check=False)
        if auth_dir is not None:
            shutil.rmtree(auth_dir, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
