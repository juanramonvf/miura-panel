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


@contextmanager
def _admin_web_prefix():
    """Carga admin-web.py aislado con MIURA_ROOT_PREFIX temporal."""
    with tempfile.TemporaryDirectory(prefix="miura-admin-v1053-") as temp:
        prefix = Path(temp)
        web = prefix / "var/www/server-dashboard"
        state = prefix / "var/lib/spanish-empire-panel-admin"
        etc_admin = prefix / "etc/spanish-empire-panel"
        web.mkdir(parents=True, exist_ok=True)
        state.mkdir(mode=0o700, parents=True, exist_ok=True)
        etc_admin.mkdir(parents=True, exist_ok=True)
        for name in ("live.py", "admin-fleet.py", "update.py", "version.json"):
            shutil.copy2(ROOT / name, web / name)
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
        before_path = list(sys.path)
        try:
            with patch.dict(os.environ, {"MIURA_ROOT_PREFIX": str(prefix)}):
                module = _load_module(
                    f"miura_admin_web_v1053_{next(_MODULE_COUNTER)}",
                    ROOT / "admin-web.py",
                )
            yield module
        finally:
            sys.path[:] = before_path


class AdminWebActionsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._loader = _admin_web_prefix()
        self.module = self._loader.__enter__()
        self.addCleanup(self._loader.__exit__, None, None, None)
        self.token = "test-token"
        self.csrf = "test-csrf"
        with self.module.lock:
            self.module.sessions[self.token] = {
                "csrf": self.csrf,
                "until": time.time() + 3600,
            }
        self.addCleanup(self.module.sessions.clear)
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
            headers["Cookie"] = f"sep_adm={self.token}"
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

    def test_blocked_web_batches_and_role_reject_explicitly_without_sudo_systemctl_or_unit_status(self) -> None:
        self.assertFalse(hasattr(self.module, "sudo_exact"))
        cases = (
            ("check", {}, "miura-panel-fleet check", True),
            ("update-all", {}, "miura-panel-fleet update", True),
            ("primary", {"enable": True}, "sudo miura-panel-fleet primary", False),
            ("primary", {"enable": False}, "sudo miura-panel-fleet secondary", False),
        )
        with patch.object(self.module.subprocess, "run",
                          side_effect=AssertionError("no subprocess allowed")), \
                patch.object(self.module, "status_of_unit",
                             side_effect=AssertionError("status_of_unit must not run")), \
                patch.object(self.module, "trigger_local_update",
                             side_effect=AssertionError("trigger must not run")), \
                patch.object(self.module.socket, "socket",
                             side_effect=AssertionError("socket must not open")):
            for action, payload, expected, is_fleet in cases:
                with self.subTest(action=action, payload=payload):
                    captured = self._post(action, payload)
                    self.assertEqual(len(captured), 1)
                    code, body = captured[0]
                    self.assertEqual(code, 400)
                    self.assertIs(body["ok"], False)
                    message = body["error"]
                    self.assertIn(expected, message)
                    if is_fleet:
                        self.assertNotIn("sudo", message)
                    else:
                        self.assertIn("sudo miura-panel-fleet primary", message)
                        self.assertIn("sudo miura-panel-fleet secondary", message)

    def test_blocked_and_local_routes_require_authenticated_same_origin_csrf(self) -> None:
        guarded_local = AssertionError("trigger_local_update must not run")
        guarded_check = AssertionError("run_update_check must not run")
        with patch.object(self.module, "trigger_local_update", side_effect=guarded_local), \
                patch.object(self.module, "run_update_check", side_effect=guarded_check), \
                patch.object(self.module, "status_of_unit",
                             side_effect=AssertionError("status_of_unit must not run")), \
                patch.object(self.module.subprocess, "run",
                             side_effect=AssertionError("no subprocess allowed")), \
                patch.object(self.module.socket, "socket",
                             side_effect=AssertionError("socket must not open")):
            for action in ("update-local", "update-check"):
                with self.subTest(no_cookie=action):
                    captured = self._post(action, include_cookie=False)
                    self.assertEqual(captured[0][0], 401)
            for action in ("update-local", "update-check", "check"):
                with self.subTest(wrong_csrf=action):
                    captured = self._post(action, csrf_value="wrong")
                    self.assertEqual(captured[0][0], 403)
                    self.assertIn("Token CSRF inválido", captured[0][1]["error"])
            captured = self._post("update-check", origin="https://evil.invalid")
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
        latest = "1.0.54"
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
    def test_admin_html_disables_fleet_and_role_web_controls(self) -> None:
        html = (ROOT / "admin.html").read_text(encoding="utf-8")
        self.assertIn('<button id="checkAll" disabled', html)
        self.assertIn('<button id="updateAll" class="gold" disabled', html)
        self.assertIn("$('#checkAll').disabled=true", html)
        self.assertIn("$('#updateAll').disabled=true", html)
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


if __name__ == "__main__":
    unittest.main()
