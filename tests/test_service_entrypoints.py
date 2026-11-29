import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ServiceEntrypointTests(unittest.TestCase):
    def test_systemd_services_use_group_readable_application_tree(self):
        installer = (ROOT / "install-spanish-empire-panel.sh").read_text(encoding="utf-8")
        setup = (ROOT / "admin-setup.py").read_text(encoding="utf-8")
        for name in ("live.py", "collect.py", "admin-web.py"):
            expected = f"/var/www/server-dashboard/{name}"
            self.assertIn(expected, installer + setup)
        unit_content = installer.split("ADMIN_UNIT_CONTENT='", 1)[1].split("'\nADMIN_UNIT_OLD_CONTENT", 1)[0]
        self.assertNotIn("ExecStart=/usr/bin/python3 /usr/local/sbin/server-dashboard-live.py", unit_content)
        self.assertNotIn("ExecStart=/usr/bin/python3 /usr/local/sbin/server-dashboard-collect.py", unit_content)
        self.assertNotIn("ExecStart=/usr/bin/python3 /usr/local/sbin/server-dashboard-admin.py", unit_content)

    def test_admin_imports_runtime_modules_from_readable_application_tree(self):
        source = (ROOT / "admin-web.py").read_text(encoding="utf-8")
        self.assertIn("str(WEB/'live.py')", source)
        self.assertIn("str(WEB/'admin-fleet.py')", source)

    def test_public_web_handlers_never_serve_runtime_python_sources(self):
        source = (ROOT / "live.py").read_text(encoding="utf-8")
        self.assertIn("path.lower().endswith('.py')", source)
        self.assertGreaterEqual(source.count("path.lower().endswith('.py')"), 2)


if __name__ == "__main__":
    unittest.main()
