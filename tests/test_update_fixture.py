import importlib.util
import os
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("miura_update", ROOT / "update.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

class UpdateFixtureTests(unittest.TestCase):
    def test_fixture_mode_allows_only_exact_loopback_routes(self):
        with patch.dict(os.environ, {"MIURA_TEST_UPDATE_CA": "/var/lib/server-dashboard/test-update-fixture/ca.pem"}), \
             patch.object(MODULE, "cfg_get", return_value="/var/lib/server-dashboard/test-update-fixture"):
            for path in ("stable.json", "installer.sh", "installer-redirect", "installer-slow"):
                MODULE.validated_https(f"https://127.0.0.1:8767/__miura_test_update__/{path}")
            for url in (
                "https://example.invalid/installer.sh",
                "https://127.0.0.1:443/__miura_test_update__/stable.json",
                "https://127.0.0.1:8767/other",
                "https://127.0.0.1:8767/__miura_test_update__/stable.json?x=1",
            ):
                with self.assertRaises(ValueError): MODULE.validated_https(url)

    def test_redirects_cannot_leave_the_local_fixture_origin(self):
        with patch.dict(os.environ, {"MIURA_TEST_UPDATE_CA": "/var/lib/server-dashboard/test-update-fixture/ca.pem"}), \
             patch.object(MODULE, "cfg_get", return_value="/var/lib/server-dashboard/test-update-fixture"):
            handler = MODULE.HttpsOnlyRedirect()
            handler.redirect_request(MODULE.urllib.request.Request("https://127.0.0.1:8767/__miura_test_update__/installer-redirect"), None, 302, "Found", {},
                "https://127.0.0.1:8767/__miura_test_update__/installer.sh")
            for target in (
                "http://127.0.0.1:8767/__miura_test_update__/installer.sh",
                "https://example.invalid/__miura_test_update__/installer.sh",
                "https://127.0.0.1:8767/other",
            ):
                with self.assertRaises(ValueError):
                    handler.redirect_request(None, None, 302, "Found", {}, target)

    def test_production_mode_keeps_https_requirement_without_local_bypass(self):
        with patch.dict(os.environ, {"MIURA_TEST_UPDATE_CA": "/var/lib/server-dashboard/test-update-fixture/ca.pem"}, clear=True), \
             patch.object(MODULE, "cfg_get", return_value=""):
            with self.assertRaises(ValueError): MODULE.validated_https("http://127.0.0.1:8767/__miura_test_update__/stable.json")
            MODULE.validated_https("https://updates.example.invalid/stable.json")

    def test_admin_fixture_is_disabled_by_default_and_bounded_to_exact_files(self):
        source = (ROOT / "admin-web.py").read_text(encoding="utf-8")
        self.assertIn("DASHBOARD_TEST_UPDATE_FIXTURE_DIR", source)
        self.assertIn("if BIND != '127.0.0.1'", source)
        self.assertIn("TEST_UPDATE_ROUTE+'stable.json'", source)
        self.assertIn("TEST_UPDATE_ROUTE+'installer.sh'", source)
        self.assertIn("TEST_UPDATE_ROUTE+'installer-redirect'", source)
        self.assertIn("TEST_UPDATE_ROUTE+'installer-slow'", source)

    def test_admin_start_is_after_same_origin_and_csrf_guard(self):
        source = (ROOT / "admin-web.py").read_text(encoding="utf-8")
        start = source.index("def do_POST(self):")
        body = source[start:]
        guarded = body.index("s=self._same_origin()")
        trigger = body.index("trigger_local_update()")
        self.assertLess(guarded, trigger)
        self.assertIn("'update-local':'server-dashboard-admin-local-update.service'", body)
        self.assertIn("if action=='update-local':trigger_local_update()", body)

    def test_header_failure_diagnostics_use_only_existing_authenticated_state_route(self):
        source = (ROOT / "admin-web.py").read_text(encoding="utf-8")
        status = source[source.index("def status_of_unit(unit):"):source.index("def trigger_local_update():")]
        self.assertIn("ExecMainStatus", status)
        self.assertIn("SubState", status)
        get_handler = source[source.index("def do_GET(self):"):source.index("def do_POST(self):")]
        guest_gate = get_handler.index("if not s:")
        state_route = get_handler.index("if path=='/api/admin/state':")
        public_allowlist = get_handler[guest_gate:state_route]
        self.assertNotIn("/api/admin/state", public_allowlist,
                         "el detalle de servicio solo se sirve a sesión HTTPS autenticada")
        self.assertIn("X-SEP-CSRF", source[source.index("def _same_origin"):source.index("def do_GET(self):")])

    def test_admin_web_removes_sudo_and_legacy_fleet_units(self):
        source = (ROOT / "admin-web.py").read_text(encoding="utf-8")
        self.assertNotIn("sudo_exact", source)
        self.assertNotIn("'/usr/bin/sudo'", source)
        post = source[source.index("def do_POST(self):"):]
        for unit in (
            "server-dashboard-admin-fleet-check.service",
            "server-dashboard-admin-fleet-update.service",
            "server-dashboard-update-check.service",
            "server-dashboard-admin-primary.service",
            "server-dashboard-admin-secondary.service",
        ):
            self.assertNotIn(unit, post)

    def test_root_trigger_accepts_only_dedicated_admin_peer_and_fixed_request(self):
        helper = (ROOT / "admin-update-trigger.py").read_text(encoding="utf-8")
        self.assertIn("SO_PEERCRED", helper)
        self.assertIn("sep-admin", helper)
        self.assertIn("REQUEST = b\"START\\n\"", helper)
        self.assertIn("server-dashboard-admin-local-update.service", helper)
        self.assertNotIn("shell=True", helper)

if __name__ == "__main__": unittest.main()
