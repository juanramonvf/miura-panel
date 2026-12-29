"""Regresiones v1.0.53: acciones web sin sudo y UI de flota deshabilitada."""

from __future__ import annotations

import importlib.util
import io
import itertools
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, call, patch

ROOT = Path(__file__).resolve().parents[1]
_MODULE_COUNTER = itertools.count(1)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _populate_prefix(prefix: Path) -> dict[str, Path]:
    """Reproduce la disposición real del instalador bajo un prefijo temporal.

    El instalador copia live.py, admin-web.py y admin-fleet.py a
    /var/www/server-dashboard, pero NO update.py; el actualizador solo existe
    como alias sin extensión en /usr/local/sbin (miura-panel-update y
    spanish-empire-panel-update) y como server-dashboard-admin.py en sbin.
    """
    web = prefix / "var/www/server-dashboard"
    state = prefix / "var/lib/spanish-empire-panel-admin"
    etc_admin = prefix / "etc/spanish-empire-panel"
    sbin = prefix / "usr/local/sbin"
    web.mkdir(parents=True, exist_ok=True)
    sbin.mkdir(parents=True, exist_ok=True)
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    etc_admin.mkdir(parents=True, exist_ok=True)
    for name in ("live.py", "admin-fleet.py", "admin-web.py", "version.json"):
        shutil.copy2(ROOT / name, web / name)
    shutil.copy2(ROOT / "update.py", sbin / "miura-panel-update")
    shutil.copy2(ROOT / "update.py", sbin / "spanish-empire-panel-update")
    shutil.copy2(ROOT / "admin-web.py", sbin / "server-dashboard-admin.py")
    (etc_admin / "admin.json").write_text(json.dumps({
        "username": "admin@example.test",
        "hash": "00" * 32,
        "salt": "00" * 16,
        "port": 18767,
        "domain": "127.0.0.1",
    }), encoding="utf-8")
    (prefix / "etc/server-dashboard.conf").write_text(
        "DASHBOARD_MODE=normal\n"
        "DASHBOARD_PORT=8766\n"
        "DASHBOARD_HTTP_BIND_IP=127.0.0.1\n"
        "DASHBOARD_ADMIN_BIND_IP=127.0.0.1\n"
        "DASHBOARD_ALLOWED_NETWORKS=127.0.0.0/8\n"
        "DASHBOARD_UPDATE_MANIFEST=https://example.invalid/stable.json\n",
        encoding="utf-8",
    )
    return {"prefix": prefix, "web": web, "sbin": sbin, "state": state}


@contextmanager
def _load_admin_web_from(prefix: Path, entrypoint: Path):
    before_path = list(sys.path)
    try:
        with patch.dict(os.environ, {"MIURA_ROOT_PREFIX": str(prefix)}):
            module = _load_module(
                f"miura_admin_web_v1053_{next(_MODULE_COUNTER)}",
                entrypoint,
            )
        yield module
    finally:
        sys.path[:] = before_path


@contextmanager
def _admin_web_prefix():
    """Carga admin-web.py aislado desde el árbol web con layout realista."""
    with tempfile.TemporaryDirectory(prefix="miura-admin-v1053-") as temp:
        prefix = Path(temp)
        layout = _populate_prefix(prefix)
        with _load_admin_web_from(prefix, layout["web"] / "admin-web.py") as module:
            yield module


def _headers_for(module, token, csrf, *, include_cookie=True, send_csrf=True,
                 csrf_value=None, origin=None):
    base = f"https://127.0.0.1:{module.PORT}"
    headers = {
        "Host": f"127.0.0.1:{module.PORT}",
        "Origin": base if origin is None else origin,
        "Content-Type": "application/json",
        "Sec-Fetch-Site": "same-origin",
    }
    if include_cookie:
        headers["Cookie"] = f"{module.SESSION_COOKIE}={token}"
    if send_csrf:
        headers["X-SEP-CSRF"] = csrf if csrf_value is None else csrf_value
    return headers


def _post_to(module, token, csrf, action, payload=None, **kwargs):
    raw = json.dumps(payload if payload is not None else {}).encode("utf-8")
    headers = _headers_for(module, token, csrf, **kwargs)
    headers["Content-Length"] = str(len(raw))
    handler = module.Handler.__new__(module.Handler)
    handler.path = "/api/admin/" + action
    handler.headers = headers
    handler.rfile = io.BytesIO(raw)
    handler.wfile = io.BytesIO()
    handler.client_address = ("127.0.0.1", 50000)
    captured = []
    handler.send_json = lambda code, obj: captured.append((code, obj))
    handler.do_POST()
    return captured


def _get_from(module, token, csrf, path, *, include_cookie=True):
    handler = module.Handler.__new__(module.Handler)
    handler.path = path
    handler.headers = _headers_for(
        module, token, csrf, include_cookie=include_cookie, send_csrf=False)
    handler.rfile = io.BytesIO()
    handler.wfile = io.BytesIO()
    handler.client_address = ("127.0.0.1", 50000)
    captured = []
    handler.send_json = lambda code, obj: captured.append((code, obj))
    handler.do_GET()
    return captured


def _add_session(module, token="test-token"):
    return module.store_session(token, time.time() + 3600)["csrf"]


class AdminWebActionsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._loader = _admin_web_prefix()
        self.module = self._loader.__enter__()
        self.addCleanup(self._loader.__exit__, None, None, None)
        self.token = "test-token"
        self.csrf = self.module.store_session(
            self.token, time.time() + 3600)["csrf"]
        self.addCleanup(self.module.clear_sessions)
        self.addCleanup(self.module.scans.clear)
        self.addCleanup(self.module.RESET_RATE.clear)
        self.addCleanup(self.module.last_job_launch.__setitem__, 0, 0.0)

    def _headers(
        self,
        *,
        include_cookie: bool = True,
        send_csrf: bool = True,
        csrf_value: str | None = None,
        origin: str | None = None,
    ) -> dict[str, str]:
        base = f"https://127.0.0.1:{self.module.PORT}"
        headers = {
            "Host": f"127.0.0.1:{self.module.PORT}",
            "Origin": base if origin is None else origin,
            "Content-Type": "application/json",
            "Sec-Fetch-Site": "same-origin",
        }
        if include_cookie:
            headers["Cookie"] = f"{self.module.SESSION_COOKIE}={self.token}"
        if send_csrf:
            headers["X-SEP-CSRF"] = self.csrf if csrf_value is None else csrf_value
        return headers

    def _post(
        self,
        action: str,
        payload: dict | None = None,
        *,
        include_cookie: bool = True,
        send_csrf: bool = True,
        csrf_value: str | None = None,
        origin: str | None = None,
    ) -> list[tuple[int, dict]]:
        raw = json.dumps(payload if payload is not None else {}).encode("utf-8")
        headers = self._headers(
            include_cookie=include_cookie,
            send_csrf=send_csrf,
            csrf_value=csrf_value,
            origin=origin,
        )
        headers["Content-Length"] = str(len(raw))
        handler = self.module.Handler.__new__(self.module.Handler)
        handler.path = "/api/admin/" + action
        handler.headers = headers
        handler.rfile = io.BytesIO(raw)
        handler.wfile = io.BytesIO()
        handler.client_address = ("127.0.0.1", 50000)
        captured: list[tuple[int, dict]] = []
        handler.send_json = lambda code, obj: captured.append((code, obj))
        handler.do_POST()
        return captured

    def _get(self, path: str, *, include_cookie: bool = True) -> list[tuple[int, dict]]:
        handler = self.module.Handler.__new__(self.module.Handler)
        handler.path = path
        handler.headers = self._headers(include_cookie=include_cookie, send_csrf=False)
        handler.rfile = io.BytesIO()
        handler.wfile = io.BytesIO()
        handler.client_address = ("127.0.0.1", 50000)
        captured: list[tuple[int, dict]] = []
        handler.send_json = lambda code, obj: captured.append((code, obj))
        handler.do_GET()
        return captured

    def test_role_stays_cli_blocked_and_fleet_actions_use_fixed_socket_without_sudo(self) -> None:
        self.assertFalse(hasattr(self.module, "sudo_exact"))
        with patch.object(self.module.subprocess, "run",
                          side_effect=AssertionError("no subprocess allowed")), \
                patch.object(self.module, "status_of_unit",
                             side_effect=AssertionError("status_of_unit must not run")), \
                patch.object(self.module, "trigger_local_update",
                             side_effect=AssertionError("trigger_local_update must not run")), \
                patch.object(self.module, "trigger_fleet_action") as fleet_trigger, \
                patch.object(self.module.fleet, "job_in_progress", return_value=False), \
                patch.object(self.module.socket, "socket",
                             side_effect=AssertionError("socket must not open")):
            for payload in ({"enable": True}, {"enable": False}):
                with self.subTest(action="primary", payload=payload):
                    captured = self._post("primary", payload)
                    self.assertEqual(len(captured), 1)
                    code, body = captured[0]
                    self.assertEqual(code, 400)
                    self.assertIs(body["ok"], False)
                    message = body["error"]
                    self.assertIn("sudo miura-panel-fleet primary", message)
                    self.assertIn("sudo miura-panel-fleet secondary", message)
            fleet_trigger.assert_not_called()
            self.module.ROLE.write_text('{"role":"principal"}', encoding="utf-8")
            for action, expected in (("check", "check"), ("update-all", "update-all")):
                with self.subTest(action=action):
                    self.module.last_fleet_launch[0] = 0.0
                    fleet_trigger.reset_mock()
                    captured = self._post(action, {})
                    self.assertEqual(len(captured), 1)
                    code, body = captured[0]
                    self.assertEqual(code, 200)
                    self.assertEqual(body, {"ok": True, "started": expected})
                    fleet_trigger.assert_called_once_with(expected)

    def test_protected_and_local_routes_require_authenticated_same_origin_csrf(self) -> None:
        guarded_local = AssertionError("trigger_local_update must not run")
        guarded_fleet = AssertionError("trigger_fleet_action must not run")
        guarded_check = AssertionError("run_update_check must not run")
        with patch.object(self.module, "trigger_local_update", side_effect=guarded_local), \
                patch.object(self.module, "trigger_fleet_action", side_effect=guarded_fleet), \
                patch.object(self.module, "run_update_check", side_effect=guarded_check), \
                patch.object(self.module, "status_of_unit",
                             side_effect=AssertionError("status_of_unit must not run")), \
                patch.object(self.module.subprocess, "run",
                             side_effect=AssertionError("no subprocess allowed")), \
                patch.object(self.module.socket, "socket",
                             side_effect=AssertionError("socket must not open")):
            for action in ("update-local", "update-check", "check", "update-all"):
                with self.subTest(no_cookie=action):
                    captured = self._post(action, include_cookie=False)
                    self.assertEqual(captured[0][0], 401)
            for action in ("update-local", "update-check", "check", "update-all"):
                with self.subTest(wrong_csrf=action):
                    captured = self._post(action, csrf_value="wrong")
                    self.assertEqual(captured[0][0], 403)
                    self.assertIn("Token CSRF inválido", captured[0][1]["error"])
            for action in ("update-check", "check", "update-all"):
                with self.subTest(origin=action):
                    captured = self._post(action, origin="https://evil.invalid")
                    self.assertEqual(captured[0][0], 403)
                    self.assertEqual(captured[0][1]["error"], "Origen rechazado")

    def test_update_check_runs_in_process_and_serves_fresh_status_for_guest_and_admin(self) -> None:
        base_at = int(time.time()) + 100
        (self.module.WEB / "panel-update.json").write_text(json.dumps({
            "current": "1.0.52",
            "latest": "1.0.53",
            "status": "ok",
            "update_available": False,
            "checked_at": base_at,
        }), encoding="utf-8")
        latest = "1.0.55"
        with patch.object(self.module.updater, "fetch_manifest",
                          return_value=(latest, "https://example.invalid/install.sh", "a" * 64)), \
                patch.object(self.module.subprocess, "run",
                             side_effect=AssertionError("no subprocess allowed")), \
                patch.object(self.module, "trigger_local_update",
                             side_effect=AssertionError("trigger must not run")):
            responses = self._post("update-check")
            self.assertEqual(len(responses), 1)
            code, body = responses[0]
            self.assertEqual(code, 200)
            self.assertIs(body["ok"], True)
            self.assertIs(body["checked"], True)
            self.assertEqual(body["status"], "ok")
            self.assertIs(body["update_available"], True)
            self.assertEqual(body["latest"], latest)
            first_at = body["checked_at"]
            self.assertGreater(first_at, base_at)
            self.assertTrue(self.module.PANEL_UPDATE_WEB.is_file())
            self.assertEqual(
                stat.S_IMODE(self.module.PANEL_UPDATE_WEB.stat().st_mode), 0o600)

            for include_cookie in (True, False):
                with self.subTest(guest=not include_cookie):
                    got = self._get("/panel-update.json", include_cookie=include_cookie)
                    self.assertEqual(len(got), 1)
                    status_code, status = got[0]
                    self.assertEqual(status_code, 200)
                    self.assertEqual(status["status"], "ok")
                    self.assertIs(status["update_available"], True)
                    self.assertEqual(status["latest"], latest)
                    self.assertEqual(status["checked_at"], first_at)

            guest_state = self._get("/api/admin/state", include_cookie=False)
            self.assertEqual(guest_state[0][0], 401)

            second = self._post("update-check")
            self.assertEqual(second[0][0], 200)
            self.assertEqual(second[0][1]["status"], "ok")
            self.assertGreater(second[0][1]["checked_at"], first_at)

    def test_update_check_reports_error_status_without_sudo_and_serves_error_in_status_file(self) -> None:
        with patch.object(self.module.updater, "fetch_manifest",
                          side_effect=ValueError("simulated feed failure")), \
                patch.object(self.module.subprocess, "run",
                             side_effect=AssertionError("no subprocess allowed")):
            responses = self._post("update-check")
            self.assertEqual(len(responses), 1)
            code, body = responses[0]
            self.assertEqual(code, 200)
            self.assertIs(body["ok"], True)
            self.assertEqual(body["status"], "error")
            self.assertIs(body["update_available"], False)
            got = self._get("/panel-update.json")
            self.assertEqual(got[0][0], 200)
            status_doc = got[0][1]
            self.assertEqual(status_doc["status"], "error")
            self.assertIn("simulated feed failure", status_doc["error"])
            self.assertEqual(status_doc["checked_at"], body["checked_at"])
            alive = self._get("/api/admin/status")
            self.assertEqual(alive[0][0], 200)
            self.assertIs(alive[0][1]["authenticated"], True)

    def test_update_local_uses_fixed_socket_without_sudo_and_checks_only_real_unit(self) -> None:
        self.module.last_job_launch[0] = 0.0
        with patch.object(self.module, "trigger_local_update") as trigger, \
                patch.object(self.module, "status_of_unit",
                             return_value={"ActiveState": "inactive"}) as status_mock, \
                patch.object(self.module.subprocess, "run") as run_mock:
            responses = self._post("update-local")
            self.assertEqual(len(responses), 1)
            code, body = responses[0]
            self.assertEqual(code, 200)
            self.assertEqual(body, {"ok": True, "started": "update-local"})
            self.assertEqual(trigger.call_count, 1)
            run_mock.assert_not_called()
            self.assertEqual(status_mock.call_args_list,
                             [call("server-dashboard-admin-local-update.service")])

    def test_admin_web_has_no_sudo_and_no_legacy_nonexistent_units(self) -> None:
        source = (ROOT / "admin-web.py").read_text(encoding="utf-8")
        self.assertNotIn("sudo_exact", source)
        self.assertNotIn("'/usr/bin/sudo'", source)
        for unit in (
            "server-dashboard-admin-fleet-check.service",
            "server-dashboard-admin-fleet-update.service",
            "server-dashboard-update-check.service",
            "server-dashboard-admin-primary.service",
            "server-dashboard-admin-secondary.service",
        ):
            self.assertNotIn(unit, source)


class AdminFleetSocketTests(unittest.TestCase):
    def _load_fleet(self):
        return _load_module(
            f"miura_admin_fleet_v1053_{next(_MODULE_COUNTER)}",
            ROOT / "admin-fleet.py",
        )

    def test_admin_fleet_trigger_socket_protocol_and_no_sudo_in_source(self) -> None:
        source = (ROOT / "admin-fleet.py").read_text(encoding="utf-8")
        self.assertNotIn("'sudo'", source)
        self.assertNotIn("systemctl", source)
        module = self._load_fleet()
        fake_sock = MagicMock()
        fake_sock.__enter__.return_value = fake_sock
        fake_sock.recv.return_value = b"OK\n"
        with patch.object(module.socket, "socket", return_value=fake_sock) as ctor:
            module.trigger_local_update()
        ctor.assert_called_once_with(socket.AF_UNIX, socket.SOCK_STREAM)
        fake_sock.connect.assert_called_once_with(
            "/run/server-dashboard-admin-update/trigger.sock")
        fake_sock.sendall.assert_called_once_with(b"START\n")
        fake_sock.recv.assert_called_once_with(32)

        bad_sock = MagicMock()
        bad_sock.__enter__.return_value = bad_sock
        bad_sock.recv.return_value = b"ERR\n"
        with patch.object(module.socket, "socket", return_value=bad_sock):
            with self.assertRaises(ValueError):
                module.trigger_local_update()

    def test_admin_fleet_local_pending_uses_socket_without_subprocess(self) -> None:
        module = self._load_fleet()
        original_read_text = Path.read_text

        def read_text(self: Path, *args, **kwargs):
            if self == Path("/var/www/server-dashboard/fleet-role.json"):
                return '{"role":"principal"}'
            return original_read_text(self, *args, **kwargs)

        with tempfile.TemporaryDirectory(prefix="miura-fleet-socket-") as temp:
            base = Path(temp)
            with patch.object(module, "STATE", base), \
                    patch.object(module, "LOCK", base / "job.lock"), \
                    patch.object(module, "JOB", base / "job.json"), \
                    patch.object(module, "HISTORY", base / "job-history.json"), \
                    patch.object(module, "TARGETS", base / "targets.json"), \
                    patch.object(module, "targets", return_value=[]), \
                    patch.object(module, "latest_local",
                                 return_value=("1.0.53", "1.0.54", True)), \
                    patch.object(Path, "read_text", new=read_text), \
                    patch.object(module, "trigger_local_update") as trigger, \
                    patch.object(module.subprocess, "run",
                                 side_effect=AssertionError("no subprocess in local trigger")):
                rc = module.run("update")
                self.assertEqual(rc, 0)
                self.assertEqual(trigger.call_count, 1)
                doc = json.loads((base / "job.json").read_text(encoding="utf-8"))
                self.assertEqual(doc["state"], "local_pending")
        with tempfile.TemporaryDirectory(prefix="miura-fleet-socket-") as temp:
            base = Path(temp)
            with patch.object(module, "STATE", base), \
                    patch.object(module, "LOCK", base / "job.lock"), \
                    patch.object(module, "JOB", base / "job.json"), \
                    patch.object(module, "HISTORY", base / "job-history.json"), \
                    patch.object(module, "TARGETS", base / "targets.json"), \
                    patch.object(module, "targets", return_value=[]), \
                    patch.object(module, "latest_local",
                                 return_value=("1.0.53", "1.0.54", True)), \
                    patch.object(Path, "read_text", new=read_text), \
                    patch.object(module, "trigger_local_update",
                                 side_effect=ValueError("socket down")), \
                    patch.object(module.subprocess, "run",
                                 side_effect=AssertionError("no subprocess in local trigger")):
                rc = module.run("update")
                self.assertEqual(rc, 1)
                doc = json.loads((base / "job.json").read_text(encoding="utf-8"))
                self.assertEqual(doc["state"], "error")
                self.assertIn("socket down", doc["message"])


class AdminUiV1053Tests(unittest.TestCase):
    def test_admin_html_keeps_role_cli_only_and_rehabilitates_fleet_controls_by_state(self) -> None:
        html = (ROOT / "admin.html").read_text(encoding="utf-8")
        self.assertNotIn('<button id="checkAll" disabled', html)
        self.assertNotIn('<button id="updateAll" class="gold" disabled', html)
        self.assertIn('<button id="setPrincipal" class="gold" disabled', html)
        self.assertIn('<button id="unsetPrincipal" disabled', html)
        self.assertIn("$('#setPrincipal').disabled=true", html)
        self.assertNotIn("$('#checkAll').disabled=true", html)
        self.assertNotIn("$('#updateAll').disabled=true", html)
        self.assertIn("$('#checkAll').disabled=busy", html)
        self.assertIn("$('#updateAll').disabled=busy||!isPrincipal", html)
        self.assertIn("miura-panel-fleet check", html)
        self.assertIn("miura-panel-fleet update", html)
        self.assertIn("sudo miura-panel-fleet primary", html)
        self.assertNotIn("api('primary'", html)
        self.assertIn("https://miura.srtgateway.ovh/help/#actualizaciones", html)
        anchors = set(re.findall(r'https://miura\.srtgateway\.ovh/help/#([a-z]+)', html))
        self.assertTrue(anchors)
        self.assertLessEqual(
            anchors,
            {"actualizaciones", "docker", "https", "recuperacion", "servidores", "ssh"},
        )

    def test_index_html_shows_update_check_error_instead_of_up_to_date(self) -> None:
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        checker = html[
            html.index("async function checkPanelUpdateNow(){"):
            html.index("async function checkPanelVersion(){")
        ]
        self.assertIn("/api/admin/update-check", checker)
        self.assertIn("X-SEP-CSRF", checker)
        self.assertIn("now.status==='error'", checker)
        self.assertLess(
            checker.index("now.status==='error'"),
            checker.index("Miura Panel está al día."),
        )


class AdminWebUpdaterLoadingTests(unittest.TestCase):
    """Regresiones del layout real: update.py no existe en el árbol web."""

    def test_updater_loads_from_usr_local_sbin_aliases_when_missing_from_web(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miura-admin-v1053-") as temp:
            prefix = Path(temp)
            layout = _populate_prefix(prefix)
            web, sbin = layout["web"], layout["sbin"]
            self.assertFalse((web / "update.py").exists())
            alias = sbin / "miura-panel-update"
            self.assertTrue(alias.is_file())
            self.assertIn("def check():", alias.read_text(encoding="utf-8"))
            with _load_admin_web_from(prefix, web / "admin-web.py") as module:
                self.assertTrue(Path(module.__file__).resolve().is_relative_to(prefix))
                updater_file = Path(module.updater.__file__).resolve()
                self.assertTrue(updater_file.is_relative_to(sbin))
                self.assertIn(updater_file.name, ("miura-panel-update", "spanish-empire-panel-update"))
                self.assertFalse(updater_file.is_relative_to(ROOT))
                self.assertEqual(module.updater.CONFIG, module.CONFIG)
                self.assertEqual(module.updater.WEB, module.WEB)
                self.assertEqual(module.WEB, web)

    def test_updater_loads_when_launching_from_sbin_entrypoint_like_bootstrap_tests(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miura-admin-v1053-") as temp:
            prefix = Path(temp)
            layout = _populate_prefix(prefix)
            web, sbin = layout["web"], layout["sbin"]
            base_at = int(time.time()) + 100
            (web / "panel-update.json").write_text(json.dumps({
                "current": "1.0.52",
                "latest": "1.0.53",
                "status": "ok",
                "update_available": False,
                "checked_at": base_at,
            }), encoding="utf-8")
            with _load_admin_web_from(prefix, sbin / "server-dashboard-admin.py") as module:
                self.assertEqual(module.WEB, web)
                self.assertEqual(module.updater.WEB, web)
                self.assertTrue(Path(module.updater.__file__).resolve().is_relative_to(sbin))
                csrf = _add_session(module)
                with patch.object(
                        module.updater, "fetch_manifest",
                        return_value=("1.0.54", "https://example.invalid/install.sh", "b" * 64)), \
                        patch.object(module.subprocess, "run",
                                     side_effect=AssertionError("no subprocess allowed")):
                    responses = _post_to(module, "test-token", csrf, "update-check")
                    self.assertEqual(len(responses), 1)
                    code, body = responses[0]
                    self.assertEqual(code, 200)
                    self.assertIs(body["ok"], True)
                    self.assertEqual(body["status"], "ok")
                    self.assertEqual(body["latest"], "1.0.54")
                    got = _get_from(module, "test-token", csrf, "/panel-update.json")
                    self.assertEqual(got[0][0], 200)
                    self.assertEqual(got[0][1]["latest"], "1.0.54")
                    self.assertGreater(got[0][1]["checked_at"], base_at)

    def test_fresh_python_process_imports_staged_service_and_runs_update_check(self) -> None:
        script = (
            "import importlib.util, json, sys\n"
            "from importlib.machinery import SourceFileLoader\n"
            "from pathlib import Path\n"
            "path = sys.argv[1]\n"
            "loader = SourceFileLoader('sep_admin_subprocess_test', path)\n"
            "spec = importlib.util.spec_from_loader('sep_admin_subprocess_test', loader)\n"
            "module = importlib.util.module_from_spec(spec)\n"
            "loader.exec_module(module)\n"
            "updater_file = Path(module.updater.__file__).resolve()\n"
            "assert updater_file.is_relative_to(Path(module.ROOT_PREFIX)), str(updater_file)\n"
            "module.updater.fetch_manifest = lambda: ("
            "'1.0.54', 'https://example.invalid/install.sh', 'c' * 64)\n"
            "st = module.run_update_check()\n"
            "print(json.dumps({'status': st.get('status'), 'latest': st.get('latest'),"
            " 'web_update_py_exists': (module.WEB / 'update.py').is_file()}))\n"
        )
        with tempfile.TemporaryDirectory(prefix="miura-admin-v1053-") as temp:
            prefix = Path(temp)
            layout = _populate_prefix(prefix)
            entrypoint = layout["sbin"] / "server-dashboard-admin.py"
            result = subprocess.run(
                [sys.executable, "-B", "-c", script, str(entrypoint)],
                env={
                    "PATH": os.environ.get("PATH", ""),
                    "MIURA_ROOT_PREFIX": str(prefix),
                },
                capture_output=True, text=True, timeout=20, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            doc = json.loads(result.stdout.strip().splitlines()[-1])
            self.assertEqual(doc["status"], "ok")
            self.assertEqual(doc["latest"], "1.0.54")
            self.assertIs(doc["web_update_py_exists"], False)

    def test_fallback_to_second_alias_and_repo_or_file_next_to_script(self) -> None:
        # Caso A1: enlace simbólico relativo legacy miura-panel-update -> spanish-empire-panel-update.
        with tempfile.TemporaryDirectory(prefix="miura-admin-v1053-") as temp:
            prefix = Path(temp)
            layout = _populate_prefix(prefix)
            web, sbin = layout["web"], layout["sbin"]
            alias = sbin / "miura-panel-update"
            alias.unlink()
            alias.symlink_to("spanish-empire-panel-update")
            with _load_admin_web_from(prefix, web / "admin-web.py") as module:
                updater_file = Path(module.updater.__file__).resolve()
                self.assertEqual(updater_file, (sbin / "spanish-empire-panel-update").resolve())
                self.assertTrue(updater_file.is_relative_to(prefix))
                with patch.object(
                        module.updater, "fetch_manifest",
                        return_value=("1.0.54", "https://example.invalid/install.sh", "d" * 64)):
                    status = module.run_update_check()
                self.assertEqual(status["status"], "ok")
                self.assertEqual(status["latest"], "1.0.54")

        # Caso A2: solo existe el alias spanish-empire-panel-update regular.
        with tempfile.TemporaryDirectory(prefix="miura-admin-v1053-") as temp:
            prefix = Path(temp)
            layout = _populate_prefix(prefix)
            web, sbin = layout["web"], layout["sbin"]
            (sbin / "miura-panel-update").unlink()
            with _load_admin_web_from(prefix, web / "admin-web.py") as module:
                updater_file = Path(module.updater.__file__).resolve()
                self.assertEqual(updater_file, (sbin / "spanish-empire-panel-update").resolve())
                with patch.object(
                        module.updater, "fetch_manifest",
                        return_value=("1.0.54", "https://example.invalid/install.sh", "e" * 64)):
                    status = module.run_update_check()
                self.assertEqual(status["status"], "ok")

        # Caso B: update.py junto a admin-web.py fuera del árbol web (ejecución desde repo).
        with tempfile.TemporaryDirectory(prefix="miura-admin-v1053-") as temp:
            prefix = Path(temp)
            layout = _populate_prefix(prefix)
            script_dir = prefix / "opt/custom-app"
            script_dir.mkdir(parents=True)
            shutil.copy2(ROOT / "admin-web.py", script_dir / "admin-web.py")
            shutil.copy2(ROOT / "update.py", script_dir / "update.py")
            with _load_admin_web_from(prefix, script_dir / "admin-web.py") as module:
                updater_file = Path(module.updater.__file__).resolve()
                self.assertEqual(updater_file, (script_dir / "update.py").resolve())
                self.assertFalse(updater_file.is_relative_to(layout["sbin"]))

    def test_prefix_confinement_and_clear_error_when_updater_missing(self) -> None:
        # Confinamiento: symlinks en sbin apuntando fuera del prefijo no se cargan.
        with tempfile.TemporaryDirectory(prefix="miura-admin-v1053-") as temp:
            prefix = Path(temp)
            layout = _populate_prefix(prefix)
            web, sbin = layout["web"], layout["sbin"]
            for name in ("miura-panel-update", "spanish-empire-panel-update"):
                target = sbin / name
                target.unlink()
                target.symlink_to(ROOT / "update.py")
            before_path = list(sys.path)
            with self.assertRaises(RuntimeError) as ctx:
                with _load_admin_web_from(prefix, web / "admin-web.py"):
                    self.fail("no debe cargar un actualizador fuera del prefijo")
            self.assertEqual(sys.path, before_path)
            message = str(ctx.exception)
            self.assertIn("actualizador", message)
            self.assertIn("fuera del prefijo", message)
            self.assertNotIn("AttributeError", message)

        # Ausencia total: sin update.py en web, junto al script ni alias válidos.
        with tempfile.TemporaryDirectory(prefix="miura-admin-v1053-") as temp:
            prefix = Path(temp)
            layout = _populate_prefix(prefix)
            web, sbin = layout["web"], layout["sbin"]
            for name in ("miura-panel-update", "spanish-empire-panel-update"):
                (sbin / name).unlink()
            before_path = list(sys.path)
            with self.assertRaises(RuntimeError) as ctx:
                with _load_admin_web_from(prefix, web / "admin-web.py"):
                    self.fail("no debe cargar sin actualizador disponible")
            self.assertEqual(sys.path, before_path)
            message = str(ctx.exception)
            self.assertIn("actualizador", message)
            self.assertIn("/usr/local/sbin", message)
            self.assertNotIn("AttributeError", message)

    def test_installer_stages_web_tree_without_update_py_and_installs_sbin_aliases(self) -> None:
        installer = (ROOT / "install-spanish-empire-panel.sh").read_text(encoding="utf-8")
        self.assertIn(
            "FILES=(index.html admin.html admin-login.html admin-reset.html sep-logo.png version.json)",
            installer,
        )
        self.assertIn("for file in live.py collect.py admin-web.py admin-fleet.py; do", installer)
        self.assertIn("[update.py]=miura-panel-update", installer)
        self.assertIn('"$SCRIPT_DIR/update.py" "$BIN/spanish-empire-panel-update"', installer)


if __name__ == "__main__":
    unittest.main()
