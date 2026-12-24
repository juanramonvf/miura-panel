"""End-to-end root-prefix install/upgrade/rollback from authentic release installers."""
import json
import os
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CURRENT_VERSION = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))["version"]
TARGET = pathlib.Path(os.environ.get(
    "MIURA_INSTALLER_PATH", ROOT / "dist" / f"install-spanish-empire-panel-v{CURRENT_VERSION}.sh"
)).resolve()
VERSIONS = ("1.0.39", "1.0.43", "1.0.48", "1.0.49", "1.0.50", "1.0.51")


class ReleaseUpgradeMatrixTests(unittest.TestCase):
    def run_installer(self, installer, prefix, *args, success=True):
        env = os.environ.copy(); env["MIURA_ROOT_PREFIX"] = str(prefix)
        result = subprocess.run(["bash", str(installer), *args], cwd=ROOT, env=env,
                                capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode == 0, success,
                         f"{installer.name} {args}:\n{result.stdout}\n{result.stderr}")
        return result

    def test_authentic_installer_matrix_update_rollback_preserves_sensitive_state(self):
        target_version = json.loads((ROOT / "version.json").read_text())["version"]
        for old_version in VERSIONS:
            with self.subTest(old_version=old_version), tempfile.TemporaryDirectory(prefix="miura-release-matrix-") as temp:
                prefix = pathlib.Path(temp) / "root"
                legacy = ROOT / "dist" / f"install-spanish-empire-panel-v{old_version}.sh"
                self.assertTrue(legacy.is_file())
                self.run_installer(legacy, prefix, "--demo")
                web = prefix / "var/www/server-dashboard"
                self.assertEqual(json.loads((web / "version.json").read_text())["version"], old_version)
                conf = prefix / "etc/server-dashboard.conf"
                text = conf.read_text()
                if "DASHBOARD_ALLOWED_NETWORKS=" not in text:
                    text += "\nDASHBOARD_ALLOWED_NETWORKS=127.0.0.1/32\n"
                prior_acl = [line for line in text.splitlines() if line.startswith("DASHBOARD_ALLOWED_NETWORKS=")]
                self.assertEqual(len(prior_acl), 1)
                conf.write_text(text)
                protected = {
                    "etc/spanish-empire-panel/admin.crt": (b"fixture cert\n", 0o400),
                    "etc/spanish-empire-panel/admin.key": (b"fixture admin key\n", 0o400),
                    "var/lib/server-dashboard/preferences/prefs.json": (b'{"server":"lan"}\n', 0o600),
                    "var/lib/spanish-empire-panel-admin/id_ed25519": (b"fixture ssh key\n", 0o600),
                    "var/lib/spanish-empire-panel-admin/known_hosts": (b"127.0.0.1 ssh-ed25519 AAAA\n", 0o600),
                }
                for rel, (content, mode) in protected.items():
                    path = prefix / rel; path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(content); path.chmod(mode)
                snapshots = {rel: (content, mode) for rel, (content, mode) in protected.items()}

                upgraded = self.run_installer(TARGET, prefix, "--upgrade")
                self.assertIn("Miura Panel", upgraded.stdout)
                self.assertEqual(json.loads((web / "version.json").read_text())["version"], target_version)
                for rel, (content, mode) in snapshots.items():
                    path = prefix / rel
                    self.assertEqual(path.read_bytes(), content, (old_version, rel))
                    self.assertEqual(path.stat().st_mode & 0o7777, mode, (old_version, rel))
                allowed = [x for x in conf.read_text().splitlines() if x.startswith("DASHBOARD_ALLOWED_NETWORKS=")]
                self.assertEqual(len(allowed), 1)
                self.assertEqual(allowed, prior_acl)

                self.run_installer(TARGET, prefix, "--rollback")
                self.assertEqual(json.loads((web / "version.json").read_text())["version"], old_version)
                for rel, (content, mode) in snapshots.items():
                    path = prefix / rel
                    self.assertEqual(path.read_bytes(), content, (old_version, rel))
                    self.assertEqual(path.stat().st_mode & 0o7777, mode, (old_version, rel))

    def test_missing_legacy_acl_aborts_before_modification(self):
        for old_version in VERSIONS:
            with self.subTest(old_version=old_version), tempfile.TemporaryDirectory(prefix="miura-acl-matrix-") as temp:
                prefix = pathlib.Path(temp) / "root"
                legacy = ROOT / "dist" / f"install-spanish-empire-panel-v{old_version}.sh"
                self.run_installer(legacy, prefix, "--demo")
                conf = prefix / "etc/server-dashboard.conf"
                contents = [line for line in conf.read_text().splitlines() if not line.startswith(("DASHBOARD_ALLOWED_NETWORKS=", "DASHBOARD_HTTP_BIND_IP=", "DASHBOARD_BIND_IP="))]
                contents.append("DASHBOARD_BIND_IP=0.0.0.0")
                conf.write_text("\n".join(contents) + "\n")
                version = prefix / "var/www/server-dashboard/version.json"
                before_version, before_conf = version.read_bytes(), conf.read_bytes()
                latest = prefix / "var/backups/server-dashboard/latest"
                before_latest = latest.read_bytes()
                result = self.run_installer(TARGET, prefix, "--upgrade", success=False)
                self.assertIn("DASHBOARD_ALLOWED_NETWORKS", result.stderr)
                self.assertEqual(version.read_bytes(), before_version)
                self.assertEqual(conf.read_bytes(), before_conf)
                self.assertEqual(latest.read_bytes(), before_latest)


if __name__ == "__main__":
    unittest.main()
