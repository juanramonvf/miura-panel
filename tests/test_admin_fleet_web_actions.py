"""Security and behavior tests for authenticated fleet web actions (issue #35)."""
from __future__ import annotations

import contextlib
import fcntl
import importlib.util
import io
import itertools
import json
import os
import pathlib
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import MagicMock, patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
_MODULE_COUNTER = itertools.count(1)


def _load_module(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _populate_prefix(prefix: pathlib.Path) -> dict[str, pathlib.Path]:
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


@contextlib.contextmanager
def _load_admin_web_from(prefix: pathlib.Path, entrypoint: pathlib.Path):
    before_path = list(sys.path)
    try:
        with patch.dict(os.environ, {"MIURA_ROOT_PREFIX": str(prefix)}):
            module = _load_module(
                f"miura_admin_web_i35_{next(_MODULE_COUNTER)}",
                entrypoint,
            )
        yield module
    finally:
        sys.path[:] = before_path


class FleetTriggerHelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.helper_path = ROOT / "admin-fleet-trigger.py"
        cls.source = cls.helper_path.read_text(encoding="utf-8")

    def _load(self):
        module = _load_module(
            f"miura_fleet_trigger_{next(_MODULE_COUNTER)}", self.helper_path
        )
        return module

    def _invoke(self, module, payload: bytes, *, shutdown: bool = True,
                expected_rc: int = 0, expected_output: str = "OK\n",
                systemctl_returncode: int = 0, peer_uid: int | None = None,
                timeout: float | None = None, systemctl_side_effect=None):
        parent, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        output = io.StringIO()
        completed = subprocess.CompletedProcess(
            ["/usr/bin/systemctl"], systemctl_returncode, "", ""
        )
        run_kwargs = {}
        if systemctl_side_effect is not None:
            run_kwargs["side_effect"] = systemctl_side_effect
        else:
            run_kwargs["return_value"] = completed
        try:
            if payload:
                parent.sendall(payload)
            if shutdown:
                parent.shutdown(socket.SHUT_WR)
            with patch.object(module, "SOCKET_FD", child.fileno()), \
                    patch.object(module.os, "geteuid", return_value=0), \
                    patch.object(
                        module.pwd, "getpwnam",
                        return_value=types.SimpleNamespace(
                            pw_uid=os.getuid() if peer_uid is None else peer_uid)), \
                    patch.object(module.subprocess, "run", **run_kwargs) as run_mock:
                if timeout is not None:
                    with patch.object(module, "PEER_TIMEOUT", timeout):
                        with contextlib.redirect_stdout(output):
                            rc = module.main()
                else:
                    with contextlib.redirect_stdout(output):
                        rc = module.main()
            self.assertEqual(rc, expected_rc)
            self.assertEqual(output.getvalue(), expected_output)
            return run_mock
        finally:
            parent.close()
            child.close()

    def test_valid_opcodes_start_only_fixed_fleet_units(self):
        for opcode, unit in (
            (b"CHECK\n", "server-dashboard-admin-fleet-check.service"),
            (b"UPDATE\n", "server-dashboard-admin-fleet-update.service"),
        ):
            with self.subTest(opcode=opcode):
                module = self._load()
                run_mock = self._invoke(module, opcode)
                run_mock.assert_called_once()
                args, kwargs = run_mock.call_args
                self.assertEqual(
                    args[0],
                    ["/usr/bin/systemctl", "start", "--no-block", unit],
                )
                self.assertTrue(kwargs.get("check") is False)
                self.assertFalse(kwargs.get("shell"))
                self.assertLessEqual(kwargs.get("timeout"), 15)
                self.assertEqual(kwargs.get("timeout"), module.SYSTEMCTL_TIMEOUT)

    def test_wrong_peer_uid_is_rejected_for_both_opcodes(self):
        for opcode in (b"CHECK\n", b"UPDATE\n"):
            with self.subTest(opcode=opcode):
                module = self._load()
                with patch.object(module.subprocess, "run",
                                  side_effect=AssertionError("systemctl must not run")) as run_mock:
                    parent, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
                    try:
                        parent.sendall(opcode)
                        parent.shutdown(socket.SHUT_WR)
                        output = io.StringIO()
                        with patch.object(module, "SOCKET_FD", child.fileno()), \
                                patch.object(module.os, "geteuid", return_value=0), \
                                patch.object(
                                    module.pwd, "getpwnam",
                                    return_value=types.SimpleNamespace(
                                        pw_uid=os.getuid() + 1)), \
                                contextlib.redirect_stdout(output):
                            rc = module.main()
                        self.assertEqual(rc, 1)
                        self.assertEqual(output.getvalue(), "ERROR\n")
                        run_mock.assert_not_called()
                    finally:
                        parent.close()
                        child.close()

    def test_invalid_payloads_are_rejected_without_systemctl(self):
        invalid_payloads = (
            b"START\n",
            b"PRIMARY\n",
            b"SECONDARY\n",
            b"ROLE\n",
            b"UPDATE-LOCAL\n",
            b"check\n",
            b"CHECK",
            b"CHECK\nEXTRA",
            b"CHECK\n\n",
            b"UPDATE\nSTART\n",
            b"",
            b"A" * 64,
            b"CHECK; id\n",
            b"server-dashboard-admin-primary.service\n",
            b"UPDATE /evil\n",
        )
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                module = self._load()
                run_mock = self._invoke(
                    module, payload, expected_rc=1, expected_output="ERROR\n"
                )
                run_mock.assert_not_called()

    def test_peer_timeout_is_rejected_without_systemctl(self):
        module = self._load()
        parent, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            with patch.object(module, "SOCKET_FD", child.fileno()), \
                    patch.object(module.os, "geteuid", return_value=0), \
                    patch.object(
                        module.pwd, "getpwnam",
                        return_value=types.SimpleNamespace(pw_uid=os.getuid())), \
                    patch.object(module, "PEER_TIMEOUT", 0.2), \
                    patch.object(module.subprocess, "run",
                                 side_effect=AssertionError("systemctl must not run")) as run_mock:
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    rc = module.main()
            self.assertEqual(rc, 1)
            self.assertEqual(output.getvalue(), "ERROR\n")
            run_mock.assert_not_called()
        finally:
            parent.close()
            child.close()

    def test_systemctl_failure_and_timeout_return_error(self):
        for outcome in ("returncode", "timeout"):
            with self.subTest(outcome=outcome):
                module = self._load()
                if outcome == "returncode":
                    run_mock = self._invoke(
                        module, b"CHECK\n", expected_rc=1, expected_output="ERROR\n",
                        systemctl_returncode=1,
                    )
                else:
                    def raise_timeout(*args, **kwargs):
                        raise subprocess.TimeoutExpired(args[0], kwargs.get("timeout"))
                    run_mock = self._invoke(
                        module, b"CHECK\n", expected_rc=1, expected_output="ERROR\n",
                        systemctl_side_effect=raise_timeout,
                    )
                run_mock.assert_called_once()

    def test_non_root_invocation_returns_2_without_socket_or_systemctl(self):
        module = self._load()
        output = io.StringIO()
        with patch.object(module.os, "geteuid", return_value=1000), \
                patch.object(module.socket, "fromfd",
                             side_effect=AssertionError("socket must not open")), \
                patch.object(module.subprocess, "run",
                             side_effect=AssertionError("systemctl must not run")):
            with contextlib.redirect_stdout(output):
                rc = module.main()
        self.assertEqual(rc, 2)
        self.assertEqual(output.getvalue(), "")

    def test_helper_source_is_fixed_and_minimal(self):
        source = self.source
        self.assertIn("from __future__ import annotations", source)
        self.assertIn("SO_PEERCRED", source)
        self.assertIn('EXPECTED_USER = "sep-admin"', source)
        self.assertIn("SOCKET_FD = 0", source)
        self.assertIn("MAX_REQUEST = 16", source)
        self.assertIn("PEER_TIMEOUT = 5.0", source)
        self.assertIn("SYSTEMCTL_TIMEOUT = 12", source)
        for forbidden in ("sudo", "shell=True", "eval(", "exec("):
            self.assertNotIn(forbidden, source)
        module = self._load()
        self.assertEqual(module.SOCKET_FD, 0)
        self.assertEqual(module.MAX_REQUEST, 16)
        self.assertEqual(module.PEER_TIMEOUT, 5.0)
        self.assertEqual(module.SYSTEMCTL_TIMEOUT, 12)
        self.assertEqual(module.OPCODES, {
            b"CHECK\n": "server-dashboard-admin-fleet-check.service",
            b"UPDATE\n": "server-dashboard-admin-fleet-update.service",
        })
        self.assertEqual(len(module.OPCODES), 2)


class FleetTriggerClientTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="miura-i35-web-")
        self.addCleanup(self.temp.cleanup)
        prefix = pathlib.Path(self.temp.name)
        self.layout = _populate_prefix(prefix)
        self._loader = _load_admin_web_from(prefix, self.layout["web"] / "admin-web.py")
        self.module = self._loader.__enter__()
        self.addCleanup(self._loader.__exit__, None, None, None)
        self.token = "test-token"
        self.csrf = self.module.store_session(
            self.token, time.time() + 3600)["csrf"]
        self.addCleanup(self.module.clear_sessions)
        self.addCleanup(self.module.scans.clear)
        self.addCleanup(self.module.RESET_RATE.clear)
        self.addCleanup(self.module.last_job_launch.__setitem__, 0, 0.0)
        self.addCleanup(self.module.last_fleet_launch.__setitem__, 0, 0.0)
        self.state = pathlib.Path(tempfile.mkdtemp(prefix="miura-i35-state-"))
        self.addCleanup(shutil.rmtree, self.state, True)
        for attr, value in {
            "STATE": self.state,
            "LOCK": self.state / "job.lock",
            "JOB": self.state / "job.json",
            "HISTORY": self.state / "job-history.json",
            "TARGETS": self.state / "targets.json",
        }.items():
            setattr(self.module.fleet, attr, value)

    def _set_role(self, principal: bool) -> None:
        role = self.module.ROLE
        if principal:
            role.write_text('{"role":"principal"}', encoding="utf-8")
        else:
            role.unlink(missing_ok=True)

    def _headers(self, *, include_cookie=True, send_csrf=True, csrf_value=None,
                 origin=None, sec_fetch_site="same-origin", content_type="application/json"):
        base = f"https://127.0.0.1:{self.module.PORT}"
        headers = {
            "Host": f"127.0.0.1:{self.module.PORT}",
            "Origin": base if origin is None else origin,
            "Content-Type": content_type,
            "Sec-Fetch-Site": sec_fetch_site,
        }
        if include_cookie:
            headers["Cookie"] = f"{self.module.SESSION_COOKIE}={self.token}"
        if send_csrf:
            headers["X-SEP-CSRF"] = self.csrf if csrf_value is None else csrf_value
        return headers

    def _post_raw(self, action, raw: bytes, **header_kwargs):
        headers = self._headers(**header_kwargs)
        headers["Content-Length"] = str(len(raw))
        handler = self.module.Handler.__new__(self.module.Handler)
        handler.path = "/api/admin/" + action
        handler.headers = headers
        handler.rfile = io.BytesIO(raw)
        handler.wfile = io.BytesIO()
        handler.client_address = ("127.0.0.1", 50000)
        captured = []
        handler.send_json = lambda code, obj: captured.append((code, obj))
        handler.do_POST()
        return captured

    def _post(self, action, payload=None, **header_kwargs):
        raw = json.dumps(payload if payload is not None else {}).encode("utf-8")
        return self._post_raw(action, raw, **header_kwargs)

    def _get(self, path, *, include_cookie=True):
        handler = self.module.Handler.__new__(self.module.Handler)
        handler.path = path
        handler.headers = self._headers(
            include_cookie=include_cookie, send_csrf=False)
        handler.rfile = io.BytesIO()
        handler.wfile = io.BytesIO()
        handler.client_address = ("127.0.0.1", 50000)
        captured = []
        handler.send_json = lambda code, obj: captured.append((code, obj))
        handler.do_GET()
        return captured

    def test_trigger_fleet_action_socket_protocol_and_errors(self):
        for action, opcode in (
            ("check", b"CHECK\n"), ("update-all", b"UPDATE\n")
        ):
            with self.subTest(action=action):
                fake = MagicMock()
                fake.__enter__.return_value = fake
                fake.recv.return_value = b"OK\n"
                with patch.object(self.module.socket, "socket", return_value=fake) as ctor:
                    self.module.trigger_fleet_action(action)
                ctor.assert_called_once_with(socket.AF_UNIX, socket.SOCK_STREAM)
                fake.settimeout.assert_called_once_with(5)
                fake.connect.assert_called_once_with(
                    "/run/server-dashboard-admin-fleet-trigger/trigger.sock")
                fake.sendall.assert_called_once_with(opcode)
                fake.shutdown.assert_called_once_with(socket.SHUT_WR)
                fake.recv.assert_called_once_with(32)

        for response in (b"ERROR\n", b"", b"OK", b"OK\n\n"):
            with self.subTest(response=response):
                fake = MagicMock()
                fake.__enter__.return_value = fake
                fake.recv.return_value = response
                with patch.object(self.module.socket, "socket", return_value=fake):
                    with self.assertRaises(ValueError) as ctx:
                        self.module.trigger_fleet_action("check")
                self.assertIn("No se pudo iniciar", str(ctx.exception))
                self.assertNotIn("/run/", str(ctx.exception))

        for error in (OSError(2, "No such file or directory"), socket.timeout("timed out")):
            with self.subTest(error=type(error).__name__):
                fake = MagicMock()
                fake.__enter__.return_value = fake
                fake.connect.side_effect = error
                with patch.object(self.module.socket, "socket", return_value=fake):
                    with self.assertRaises(ValueError) as ctx:
                        self.module.trigger_fleet_action("check")
                self.assertEqual(
                    str(ctx.exception),
                    "No se pudo contactar con el servicio local de flota",
                )
                self.assertNotIn("No such file", str(ctx.exception))
                self.assertNotIn("/run/", str(ctx.exception))

    def test_trigger_fleet_action_rejects_unknown_actions_without_socket(self):
        for action in ("primary", "update-local", "START", "foo", "", None, "CHECK"):
            with self.subTest(action=action):
                with patch.object(self.module.socket, "socket",
                                  side_effect=AssertionError("socket must not open")) as ctor:
                    with self.assertRaises(ValueError) as ctx:
                        self.module.trigger_fleet_action(action)
                self.assertEqual(str(ctx.exception), "Acción de flota no permitida")
                ctor.assert_not_called()

    def test_http_check_and_update_all_start_fixed_actions_without_subprocess_or_unit_status(self):
        self._set_role(True)
        for action in ("check", "update-all"):
            with self.subTest(action=action):
                self.module.last_fleet_launch[0] = 0.0
                with patch.object(self.module, "trigger_fleet_action") as trigger, \
                        patch.object(self.module.fleet, "job_in_progress", return_value=False), \
                        patch.object(self.module, "status_of_unit",
                                     side_effect=AssertionError("status_of_unit must not run")), \
                        patch.object(self.module.subprocess, "run",
                                     side_effect=AssertionError("no subprocess allowed")):
                    captured = self._post(action, {})
                    self.assertEqual(len(captured), 1)
                    code, body = captured[0]
                    self.assertEqual(code, 200)
                    self.assertEqual(body, {"ok": True, "started": action})
                    trigger.assert_called_once_with(action)

    def test_injected_http_body_does_not_change_fixed_action(self):
        self._set_role(True)
        payload = {
            "unit": "server-dashboard-admin-primary.service",
            "command": "id",
            "host": "10.0.0.1",
            "action": "primary",
            "extra": "x" * 2000,
        }
        for action in ("check", "update-all"):
            with self.subTest(action=action):
                self.module.last_fleet_launch[0] = 0.0
                with patch.object(self.module, "trigger_fleet_action") as trigger, \
                        patch.object(self.module.fleet, "job_in_progress", return_value=False), \
                        patch.object(self.module.subprocess, "run",
                                     side_effect=AssertionError("no subprocess allowed")):
                    captured = self._post(action, payload)
                    self.assertEqual(captured[0][0], 200)
                    self.assertEqual(captured[0][1], {"ok": True, "started": action})
                    trigger.assert_called_once_with(action)

    def test_update_all_requires_principal_role_without_socket(self):
        self._set_role(False)
        with patch.object(self.module, "trigger_fleet_action",
                          side_effect=AssertionError("trigger must not run")), \
                patch.object(self.module.socket, "socket",
                             side_effect=AssertionError("socket must not open")), \
                patch.object(self.module.subprocess, "run",
                             side_effect=AssertionError("no subprocess allowed")), \
                patch.object(self.module.fleet, "job_in_progress",
                             side_effect=AssertionError("lock must not be checked")):
            captured = self._post("update-all", {})
        self.assertEqual(len(captured), 1)
        code, body = captured[0]
        self.assertEqual(code, 400)
        self.assertIs(body["ok"], False)
        self.assertIn("principal", body["error"])
        self.assertIn("sudo miura-panel-fleet primary", body["error"])

    def test_primary_remains_cli_only_without_socket_or_subprocess(self):
        with patch.object(self.module, "trigger_fleet_action",
                          side_effect=AssertionError("trigger must not run")), \
                patch.object(self.module.socket, "socket",
                             side_effect=AssertionError("socket must not open")), \
                patch.object(self.module.subprocess, "run",
                             side_effect=AssertionError("no subprocess allowed")), \
                patch.object(self.module, "status_of_unit",
                             side_effect=AssertionError("status_of_unit must not run")):
            for payload in ({"enable": True}, {"enable": False}):
                with self.subTest(payload=payload):
                    captured = self._post("primary", payload)
                    self.assertEqual(len(captured), 1)
                    code, body = captured[0]
                    self.assertEqual(code, 400)
                    self.assertIs(body["ok"], False)
                    self.assertIn("sudo miura-panel-fleet primary", body["error"])
                    self.assertIn("sudo miura-panel-fleet secondary", body["error"])

    def test_unknown_fleet_actions_are_rejected_without_socket(self):
        with patch.object(self.module, "trigger_fleet_action",
                          side_effect=AssertionError("trigger must not run")), \
                patch.object(self.module.socket, "socket",
                             side_effect=AssertionError("socket must not open")), \
                patch.object(self.module.fleet, "job_in_progress",
                             side_effect=AssertionError("lock must not be checked")):
            for action in ("fleet", "update-fleet", "primary-all"):
                with self.subTest(action=action):
                    captured = self._post(action, {})
                    self.assertEqual(len(captured), 1)
                    self.assertEqual(captured[0][0], 400)
                    self.assertEqual(captured[0][1]["error"], "Operación desconocida")

    def test_http_security_guards_apply_to_check_and_update_all(self):
        self._set_role(True)
        guarded_socket = AssertionError("socket must not open")
        guarded_trigger = AssertionError("trigger must not run")
        for action in ("check", "update-all"):
            with patch.object(self.module, "trigger_fleet_action",
                              side_effect=guarded_trigger), \
                    patch.object(self.module.socket, "socket",
                                 side_effect=guarded_socket), \
                    patch.object(self.module.fleet, "job_in_progress",
                                 side_effect=AssertionError("lock must not be checked")):
                with self.subTest(no_cookie=action):
                    captured = self._post(action, include_cookie=False)
                    self.assertEqual(captured[0][0], 401)
                with self.subTest(missing_csrf=action):
                    captured = self._post(action, send_csrf=False)
                    self.assertEqual(captured[0][0], 403)
                with self.subTest(wrong_csrf=action):
                    captured = self._post(action, csrf_value="wrong")
                    self.assertEqual(captured[0][0], 403)
                    self.assertIn("Token CSRF inválido", captured[0][1]["error"])
                with self.subTest(origin=action):
                    captured = self._post(action, origin="https://evil.invalid")
                    self.assertEqual(captured[0][0], 403)
                    self.assertEqual(captured[0][1]["error"], "Origen rechazado")
                with self.subTest(cross_site=action):
                    captured = self._post(action, sec_fetch_site="cross-site")
                    self.assertEqual(captured[0][0], 403)
                    self.assertEqual(captured[0][1]["error"], "Origen rechazado")
                with self.subTest(non_json=action):
                    captured = self._post_raw(
                        action, b"not-json", content_type="text/plain")
                    self.assertEqual(captured[0][0], 400)
                with self.subTest(malformed_json=action):
                    captured = self._post_raw(action, b"{broken")
                    self.assertEqual(captured[0][0], 400)
                with self.subTest(oversized=action):
                    raw = json.dumps({"padding": "x" * 5000}).encode("utf-8")
                    captured = self._post_raw(action, raw)
                    self.assertEqual(captured[0][0], 400)
                with self.subTest(demo_mode=action):
                    with patch.object(self.module, "dashboard_mode", return_value="demo"):
                        captured = self._post(action, {})
                    self.assertEqual(captured[0][0], 404)
                    self.assertIn("modo demo", captured[0][1]["error"])

    def test_job_in_progress_and_cooldown_limit_abuse(self):
        with patch.object(self.module.fleet, "job_in_progress", return_value=True), \
                patch.object(self.module, "trigger_fleet_action",
                             side_effect=AssertionError("trigger must not run")), \
                patch.object(self.module.socket, "socket",
                             side_effect=AssertionError("socket must not open")):
            self.module.last_fleet_launch[0] = 0.0
            captured = self._post("check", {})
        self.assertEqual(captured[0][0], 400)
        self.assertEqual(captured[0][1]["error"], "Ya hay una operación de flota en curso")

        clock = {"now": 100.0}
        with patch.object(self.module, "trigger_fleet_action") as trigger, \
                patch.object(self.module.fleet, "job_in_progress", return_value=False), \
                patch.object(self.module.time, "monotonic",
                             side_effect=lambda: clock["now"]):
            self.module.last_fleet_launch[0] = 0.0
            first = self._post("check", {})
            self.assertEqual(first[0][0], 200)
            self.assertEqual(trigger.call_count, 1)
            clock["now"] = 105.0
            second = self._post("check", {})
            self.assertEqual(second[0][0], 400)
            self.assertIn("espera unos segundos", second[0][1]["error"])
            self.assertEqual(trigger.call_count, 1)
            clock["now"] = 111.0
            third = self._post("check", {})
            self.assertEqual(third[0][0], 200)
            self.assertEqual(trigger.call_count, 2)

    def test_job_lock_real_flock_detection_and_private_permissions(self):
        fleet = self.module.fleet
        self.assertFalse(fleet.job_in_progress())
        self.assertEqual(stat.S_IMODE(fleet.LOCK.stat().st_mode), 0o600)
        fd = os.open(str(fleet.LOCK), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertTrue(fleet.job_in_progress())
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
        self.assertFalse(fleet.job_in_progress())

        fleet.LOCK.write_text("", encoding="utf-8")
        fleet.LOCK.chmod(0o644)
        with patch.object(fleet, "targets", return_value=[]), \
                patch.object(fleet, "latest_local",
                             return_value=("1.0.54", "1.0.54", False)):
            rc = fleet.run("check")
        self.assertEqual(rc, 0)
        self.assertEqual(stat.S_IMODE(fleet.LOCK.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(fleet.JOB.stat().st_mode), 0o600)

    def test_get_job_reconciles_interrupted_running_job_on_disk(self):
        job = {
            "run_id": "interrupted-1",
            "state": "running",
            "mode": "update",
            "phase": "updating",
            "started": int(time.time()) - 30,
            "message": "Actualizando servidor",
            "events": [{"at": 1, "name": "", "text": "Iniciada", "level": "info"}],
            "items": [
                {"name": "uno", "host": "10.0.0.1", "state": "updated"},
                {"name": "dos", "host": "10.0.0.2", "state": "pending"},
                {"name": "tres", "host": "10.0.0.3", "state": "updating"},
                {"name": "cuatro", "host": "10.0.0.4", "state": "verifying"},
                {"name": "cinco", "host": "10.0.0.5", "state": "error", "message": "falló"},
                {"name": "seis", "host": "10.0.0.6", "state": "queued"},
            ],
        }
        self.module.fleet.JOB.write_text(json.dumps(job), encoding="utf-8")
        self.module.fleet.JOB.chmod(0o644)
        with patch.object(self.module, "status_of_unit", return_value={}):
            captured = self._get("/api/admin/job")
        self.assertEqual(len(captured), 1)
        code, body = captured[0]
        self.assertEqual(code, 200)
        reconciled = body["job"]
        self.assertEqual(reconciled["state"], "error")
        self.assertEqual(reconciled["phase"], "finished")
        self.assertIsInstance(reconciled["finished"], int)
        self.assertEqual(reconciled["failed_phase"], "updating")
        self.assertIn("interrumpió", reconciled["message"])
        states = {item["name"]: item["state"] for item in reconciled["items"]}
        self.assertEqual(states, {
            "uno": "updated",
            "dos": "pending",
            "tres": "error",
            "cuatro": "error",
            "cinco": "error",
            "seis": "error",
        })
        on_disk = json.loads(self.module.fleet.JOB.read_text(encoding="utf-8"))
        self.assertEqual(on_disk["state"], "error")
        self.assertEqual(stat.S_IMODE(self.module.fleet.JOB.stat().st_mode), 0o600)
        history = json.loads(self.module.fleet.HISTORY.read_text(encoding="utf-8"))
        self.assertEqual(history[0]["run_id"], "interrupted-1")
        self.assertEqual(history[0]["state"], "error")
        self.assertEqual(stat.S_IMODE(self.module.fleet.HISTORY.stat().st_mode), 0o600)

        self.module.last_fleet_launch[0] = 0.0
        with patch.object(self.module, "trigger_fleet_action") as trigger, \
                patch.object(self.module.subprocess, "run",
                             side_effect=AssertionError("no subprocess allowed")):
            posted = self._post("check", {})
        self.assertEqual(posted[0][0], 200)
        self.assertEqual(posted[0][1], {"ok": True, "started": "check"})
        trigger.assert_called_once_with("check")

    def test_get_job_normalizes_non_object_json_without_attribute_error(self):
        self.module.fleet.JOB.write_text(json.dumps([1, 2]), encoding="utf-8")
        self.module.ROLE.write_text('{"role":"principal"}', encoding="utf-8")
        with patch.object(self.module, "trigger_fleet_action",
                          side_effect=AssertionError("trigger must not run")), \
                patch.object(self.module.socket, "socket",
                             side_effect=AssertionError("socket must not open")), \
                patch.object(self.module, "status_of_unit", return_value={}):
            captured = self._get("/api/admin/job")
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0][0], 200)
        self.assertEqual(captured[0][1]["job"], {"state": "idle"})
        self.module.fleet.JOB.write_text(json.dumps(42), encoding="utf-8")
        with patch.object(self.module, "trigger_fleet_action",
                          side_effect=AssertionError("trigger must not run")), \
                patch.object(self.module.socket, "socket",
                             side_effect=AssertionError("socket must not open")), \
                patch.object(self.module, "status_of_unit", return_value={}):
            captured = self._get("/api/admin/job")
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0][0], 200)
        self.assertEqual(captured[0][1]["job"], {"state": "idle"})

    def test_get_job_keeps_live_running_job_untouched_when_lock_held(self):
        fleet = self.module.fleet
        job = {
            "run_id": "live-job",
            "state": "running",
            "mode": "check",
            "phase": "checking",
            "started": int(time.time()),
            "message": "Comprobando",
            "events": [{"at": 1, "name": "", "text": "Iniciada", "level": "info"}],
            "items": [{"name": "uno", "host": "10.0.0.1", "state": "checking"}],
        }
        original = json.dumps(job).encode("utf-8")
        fleet.JOB.write_bytes(original)
        fd = os.open(str(fleet.LOCK), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with patch.object(self.module, "status_of_unit", return_value={}):
                captured = self._get("/api/admin/job")
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
        self.assertEqual(captured[0][0], 200)
        self.assertEqual(captured[0][1]["job"], job)
        self.assertEqual(fleet.JOB.read_bytes(), original)
        self.assertFalse(fleet.HISTORY.exists())

    def test_get_job_reconciles_local_pending_success_and_failure(self):
        self.module.fleet.JOB.write_text(json.dumps({
            "run_id": "local-success",
            "state": "local_pending",
            "mode": "update",
            "phase": "local",
            "started": int(time.time()) - 20,
            "message": "Esperando",
            "events": [],
            "items": [],
            "local": {"current": "1.0.53", "latest": "1.0.54",
                      "pending": True, "state": "updating"},
        }), encoding="utf-8")
        with patch.object(self.module, "status_of_unit",
                          return_value={"ActiveState": "inactive", "Result": "success"}):
            captured = self._get("/api/admin/job")
        job = captured[0][1]["job"]
        self.assertEqual(job["state"], "done")
        self.assertEqual(job["phase"], "finished")
        self.assertEqual(job["local"]["state"], "updated")
        self.assertEqual(job["local"]["current"], "1.0.54")
        self.assertIs(job["local"]["pending"], False)

        self.module.fleet.JOB.write_text(json.dumps({
            "run_id": "local-failure",
            "state": "local_pending",
            "mode": "update",
            "phase": "local",
            "started": int(time.time()) - 20,
            "message": "Esperando",
            "events": [],
            "items": [],
            "local": {"current": "1.0.53", "latest": "1.0.54",
                      "pending": True, "state": "updating"},
        }), encoding="utf-8")
        with patch.object(self.module, "status_of_unit",
                          return_value={"ActiveState": "failed", "Result": "exit-code"}):
            captured = self._get("/api/admin/job")
        job = captured[0][1]["job"]
        self.assertEqual(job["state"], "error")
        self.assertEqual(job["phase"], "finished")
        self.assertEqual(job["local"]["state"], "error")
        self.assertEqual(job["local"]["current"], "1.0.53")
        self.assertIn("exit-code", job["message"])


class InstallerFleetUnitsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.installer = (ROOT / "install-spanish-empire-panel.sh").read_text(encoding="utf-8")

    def _unit_content(self, variable: str) -> str:
        match = re.search(rf"{variable}='([^']*)'", self.installer, re.S)
        self.assertIsNotNone(match, variable)
        return match.group(1) + "\n"

    @staticmethod
    def _parse_unit(text: str) -> dict[str, list[tuple[str, str]]]:
        sections: dict[str, list[tuple[str, str]]] = {}
        current = ""
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.startswith("[") and stripped.endswith("]"):
                current = stripped[1:-1]
                sections.setdefault(current, [])
                continue
            key, separator, value = line.partition("=")
            if separator:
                sections.setdefault(current, []).append((key.strip(), value))
        return sections

    @staticmethod
    def _values(unit: dict[str, list[tuple[str, str]]], section: str, key: str) -> list[str]:
        return [value for name, value in unit.get(section, []) if name == key]

    def test_four_fleet_units_verify_with_systemd_analyze(self):
        analyzer = shutil.which("systemd-analyze")
        self.assertTrue(analyzer, "systemd-analyze is required for unit verification")
        units = {
            "server-dashboard-admin-fleet-check.service": "FLEET_CHECK_UNIT_CONTENT",
            "server-dashboard-admin-fleet-update.service": "FLEET_UPDATE_UNIT_CONTENT",
            "server-dashboard-admin-fleet-trigger.socket": "FLEET_TRIGGER_SOCKET_CONTENT",
            "server-dashboard-admin-fleet-trigger@.service": "FLEET_TRIGGER_SERVICE_CONTENT",
        }
        with tempfile.TemporaryDirectory(prefix="miura-i35-units-") as temp:
            paths = []
            for filename, variable in units.items():
                path = pathlib.Path(temp) / filename
                path.write_text(self._unit_content(variable), encoding="utf-8")
                paths.append(str(path))
            result = subprocess.run(
                [analyzer, "verify", *paths],
                capture_output=True, text=True, timeout=30, check=False,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("server-dashboard-admin-fleet", result.stderr)

    def test_batch_services_are_hardened_fixed_oneshots_with_finite_timeouts(self):
        cases = (
            ("FLEET_CHECK_UNIT_CONTENT", "check", "1800"),
            ("FLEET_UPDATE_UNIT_CONTENT", "update", "7200"),
        )
        for variable, mode, timeout in cases:
            with self.subTest(variable=variable):
                text = self._unit_content(variable)
                unit = self._parse_unit(text)
                self.assertNotIn("Install", unit)
                self.assertEqual(self._values(unit, "Unit", "After"), ["network-online.target"])
                self.assertEqual(self._values(unit, "Service", "Type"), ["oneshot"])
                self.assertEqual(self._values(unit, "Service", "User"), ["sep-admin"])
                self.assertEqual(self._values(unit, "Service", "Group"), ["sep-admin"])
                self.assertEqual(
                    self._values(unit, "Service", "SupplementaryGroups"),
                    ["server-dashboard-read server-dashboard-prefs"],
                )
                self.assertEqual(
                    self._values(unit, "Service", "WorkingDirectory"),
                    ["/var/www/server-dashboard"],
                )
                self.assertEqual(
                    self._values(unit, "Service", "ExecStart"),
                    [f"/usr/bin/python3 /var/www/server-dashboard/admin-fleet.py {mode}"],
                )
                self.assertNotIn("sudo", text)
                self.assertEqual(self._values(unit, "Service", "UMask"), ["0077"])
                self.assertEqual(self._values(unit, "Service", "NoNewPrivileges"), ["true"])
                self.assertEqual(self._values(unit, "Service", "RestrictSUIDSGID"), ["true"])
                self.assertEqual(self._values(unit, "Service", "PrivateTmp"), ["true"])
                self.assertEqual(self._values(unit, "Service", "ProtectSystem"), ["strict"])
                self.assertEqual(self._values(unit, "Service", "ProtectHome"), ["true"])
                self.assertEqual(
                    self._values(unit, "Service", "RestrictAddressFamilies"),
                    ["AF_UNIX AF_INET AF_INET6"],
                )
                self.assertEqual(
                    self._values(unit, "Service", "UnsetEnvironment"),
                    ["MIURA_ROOT_PREFIX"],
                )
                self.assertEqual(self._values(unit, "Service", "ProtectKernelTunables"), ["true"])
                self.assertEqual(self._values(unit, "Service", "ProtectKernelModules"), ["true"])
                self.assertEqual(self._values(unit, "Service", "ProtectControlGroups"), ["true"])
                self.assertEqual(
                    self._values(unit, "Service", "StateDirectory"),
                    ["spanish-empire-panel-admin"],
                )
                self.assertEqual(self._values(unit, "Service", "StateDirectoryMode"), ["0700"])
                self.assertEqual(self._values(unit, "Service", "TimeoutStartSec"), [timeout])
                self.assertGreater(int(timeout), 0)

    def test_trigger_socket_and_template_match_fixed_least_privilege_profile(self):
        socket_unit = self._parse_unit(self._unit_content("FLEET_TRIGGER_SOCKET_CONTENT"))
        self.assertEqual(self._values(socket_unit, "Socket", "ListenStream"),
                         ["/run/server-dashboard-admin-fleet-trigger/trigger.sock"])
        self.assertEqual(self._values(socket_unit, "Socket", "SocketUser"), ["root"])
        self.assertEqual(self._values(socket_unit, "Socket", "SocketGroup"), ["sep-admin"])
        self.assertEqual(self._values(socket_unit, "Socket", "SocketMode"), ["0660"])
        self.assertEqual(self._values(socket_unit, "Socket", "DirectoryMode"), ["0755"])
        self.assertEqual(self._values(socket_unit, "Socket", "Accept"), ["yes"])
        self.assertEqual(self._values(socket_unit, "Socket", "MaxConnections"), ["1"])
        self.assertEqual(self._values(socket_unit, "Socket", "RemoveOnStop"), ["true"])
        self.assertEqual(self._values(socket_unit, "Install", "WantedBy"), ["multi-user.target"])

        trigger_unit = self._parse_unit(
            self._unit_content("FLEET_TRIGGER_SERVICE_CONTENT"))
        self.assertNotIn("Install", trigger_unit)
        self.assertEqual(self._values(trigger_unit, "Service", "Type"), ["oneshot"])
        self.assertEqual(self._values(trigger_unit, "Service", "User"), ["root"])
        self.assertEqual(self._values(trigger_unit, "Service", "Group"), ["root"])
        self.assertEqual(self._values(trigger_unit, "Service", "WorkingDirectory"), ["/"])
        self.assertEqual(self._values(trigger_unit, "Service", "StandardInput"), ["socket"])
        self.assertEqual(self._values(trigger_unit, "Service", "StandardOutput"), ["socket"])
        self.assertEqual(self._values(trigger_unit, "Service", "UMask"), ["0077"])
        self.assertEqual(self._values(trigger_unit, "Service", "NoNewPrivileges"), ["true"])
        self.assertEqual(self._values(trigger_unit, "Service", "PrivateTmp"), ["true"])
        self.assertEqual(self._values(trigger_unit, "Service", "ProtectSystem"), ["strict"])
        self.assertEqual(self._values(trigger_unit, "Service", "ProtectHome"), ["true"])
        self.assertEqual(self._values(trigger_unit, "Service", "RestrictAddressFamilies"),
                         ["AF_UNIX"])
        self.assertEqual(self._values(trigger_unit, "Service", "RestrictSUIDSGID"), ["true"])
        self.assertEqual(self._values(trigger_unit, "Service", "CapabilityBoundingSet"), [""])
        self.assertEqual(self._values(trigger_unit, "Service", "AmbientCapabilities"), [""])
        self.assertEqual(
            self._values(trigger_unit, "Service", "ExecStart"),
            ["/usr/bin/python3 /usr/local/sbin/server-dashboard-admin-fleet-trigger"],
        )

    def test_admin_unit_and_sudoers_surface_are_not_weakened(self):
        admin_unit = self._parse_unit(self._unit_content("ADMIN_UNIT_CONTENT"))
        self.assertEqual(self._values(admin_unit, "Service", "NoNewPrivileges"), ["true"])
        self.assertEqual(self._values(admin_unit, "Service", "RestrictSUIDSGID"), ["true"])
        sudoers_paths = set(re.findall(
            r"etc/sudoers\.d/[A-Za-z0-9_.-]+", self.installer))
        self.assertEqual(sudoers_paths, {"etc/sudoers.d/server-dashboard-admin-update"})
        self.assertEqual(self.installer.count("NOPASSWD"), 1)
        self.assertIn("rm -- \"$LEGACY_SUDOERS\"", self.installer)

    def test_installer_wires_fleet_units_socket_alias_and_systemd_enable(self):
        for text in (
            "admin-fleet-trigger.py",
            "[admin-fleet-trigger.py]=server-dashboard-admin-fleet-trigger",
            "usr/local/sbin/server-dashboard-admin-fleet-trigger",
            "server-dashboard-admin-fleet-check.service",
            "server-dashboard-admin-fleet-update.service",
            "server-dashboard-admin-fleet-trigger.socket",
            "server-dashboard-admin-fleet-trigger@.service",
            "systemctl enable server-dashboard-admin-fleet-trigger.socket",
            "systemctl restart server-dashboard-admin-fleet-trigger.socket",
            "systemctl disable --now server-dashboard-admin-fleet-trigger.socket",
            'systemctl --root="$ROOT_PREFIX" enable server-dashboard-admin-fleet-trigger.socket',
            'systemctl --root="$ROOT_PREFIX" disable server-dashboard-admin-fleet-trigger.socket',
        ):
            with self.subTest(text=text):
                self.assertIn(text, self.installer)
        setup = (ROOT / "admin-setup.py").read_text(encoding="utf-8")
        self.assertIn(
            "FLEET_TRIGGER_SOCKET='server-dashboard-admin-fleet-trigger.socket'", setup)
        self.assertIn("'enable',FLEET_TRIGGER_SOCKET", setup)
        self.assertIn("'restart',FLEET_TRIGGER_SOCKET", setup)
        self.assertIn("'disable','--now',FLEET_TRIGGER_SOCKET", setup)


class FleetManagementListsTests(unittest.TestCase):
    def test_upgrade_state_and_uninstaller_manage_all_fleet_units(self):
        state = _load_module(f"miura_upgrade_state_i35_{next(_MODULE_COUNTER)}",
                             ROOT / "upgrade_state.py")
        uninstall = _load_module(f"miura_uninstall_i35_{next(_MODULE_COUNTER)}",
                                 ROOT / "miura-uninstall.py")
        units = (
            "server-dashboard-admin-fleet-check.service",
            "server-dashboard-admin-fleet-update.service",
            "server-dashboard-admin-fleet-trigger.socket",
            "server-dashboard-admin-fleet-trigger@.service",
        )
        for unit in units:
            with self.subTest(unit=unit):
                self.assertIn(unit, state.MANAGED_UNITS)
                self.assertIn(unit, state.OPTIONAL_UNITS)
                self.assertIn(f"etc/systemd/system/{unit}", state.BACKUP_PATHS)
                self.assertIn(unit, uninstall.UNITS)
        self.assertIn("usr/local/sbin/server-dashboard-admin-fleet-trigger",
                      state.BACKUP_PATHS)
        self.assertIn("server-dashboard-admin-fleet-trigger", uninstall.ALIASES)
        self.assertIn("/usr/local/sbin/server-dashboard-admin-fleet-trigger",
                      uninstall.OWNED_PATHS)

    def test_fleet_trigger_socket_is_restarted_in_live_restore(self):
        state = _load_module(f"miura_upgrade_state_restart_{next(_MODULE_COUNTER)}",
                             ROOT / "upgrade_state.py")
        payload = {"units": {
            unit: {"enabled": "static", "active": "inactive"}
            for unit in state.MANAGED_UNITS
        }}
        payload["units"]["server-dashboard-admin-fleet-trigger.socket"] = {
            "enabled": "enabled", "active": "active"}
        calls = []

        def fake_systemctl(root_prefix, *args):
            calls.append(args)
            return ("", 0)

        with tempfile.TemporaryDirectory(prefix="miura-i35-restore-") as temp, \
                patch.object(state, "_load_manifest", return_value=payload), \
                patch.object(state, "_systemctl", side_effect=fake_systemctl):
            state.restore_unit_states(pathlib.Path(temp), pathlib.Path(temp), root_prefix=False)
        self.assertIn(("enable", "server-dashboard-admin-fleet-trigger.socket"), calls)
        self.assertIn(("restart", "server-dashboard-admin-fleet-trigger.socket"), calls)

    def test_fleet_template_unit_is_not_passed_to_runtime_systemctl(self):
        state = _load_module(f"miura_upgrade_state_template_{next(_MODULE_COUNTER)}",
                             ROOT / "upgrade_state.py")
        payload = {"units": {
            unit: {"enabled": "static", "active": "inactive"}
            for unit in state.MANAGED_UNITS
        }}
        calls = []

        def fake_systemctl(root_prefix, *args):
            calls.append(args)
            return ("", 0)

        with tempfile.TemporaryDirectory(prefix="miura-i35-restore-tpl-") as temp, \
                patch.object(state, "_load_manifest", return_value=payload), \
                patch.object(state, "_systemctl", side_effect=fake_systemctl):
            state.restore_unit_states(pathlib.Path(temp), pathlib.Path(temp), root_prefix=False)
        self.assertNotIn("server-dashboard-admin-fleet-trigger@.service",
                         [arg for call in calls for arg in call])


class AdminHtmlFleetControlsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "admin.html").read_text(encoding="utf-8")

    def test_fleet_buttons_enabled_in_static_html_role_buttons_stay_disabled(self):
        self.assertIn('<button id="checkAll">Comprobar todos</button>', self.html)
        self.assertIn('<button id="updateAll" class="gold">Actualizar todos</button>', self.html)
        self.assertIn('<button id="updateLocal">Actualizar solo este panel</button>', self.html)
        self.assertNotIn('<button id="checkAll" disabled', self.html)
        self.assertNotIn('<button id="updateAll" class="gold" disabled', self.html)
        self.assertRegex(self.html, r'<button id="setPrincipal"[^>]* disabled')
        self.assertRegex(self.html, r'<button id="unsetPrincipal"[^>]* disabled')
        self.assertIn('id="principalWebDisabledNote"', self.html)

    def test_fleet_ui_explains_web_list_principal_role_and_fixed_socket(self):
        self.assertIn("lista web de equipos autorizados", self.html)
        self.assertIn("~/.config/spanish-empire-panel/fleet.json", self.html)
        self.assertIn("SO_PEERCRED", self.html)
        self.assertIn("sudo miura-panel-fleet primary", self.html)
        self.assertIn("sudo miura-panel-fleet secondary", self.html)
        self.assertIn("Designa primero este panel como principal desde consola: sudo miura-panel-fleet primary",
                      self.html)
        self.assertNotIn("Esta acción de flota por web está desactivada", self.html)
        self.assertNotIn("api('primary'", self.html)
        anchors = set(re.findall(r'https://miura\.srtgateway\.ovh/help/#([a-z]+)', self.html))
        self.assertTrue(anchors)
        self.assertLessEqual(
            anchors,
            {"actualizaciones", "docker", "https", "recuperacion", "servidores", "ssh"},
        )

    def test_fleet_ui_state_and_launch_logic(self):
        self.assertIn("isPrincipal=false", self.html)
        self.assertIn("isPrincipal=!!j.principal", self.html)
        self.assertIn("$('#checkAll').disabled=busy", self.html)
        self.assertIn("$('#updateAll').disabled=busy||!isPrincipal", self.html)
        self.assertIn("$('#updateLocal').disabled=busy", self.html)
        self.assertNotIn("$('#checkAll').disabled=true", self.html)
        self.assertNotIn("$('#updateAll').disabled=true", self.html)
        self.assertIn("$('#setPrincipal').disabled=true", self.html)
        self.assertIn("$('#unsetPrincipal').disabled=true", self.html)
        self.assertIn("await api(mode,{})", self.html)
        self.assertIn("awaitingRun=true", self.html)
        self.assertIn("lastRunId", self.html)
        self.assertIn("expectVersionChange=true", self.html)
        launch_block = self.html[self.html.index("async function launch(mode){"):
                                 self.html.index("$('#checkAll').onclick")]
        self.assertLess(launch_block.index("if(awaitingRun)return;"),
                        launch_block.index("expectVersionChange=true"))
        self.assertNotRegex(self.html, r"launch\(['\"]primary")


if __name__ == "__main__":
    unittest.main()
