"""Regresiones v1.0.54: persistencia de sesión, cookies por instancia y CSRF.

Solo usa loopback 127.0.0.1, TLS autofirmado efímero en un directorio
temporal y servidores/procesos que siempre se cierran en finally. Nunca toca
rutas reales fuera del TemporaryDirectory de cada prueba.
"""

from __future__ import annotations

import contextlib
import hashlib
import http.client
import http.cookiejar
import importlib.util
import io
import itertools
import json
import os
import secrets
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
_MODULE_COUNTER = itertools.count(1)
EMAIL = "admin@example.test"
PASSWORD = "Session-Test-Password-1054!"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _populate_prefix(prefix: Path, port: int, *, password: str = PASSWORD,
                     email: str = EMAIL) -> dict[str, Path]:
    web = prefix / "var/www/server-dashboard"
    state = prefix / "var/lib/spanish-empire-panel-admin"
    etc_admin = prefix / "etc/spanish-empire-panel"
    sbin = prefix / "usr/local/sbin"
    for directory in (web, sbin, etc_admin):
        directory.mkdir(parents=True, exist_ok=True)
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in ("live.py", "admin-fleet.py", "admin-web.py", "version.json",
                 "index.html", "admin.html", "admin-login.html", "admin-reset.html"):
        shutil.copy2(ROOT / name, web / name)
    shutil.copy2(ROOT / "update.py", sbin / "miura-panel-update")
    shutil.copy2(ROOT / "update.py", sbin / "spanish-empire-panel-update")
    shutil.copy2(ROOT / "admin-web.py", sbin / "server-dashboard-admin.py")
    salt = secrets.token_hex(16)
    password_hash = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), 510000).hex()
    (etc_admin / "admin.json").write_text(json.dumps({
        "username": email,
        "hash": password_hash,
        "salt": salt,
        "port": port,
        "domain": "127.0.0.1",
    }), encoding="utf-8")
    crt, key = etc_admin / "admin.crt", etc_admin / "admin.key"
    subprocess.run([
        "/usr/bin/openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
        "-days", "1", "-subj", "/CN=127.0.0.1",
        "-addext", "subjectAltName=IP:127.0.0.1",
        "-keyout", str(key), "-out", str(crt),
    ], check=True, capture_output=True, timeout=30)
    (prefix / "etc/server-dashboard.conf").write_text(
        "DASHBOARD_MODE=normal\n"
        "DASHBOARD_PORT=8766\n"
        "DASHBOARD_HTTP_BIND_IP=127.0.0.1\n"
        "DASHBOARD_ADMIN_BIND_IP=127.0.0.1\n"
        "DASHBOARD_ALLOWED_NETWORKS=127.0.0.0/8\n"
        "DASHBOARD_UPDATE_MANIFEST=https://example.invalid/stable.json\n",
        encoding="utf-8",
    )
    (state / "targets.json").write_text("[]\n", encoding="utf-8")
    return {"prefix": prefix, "web": web, "sbin": sbin, "state": state,
            "admin_dir": etc_admin}


def _load_admin(prefix: Path, entrypoint: Path | None = None):
    entry = entrypoint or (prefix / "var/www/server-dashboard/admin-web.py")
    before = list(sys.path)
    try:
        with patch.dict(os.environ, {"MIURA_ROOT_PREFIX": str(prefix)}):
            module = _load_module(f"miura_session_admin_{next(_MODULE_COUNTER)}", entry)
    finally:
        sys.path[:] = before
    state = prefix / "var/lib/spanish-empire-panel-admin"
    module.fleet.STATE = state
    module.fleet.TARGETS = state / "targets.json"
    module.fleet.JOB = state / "job.json"
    module.fleet.HISTORY = state / "job-history.json"
    module.fleet.KEY = state / "id_ed25519"
    module.fleet.KNOWN = state / "known_hosts"
    module.fleet.LOCK = state / "job.lock"
    assert module.CONF == prefix / "etc/spanish-empire-panel/admin.json"
    assert module.CONFIG == prefix / "etc/server-dashboard.conf"
    assert module.ROOT == state
    assert module.ACCOUNT == state / "account.json"
    assert module.SETTINGS == state / "settings.json"
    assert module.RESET == state / "password-reset.json"
    assert module.SESSIONS_FILE == state / "sessions.json"
    assert module.WEB == prefix / "var/www/server-dashboard"
    return module


class _TLSServer:
    def __init__(self, module, port: int):
        self.module = module
        self.port = port
        self.httpd = module.live.NetworkRestrictedHTTPServer(("127.0.0.1", port), module.Handler)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(
            str(module.rooted("/etc/spanish-empire-panel/admin.crt")),
            str(module.rooted("/etc/spanish-empire-panel/admin.key")),
        )
        self.httpd.socket = ctx.wrap_socket(self.httpd.socket, server_side=True)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.stopped = False

    def stop(self) -> None:
        if self.stopped:
            return
        self.stopped = True
        with contextlib.suppress(Exception):
            self.httpd.shutdown()
        with contextlib.suppress(Exception):
            self.httpd.server_close()
        self.thread.join(timeout=5)
        if self.thread.is_alive():
            raise AssertionError("el hilo del servidor TLS no terminó")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _Client:
    def __init__(self, port: int, jar=None, *, follow_redirects: bool = True):
        self.port = port
        self.origin = f"https://127.0.0.1:{port}"
        self.jar = jar if jar is not None else http.cookiejar.CookieJar()
        handlers = [
            urllib.request.HTTPCookieProcessor(self.jar),
            urllib.request.HTTPSHandler(context=ssl._create_unverified_context()),
        ]
        if not follow_redirects:
            handlers.append(_NoRedirect())
        self.opener = urllib.request.build_opener(*handlers)

    def request(self, method: str, path: str, *, payload=None, headers=None):
        hdrs = dict(headers or {})
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
            hdrs.setdefault("Origin", self.origin)
        req = urllib.request.Request(self.origin + path, data=data, headers=hdrs, method=method)
        try:
            response = self.opener.open(req, timeout=5)
            status = response.status
            response_headers = response.headers
            body = response.read()
            response.close()
        except urllib.error.HTTPError as exc:
            status = exc.code
            response_headers = exc.headers
            body = exc.read()
            exc.close()
        return status, response_headers, body

    def login(self, email: str = EMAIL, password: str = PASSWORD):
        return self.request("POST", "/api/admin/login", payload={
            "email": email, "password": password,
        })

    def set_cookies(self, response_headers) -> list[str]:
        return response_headers.get_all("Set-Cookie") or []


def _raw_https(port: int, method: str, path: str, *, headers=None, payload=None):
    hdrs = dict(headers or {})
    body = None
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    connection = http.client.HTTPSConnection(
        "127.0.0.1", port, context=ssl._create_unverified_context(), timeout=5)
    try:
        connection.request(method, path, body=body, headers=hdrs)
        response = connection.getresponse()
        data = response.read()
        return response.status, response.getheaders(), data
    finally:
        connection.close()


def _header_values(headers, name: str) -> list[str]:
    return [value for key, value in headers if key.lower() == name.lower()]


def _cookie_summary(jar) -> dict[str, object]:
    return {cookie.name: cookie for cookie in jar}


def _session_cookie_values(set_cookies: list[str]) -> dict[str, str]:
    result = {}
    for header in set_cookies:
        first = header.split(";", 1)[0]
        if "=" in first:
            name, value = first.split("=", 1)
            result[name] = header
    return result


def simulate_browser_cookie_header(jar, url: str, *, cross_site_top_level_get: bool = False,
                                   cross_site_post: bool = False,
                                   same_site_override: str | None = None) -> str:
    """Modela RFC 6265bis para SameSite sobre las cookies del CookieJar.

    http.cookiejar valida Secure/Path/Max-Age/dominio pero no aplica SameSite
    al adjuntar cabeceras; esta función modela la regla de navegador.
    """
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or "").lower()
    path = parsed.path or "/"
    now = time.time()
    parts = []
    for cookie in jar:
        if cookie.is_expired(now):
            continue
        domain = cookie.domain.lstrip(".").lower()
        if host != domain and not host.endswith("." + domain):
            continue
        if not path.startswith(cookie.path):
            continue
        if cookie.secure and parsed.scheme != "https":
            continue
        same_site = same_site_override
        if same_site is None:
            for key, value in getattr(cookie, "_rest", {}).items():
                if key.lower() == "samesite":
                    same_site = value
                    break
        same_site = (same_site or "Lax").strip().capitalize()
        if cross_site_top_level_get and same_site == "Strict":
            continue
        if cross_site_post and same_site in ("Strict", "Lax"):
            continue
        parts.append(f"{cookie.name}={cookie.value}")
    return "; ".join(parts)


def _wait_for_https(port: int, timeout: float = 10.0) -> None:
    deadline = time.time() + timeout
    last_error: Exception | None = None
    while time.time() < deadline:
        try:
            status, _, _ = _raw_https(port, "GET", "/api/admin/status")
            if status == 200:
                return
        except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
            last_error = exc
        time.sleep(0.1)
    raise AssertionError(f"el servicio HTTPS temporal no respondió: {last_error}")


def _start_admin_process(prefix: Path, port: int) -> subprocess.Popen:
    entrypoint = prefix / "usr/local/sbin/server-dashboard-admin.py"
    env = {
        **os.environ,
        "MIURA_ROOT_PREFIX": str(prefix),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    process = subprocess.Popen(
        [sys.executable, "-B", str(entrypoint)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        _wait_for_https(port)
    except Exception:
        _stop_process(process)
        raise
    return process


def _stop_process(process: subprocess.Popen | None) -> None:
    if process is None:
        return
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    if process.stdout is not None:
        with contextlib.suppress(Exception):
            process.stdout.close()


class SessionPersistenceV1054Tests(unittest.TestCase):
    def test_real_https_cookie_jar_survives_reload_and_service_process_restart(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miura-v1054-reload-") as temp:
            prefix = Path(temp)
            port = _free_port()
            _populate_prefix(prefix, port)
            servers: list[_TLSServer] = []
            processes: list[subprocess.Popen] = []
            try:
                module1 = _load_admin(prefix)
                server1 = _TLSServer(module1, port)
                servers.append(server1)
                jar = http.cookiejar.CookieJar()
                client = _Client(port, jar)
                status, _, _ = client.login()
                self.assertEqual(status, 200)
                self.assertIn(module1.SESSION_COOKIE, _cookie_summary(jar))
                status, _, _ = client.request("GET", "/api/admin/status")
                self.assertEqual(status, 200)
                self.assertIs(json.loads(client.request(
                    "GET", "/api/admin/status")[2])["authenticated"], True)
                status, _, body = client.request("GET", "/api/admin/state")
                self.assertEqual(status, 200)
                csrf_before = json.loads(body)["csrf"]
                status, _, _ = client.request("GET", "/configuracion")
                self.assertEqual(status, 200)

                server1.stop()
                servers.remove(server1)
                module2 = _load_admin(prefix)
                server2 = _TLSServer(module2, port)
                servers.append(server2)
                self.assertEqual(len(module2.sessions), 1)

                status, _, body = client.request("GET", "/api/admin/state")
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body)["csrf"], csrf_before)
                status, _, body = client.request("GET", "/api/admin/status")
                self.assertEqual(status, 200)
                self.assertIs(json.loads(body)["authenticated"], True)
                status, _, _ = client.request("GET", "/configuracion")
                self.assertEqual(status, 200)

                status, _, _ = client.request(
                    "POST", "/api/admin/logout", payload={},
                    headers={"X-SEP-CSRF": csrf_before})
                self.assertEqual(status, 200)
                status, headers, body = _raw_https(
                    port, "GET", "/configuracion")
                self.assertEqual(status, 303)
                self.assertEqual(_header_values(headers, "Location"),
                                 ["/login?next=%2Fconfiguracion"])
                status, _, body = client.request("GET", "/api/admin/status")
                self.assertIs(json.loads(body)["authenticated"], False)

                server2.stop()
                servers.remove(server2)

                process1 = _start_admin_process(prefix, port)
                processes.append(process1)
                jar2 = http.cookiejar.CookieJar()
                client2 = _Client(port, jar2)
                status, _, _ = client2.login()
                self.assertEqual(status, 200)
                status, _, body = client2.request("GET", "/api/admin/state")
                self.assertEqual(status, 200)
                csrf_process = json.loads(body)["csrf"]
                raw_token = _cookie_summary(jar2)[module2.SESSION_COOKIE].value
                sessions_path = prefix / "var/lib/spanish-empire-panel-admin/sessions.json"
                self.assertTrue(sessions_path.is_file())
                self.assertEqual(stat.S_IMODE(sessions_path.stat().st_mode), 0o600)
                raw_file = sessions_path.read_bytes()
                self.assertNotIn(raw_token.encode("utf-8"), raw_file)
                self.assertNotIn(csrf_process.encode("utf-8"), raw_file)
                stored = json.loads(raw_file.decode("utf-8"))
                self.assertEqual(stored["version"], 1)
                self.assertRegex(stored["key"], r"^[0-9a-f]{64}$")
                digest = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
                self.assertIn(digest, stored["sessions"])
                self.assertEqual(set(stored["sessions"][digest]), {"until"})
                self.assertNotIn("csrf", stored["sessions"][digest])

                _stop_process(process1)
                processes.remove(process1)
                process2 = _start_admin_process(prefix, port)
                processes.append(process2)
                status, _, body = client2.request("GET", "/api/admin/state")
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body)["csrf"], csrf_process)
                status, _, body = client2.request("GET", "/api/admin/status")
                self.assertIs(json.loads(body)["authenticated"], True)
                status, _, _ = client2.request(
                    "POST", "/api/admin/logout", payload={},
                    headers={"X-SEP-CSRF": csrf_process})
                self.assertEqual(status, 200)
            finally:
                for process in processes:
                    _stop_process(process)
                for server in servers:
                    server.stop()

    def test_session_cookie_attributes_max_age_and_session_hours(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miura-v1054-attrs-") as temp:
            prefix = Path(temp)
            port = _free_port()
            _populate_prefix(prefix, port)
            server = None
            try:
                module = _load_admin(prefix)
                server = _TLSServer(module, port)
                jar = http.cookiejar.CookieJar()
                client = _Client(port, jar)
                status, headers, _ = client.login()
                self.assertEqual(status, 200)
                set_cookies = client.set_cookies(headers)
                session_header = next(
                    header for header in set_cookies
                    if header.startswith(module.SESSION_COOKIE + "="))
                self.assertEqual(module.SESSION_COOKIE, f"sep_adm_{port}")
                self.assertRegex(module.SESSION_COOKIE, r"^sep_adm_\d+$")
                self.assertNotEqual(module.SESSION_COOKIE, "sep_adm")
                self.assertIn("; Secure", session_header)
                self.assertIn("; HttpOnly", session_header)
                self.assertIn("SameSite=Lax", session_header)
                self.assertNotIn("SameSite=Strict", session_header)
                self.assertIn("Path=/", session_header)
                self.assertIn("Max-Age=43200", session_header)
                cookie = _cookie_summary(jar)[module.SESSION_COOKIE]
                self.assertTrue(cookie.secure)
                self.assertTrue(cookie.has_nonstandard_attr("HttpOnly"))
                self.assertIsInstance(cookie.expires, (int, float))
                self.assertAlmostEqual(
                    cookie.expires - time.time(), 43200, delta=15)
                raw_token = cookie.value
                record = module.sessions[module._session_digest(raw_token)]
                self.assertAlmostEqual(record["until"] - time.time(), 43200, delta=10)
                initial_until = record["until"]

                status, _, body = client.request("GET", "/api/admin/state")
                self.assertEqual(status, 200)
                csrf = json.loads(body)["csrf"]
                for hours in (1, 4, 24, 168):
                    with self.subTest(hours=hours):
                        status, _, body = client.request(
                            "POST", "/api/admin/session-hours",
                            payload={"hours": hours},
                            headers={"X-SEP-CSRF": csrf})
                        self.assertEqual(status, 200)
                        self.assertEqual(json.loads(body)["session_hours"], hours)
                        self.assertEqual(module.session_hours(), hours)
                        fresh_jar = http.cookiejar.CookieJar()
                        fresh_client = _Client(port, fresh_jar)
                        status, headers, _ = fresh_client.login()
                        self.assertEqual(status, 200)
                        login_headers = fresh_client.set_cookies(headers)
                        header = next(
                            value for value in login_headers
                            if value.startswith(module.SESSION_COOKIE + "="))
                        expected = hours * 3600
                        self.assertIn(f"Max-Age={expected}", header)
                        fresh_cookie = _cookie_summary(fresh_jar)[module.SESSION_COOKIE]
                        self.assertIsInstance(fresh_cookie.expires, (int, float))
                        self.assertAlmostEqual(
                            fresh_cookie.expires - time.time(), expected, delta=15)
                        record = module.sessions[module._session_digest(fresh_cookie.value)]
                        self.assertAlmostEqual(
                            record["until"] - time.time(), expected, delta=10)
                self.assertEqual(
                    module.sessions[module._session_digest(raw_token)]["until"],
                    initial_until)
                status, _, body = client.request("GET", "/api/admin/status")
                self.assertIs(json.loads(body)["authenticated"], True)
            finally:
                if server is not None:
                    server.stop()

    def test_cookie_isolation_two_instances_same_host_different_ports_and_cross_site_return(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miura-v1054-a-") as temp_a, \
                tempfile.TemporaryDirectory(prefix="miura-v1054-b-") as temp_b:
            prefix_a, prefix_b = Path(temp_a), Path(temp_b)
            port_a, port_b = _free_port(), _free_port()
            while port_b == port_a:
                port_b = _free_port()
            password_a = "Instance-A-Password-1054!"
            password_b = "Instance-B-Password-1054!"
            _populate_prefix(prefix_a, port_a, password=password_a)
            _populate_prefix(prefix_b, port_b, password=password_b)
            servers = []
            try:
                module_a = _load_admin(prefix_a)
                module_b = _load_admin(prefix_b)
                server_a = _TLSServer(module_a, port_a)
                server_b = _TLSServer(module_b, port_b)
                servers.extend([server_a, server_b])
                jar = http.cookiejar.CookieJar()
                client_a = _Client(port_a, jar)
                client_b = _Client(port_b, jar)

                status, _, _ = client_a.login(password=password_a)
                self.assertEqual(status, 200)
                status, _, body = client_a.request("GET", "/api/admin/status")
                self.assertIs(json.loads(body)["authenticated"], True)
                status, _, _ = client_b.login(password=password_b)
                self.assertEqual(status, 200)
                status, _, body = client_a.request("GET", "/api/admin/status")
                self.assertIs(json.loads(body)["authenticated"], True)
                status, _, body = client_b.request("GET", "/api/admin/status")
                self.assertIs(json.loads(body)["authenticated"], True)
                cookies = _cookie_summary(jar)
                self.assertEqual(
                    {name for name in cookies if name.startswith("sep_adm_")},
                    {f"sep_adm_{port_a}", f"sep_adm_{port_b}"})
                self.assertEqual(module_a.SESSION_COOKIE, f"sep_adm_{port_a}")
                self.assertEqual(module_b.SESSION_COOKIE, f"sep_adm_{port_b}")

                token_a = cookies[module_a.SESSION_COOKIE].value
                for cookie_name in (module_a.SESSION_COOKIE, module_b.SESSION_COOKIE):
                    with self.subTest(token_a_sent_to_b_as=cookie_name):
                        status, _, body = _raw_https(
                            port_b, "GET", "/api/admin/status",
                            headers={"Cookie": f"{cookie_name}={token_a}"})
                        self.assertEqual(status, 200)
                        self.assertIs(json.loads(body)["authenticated"], False)
                        status, _, _ = _raw_https(
                            port_b, "GET", "/api/admin/state",
                            headers={"Cookie": f"{cookie_name}={token_a}"})
                        self.assertEqual(status, 401)

                url_a = f"https://127.0.0.1:{port_a}/"
                strict_header = simulate_browser_cookie_header(
                    jar, url_a, cross_site_top_level_get=True,
                    same_site_override="Strict")
                self.assertEqual(strict_header, "")
                lax_header = simulate_browser_cookie_header(
                    jar, url_a, cross_site_top_level_get=True)
                self.assertIn(f"{module_a.SESSION_COOKIE}={token_a}", lax_header)
                self.assertEqual(
                    simulate_browser_cookie_header(
                        jar, url_a, cross_site_post=True),
                    "")
                status, _, body = _raw_https(
                    port_a, "GET", "/api/admin/status",
                    headers={"Cookie": strict_header} if strict_header else {})
                self.assertIs(json.loads(body)["authenticated"], False)
                status, _, body = _raw_https(
                    port_a, "GET", "/api/admin/status",
                    headers={"Cookie": lax_header})
                self.assertEqual(status, 200)
                self.assertIs(json.loads(body)["authenticated"], True)

                status, _, body = client_a.request("GET", "/api/admin/state")
                self.assertEqual(status, 200)
                csrf_a = json.loads(body)["csrf"]
                status, _, body = client_b.request("GET", "/api/admin/state")
                self.assertEqual(status, 200)
                csrf_b = json.loads(body)["csrf"]

                status, _, body = _raw_https(
                    port_a, "POST", "/api/admin/session-hours",
                    headers={
                        "Origin": "https://evil.invalid",
                        "X-SEP-CSRF": csrf_a,
                        "Cookie": f"{module_a.SESSION_COOKIE}={token_a}",
                    },
                    payload={"hours": 12})
                self.assertEqual(status, 403)
                self.assertEqual(json.loads(body)["error"], "Origen rechazado")
                status, _, body = _raw_https(
                    port_a, "POST", "/api/admin/session-hours",
                    headers={
                        "Origin": f"https://127.0.0.1:{port_a}",
                        "Cookie": f"{module_a.SESSION_COOKIE}={token_a}",
                    },
                    payload={"hours": 12})
                self.assertEqual(status, 403)
                self.assertEqual(json.loads(body)["error"], "Token CSRF inválido")
                status, _, body = client_a.request("GET", "/api/admin/status")
                self.assertIs(json.loads(body)["authenticated"], True)

                status, headers, _ = client_b.request(
                    "POST", "/api/admin/logout", payload={},
                    headers={"X-SEP-CSRF": csrf_b})
                self.assertEqual(status, 200)
                logout_headers = client_b.set_cookies(headers)
                logout_b = next(
                    value for value in logout_headers
                    if value.startswith(module_b.SESSION_COOKIE + "="))
                self.assertIn("Max-Age=0", logout_b)
                self.assertIn("Secure", logout_b)
                self.assertIn("HttpOnly", logout_b)
                self.assertIn("Path=/", logout_b)
                remaining = _cookie_summary(jar)
                self.assertIn(module_a.SESSION_COOKIE, remaining)
                self.assertNotIn(module_b.SESSION_COOKIE, remaining)
                status, _, body = client_a.request("GET", "/api/admin/status")
                self.assertIs(json.loads(body)["authenticated"], True)
                status, _, body = client_b.request("GET", "/api/admin/status")
                self.assertIs(json.loads(body)["authenticated"], False)
            finally:
                for server in servers:
                    server.stop()

    def test_expired_session_rejected_and_pruned_even_with_live_cookie_and_server_time(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miura-v1054-expiry-") as temp:
            prefix = Path(temp)
            port = _free_port()
            _populate_prefix(prefix, port)
            servers = []
            try:
                module = _load_admin(prefix)
                server = _TLSServer(module, port)
                servers.append(server)
                jar = http.cookiejar.CookieJar()
                client = _Client(port, jar)
                status, _, _ = client.login()
                self.assertEqual(status, 200)
                raw_token = _cookie_summary(jar)[module.SESSION_COOKIE].value
                digest = module._session_digest(raw_token)
                with module.lock:
                    module.sessions[digest]["until"] = time.time() - 5
                status, _, body = client.request("GET", "/api/admin/status")
                self.assertEqual(status, 200)
                self.assertIs(json.loads(body)["authenticated"], False)
                status, _, _ = client.request("GET", "/api/admin/state")
                self.assertEqual(status, 401)
                persisted = json.loads(
                    module.SESSIONS_FILE.read_text(encoding="utf-8"))
                self.assertNotIn(digest, persisted["sessions"])
                self.assertEqual(module.sessions, {})

                jar2 = http.cookiejar.CookieJar()
                client2 = _Client(port, jar2)
                status, _, _ = client2.login()
                self.assertEqual(status, 200)
                raw_token2 = _cookie_summary(jar2)[module.SESSION_COOKIE].value
                digest2 = module._session_digest(raw_token2)
                doc = json.loads(module.SESSIONS_FILE.read_text(encoding="utf-8"))
                doc["sessions"][digest2]["until"] = time.time() - 5
                module.SESSIONS_FILE.write_text(
                    json.dumps(doc), encoding="utf-8")
                server.stop()
                servers.remove(server)
                reloaded = _load_admin(prefix)
                self.assertEqual(reloaded.sessions, {})
                clean_doc = json.loads(
                    reloaded.SESSIONS_FILE.read_text(encoding="utf-8"))
                self.assertNotIn(digest2, clean_doc["sessions"])
                self.assertEqual(clean_doc["sessions"], {})
                self.assertEqual(
                    stat.S_IMODE(reloaded.SESSIONS_FILE.stat().st_mode), 0o600)
                server2 = _TLSServer(reloaded, port)
                servers.append(server2)
                status, _, body = _raw_https(
                    port, "GET", "/api/admin/status",
                    headers={"Cookie": f"{reloaded.SESSION_COOKIE}={raw_token2}"})
                self.assertIs(json.loads(body)["authenticated"], False)
                status, _, _ = _raw_https(
                    port, "GET", "/api/admin/state",
                    headers={"Cookie": f"{reloaded.SESSION_COOKIE}={raw_token2}"})
                self.assertEqual(status, 401)

                expired_jar = http.cookiejar.CookieJar()
                expired_cookie = http.cookiejar.Cookie(
                    version=0, name="sep_adm_expired", value="ignored",
                    port=None, port_specified=False, domain="127.0.0.1",
                    domain_specified=False, domain_initial_dot=False, path="/",
                    path_specified=True, secure=True, expires=time.time() - 10,
                    discard=False, comment=None, comment_url=None, rest={},
                    rfc2109=False)
                expired_jar.set_cookie(expired_cookie)
                request = urllib.request.Request("https://127.0.0.1/status")
                expired_jar.add_cookie_header(request)
                self.assertNotIn("sep_adm_expired", request.get_header("Cookie", ""))
                future_cookie = http.cookiejar.Cookie(
                    version=0, name="sep_adm_future", value="kept",
                    port=None, port_specified=False, domain="127.0.0.1",
                    domain_specified=False, domain_initial_dot=False, path="/",
                    path_specified=True, secure=True, expires=time.time() + 60,
                    discard=False, comment=None, comment_url=None, rest={},
                    rfc2109=False)
                expired_jar.set_cookie(future_cookie)
                request2 = urllib.request.Request("https://127.0.0.1/status")
                expired_jar.add_cookie_header(request2)
                self.assertIn("sep_adm_future=kept", request2.get_header("Cookie", ""))
            finally:
                for server in servers:
                    server.stop()

    def test_revocation_logout_logout_all_password_change_and_reset_survive_restart(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miura-v1054-revoke-") as temp:
            prefix = Path(temp)
            port = _free_port()
            password_initial = "Initial-Password-1054!"
            password_changed = "Changed-Password-1054!"
            password_reset = "Reset-Password-1054!"
            _populate_prefix(prefix, port, password=password_initial)
            servers: list[_TLSServer] = []
            try:
                module = _load_admin(prefix)
                server = _TLSServer(module, port)
                servers.append(server)

                jars = [http.cookiejar.CookieJar() for _ in range(3)]
                clients = [_Client(port, jar) for jar in jars]
                tokens = []
                csrfs = []
                for client, jar in zip(clients, jars):
                    status, _, _ = client.login(password=password_initial)
                    self.assertEqual(status, 200)
                    tokens.append(_cookie_summary(jar)[module.SESSION_COOKIE].value)
                    status, _, body = client.request("GET", "/api/admin/state")
                    self.assertEqual(status, 200)
                    csrfs.append(json.loads(body)["csrf"])
                self.assertEqual(len(set(tokens)), 3)
                self.assertEqual(len(module.sessions), 3)

                status, _, _ = clients[0].request(
                    "POST", "/api/admin/logout", payload={},
                    headers={"X-SEP-CSRF": csrfs[0]})
                self.assertEqual(status, 200)
                status, _, body = clients[0].request("GET", "/api/admin/status")
                self.assertIs(json.loads(body)["authenticated"], False)
                for client in clients[1:]:
                    status, _, body = client.request("GET", "/api/admin/status")
                    self.assertIs(json.loads(body)["authenticated"], True)

                server.stop()
                servers.remove(server)
                module = _load_admin(prefix)
                server = _TLSServer(module, port)
                servers.append(server)
                self.assertEqual(len(module.sessions), 2)
                status, _, _ = _raw_https(
                    port, "GET", "/api/admin/state",
                    headers={"Cookie": f"{module.SESSION_COOKIE}={tokens[0]}"})
                self.assertEqual(status, 401)
                for client, csrf in zip(clients[1:], csrfs[1:]):
                    status, _, body = client.request("GET", "/api/admin/state")
                    self.assertEqual(status, 200)
                    self.assertEqual(json.loads(body)["csrf"], csrf)

                status, _, _ = clients[1].request(
                    "POST", "/api/admin/logout-all", payload={},
                    headers={"X-SEP-CSRF": csrfs[1]})
                self.assertEqual(status, 200)
                status, _, body = clients[1].request("GET", "/api/admin/status")
                self.assertIs(json.loads(body)["authenticated"], False)
                status, _, body = clients[2].request("GET", "/api/admin/status")
                self.assertIs(json.loads(body)["authenticated"], False)
                server.stop()
                servers.remove(server)
                module = _load_admin(prefix)
                server = _TLSServer(module, port)
                servers.append(server)
                self.assertEqual(module.sessions, {})
                self.assertEqual(
                    json.loads(module.SESSIONS_FILE.read_text(encoding="utf-8"))["sessions"],
                    {})
                for token in tokens[1:]:
                    status, _, _ = _raw_https(
                        port, "GET", "/api/admin/state",
                        headers={"Cookie": f"{module.SESSION_COOKIE}={token}"})
                    self.assertEqual(status, 401)

                jar_account = http.cookiejar.CookieJar()
                client_account = _Client(port, jar_account)
                status, _, _ = client_account.login(password=password_initial)
                self.assertEqual(status, 200)
                status, _, body = client_account.request("GET", "/api/admin/state")
                csrf_account = json.loads(body)["csrf"]
                token_account = _cookie_summary(jar_account)[module.SESSION_COOKIE].value
                status, _, body = client_account.request(
                    "POST", "/api/admin/account",
                    payload={
                        "email": EMAIL,
                        "email_confirm": EMAIL,
                        "current_password": password_initial,
                        "new_password": password_changed,
                        "new_password_confirm": password_changed,
                    },
                    headers={"X-SEP-CSRF": csrf_account})
                self.assertEqual(status, 200, body)
                status, _, body = client_account.request("GET", "/api/admin/status")
                self.assertIs(json.loads(body)["authenticated"], False)
                server.stop()
                servers.remove(server)
                module = _load_admin(prefix)
                server = _TLSServer(module, port)
                servers.append(server)
                self.assertEqual(module.sessions, {})
                status, _, _ = _raw_https(
                    port, "GET", "/api/admin/state",
                    headers={"Cookie": f"{module.SESSION_COOKIE}={token_account}"})
                self.assertEqual(status, 401)
                other_client = _Client(port)
                status, _, _ = other_client.login(password=password_initial)
                self.assertEqual(status, 403)

                jar_new = http.cookiejar.CookieJar()
                client_new = _Client(port, jar_new)
                status, _, _ = client_new.login(password=password_changed)
                self.assertEqual(status, 200)
                jar_extra = http.cookiejar.CookieJar()
                client_extra = _Client(port, jar_extra)
                status, _, _ = client_extra.login(password=password_changed)
                self.assertEqual(status, 200)
                self.assertEqual(len(module.sessions), 2)
                tokens_before_reset = [
                    _cookie_summary(jar_new)[module.SESSION_COOKIE].value,
                    _cookie_summary(jar_extra)[module.SESSION_COOKIE].value,
                ]
                reset_token = secrets.token_urlsafe(32)
                module.RESET.write_text(json.dumps({
                    "hash": hashlib.sha256(reset_token.encode("utf-8")).hexdigest(),
                    "expires": int(time.time() + 1200),
                }), encoding="utf-8")
                status, headers, body = _raw_https(
                    port, "POST", "/api/admin/reset-password",
                    headers={"Origin": f"https://127.0.0.1:{port}"},
                    payload={"token": reset_token, "password": password_reset})
                self.assertEqual(status, 200, body)
                self.assertIs(json.loads(body)["ok"], True)
                status, _, body = client_new.request("GET", "/api/admin/status")
                self.assertIs(json.loads(body)["authenticated"], False)
                status, _, body = client_extra.request("GET", "/api/admin/status")
                self.assertIs(json.loads(body)["authenticated"], False)
                server.stop()
                servers.remove(server)
                module = _load_admin(prefix)
                server = _TLSServer(module, port)
                servers.append(server)
                self.assertEqual(module.sessions, {})
                for token in tokens_before_reset:
                    status, _, _ = _raw_https(
                        port, "GET", "/api/admin/state",
                        headers={"Cookie": f"{module.SESSION_COOKIE}={token}"})
                    self.assertEqual(status, 401)

                jar_final = http.cookiejar.CookieJar()
                client_final = _Client(port, jar_final)
                status, _, _ = client_final.login(password=password_changed)
                self.assertEqual(status, 403)
                status, _, _ = client_final.login(password=password_reset)
                self.assertEqual(status, 200)

                for _ in range(5):
                    status, _, _ = _Client(port).login(password="wrong-password")
                    self.assertEqual(status, 403)
                status, _, _ = _Client(port).login(password="wrong-password")
                self.assertEqual(status, 429)
            finally:
                for server in servers:
                    server.stop()

    def test_sessions_store_corrupt_or_symlink_fails_closed_and_sanitizer_redacts_port_cookies(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miura-v1054-corrupt-") as temp:
            prefix = Path(temp)
            port = _free_port()
            layout = _populate_prefix(prefix, port)
            sessions_path = layout["state"] / "sessions.json"
            sessions_path.write_text("not-json{{corrupto", encoding="utf-8")
            sessions_path.chmod(0o600)
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                module = _load_admin(prefix)
            self.assertEqual(module.sessions, {})
            self.assertIn("AVISO", stderr.getvalue())
            clean = json.loads(sessions_path.read_text(encoding="utf-8"))
            self.assertEqual(clean["version"], 1)
            self.assertRegex(clean["key"], r"^[0-9a-f]{64}$")
            self.assertEqual(clean["sessions"], {})
            self.assertEqual(stat.S_IMODE(sessions_path.stat().st_mode), 0o600)

            server = _TLSServer(module, port)
            jar = http.cookiejar.CookieJar()
            try:
                client = _Client(port, jar)
                status, _, _ = client.login()
                self.assertEqual(status, 200)
                status, _, body = client.request("GET", "/api/admin/status")
                self.assertIs(json.loads(body)["authenticated"], True)
                stored = json.loads(sessions_path.read_text(encoding="utf-8"))
                self.assertEqual(len(stored["sessions"]), 1)
            finally:
                server.stop()

        with tempfile.TemporaryDirectory(prefix="miura-v1054-symlink-") as temp:
            prefix = Path(temp)
            port = _free_port()
            layout = _populate_prefix(prefix, port)
            sessions_path = layout["state"] / "sessions.json"
            target = layout["state"] / "outside.json"
            target.write_text('{"version":1,"key":"' + "0" * 64 + '","sessions":{}}',
                              encoding="utf-8")
            original = target.read_bytes()
            sessions_path.symlink_to(target)
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                module = _load_admin(prefix)
            self.assertEqual(module.sessions, {})
            self.assertFalse(sessions_path.is_symlink())
            self.assertTrue(sessions_path.is_file())
            self.assertEqual(stat.S_IMODE(sessions_path.stat().st_mode), 0o600)
            self.assertEqual(target.read_bytes(), original)
            self.assertEqual(
                json.loads(sessions_path.read_text(encoding="utf-8"))["sessions"], {})

        sanitizer = _load_module(
            f"miura_run_unittest_{next(_MODULE_COUNTER)}",
            ROOT / "scripts/ci/run_unittest.py")
        redacted = sanitizer.redact(
            "Cookie: sep_adm_8767=supersecrettoken123; Path=/ sep_adm=otrotoken456")
        self.assertNotIn("supersecrettoken123", redacted)
        self.assertNotIn("otrotoken456", redacted)
        self.assertIn("[REDACTED]", redacted)
        fixture = sanitizer.redact("sep_adm_8767=test-session-cookie")
        self.assertNotIn("test-session-cookie", fixture)

        installer = (ROOT / "install-spanish-empire-panel.sh").read_text(encoding="utf-8")
        start = installer.index("ADMIN_UNIT_CONTENT='[Unit]")
        admin_unit = installer[start:installer.index("\n'\n", start)]
        self.assertIn("NoNewPrivileges=true", admin_unit)
        self.assertIn("RestrictSUIDSGID=true", admin_unit)
        self.assertIn("StateDirectory=spanish-empire-panel-admin", admin_unit)
        self.assertIn("StateDirectoryMode=0700", admin_unit)
        source = (ROOT / "admin-web.py").read_text(encoding="utf-8")
        self.assertNotIn("sudo_exact", source)
        self.assertNotIn("'/usr/bin/sudo'", source)


if __name__ == "__main__":
    unittest.main()
