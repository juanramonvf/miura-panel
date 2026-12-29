import importlib.util
import json
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("miura_uninstall", ROOT / "miura-uninstall.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

class UninstallSafetyTests(unittest.TestCase):
    def test_update_trigger_is_socket_activated_and_has_no_sudoers_escape(self):
        installer = (ROOT / "install-spanish-empire-panel.sh").read_text()
        self.assertIn("server-dashboard-admin-local-update.service", installer)
        self.assertIn("server-dashboard-admin-update-trigger.socket", installer)
        self.assertIn("server-dashboard-admin-update-trigger@.service", installer)
        self.assertIn("admin-update-trigger.py", installer)
        for unit in (
            "server-dashboard-admin-fleet-check.service",
            "server-dashboard-admin-fleet-update.service",
            "server-dashboard-admin-fleet-trigger.socket",
            "server-dashboard-admin-fleet-trigger@.service",
        ):
            self.assertIn(unit, installer)
        self.assertIn("admin-fleet-trigger.py", installer)
        self.assertIn("server-dashboard-admin-fleet-trigger", installer)
        self.assertNotIn("SUDOERS_TMP=", installer)
        self.assertIn("rm -- \"$LEGACY_SUDOERS\"", installer)
        self.assertIn("ExecStart=/usr/bin/python3 /usr/local/sbin/spanish-empire-panel-update --fleet-apply", installer)

    def test_uninstaller_allowlists_socket_trigger_resources(self):
        for unit in (
            "server-dashboard-admin-update-trigger.socket",
            "server-dashboard-admin-update-trigger@.service",
            "server-dashboard-admin-fleet-check.service",
            "server-dashboard-admin-fleet-update.service",
            "server-dashboard-admin-fleet-trigger.socket",
            "server-dashboard-admin-fleet-trigger@.service",
        ):
            self.assertIn(unit, MODULE.UNITS)
        self.assertIn("/usr/local/sbin/server-dashboard-admin-update-trigger", MODULE.OWNED_PATHS)
        self.assertIn("/usr/local/sbin/server-dashboard-admin-fleet-trigger", MODULE.OWNED_PATHS)
        self.assertIn("server-dashboard-admin-fleet-trigger", MODULE.ALIASES)

    def test_rollback_rebinds_the_admin_trigger_socket_after_daemon_reload(self):
        installer = (ROOT / "install-spanish-empire-panel.sh").read_text()
        block = installer.split("if ((ROLLBACK_REQUESTED)); then", 1)[1].split("printf 'Rollback completado", 1)[0]
        self.assertIn('upgrade_state.py" restore-unit-state', block)
        helper = (ROOT / "upgrade_state.py").read_text(encoding="utf-8")
        self.assertIn('"server-dashboard-admin-update-trigger.socket"', helper)
        self.assertIn('"server-dashboard-admin-fleet-trigger.socket"', helper)
        self.assertIn('"server-dashboard-collect.timer"', helper)
        self.assertIn('"server-dashboard-collector.timer"', helper)
        self.assertIn('_systemctl(None, action, unit)', helper)
        self.assertIn('_systemctl(None, "disable", "--now", unit)', helper)

    def test_upgrade_backup_includes_all_local_update_trigger_files(self):
        installer = (ROOT / "install-spanish-empire-panel.sh").read_text()
        block = installer.split("BACKUP_PATHS=(", 1)[1].split("\n)", 1)[0]
        for path in (
            "etc/systemd/system/server-dashboard-admin-fleet-check.service",
            "etc/systemd/system/server-dashboard-admin-fleet-update.service",
            "etc/systemd/system/server-dashboard-admin-fleet-trigger.socket",
            "etc/systemd/system/server-dashboard-admin-fleet-trigger@.service",
            "etc/systemd/system/server-dashboard-admin-local-update.service",
            "etc/systemd/system/server-dashboard-admin-update-trigger.socket",
            "etc/systemd/system/server-dashboard-admin-update-trigger@.service",
            "etc/sudoers.d/server-dashboard-admin-update",
            "usr/local/sbin/server-dashboard-admin-update-trigger",
            "usr/local/sbin/server-dashboard-admin-fleet-trigger",
        ):
            self.assertIn(path, block)

    def test_upgrade_rollback_allowlist_has_no_duplicate_paths(self):
        installer = (ROOT / "install-spanish-empire-panel.sh").read_text()
        start = installer.index("managed = {")
        end = installer.index("\n}\n", start)
        paths = [line.strip().strip(",'") for line in installer[start:end].splitlines()[1:]]
        paths = [path for path in paths if path]
        self.assertEqual(len(paths), len(set(paths)), "rollback manifest contains duplicate managed paths")

    def test_record_preserves_created_account_provenance_on_upgrade(self):
        with tempfile.TemporaryDirectory(prefix="miura-record-provenance-") as temp:
            root = Path(temp)
            manifest = root / "var/lib/server-dashboard/miura-owned.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({
                "schema": 2, "product": "miura-panel", "files": {},
                "created_users": ["sep-admin"],
                "created_groups": ["sep-admin", "server-dashboard-read", "server-dashboard-prefs"],
            }), encoding="utf-8")
            manifest.chmod(0o600)
            with patch.object(MODULE, "ROOT", root), patch.dict(os.environ, {
                "MIURA_CREATED_USER": "0", "MIURA_CREATED_ADMIN_GROUP": "0",
                "MIURA_CREATED_READ_GROUP": "0", "MIURA_CREATED_PREFS_GROUP": "0",
            }, clear=False):
                MODULE.record()
            result = json.loads(manifest.read_text(encoding="utf-8"))
            self.assertEqual(result["created_users"], ["sep-admin"])
            self.assertEqual(set(result["created_groups"]), {
                "sep-admin", "server-dashboard-read", "server-dashboard-prefs"})

    def test_default_preserves_user_data_and_config(self):
        plan = MODULE.plan({"files": {}, "created_users": [], "created_groups": []})
        self.assertNotIn("/var/lib/server-dashboard", plan["remove_paths"])
        self.assertNotIn("/etc/server-dashboard.conf", plan["remove_paths"])

    def test_purge_only_targets_allowlisted_data(self):
        plan = MODULE.plan({"files": {"/usr/local/sbin/miura-panel-uninstall": {"sha256": "a" * 64, "uid": 0, "gid": 0, "mode": 0o750}}}, purge=True)
        self.assertEqual(set(plan["purge_paths"]), set(MODULE.PURGE_DATA))
        self.assertIn("/usr/local/sbin/miura-panel-uninstall", plan["remove_paths"])

    def test_runtime_data_is_retained_by_default_and_purge_is_exactly_allowlisted(self):
        plan = MODULE.plan({"files": {}, "created_users": [], "created_groups": []})
        self.assertEqual(plan["purge_paths"], [])
        purge = MODULE.plan({"files": {}, "created_users": [], "created_groups": []}, purge=True)
        self.assertIn("/var/www/server-dashboard/data.json", purge["purge_paths"])
        self.assertIn("/var/www/server-dashboard/history.json", purge["purge_paths"])
        self.assertNotIn("/var/www/server-dashboard/version.json", purge["purge_paths"])

    def test_logo_asset_is_manifested_at_its_actual_path(self):
        self.assertIn("/var/www/server-dashboard/assets/sep-logo.png", MODULE.OWNED_PATHS)

    def test_target_rejects_symlinked_parent_escape(self):
        with tempfile.TemporaryDirectory(prefix="miura-uninstall-parent-link-") as temp:
            root = Path(temp) / "root"
            outside = Path(temp) / "outside"
            root.mkdir()
            outside.mkdir()
            (root / "var").symlink_to(outside, target_is_directory=True)
            with patch.object(MODULE, "ROOT", root):
                with self.assertRaises(MODULE.UnsafeState):
                    MODULE.target("/var/www/server-dashboard/data.json")

    def test_record_tracks_logo_under_assets_directory(self):
        with tempfile.TemporaryDirectory(prefix="miura-record-logo-") as temp:
            root = Path(temp)
            logo = root / "var/www/server-dashboard/assets/sep-logo.png"
            logo.parent.mkdir(parents=True)
            logo.write_bytes(b"fixture-logo")
            with patch.object(MODULE, "ROOT", root):
                MODULE.record()
            result = json.loads((root / "var/lib/server-dashboard/miura-owned.json").read_text())
            self.assertIn("/var/www/server-dashboard/assets/sep-logo.png", result["files"])

    def test_purge_deletes_exact_unchanged_installer_created_config(self):
        with tempfile.TemporaryDirectory(prefix="miura-purge-config-owned-") as temp:
            root = Path(temp) / "root"
            config = root / "etc/server-dashboard.conf"
            config.parent.mkdir(parents=True)
            config.write_text("# Miura Panel configuration. Updates preserve this file\nDASHBOARD_MODE=normal\n")
            config.chmod(0o640)
            with patch.object(MODULE, "ROOT", root):
                entry = MODULE.config_entry_for("/etc/server-dashboard.conf")
                MODULE.remove_owned_config("/etc/server-dashboard.conf", entry)
            self.assertFalse(config.exists())

    def test_purge_preserves_modified_or_ambiguous_config_and_unrelated_paths(self):
        with tempfile.TemporaryDirectory(prefix="miura-purge-config-ambiguous-") as temp:
            root = Path(temp) / "root"
            config = root / "etc/server-dashboard.conf"
            config.parent.mkdir(parents=True)
            config.write_text("operator configuration\n")
            config.chmod(0o640)
            with patch.object(MODULE, "ROOT", root):
                entry = MODULE.config_entry_for("/etc/server-dashboard.conf")
                config.write_text("operator changed it\n")
                with self.assertRaises(MODULE.UnsafeState):
                    MODULE.remove_owned_config("/etc/server-dashboard.conf", entry)
            self.assertEqual(config.read_text(), "operator changed it\n")
            plan = MODULE.plan({"files": {}, "created_users": [], "created_groups": []}, purge=True)
            self.assertEqual(plan["purge_config"], [])
            self.assertFalse((root / "usr/lib/shared-package").exists())

    def test_purge_config_rejects_symlink_and_wrong_owner_metadata(self):
        with tempfile.TemporaryDirectory(prefix="miura-purge-config-link-") as temp:
            root = Path(temp) / "root"
            etc = root / "etc"; etc.mkdir(parents=True)
            target = Path(temp) / "foreign"; target.write_text("foreign\n")
            link = etc / "server-dashboard.conf"; link.symlink_to(target)
            with patch.object(MODULE, "ROOT", root):
                with self.assertRaises(MODULE.UnsafeState):
                    MODULE.remove_owned_config("/etc/server-dashboard.conf", {"sha256":"0"*64,"uid":0,"gid":0,"mode":0o640})
            self.assertEqual(target.read_text(), "foreign\n")

    def test_purge_removes_only_regular_mutable_data_and_rejects_symlinks(self):
        with tempfile.TemporaryDirectory(prefix="miura-purge-data-") as temp:
            root = Path(temp) / "root"
            data = root / "var/www/server-dashboard/data.json"
            data.parent.mkdir(parents=True)
            data.write_text("synthetic")
            data.chmod(0o644)
            with patch.object(MODULE, "ROOT", root):
                MODULE.remove_purge_path("/var/www/server-dashboard/data.json")
            self.assertFalse(data.exists())
            outside = Path(temp) / "outside.json"
            outside.write_text("foreign")
            data.symlink_to(outside)
            with patch.object(MODULE, "ROOT", root):
                with self.assertRaises(MODULE.UnsafeState):
                    MODULE.remove_purge_path("/var/www/server-dashboard/data.json")
            self.assertEqual(outside.read_text(), "foreign")

    def test_default_keeps_cli_for_repeat_and_later_purge(self):
        manifest = {"files": {"/usr/local/sbin/miura-panel-uninstall": {"sha256": "a" * 64, "uid": 0, "gid": 0, "mode": 0o750}}}
        self.assertNotIn("/usr/local/sbin/miura-panel-uninstall", MODULE.plan(manifest)["remove_paths"])

    def test_manifest_file_entry_requires_hash_and_metadata(self):
        with self.assertRaises(MODULE.UnsafeState):
            MODULE.validate_entry("/usr/local/sbin/miura-owned", {"sha256": "a" * 64, "uid": 0})

    def test_manifest_cannot_claim_paths_outside_allowlist(self):
        with self.assertRaises(MODULE.UnsafeState):
            MODULE.plan({"files": {"/etc/passwd": {"sha256": "a" * 64, "uid": 0, "gid": 0, "mode": 0o644}}})

    def test_manifest_account_provenance_is_strictly_allowlisted(self):
        with self.assertRaises(MODULE.UnsafeState):
            MODULE.plan({"files": {}, "created_users": ["www-data"], "created_groups": ["docker"]})

    def test_refuses_unowned_or_modified_files(self):
        with self.assertRaises(MODULE.UnsafeState):
            MODULE.verify_file("/etc/passwd", "deadbeef", b"not owned")

    def test_never_targets_shared_accounts_or_dependencies(self):
        with self.assertRaises(MODULE.UnsafeState):
            MODULE.plan({"files": {}, "created_users": ["www-data"], "created_groups": ["docker"]})

    def test_trigger_instances_are_stopped_without_template_operand(self):
        update_listing = types.SimpleNamespace(
            returncode=0,
            stdout="server-dashboard-admin-update-trigger@abc123.service loaded active running\n"
                   "server-dashboard-admin-update-trigger@../evil.service loaded active running\n"
                   "server-dashboard-admin-update-trigger@bad;rm.service loaded active running\n"
                   "other.service loaded active running\n",
        )
        fleet_listing = types.SimpleNamespace(
            returncode=0,
            stdout="server-dashboard-admin-fleet-trigger@def456.service loaded active running\n"
                   "server-dashboard-admin-fleet-trigger@bad name.service loaded active running\n",
        )
        def fake_run(*args, **kwargs):
            if args and "list-units" in args[0]:
                pattern = args[0][-1]
                if "fleet-trigger" in pattern:
                    return fleet_listing
                return update_listing
            return types.SimpleNamespace(returncode=0)

        with patch.object(MODULE.subprocess, "run", side_effect=fake_run) as run:
            MODULE._stop_trigger_instances()
        self.assertEqual(run.call_count, 4)
        commands = [call.args[0] for call in run.call_args_list]
        list_calls = [cmd for cmd in commands if "list-units" in cmd]
        stop_calls = [cmd for cmd in commands if "stop" in cmd]
        self.assertEqual(len(list_calls), 2)
        self.assertIn("server-dashboard-admin-update-trigger@*.service", list_calls[0])
        self.assertIn("server-dashboard-admin-fleet-trigger@*.service", list_calls[1])
        self.assertEqual(stop_calls, [
            ["systemctl", "stop", "server-dashboard-admin-update-trigger@abc123.service"],
            ["systemctl", "stop", "server-dashboard-admin-fleet-trigger@def456.service"],
        ])
        source = (ROOT / "miura-uninstall.py").read_text(encoding="utf-8")
        self.assertIn('if "@" in unit:', source)
        self.assertIn(r"server-dashboard-admin-(?:update|fleet)-trigger@[A-Za-z0-9_.-]+\.service", source)

if __name__ == "__main__":
    unittest.main()
