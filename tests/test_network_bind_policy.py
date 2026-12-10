import importlib.util
import os
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONF_REL = pathlib.Path("etc/server-dashboard.conf")
WEB_REL = pathlib.Path("var/www/server-dashboard")
DEFAULT_ALLOWLIST = "127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"


class NetworkBindPolicyTests(unittest.TestCase):
    @property
    def installer(self):
        version = __import__("json").loads((ROOT / "version.json").read_text())["version"]
        return pathlib.Path(os.environ.get("MIURA_INSTALLER_PATH", ROOT / "dist" / f"install-spanish-empire-panel-v{version}.sh"))

    def run_installer(self, installer, prefix, *args):
        env = os.environ.copy()
        env["MIURA_ROOT_PREFIX"] = str(prefix)
        result = __import__("subprocess").run(["bash", str(installer), *args], cwd=ROOT, env=env,
            capture_output=True, text=True, timeout=90, check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def load_live(self, prefix):
        old = os.environ.get("MIURA_ROOT_PREFIX")
        os.environ["MIURA_ROOT_PREFIX"] = str(prefix)
        try:
            path = prefix / WEB_REL / "live.py"
            spec = importlib.util.spec_from_file_location(f"miura_live_{id(prefix)}", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
        finally:
            if old is None:
                os.environ.pop("MIURA_ROOT_PREFIX", None)
            else:
                os.environ["MIURA_ROOT_PREFIX"] = old

    def test_clean_normal_install_enables_private_lan_and_keeps_admin_local_optional(self):
        with tempfile.TemporaryDirectory(prefix="miura-lan-clean-") as temp:
            prefix = pathlib.Path(temp) / "root"
            self.run_installer(self.installer, prefix, "--normal")
            config = (prefix / CONF_REL).read_text(encoding="utf-8")
            self.assertIn("DASHBOARD_HTTP_BIND_IP=0.0.0.0\n", config)
            self.assertIn(f"DASHBOARD_ALLOWED_NETWORKS={DEFAULT_ALLOWLIST}\n", config)
            self.assertIn("DASHBOARD_ADMIN_BIND_IP=127.0.0.1\n", config)
            self.assertFalse((prefix / "etc/server-dashboard/admin-enabled").exists())
            live = self.load_live(prefix)
            self.assertEqual(live.BIND_IP, "0.0.0.0")
            self.assertEqual(live.ALLOWED_NETWORKS, live.parse_allowed_networks(DEFAULT_ALLOWLIST))
            server = live.NetworkRestrictedHTTPServer.__new__(live.NetworkRestrictedHTTPServer)
            server.allowed_networks = live.ALLOWED_NETWORKS
            allowed = (("127.0.0.1", 50000), ("10.20.30.40", 50000),
                       ("172.20.3.4", 50000), ("192.168.100.21", 50000))
            denied = (("8.8.8.8", 50000), ("203.0.113.7", 50000))
            for peer in allowed:
                with self.subTest(peer=peer):
                    self.assertTrue(server.verify_request(None, peer))
            for peer in denied:
                with self.subTest(peer=peer):
                    self.assertFalse(server.verify_request(None, peer))

    def test_invalid_or_empty_allowlist_fails_closed(self):
        with tempfile.TemporaryDirectory(prefix="miura-lan-policy-") as temp:
            prefix = pathlib.Path(temp) / "root"
            self.run_installer(self.installer, prefix, "--normal")
            live = self.load_live(prefix)
            for value in ("", "not-a-network", "0.0.0.0/0", "10.0.0.0/8,2001:db8::/32"):
                with self.subTest(value=value):
                    self.assertEqual(live.parse_allowed_networks(value), ())

    def test_upgrade_preserves_existing_bind_and_network_configuration_byte_for_byte(self):
        with tempfile.TemporaryDirectory(prefix="miura-lan-upgrade-") as temp:
            prefix = pathlib.Path(temp) / "root"
            self.run_installer(self.installer, prefix, "--normal")
            config_path = prefix / CONF_REL
            custom = (
                "DASHBOARD_MODE=normal\n"
                "DASHBOARD_HTTP_BIND_IP=10.23.4.5\n"
                "DASHBOARD_ALLOWED_NETWORKS=10.23.4.0/24,127.0.0.0/8\n"
                "DASHBOARD_ADMIN_BIND_IP=10.23.4.6\n"
                "DASHBOARD_BIND_IP=0.0.0.0\n"
                "DASHBOARD_PORT=8766\n"
            )
            config_path.write_text(custom, encoding="utf-8")
            self.run_installer(self.installer, prefix, "--upgrade")
            self.assertEqual(config_path.read_text(encoding="utf-8"), custom)

    def test_admin_code_uses_dedicated_admin_bind_and_keeps_authentication(self):
        setup = (ROOT / "admin-setup.py").read_text(encoding="utf-8")
        admin = (ROOT / "admin-web.py").read_text(encoding="utf-8")
        self.assertIn("DASHBOARD_ADMIN_BIND_IP", setup)
        self.assertIn("DASHBOARD_ADMIN_BIND_IP", admin)
        self.assertIn("def do_POST", admin)
        self.assertIn("verify_password", admin)
        installer = (ROOT / "install-spanish-empire-panel.sh").read_text(encoding="utf-8")
        self.assertIn("ADMIN_BIND_IP_VALUE='127.0.0.1'", installer)
        self.assertIn("DASHBOARD_ADMIN_BIND_IP=$ADMIN_BIND_IP_VALUE", installer)
        self.assertIn("ADMIN_BIND_IP_VALUE='0.0.0.0'", installer)


if __name__ == "__main__":
    unittest.main()
