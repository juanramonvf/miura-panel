"""Fail-closed ACL migration and secret-safe rollback snapshot regression tests."""
from __future__ import annotations

import os
import pathlib
import shutil
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import upgrade_state as state


class UpgradeNetworkPolicyTests(unittest.TestCase):
    def config(self, text: str) -> pathlib.Path:
        temp = tempfile.TemporaryDirectory(prefix="miura-acl-preflight-")
        self.addCleanup(temp.cleanup)
        root = pathlib.Path(temp.name)
        (root / "etc").mkdir()
        (root / "etc/server-dashboard.conf").write_text(text, encoding="utf-8")
        return root

    def test_explicit_acl_is_recognized_without_expansion(self):
        root = self.config("DASHBOARD_HTTP_BIND_IP=100.64.2.3\nDASHBOARD_ALLOWED_NETWORKS=172.31.255.0/24,100.64.1.2/32\n")
        self.assertEqual(state.check_upgrade_network_policy(root), "explicit")

    def test_unknown_non_loopback_bind_fails_closed_before_mutation(self):
        root = self.config("DASHBOARD_BIND_IP=100.64.2.3\nDASHBOARD_TITLE=untouched\n")
        conf = root / "etc/server-dashboard.conf"
        before = conf.read_bytes()
        with self.assertRaises(state.NetworkPolicyUnknown):
            state.check_upgrade_network_policy(root)
        self.assertEqual(conf.read_bytes(), before)

    def test_loopback_only_legacy_install_is_safe_without_acl(self):
        root = self.config("DASHBOARD_BIND_IP=127.0.0.1\n")
        self.assertEqual(state.check_upgrade_network_policy(root), "loopback-only")

    def test_duplicate_empty_invalid_or_too_broad_cidr_is_rejected(self):
        for config in (
            "DASHBOARD_ALLOWED_NETWORKS=172.31.255.0/24\nDASHBOARD_ALLOWED_NETWORKS=10.0.0.0/8\n",
            "DASHBOARD_ALLOWED_NETWORKS=192.168.1.0/24,\n",
            "DASHBOARD_ALLOWED_NETWORKS=not-a-network\n",
            "DASHBOARD_ALLOWED_NETWORKS=0.0.0.0/0\n",
        ):
            with self.subTest(config=config):
                root = self.config(config)
                with self.assertRaises(state.UpgradeStateError):
                    state.check_upgrade_network_policy(root)


class RollbackStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="miura-rollback-state-")
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name) / "root"
        self.root.mkdir()
        self.backup = pathlib.Path(self.temp.name) / "backup"
        self.backup.mkdir(mode=0o700)
        self.etc = self.root / "etc"
        self.units = self.etc / "systemd/system"
        self._file("etc/server-dashboard.conf", b"DASHBOARD_ALLOWED_NETWORKS=172.31.255.0/24\n", 0o640)
        self._file("etc/spanish-empire-panel/admin.json", b'{"user":"fixture"}\n', 0o600)
        self._file("etc/spanish-empire-panel/admin.crt", b"dummy certificate, not a credential\n", 0o400)
        self._file("etc/spanish-empire-panel/admin.key", b"dummy private-key fixture\n", 0o400)
        prefs = self.root / "var/lib/server-dashboard/preferences"
        prefs.mkdir(parents=True)
        prefs.chmod(0o2770)
        (prefs / "preferences.json").write_bytes(b'{"selected":"lan"}\n')
        (prefs / "preferences.json").chmod(0o640)
        self._file("var/lib/spanish-empire-panel-admin/targets.json", b'[]\n', 0o600)
        self._file("var/lib/spanish-empire-panel-admin/id_ed25519", b"dummy SSH private key fixture\n", 0o600)
        self._file("var/lib/spanish-empire-panel-admin/known_hosts", b"fixture ssh-ed25519 AAAA\n", 0o600)
        self._file("etc/systemd/system/server-dashboard-collect.service", b"[Service]\nType=oneshot\n", 0o644)
        self._file("etc/systemd/system/server-dashboard-collect.timer", b"[Timer]\nOnBootSec=1m\n", 0o644)
        self._file("etc/systemd/system/server-dashboard-collector.service", b"[Service]\nType=oneshot\n", 0o644)
        self._file("etc/systemd/system/server-dashboard-collector.timer", b"[Timer]\nOnBootSec=2m\n", 0o644)
        wants = self.units / "timers.target.wants"
        wants.mkdir(parents=True)
        (wants / "server-dashboard-collect.timer").symlink_to("../server-dashboard-collect.timer")
        service_wants = self.units / "multi-user.target.wants"
        service_wants.mkdir(parents=True)
        (service_wants / "server-dashboard-collect.service").symlink_to("../server-dashboard-collect.service")

    def _file(self, rel: str, data: bytes, mode: int):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(mode)
        return path

    def _archive(self):
        archive = self.backup / "panel-backup.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            for rel in state.BACKUP_PATHS:
                path = self.root / rel
                if path.exists() or path.is_symlink():
                    tar.add(path, arcname=rel, recursive=True)
        archive.chmod(0o600)
        return archive

    def test_secret_config_preferences_keys_modes_and_legacy_timer_restore(self):
        state.capture_state(self.root, self.backup, root_prefix=True)
        archive = self._archive()
        state.seal_backup(self.backup, archive)
        state.verify_backup(self.backup, archive)

        for rel in (
            "etc/server-dashboard.conf", "etc/spanish-empire-panel/admin.json",
            "etc/spanish-empire-panel/admin.crt", "etc/spanish-empire-panel/admin.key",
            "var/lib/server-dashboard/preferences/preferences.json",
            "var/lib/spanish-empire-panel-admin/id_ed25519",
            "var/lib/spanish-empire-panel-admin/known_hosts",
        ):
            path = self.root / rel
            path.chmod(0o600)
            path.write_bytes(b"corrupt/update-only-state\n")
            path.chmod(0o644)
        for unit in state.MANAGED_UNITS:
            path = self.units / unit
            if path.exists(): path.unlink()
        for target in ("timers.target.wants", "multi-user.target.wants"):
            link = self.units / target / "server-dashboard-collect.timer"
            if link.exists() or link.is_symlink(): link.unlink()
        (self.units / "timers.target.wants").mkdir(exist_ok=True)
        new_unit = self.units / "server-dashboard-collector.timer"
        new_unit.write_text("[Timer]\n", encoding="utf-8")
        (self.units / "timers.target.wants/server-dashboard-collector.timer").symlink_to("../server-dashboard-collector.timer")

        state.restore_persistent_state(self.root, self.backup, archive, root_prefix=True)
        state.restore_unit_states(self.root, self.backup, root_prefix=True)

        expected = {
            "etc/server-dashboard.conf": (b"DASHBOARD_ALLOWED_NETWORKS=172.31.255.0/24\n", 0o640),
            "etc/spanish-empire-panel/admin.json": (b'{"user":"fixture"}\n', 0o600),
            "etc/spanish-empire-panel/admin.crt": (b"dummy certificate, not a credential\n", 0o400),
            "etc/spanish-empire-panel/admin.key": (b"dummy private-key fixture\n", 0o400),
            "var/lib/server-dashboard/preferences/preferences.json": (b'{"selected":"lan"}\n', 0o640),
            "var/lib/spanish-empire-panel-admin/id_ed25519": (b"dummy SSH private key fixture\n", 0o600),
            "var/lib/spanish-empire-panel-admin/known_hosts": (b"fixture ssh-ed25519 AAAA\n", 0o600),
        }
        for rel, (content, mode) in expected.items():
            path = self.root / rel
            self.assertEqual(path.read_bytes(), content, rel)
            self.assertEqual(path.stat().st_mode & 0o7777, mode, rel)
            self.assertEqual(path.stat().st_uid, os.geteuid(), rel)
        legacy_link = self.units / "timers.target.wants/server-dashboard-collect.timer"
        self.assertTrue(legacy_link.is_symlink())
        self.assertEqual(os.readlink(legacy_link), "../server-dashboard-collect.timer")
        self.assertFalse((self.units / "timers.target.wants/server-dashboard-collector.timer").exists())
        prefs = self.root / "var/lib/server-dashboard/preferences"
        self.assertEqual(prefs.stat().st_mode & 0o7777, 0o2770)

    def test_tampered_archive_is_rejected_before_restore(self):
        state.capture_state(self.root, self.backup, root_prefix=True)
        archive = self._archive()
        state.seal_backup(self.backup, archive)
        target = self.root / "etc/server-dashboard.conf"
        target.write_text("sentinel\n", encoding="utf-8")
        with archive.open("ab") as stream:
            stream.write(b"tamper")
        with self.assertRaises(state.BackupIntegrityError):
            state.restore_persistent_state(self.root, self.backup, archive, root_prefix=True)
        self.assertEqual(target.read_text(encoding="utf-8"), "sentinel\n")


if __name__ == "__main__":
    unittest.main()
