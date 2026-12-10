"""First-run wizard, admin network/link and updater command regressions."""
from __future__ import annotations

import importlib.util
import ipaddress
import json
import os
import pathlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
VERSION = json.loads((ROOT / "version.json").read_text())["version"]
INSTALLER = pathlib.Path(os.environ.get("MIURA_INSTALLER_PATH", ROOT / "dist" / f"install-spanish-empire-panel-v{VERSION}.sh")).resolve()


class FirstRunSetupTests(unittest.TestCase):
    def load_live(self, prefix: pathlib.Path):
        env = patch.dict(os.environ, {"MIURA_ROOT_PREFIX": str(prefix)})
        env.start()
        self.addCleanup(env.stop)
        spec = importlib.util.spec_from_file_location(f"miura_live_{id(prefix)}", ROOT / "live.py")
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        return module

    def load_setup(self, prefix: pathlib.Path):
        env = patch.dict(os.environ, {"MIURA_ROOT_PREFIX": str(prefix)})
        env.start()
        self.addCleanup(env.stop)
        spec = importlib.util.spec_from_file_location(f"miura_setup_{id(prefix)}", ROOT / "admin-setup.py")
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        return module

    def test_allowed_networks_accept_lan_and_vpn_but_reject_public_ranges(self):
        with tempfile.TemporaryDirectory() as temp:
            live = self.load_live(pathlib.Path(temp))
            networks = live.parse_allowed_networks("192.168.10.0/24,100.64.0.0/10")
            self.assertTrue(networks)
            self.assertIn(ipaddress.ip_network("127.0.0.0/8"), networks)
            self.assertFalse(live.parse_allowed_networks("8.8.8.0/24"))

    def test_admin_server_restricts_peers_to_configured_networks(self):
        with tempfile.TemporaryDirectory() as temp:
            live = self.load_live(pathlib.Path(temp))
            allowed = live.parse_allowed_networks("192.168.10.0/24,100.64.0.0/10")
            server = live.NetworkRestrictedHTTPServer(("127.0.0.1", 0), object, allowed)
            self.addCleanup(server.server_close)
            self.assertTrue(server.verify_request(None, ("192.168.10.7", 1)))
            self.assertTrue(server.verify_request(None, ("100.64.2.9", 1)))
            self.assertFalse(server.verify_request(None, ("8.8.8.8", 1)))

    def test_installer_creates_both_updater_commands_in_clean_install(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            env = os.environ.copy()
            env["MIURA_ROOT_PREFIX"] = str(root)
            result = subprocess.run(
                ["bash", str(INSTALLER), "--normal"], cwd=ROOT, env=env,
                capture_output=True, text=True, timeout=90,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            updater_paths = [root / "usr/local/sbin" / name for name in
                             ("miura-panel-update", "spanish-empire-panel-update")]
            for path in updater_paths:
                self.assertTrue(path.is_file(), path.name)
                self.assertTrue(os.access(path, os.X_OK), path.name)
            self.assertEqual(updater_paths[0].read_bytes(), updater_paths[1].read_bytes())
            remover = (root / "usr/local/sbin/miura-panel-uninstall").read_text(encoding="utf-8")
            self.assertIn("miura-panel-update", remover)

    def test_admin_status_contains_configured_url_and_http_link_uses_it(self):
        with tempfile.TemporaryDirectory() as temp:
            prefix = pathlib.Path(temp)
            module = self.load_setup(prefix)
            (prefix / "etc/spanish-empire-panel").mkdir(parents=True)
            (prefix / "var/www/server-dashboard").mkdir(parents=True)
            module.complete_activation({"domain": "miura.example.lan", "port": 8767}, "0.0.0.0")
            status = json.loads((prefix / "var/www/server-dashboard/admin-status.json").read_text())
            self.assertEqual(status, {"enabled": True, "url": "https://miura.example.lan:8767/configuracion"})
            html = (ROOT / "index.html").read_text(encoding="utf-8")
            start = html.index("fetch('admin-status.json?")
            snippet = html[start:start + 900]
            self.assertIn("v.url", snippet)
            self.assertIn("const configured=typeof v.url==='string'&&v.url?v.url", snippet)
            admin = (ROOT / "admin-web.py").read_text(encoding="utf-8")
            self.assertIn("live.NetworkRestrictedHTTPServer((BIND,PORT),Handler)", admin)

    def test_fresh_normal_install_documents_interactive_optional_admin_but_upgrade_does_not(self):
        script = (ROOT / "install-spanish-empire-panel.sh").read_text(encoding="utf-8")
        self.assertIn("¿Configurar ahora la administración HTTPS?", script)
        self.assertIn("DASHBOARD_ALLOWED_NETWORKS", script)
        self.assertIn("ADMIN_BIND_IP_VALUE='0.0.0.0'", script)
        self.assertIn("DASHBOARD_ADMIN_BIND_IP=$ADMIN_BIND_IP_VALUE", script)
        wizard_guard = 'if [[ -z "$ROOT_PREFIX" && $UPGRADE -eq 0 && "$MODE" == normal && $INTERACTIVE -eq 1 ]]; then'
        self.assertIn(wizard_guard, script)
        self.assertIn("miura-panel-admin-setup", script)
        self.assertIn("if [[ -z \"$ROOT_PREFIX\" && $UPGRADE -eq 0 && \"$MODE\" == normal ]]; then", script)

    def test_installer_lists_discovered_interfaces_and_tailscale_peer_selection_without_broad_range(self):
        script = (ROOT / "install-spanish-empire-panel.sh").read_text(encoding="utf-8")
        self.assertIn("from network_access import discover_access_candidates", script)
        self.assertIn("Números separados por comas; intro = solo loopback", script)
        self.assertIn("100.64.0.0/10')", script)
        self.assertIn("net.prefixlen!=32", script)
        self.assertIn("DEFAULT_ALLOWED_NETWORKS='127.0.0.0/8'", script)
        self.assertIn("HTTPS admin (loopback 127.0.0.1): %s", script)
        self.assertIn("el login /login vuelve a /configuracion", script)
        helper = (ROOT / "network_access.py").read_text(encoding="utf-8")
        for excluded in ("docker", "br-", "veth", "podman", "cni", "virbr"):
            self.assertIn(excluded, helper)

    def test_interactive_wizard_requires_a_real_stdin_tty(self):
        script = (ROOT / "install-spanish-empire-panel.sh").read_text(encoding="utf-8")
        self.assertIn("[[ -t 0 && -r /dev/tty && -w /dev/tty ]] && INTERACTIVE=1", script)

    def test_interface_enumeration_failure_does_not_abort_systemd_update_install(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            shim = root / "bin"
            shim.mkdir()
            ip = shim / "ip"
            ip.write_text("#!/bin/sh\necho 'Cannot open netlink socket' >&2\nexit 1\n", encoding="utf-8")
            ip.chmod(0o755)
            env = os.environ.copy()
            env["MIURA_ROOT_PREFIX"] = str(root / "root")
            env["PATH"] = f"{shim}:{env.get('PATH', '')}"
            result = subprocess.run(
                ["bash", str(ROOT / "install-spanish-empire-panel.sh"), "--normal"],
                cwd=ROOT, env=env, capture_output=True, text=True, timeout=90,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            config = (root / "root/etc/server-dashboard.conf").read_text(encoding="utf-8")
            self.assertIn("DASHBOARD_ALLOWED_NETWORKS=127.0.0.0/8\n", config)
            self.assertIn("No se detectaron redes LAN/VPN seguras", (ROOT / "install-spanish-empire-panel.sh").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
