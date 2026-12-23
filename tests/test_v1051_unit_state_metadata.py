"""v1.0.51 regressions: absent/optional units and full rollback metadata."""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import upgrade_state as state

TEMPLATE_UNIT = "server-dashboard-admin-update-trigger@.service"
SOCKET_UNIT = "server-dashboard-admin-update-trigger.socket"


def posix_acl_bytes() -> bytes:
    entries = (
        (0x01, 0x06, 0xFFFFFFFF),  # user::rw-
        (0x02, 0x04, 65534),       # user:nobody:r--
        (0x04, 0x04, 0xFFFFFFFF),  # group::r--
        (0x10, 0x04, 0xFFFFFFFF),  # mask::r--
        (0x20, 0x00, 0xFFFFFFFF),  # other::---
    )
    return struct.pack("<I", 2) + b"".join(struct.pack("<HHI", *entry) for entry in entries)


class UnitStateClassificationTests(unittest.TestCase):
    def test_missing_unit_from_show_is_not_found(self):
        with patch.object(state, "_systemctl",
                          return_value=("LoadState=not-found\nUnitFileState=\nActiveState=inactive\n", 0)):
            self.assertEqual(state._live_unit_state(SOCKET_UNIT), ("not-found", "not-found"))

    def test_show_transport_error_is_not_hidden(self):
        with patch.object(state, "_systemctl",
                          return_value=("Failed to connect to bus: No such file or directory", 1)):
            with self.assertRaisesRegex(state.UnsafeStatePath, "no se pudo consultar"):
                state._live_unit_state(SOCKET_UNIT)

    def test_omv7_is_enabled_error_for_absent_unit_is_classified_as_not_found(self):
        text = ("Failed to get unit file state for server-dashboard-admin-update-trigger.socket: "
                "No such file or directory")
        self.assertEqual(state._parse_enabled(text, 1, SOCKET_UNIT, file_exists=False), "not-found")

    def test_is_enabled_error_for_present_unit_raises(self):
        text = "Failed to get unit file state for server-dashboard-web.service: Permission denied"
        with self.assertRaisesRegex(state.UnsafeStatePath, "no se pudo determinar"):
            state._parse_enabled(text, 1, "server-dashboard-web.service", file_exists=True)

    def test_absent_template_returns_not_found_without_querying_it(self):
        with patch.object(state, "_unit_file_candidates", return_value=[]), \
                patch.object(state, "_systemctl", side_effect=AssertionError("must not query absent template")):
            self.assertEqual(state._live_unit_state(TEMPLATE_UNIT), ("not-found", "not-found"))

    def test_static_disabled_and_active_states_are_preserved(self):
        cases = {
            "server-dashboard-web.service": ("enabled", "active"),
            "server-dashboard-collector.service": ("static", "inactive"),
            "server-dashboard-collector.timer": ("disabled", "inactive"),
        }
        for unit, expected in cases.items():
            with self.subTest(unit=unit), patch.object(
                    state, "_systemctl",
                    return_value=(f"LoadState=loaded\nUnitFileState={expected[0]}\n"
                                  f"ActiveState={expected[1]}\n", 0)):
                self.assertEqual(state._live_unit_state(unit), expected)

    def test_masked_unit_is_rejected_explicitly(self):
        with patch.object(
                state, "_systemctl",
                return_value=("LoadState=masked\nUnitFileState=masked\nActiveState=inactive\n", 0)):
            with self.assertRaisesRegex(state.UnsafeStatePath, "enmascarada"):
                state._live_unit_state("server-dashboard-web.service")

    def test_root_prefix_masked_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix="miura-masked-unit-") as temp:
            root = pathlib.Path(temp)
            unit_dir = root / "etc/systemd/system"
            unit_dir.mkdir(parents=True)
            (unit_dir / "server-dashboard-web.service").symlink_to("/dev/null")
            with self.assertRaisesRegex(state.UnsafeStatePath, "enmascarada"):
                state._unit_snapshot(root, root_prefix=True)

    def test_snapshot_marks_required_and_optional_units(self):
        def fake_systemctl(root_prefix, *args):
            if args[0] == "show":
                return ("LoadState=loaded\nUnitFileState=disabled\nActiveState=inactive\n", 0)
            if args[0] == "is-enabled":
                return ("static", 0)
            return ("", 0)

        with tempfile.TemporaryDirectory(prefix="miura-unit-flags-") as temp, \
                patch.object(state, "_systemctl", side_effect=fake_systemctl):
            units = state._unit_snapshot(pathlib.Path(temp), root_prefix=False)
        self.assertFalse(units["server-dashboard-web.service"]["optional"])
        self.assertTrue(units["server-dashboard-admin.service"]["optional"])
        self.assertTrue(units[TEMPLATE_UNIT]["optional"])
        self.assertEqual(set(units), set(state.MANAGED_UNITS))

    def test_snapshot_handles_absent_socket_and_template_like_omv7(self):
        original_candidates = state._unit_file_candidates

        def fake_candidates(root, unit):
            if unit == TEMPLATE_UNIT:
                return []
            return original_candidates(root, unit)

        def fake_systemctl(root_prefix, *args):
            if args[0] == "show":
                if args[1] == SOCKET_UNIT:
                    return ("LoadState=not-found\nUnitFileState=\nActiveState=inactive\n", 0)
                return ("LoadState=loaded\nUnitFileState=enabled\nActiveState=active\n", 0)
            if args[0] == "is-enabled":
                return ("static", 0)
            return ("", 0)

        with tempfile.TemporaryDirectory(prefix="miura-omv7-unit-snapshot-") as temp, \
                patch.object(state, "_unit_file_candidates", side_effect=fake_candidates), \
                patch.object(state, "_systemctl", side_effect=fake_systemctl):
            units = state._unit_snapshot(pathlib.Path(temp), root_prefix=False)
        self.assertEqual(units[SOCKET_UNIT], {"enabled": "not-found", "active": "not-found", "optional": True})
        self.assertEqual(units[TEMPLATE_UNIT], {"enabled": "not-found", "active": "not-found", "optional": True})
        self.assertEqual(units["server-dashboard-web.service"]["active"], "active")

    def test_restore_skips_absent_units(self):
        payload = {"units": {
            unit: {"enabled": "static", "active": "inactive"}
            for unit in state.MANAGED_UNITS
        }}
        payload["units"][SOCKET_UNIT] = {"enabled": "not-found", "active": "not-found"}
        payload["units"][TEMPLATE_UNIT] = {"enabled": "not-found", "active": "not-found"}
        calls = []

        def fake_systemctl(root_prefix, *args):
            calls.append(args)
            return ("", 0)

        with tempfile.TemporaryDirectory(prefix="miura-unit-restore-") as temp, \
                patch.object(state, "_load_manifest", return_value=payload), \
                patch.object(state, "_systemctl", side_effect=fake_systemctl):
            state.restore_unit_states(pathlib.Path(temp), pathlib.Path(temp), root_prefix=False)
        self.assertFalse(any(SOCKET_UNIT in call or TEMPLATE_UNIT in call for call in calls))
        self.assertIn(("daemon-reload",), calls)

    def test_restore_applies_disabled_active_and_static_states(self):
        payload = {"units": {
            unit: {"enabled": "static", "active": "inactive"}
            for unit in state.MANAGED_UNITS
        }}
        payload["units"]["server-dashboard-web.service"] = {"enabled": "enabled", "active": "active"}
        payload["units"]["server-dashboard-collector.service"] = {"enabled": "disabled", "active": "inactive"}
        calls = []

        def fake_systemctl(root_prefix, *args):
            calls.append(args)
            return ("", 0)

        with tempfile.TemporaryDirectory(prefix="miura-unit-restore-actions-") as temp, \
                patch.object(state, "_load_manifest", return_value=payload), \
                patch.object(state, "_systemctl", side_effect=fake_systemctl):
            state.restore_unit_states(pathlib.Path(temp), pathlib.Path(temp), root_prefix=False)
        self.assertIn(("enable", "server-dashboard-web.service"), calls)
        self.assertIn(("restart", "server-dashboard-web.service"), calls)
        self.assertIn(("disable", "--now", "server-dashboard-collector.service"), calls)

    def test_restore_rejects_masked_or_unknown_manifest_state(self):
        for state_value in ({"enabled": "masked", "active": "inactive"},
                            {"enabled": "bogus", "active": "inactive"},
                            {"enabled": "static", "active": "bogus"}):
            payload = {"units": {
                unit: {"enabled": "static", "active": "inactive"}
                for unit in state.MANAGED_UNITS
            }}
            payload["units"]["server-dashboard-web.service"] = state_value
            with self.subTest(state=state_value), tempfile.TemporaryDirectory(prefix="miura-unit-bad-") as temp, \
                    patch.object(state, "_load_manifest", return_value=payload), \
                    patch.object(state, "_systemctl", return_value=("", 0)):
                with self.assertRaises(state.BackupIntegrityError):
                    state.restore_unit_states(pathlib.Path(temp), pathlib.Path(temp), root_prefix=False)


class FullMetadataRollbackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="miura-v1051-metadata-")
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name) / "root"
        self.root.mkdir()
        self.backup = pathlib.Path(self.temp.name) / "backup"
        self.backup.mkdir(mode=0o700)
        self.acl = posix_acl_bytes()
        self._file("etc/server-dashboard.conf", b"DASHBOARD_ALLOWED_NETWORKS=127.0.0.0/8\n", 0o640,
                   attrs={"user.miura_conf": b"conf-marker"})
        self._file("etc/spanish-empire-panel/admin.key", b"dummy key fixture\n", 0o400)
        self._file("var/lib/server-dashboard/preferences/ui.json", b'{"selected":"lan"}\n', 0o640)
        self._file("var/www/server-dashboard/index.html", b"<html>fixture</html>\n", 0o640,
                   attrs={"user.miura_web": b"web-marker"}, acl=True)
        self._file("var/www/server-dashboard/assets/sep-logo.png", b"logo\n", 0o640)
        self._file("usr/local/sbin/spanish-empire-panel-fleet-receiver", b"#!/usr/bin/python3\n", 0o750,
                   attrs={"user.miura_fleet": b"fleet-marker"}, acl=True)
        self._file("usr/local/sbin/spanish-empire-panel-update", b"#!/usr/bin/python3\n", 0o750)
        self._file("usr/local/sbin/miura-panel-update", b"#!/usr/bin/python3\n", 0o750)
        (self.root / "usr/local/sbin/miura-panel-update").unlink()
        (self.root / "usr/local/sbin/miura-panel-update").symlink_to("spanish-empire-panel-update")
        self._file("etc/systemd/system/server-dashboard-web.service", b"[Service]\nExecStart=/bin/true\n", 0o644)

    def _file(self, rel: str, data: bytes, mode: int, *, attrs=None, acl=False):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(mode)
        for name, value in (attrs or {}).items():
            os.setxattr(path, name, value)
        if acl:
            os.setxattr(path, "system.posix_acl_access", self.acl)
        return path

    def _archive(self) -> pathlib.Path:
        archive = self.backup / "panel-backup.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            for rel in state.BACKUP_PATHS:
                path = self.root / rel
                if path.exists() or path.is_symlink():
                    tar.add(path, arcname=rel, recursive=True)
        archive.chmod(0o600)
        return archive

    def _capture_and_seal(self):
        state.capture_state(self.root, self.backup, root_prefix=True)
        archive = self._archive()
        state.seal_backup(self.backup, archive)
        return archive

    def test_rollback_preserves_owner_group_mode_acl_and_xattrs(self):
        archive = self._capture_and_seal()
        receiver = self.root / "usr/local/sbin/spanish-empire-panel-fleet-receiver"
        web = self.root / "var/www/server-dashboard/index.html"
        conf = self.root / "etc/server-dashboard.conf"
        original_attrs = {path: {name: os.getxattr(path, name) for name in os.listxattr(path)}
                          for path in (receiver, web)}
        original_modes = {path: path.stat().st_mode & 0o7777 for path in (receiver, web)}
        original_conf_attrs = {name: os.getxattr(conf, name) for name in os.listxattr(conf)}

        # Simulate an upgrade overwriting content and metadata of every kind
        # of path, then a rollback restoring state + metadata in two passes.
        conf.write_text("corrupted\n", encoding="utf-8")
        conf.chmod(0o600)
        for name in os.listxattr(conf):
            os.removexattr(conf, name)
        for path in (receiver, web):
            path.chmod(0o600)
            for name in os.listxattr(path):
                os.removexattr(path, name)

        state.restore_persistent_state(self.root, self.backup, archive, root_prefix=True)
        state.restore_metadata(self.root, self.backup, root_prefix=True)

        self.assertEqual(conf.read_text(encoding="utf-8"), "DASHBOARD_ALLOWED_NETWORKS=127.0.0.0/8\n")
        self.assertEqual(conf.stat().st_mode & 0o7777, 0o640)
        self.assertEqual({name: os.getxattr(conf, name) for name in os.listxattr(conf)}, original_conf_attrs)
        for path in (receiver, web):
            self.assertEqual(path.stat().st_mode & 0o7777, original_modes[path])
            self.assertEqual(path.stat().st_uid, os.geteuid())
            self.assertEqual(path.stat().st_gid, os.getegid())
            self.assertEqual({name: os.getxattr(path, name) for name in os.listxattr(path)},
                             original_attrs[path])
        symlink = self.root / "usr/local/sbin/miura-panel-update"
        self.assertTrue(symlink.is_symlink())
        self.assertEqual(os.readlink(symlink), "spanish-empire-panel-update")

    def test_restore_metadata_rejects_mismatched_content_before_mutation(self):
        self._capture_and_seal()
        receiver = self.root / "usr/local/sbin/spanish-empire-panel-fleet-receiver"
        receiver.write_bytes(b"tampered working tree content\n")
        receiver.chmod(0o600)
        with self.assertRaisesRegex(state.BackupIntegrityError, "contenido restaurado no coincide"):
            state.restore_metadata(self.root, self.backup, root_prefix=True)
        self.assertEqual(receiver.stat().st_mode & 0o7777, 0o600)

    def test_legacy_manifest_without_metadata_records_still_restores_state(self):
        archive = self._capture_and_seal()
        manifest_path = self.backup / state.MANIFEST_NAME
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest.pop("metadata_records")
        manifest_path.write_text(json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n",
                                 encoding="utf-8")
        manifest_path.chmod(0o600)
        conf = self.root / "etc/server-dashboard.conf"
        conf.write_text("changed\n", encoding="utf-8")
        state.restore_persistent_state(self.root, self.backup, archive, root_prefix=True)
        state.restore_metadata(self.root, self.backup, root_prefix=True)
        self.assertEqual(conf.read_text(encoding="utf-8"), "DASHBOARD_ALLOWED_NETWORKS=127.0.0.0/8\n")
        self.assertEqual(conf.stat().st_mode & 0o7777, 0o640)

    @unittest.skipUnless(os.geteuid() == 0, "cambiar propietario requiere UID 0")
    def test_rollback_restores_non_root_owner_and_group(self):
        archive_path = self.backup / "panel-backup.tar.gz"
        receiver = self.root / "usr/local/sbin/spanish-empire-panel-fleet-receiver"
        os.chown(receiver, 12345, 54321)
        os.chmod(receiver, 0o750)
        state.capture_state(self.root, self.backup, root_prefix=True)
        with tarfile.open(archive_path, "w:gz") as tar:
            for rel in state.BACKUP_PATHS:
                path = self.root / rel
                if path.exists() or path.is_symlink():
                    tar.add(path, arcname=rel, recursive=True)
        archive_path.chmod(0o600)
        state.seal_backup(self.backup, archive_path)
        os.chown(receiver, 0, 0)
        receiver.chmod(0o700)
        state.restore_metadata(self.root, self.backup, root_prefix=True)
        info = receiver.stat()
        self.assertEqual((info.st_uid, info.st_gid, info.st_mode & 0o7777), (12345, 54321, 0o750))


class InstallerV1051CompatibilityTests(unittest.TestCase):
    VERSION = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))["version"]

    def installer(self) -> pathlib.Path:
        return pathlib.Path(os.environ.get(
            "MIURA_INSTALLER_PATH", ROOT / "install-spanish-empire-panel.sh")).resolve()

    def run_installer(self, installer: pathlib.Path, prefix: pathlib.Path, *args, ok=True, env=None):
        merged = os.environ.copy()
        merged["MIURA_ROOT_PREFIX"] = str(prefix)
        merged.update(env or {})
        result = subprocess.run(["bash", str(installer), *args], cwd=ROOT, env=merged,
                                capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(result.returncode == 0, ok,
                         f"{installer.name} {args}:\n{result.stdout}\n{result.stderr}")
        return result

    def test_loopback_only_legacy_install_gets_explicit_loopback_acl_and_rolls_back(self):
        legacy = ROOT / "dist/install-spanish-empire-panel-v1.0.39.sh"
        self.assertTrue(legacy.is_file())
        with tempfile.TemporaryDirectory(prefix="miura-v1051-loopback-") as temp:
            prefix = pathlib.Path(temp) / "root"
            self.run_installer(legacy, prefix, "--demo")
            conf = prefix / "etc/server-dashboard.conf"
            old_conf = conf.read_text(encoding="utf-8")
            self.assertNotIn("DASHBOARD_ALLOWED_NETWORKS=", old_conf)

            self.run_installer(self.installer(), prefix, "--upgrade")
            upgraded = conf.read_text(encoding="utf-8")
            self.assertEqual(upgraded.count("DASHBOARD_ALLOWED_NETWORKS="), 1)
            self.assertIn("DASHBOARD_ALLOWED_NETWORKS=127.0.0.0/8\n", upgraded)
            self.assertEqual(json.loads((prefix / "var/www/server-dashboard/version.json").read_text())["version"],
                             self.VERSION)

            self.run_installer(self.installer(), prefix, "--rollback")
            self.assertEqual(conf.read_text(encoding="utf-8"), old_conf)
            self.assertEqual(json.loads((prefix / "var/www/server-dashboard/version.json").read_text())["version"],
                             "1.0.39")

    def test_interrupted_upgrade_restores_helper_mode_and_xattr(self):
        legacy = ROOT / "dist/install-spanish-empire-panel-v1.0.43.sh"
        self.assertTrue(legacy.is_file())
        with tempfile.TemporaryDirectory(prefix="miura-v1051-interrupted-") as temp:
            prefix = pathlib.Path(temp) / "root"
            self.run_installer(legacy, prefix, "--demo")
            receiver = prefix / "usr/local/sbin/spanish-empire-panel-fleet-receiver"
            conf = prefix / "etc/server-dashboard.conf"
            os.setxattr(receiver, "user.miura_fixture", b"preserved")
            acl = posix_acl_bytes()
            os.setxattr(receiver, "system.posix_acl_access", acl)
            os.setxattr(conf, "user.miura_conf_fixture", b"config-preserved")
            os.setxattr(conf, "system.posix_acl_access", acl)
            before_conf = conf.read_bytes()
            before_conf_mode = conf.stat().st_mode & 0o7777
            before_mode = receiver.stat().st_mode & 0o7777
            self.assertEqual(receiver.stat().st_mode & 0o7777, before_mode)

            result = self.run_installer(self.installer(), prefix, "--upgrade", ok=False,
                                        env={"MIURA_TEST_FAIL_AFTER_WEB_COMMIT": "1"})
            self.assertIn("Fallo de prueba", result.stderr)
            self.assertEqual(json.loads((prefix / "var/www/server-dashboard/version.json").read_text())["version"],
                             "1.0.43")
            self.assertEqual(receiver.stat().st_mode & 0o7777, before_mode)
            self.assertEqual(os.getxattr(receiver, "user.miura_fixture"), b"preserved")
            self.assertEqual(os.getxattr(receiver, "system.posix_acl_access"), acl)
            self.assertEqual(conf.read_bytes(), before_conf)
            self.assertEqual(conf.stat().st_mode & 0o7777, before_conf_mode)
            self.assertEqual(os.getxattr(conf, "user.miura_conf_fixture"), b"config-preserved")
            self.assertEqual(os.getxattr(conf, "system.posix_acl_access"), acl)

    def test_failure_after_config_update_does_not_clobber_restored_config_metadata(self):
        legacy = ROOT / "dist/install-spanish-empire-panel-v1.0.43.sh"
        self.assertTrue(legacy.is_file())
        with tempfile.TemporaryDirectory(prefix="miura-v1051-config-cleanup-") as temp:
            prefix = pathlib.Path(temp) / "root"
            self.run_installer(legacy, prefix, "--demo")
            conf = prefix / "etc/server-dashboard.conf"
            acl = posix_acl_bytes()
            os.setxattr(conf, "user.miura_conf_fixture", b"config-preserved")
            os.setxattr(conf, "system.posix_acl_access", acl)
            before_conf = conf.read_bytes()
            before_conf_mode = conf.stat().st_mode & 0o7777
            # A foreign unit conflict is detected after the configuration
            # update step, exercising the automatic rollback cleanup path.
            trigger = prefix / "etc/systemd/system/server-dashboard-admin-update-trigger.socket"
            trigger.write_text("[Unit]\nDescription=foreign conflict fixture\n", encoding="utf-8")
            trigger.chmod(0o644)
            result = self.run_installer(self.installer(), prefix, "--upgrade", ok=False)
            self.assertIn("colisión ajena", result.stderr)
            self.assertEqual(conf.read_bytes(), before_conf)
            self.assertEqual(conf.stat().st_mode & 0o7777, before_conf_mode)
            self.assertEqual(os.getxattr(conf, "user.miura_conf_fixture"), b"config-preserved")
            self.assertEqual(os.getxattr(conf, "system.posix_acl_access"), acl)
            self.assertEqual(json.loads((prefix / "var/www/server-dashboard/version.json").read_text())["version"],
                             "1.0.43")


if __name__ == "__main__":
    unittest.main()
