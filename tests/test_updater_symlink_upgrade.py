"""Safe compatibility for the historical updater alias, using a real v1.0.39 base."""
import json
import os
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CURRENT_VERSION = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))["version"]
INSTALLER = pathlib.Path(os.environ.get(
    "MIURA_INSTALLER_PATH", ROOT / "dist" / f"install-spanish-empire-panel-v{CURRENT_VERSION}.sh"
)).resolve()
LEGACY_INSTALLER = ROOT / "dist/install-spanish-empire-panel-v1.0.39.sh"
ALIAS = "miura-panel-update"
TARGET = "spanish-empire-panel-update"


class UpdaterSymlinkUpgradeTests(unittest.TestCase):
    def run_installer(self, installer, prefix, *args, ok=True):
        env = os.environ.copy(); env["MIURA_ROOT_PREFIX"] = str(prefix)
        result = subprocess.run(["bash", str(installer), *args], cwd=ROOT, env=env,
                                capture_output=True, text=True, timeout=90)
        if ok and result.returncode:
            self.fail(f"{args} failed: {result.stdout}\n{result.stderr}")
        if not ok and result.returncode == 0:
            self.fail(f"{args} unexpectedly succeeded")
        return result

    def base(self, parent):
        prefix = parent / "root"
        self.run_installer(LEGACY_INSTALLER, prefix, "--demo")
        self.assertEqual(json.loads((prefix / "var/www/server-dashboard/version.json").read_text())["version"], "1.0.39")
        config = prefix / "etc/server-dashboard.conf"
        value = config.read_text()
        if "DASHBOARD_ALLOWED_NETWORKS=" not in value:
            value += "\nDASHBOARD_ALLOWED_NETWORKS=127.0.0.1/32\n"
        config.write_text(value)
        return prefix

    def test_exact_legacy_relative_updater_symlink_upgrades_and_rolls_back(self):
        with tempfile.TemporaryDirectory(prefix="miura-old-updater-link-") as temp:
            prefix = self.base(pathlib.Path(temp))
            directory = prefix / "usr/local/sbin"
            alias, target = directory / ALIAS, directory / TARGET
            if alias.is_symlink() or alias.exists(): alias.unlink()
            self.assertTrue(target.is_file() and not target.is_symlink())
            target.chmod(0o755)
            before = target.read_bytes()
            alias.symlink_to(TARGET)

            self.run_installer(INSTALLER, prefix, "--upgrade")
            self.assertEqual(json.loads((prefix / "var/www/server-dashboard/version.json").read_text())["version"], json.loads((ROOT / "version.json").read_text())["version"])
            self.assertTrue(alias.is_symlink())
            self.assertEqual(os.readlink(alias), TARGET)
            self.assertEqual(target.read_bytes(), (ROOT / "update.py").read_bytes())

            self.run_installer(INSTALLER, prefix, "--rollback")
            self.assertEqual(json.loads((prefix / "var/www/server-dashboard/version.json").read_text())["version"], "1.0.39")
            # Rollback restores the exact trusted legacy relative symlink.
            self.assertTrue(alias.is_symlink())
            self.assertEqual(os.readlink(alias), TARGET)
            self.assertEqual(alias.read_bytes(), before)
            self.assertEqual(target.read_bytes(), before)

    def test_unsafe_alias_forms_abort_without_changing_install_or_backup_pointer(self):
        for form in ("absolute", "traversal", "unknown", "missing", "symlink-target", "writable", "hardlink"):
            with self.subTest(form=form), tempfile.TemporaryDirectory(prefix="miura-bad-update-link-") as temp:
                prefix = self.base(pathlib.Path(temp))
                directory = prefix / "usr/local/sbin"
                alias, target = directory / ALIAS, directory / TARGET
                if alias.is_symlink() or alias.exists(): alias.unlink()
                if form == "absolute": alias.symlink_to("/etc/passwd")
                elif form == "traversal": alias.symlink_to("../../etc/passwd")
                elif form == "unknown": alias.symlink_to("not-the-update-command")
                elif form == "missing":
                    target.unlink(); alias.symlink_to(TARGET)
                elif form == "symlink-target":
                    target.unlink(); target.symlink_to("/etc/passwd"); alias.symlink_to(TARGET)
                elif form == "writable":
                    target.chmod(0o777); alias.symlink_to(TARGET)
                elif form == "hardlink":
                    alias.hardlink_to(target)
                version = prefix / "var/www/server-dashboard/version.json"
                before_version = version.read_bytes()
                conf = prefix / "etc/server-dashboard.conf"
                before_config = conf.read_bytes()
                latest = prefix / "var/backups/server-dashboard/latest"
                before_latest = latest.read_bytes()
                count = len(list((prefix / "var/backups/server-dashboard").glob("20*")))
                result = self.run_installer(INSTALLER, prefix, "--upgrade", ok=False)
                self.assertTrue(result.stderr.strip())
                self.assertEqual(version.read_bytes(), before_version)
                self.assertEqual(conf.read_bytes(), before_config)
                self.assertEqual(latest.read_bytes(), before_latest)
                self.assertEqual(len(list((prefix / "var/backups/server-dashboard").glob("20*"))), count)


if __name__ == "__main__":
    unittest.main()
