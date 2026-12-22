"""Regression tests using authentic published v1.0.35 and v1.0.43 artifacts.

No version.json rewriting impersonates unavailable historical installers.
"""

import json
import io
import hashlib
import os
from pathlib import Path, PurePosixPath
import subprocess
import stat
import tempfile
import tarfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))["version"]
INSTALLER = Path(os.environ.get(
    "MIURA_INSTALLER_PATH",
    ROOT / "dist" / "install-spanish-empire-panel-v1.0.43.sh",
)).resolve()
LEGACY_INSTALLER = ROOT / "dist" / "install-spanish-empire-panel-v1.0.35.sh"
LEGACY_UNIT = """[Unit]
Description=Actualizar Miura Panel local, solicitado por administrador HTTPS
After=network-online.target

[Service]
Type=oneshot
User=root
ExecStart=/usr/local/sbin/spanish-empire-panel-update --fleet-apply
TimeoutStartSec=1500
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=false
"""
KNOWN_UNIT = """[Unit]
Description=Miura Panel admin-triggered local update
After=network.target

[Service]
Type=oneshot
User=root
UMask=0027
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
Environment=MIURA_TEST_UPDATE_CA=/var/lib/server-dashboard/test-update-fixture/ca.pem
ExecStart=/usr/bin/python3 /usr/local/sbin/spanish-empire-panel-update --fleet-apply
"""


class LegacyUpgradeCompatibilityTests(unittest.TestCase):
    @staticmethod
    def snapshot_tree(root):
        snapshot = {}
        for path in [root, *root.rglob("*")]:
            info = path.lstat()
            kind = stat.S_IFMT(info.st_mode)
            record = [kind, info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)]
            if stat.S_ISLNK(info.st_mode):
                record.append(os.readlink(path))
            elif stat.S_ISREG(info.st_mode):
                content = path.read_bytes()
                record.extend((len(content), hashlib.sha256(content).hexdigest()))
            snapshot[str(path.relative_to(root))] = tuple(record)
        return snapshot

    def test_web_commit_failure_hook_requires_explicit_root_prefix_harness(self):
        source = (ROOT / "install-spanish-empire-panel.sh").read_text(encoding="utf-8")
        self.assertIn(
            'if [[ -n "$ROOT_PREFIX" && "${MIURA_TEST_FAIL_AFTER_WEB_COMMIT:-0}" == 1 ]]; then',
            source,
        )

    def run_installer(self, installer, prefix, *args, success=True, extra_env=None):
        env = os.environ.copy()
        env["MIURA_ROOT_PREFIX"] = str(prefix)
        env.update(extra_env or {})
        result = subprocess.run(
            ["bash", str(installer), *args], cwd=ROOT, env=env,
            capture_output=True, text=True, timeout=90, check=False,
        )
        self.assertEqual(result.returncode == 0, success,
                         f"{args}:\n{result.stdout}\n{result.stderr}")
        return result

    def base_install(self, parent):
        prefix = parent / "root"
        self.run_installer(LEGACY_INSTALLER, prefix, "--demo")
        self.assertEqual(json.loads((prefix / "var/www/server-dashboard/version.json").read_text())["version"], "1.0.35")
        return prefix

    def test_published_v1035_unit_profile_migrates_to_hardened_template(self):
        with tempfile.TemporaryDirectory(prefix="miura-legacy-unit-") as temporary:
            prefix = self.base_install(Path(temporary))
            self.assertEqual(json.loads((prefix / "var/www/server-dashboard/version.json").read_text())["version"], "1.0.35")
            unit = prefix / "etc/systemd/system/server-dashboard-admin-local-update.service"
            unit.parent.mkdir(parents=True, exist_ok=True)
            unit.write_text(LEGACY_UNIT, encoding="utf-8")
            unit.chmod(0o644)

            self.run_installer(INSTALLER, prefix, "--upgrade")
            installed = unit.read_text(encoding="utf-8")
            self.assertIn("ProtectHome=true", installed)
            self.assertIn("ExecStart=/usr/bin/python3 /usr/local/sbin/spanish-empire-panel-update --fleet-apply", installed)
            self.assertNotIn("ProtectHome=false", installed)
            self.assertIn("TimeoutStartSec=1500", installed)
            self.assertEqual(json.loads((prefix / "var/www/server-dashboard/version.json").read_text())["version"], CURRENT_VERSION)

    def test_deleted_web_cwd_reproduces_getcwd_failure_and_service_uses_absolute_web_root(self):
        with tempfile.TemporaryDirectory(prefix="miura-deleted-cwd-") as temporary:
            old_tree = Path(temporary) / "tree"
            old_tree.mkdir()
            ready = subprocess.Popen(
                ["python3", "-c",
                 "import os,sys; print('ready', flush=True); sys.stdin.readline(); "
                 "exec('try:\\n print(os.getcwd())\\nexcept FileNotFoundError:\\n print(\"GETCWD_FILE_NOT_FOUND\")')"],
                cwd=old_tree, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True,
            )
            self.assertEqual(ready.stdout.readline().strip(), "ready")
            old_tree.rename(Path(temporary) / "swap-tree")
            (Path(temporary) / "swap-tree").rename(old_tree)
            import shutil
            shutil.rmtree(old_tree)
            ready.stdin.write("\\n")
            ready.stdin.flush()
            stdout, stderr = ready.communicate(timeout=5)
            self.assertEqual(ready.returncode, 0, stderr)
            self.assertIn("GETCWD_FILE_NOT_FOUND", stdout)

        source = (ROOT / "live.py").read_text(encoding="utf-8")
        self.assertIn("directory=str(WEB_DIR)", source)
        self.assertNotIn("os.chdir(WEB_DIR)", source)
        installer = (ROOT / "install-spanish-empire-panel.sh").read_text(encoding="utf-8")
        web_unit = installer.split("Description=Miura Panel read-only web interface", 1)[1].split("EOF", 1)[0]
        self.assertNotIn("WorkingDirectory=", web_unit)

    def test_published_v1043_partial_tree_recovers_with_target_installer(self):
        with tempfile.TemporaryDirectory(prefix="miura-partial-v1043-") as temporary:
            prefix = self.base_install(Path(temporary))
            web = prefix / "var/www/server-dashboard"
            version_file = web / "version.json"
            v1043 = ROOT / "dist/install-spanish-empire-panel-v1.0.43.sh"
            self.run_installer(v1043, prefix, "--upgrade")
            self.assertEqual(json.loads(version_file.read_text())["version"], "1.0.43")
            (web / "index.html").unlink()
            self.assertFalse((web / "index.html").exists())

            self.run_installer(INSTALLER, prefix, "--upgrade")

            self.assertEqual(json.loads(version_file.read_text())["version"], CURRENT_VERSION)
            self.assertTrue((web / "index.html").is_file())
            self.assertTrue((web / "live.py").is_file())

    def test_exact_legacy_uninstall_symlink_survives_upgrade_and_rollback(self):
        with tempfile.TemporaryDirectory(prefix="miura-legacy-uninstall-link-") as temporary:
            prefix = self.base_install(Path(temporary))
            bin_dir = prefix / "usr/local/sbin"
            target = bin_dir / "uninstall-server-dashboard.sh"
            target.write_text("#!/bin/sh\nprintf 'legacy uninstall fixture\\n'\n", encoding="utf-8")
            target.chmod(0o755)
            alias = bin_dir / "miura-panel-uninstall"
            alias.symlink_to(target.name)
            before = target.read_bytes()

            self.run_installer(INSTALLER, prefix, "--upgrade")
            self.assertTrue(alias.is_file() and not alias.is_symlink())
            self.assertEqual(target.read_bytes(), before)
            self.run_installer(INSTALLER, prefix, "--rollback")

            self.assertTrue(alias.is_symlink())
            self.assertEqual(os.readlink(alias), "uninstall-server-dashboard.sh")
            self.assertEqual(target.read_bytes(), before)
            self.assertEqual(json.loads((prefix / "var/www/server-dashboard/version.json").read_text())["version"], "1.0.35")

    def test_unknown_unit_and_external_uninstall_link_fail_before_backup_or_payload_change(self):
        for kind in ("unknown-unit", "external-link"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory(prefix="miura-legacy-preflight-") as temporary:
                prefix = self.base_install(Path(temporary))
                web = prefix / "var/www/server-dashboard"
                data = web / "data.json"
                data.write_text('{"sentinel":"preflight"}\n', encoding="utf-8")
                before_data = data.read_bytes()
                latest = prefix / "var/backups/server-dashboard/latest"
                before_latest = latest.read_bytes()
                backup_count = len(list((prefix / "var/backups/server-dashboard").glob("20*")))
                if kind == "unknown-unit":
                    unit = prefix / "etc/systemd/system/server-dashboard-admin-local-update.service"
                    unit.parent.mkdir(parents=True, exist_ok=True)
                    unit.write_text(LEGACY_UNIT.replace("--fleet-apply", "--arbitrary-command"), encoding="utf-8")
                    unit.chmod(0o644)
                else:
                    alias = prefix / "usr/local/sbin/miura-panel-uninstall"
                    alias.symlink_to("../../etc/passwd")

                result = self.run_installer(INSTALLER, prefix, "--upgrade", success=False)

                self.assertIn("cambios ajenos" if kind == "unknown-unit" else "destino no permitido", result.stderr)
                self.assertEqual(json.loads((web / "version.json").read_text())["version"], "1.0.35")
                self.assertEqual(data.read_bytes(), before_data)
                self.assertEqual(latest.read_bytes(), before_latest)
                self.assertEqual(len(list((prefix / "var/backups/server-dashboard").glob("20*"))), backup_count)

    def test_rollback_rejects_traversal_links_special_nodes_and_hardlinks_before_mutation(self):
        for kind in ("traversal", "absolute", "external-symlink", "absolute-link", "fifo", "device", "socket", "hardlink", "pax-path", "pax-linkpath", "pax-global-path", "pax-global-linkpath", "duplicate", "special-mode", "gnu-sparse", "oversized-sparse"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory(prefix="miura-legacy-archive-") as temporary:
                prefix = self.base_install(Path(temporary))
                self.run_installer(INSTALLER, prefix, "--upgrade")
                web = prefix / "var/www/server-dashboard"
                version = web / "version.json"
                before_version = version.read_bytes()
                before_meta = (version.stat().st_uid, version.stat().st_gid, version.stat().st_mode & 0o7777)
                unit = prefix / "etc/systemd/system/server-dashboard-admin-local-update.service"
                before_unit = unit.read_bytes()
                backup_dir = Path((prefix / "var/backups/server-dashboard/latest").read_text().strip())
                archive = backup_dir / "panel-backup.tar.gz"
                replacement = backup_dir / "tampered.tar.gz"
                tamper_name = "usr/local/sbin/spanish-empire-panel-update"
                bad = tarfile.TarInfo(tamper_name)
                payload = None
                if kind == "traversal":
                    bad.name = "../../etc/passwd"
                    bad.type = tarfile.REGTYPE
                    bad.size = 1
                    payload = io.BytesIO(b"x")
                elif kind == "external-symlink":
                    bad.type = tarfile.SYMTYPE
                    bad.linkname = "../../etc/passwd"
                elif kind == "absolute-link":
                    bad.type = tarfile.SYMTYPE
                    bad.linkname = "/etc/passwd"
                elif kind == "fifo":
                    bad.type = tarfile.FIFOTYPE
                elif kind == "device":
                    bad.type = tarfile.CHRTYPE
                    bad.devmajor = 1
                    bad.devminor = 3
                elif kind == "socket":
                    bad.type = b"s"
                elif kind == "absolute":
                    bad.name = "/etc/passwd"
                    bad.type = tarfile.REGTYPE
                elif kind == "pax-path":
                    bad.type = tarfile.REGTYPE
                    bad.pax_headers = {"path": "../../etc/passwd"}
                elif kind == "pax-linkpath":
                    bad.type = tarfile.SYMTYPE
                    bad.linkname = "uninstall-server-dashboard.sh"
                    bad.pax_headers = {"linkpath": "../../etc/passwd"}
                elif kind == "pax-global-linkpath":
                    bad.type = tarfile.SYMTYPE
                    bad.linkname = "uninstall-server-dashboard.sh"
                elif kind == "special-mode":
                    bad.type = tarfile.REGTYPE
                    bad.mode = 0o4755
                    bad.size = 1
                    payload = io.BytesIO(b"x")
                elif kind == "duplicate":
                    bad.name = tamper_name
                    bad.type = tarfile.REGTYPE
                    bad.size = 1
                    payload = io.BytesIO(b"duplicate-original")
                else:
                    bad.type = tarfile.LNKTYPE
                    bad.linkname = "../../etc/passwd"
                bad_name = bad.name
                if kind in ("gnu-sparse", "oversized-sparse"):
                    sparse_path = Path(temporary) / "logical-sparse"
                    logical_size = 1_073_741_825 if kind == "oversized-sparse" else 536_870_913
                    with sparse_path.open("wb") as sparse_file:
                        sparse_file.truncate(logical_size)
                        if kind == "gnu-sparse":
                            sparse_file.seek(logical_size - 1)
                            sparse_file.write(b"x")
                    self.assertLessEqual(sparse_path.stat().st_blocks * 512, 8192)
                    sparse_root = Path(temporary) / "sparse-root/var/www/server-dashboard"
                    sparse_root.mkdir(parents=True)
                    sparse_target = sparse_root / "data.json"
                    with sparse_target.open("wb") as sparse_file:
                        sparse_file.truncate(logical_size)
                        if kind == "gnu-sparse":
                            sparse_file.seek(logical_size - 1); sparse_file.write(b"x")
                    subprocess.run(["tar", "--sparse", "-czf", str(replacement), "-C",
                                    str(Path(temporary) / "sparse-root"), "var/www/server-dashboard/data.json"], check=True)
                elif kind.startswith("pax-global-"):
                    key, value = (("path", "../../etc/passwd") if kind == "pax-global-path"
                                  else ("linkpath", "/etc/passwd"))
                    with tarfile.open(replacement, "w:gz", format=tarfile.PAX_FORMAT,
                                      pax_headers={key: value}) as output:
                        output.addfile(bad, payload)
                elif kind not in ("gnu-sparse", "oversized-sparse"):
                    with tarfile.open(archive, "r:gz") as source, tarfile.open(replacement, "w:gz", format=tarfile.PAX_FORMAT) as output:
                        for member in source.getmembers():
                            if member.name == tamper_name:
                                output.addfile(bad, payload)
                            elif member.isfile():
                                output.addfile(member, source.extractfile(member))
                            else:
                                output.addfile(member)
                        if kind == "duplicate":
                            duplicate = tarfile.TarInfo("usr/local/sbin/./spanish-empire-panel-update")
                            duplicate.type = tarfile.REGTYPE
                            duplicate.size = 1
                            output.addfile(duplicate, io.BytesIO(b"x"))
                replacement.replace(archive)
                archive.chmod(0o600)
                manifest_path = backup_dir / "rollback-state.json"
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                manifest["archive_sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
                manifest_path.write_text(json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
                manifest_path.chmod(0o600)
                with tarfile.open(archive, "r:gz") as check_archive:
                    visible = check_archive.getmembers()
                    self.assertGreater(len(visible), 0)
                    if kind == "pax-global-path":
                        self.assertEqual(visible[0].name, "../../etc/passwd")
                    if kind == "pax-global-linkpath":
                        self.assertEqual(visible[0].linkname, "/etc/passwd")
                    if kind == "duplicate":
                        duplicate_names = [m.name for m in visible if "spanish-empire-panel-update" in m.name]
                        self.assertEqual(len(duplicate_names), 2)
                        self.assertNotEqual(duplicate_names[0], duplicate_names[1])
                        self.assertEqual([str(PurePosixPath(name)) for name in duplicate_names],
                                         [tamper_name, tamper_name])
                    if kind in ("gnu-sparse", "oversized-sparse"):
                        self.assertEqual(visible[0].size, logical_size)
                        self.assertTrue(visible[0].sparse)
                before_tree = self.snapshot_tree(prefix)

                rejected = self.run_installer(INSTALLER, prefix, "--rollback", success=False)
                if kind == "duplicate":
                    self.assertIn("rutas inseguras o duplicadas", rejected.stderr)
                if kind == "oversized-sparse":
                    self.assertIn("backup supera límites de tamaño", rejected.stderr)
                if kind == "gnu-sparse":
                    self.assertTrue(rejected.stderr.strip())

                self.assertEqual(self.snapshot_tree(prefix), before_tree)
                self.assertEqual(version.read_bytes(), before_version)
                self.assertEqual(unit.read_bytes(), before_unit)
                self.assertEqual((version.stat().st_uid, version.stat().st_gid, version.stat().st_mode & 0o7777),
                                 before_meta)
                self.assertEqual(json.loads(version.read_text())["version"], CURRENT_VERSION)

    def test_rollback_refuses_changed_legacy_uninstall_target_before_mutation(self):
        with tempfile.TemporaryDirectory(prefix="miura-legacy-target-changed-") as temporary:
            prefix = self.base_install(Path(temporary))
            bin_dir = prefix / "usr/local/sbin"
            target = bin_dir / "uninstall-server-dashboard.sh"
            target.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            target.chmod(0o755)
            alias = bin_dir / "miura-panel-uninstall"
            alias.symlink_to(target.name)
            self.run_installer(INSTALLER, prefix, "--upgrade")
            version = prefix / "var/www/server-dashboard/version.json"
            before_version = version.read_bytes()
            unit = prefix / "etc/systemd/system/server-dashboard-admin-local-update.service"
            before_unit = unit.read_bytes()
            target.write_text("#!/bin/sh\nexit 17\n", encoding="utf-8")

            result = self.run_installer(INSTALLER, prefix, "--rollback", success=False)

            self.assertIn("destino del alias legacy cambió", result.stderr)
            self.assertEqual(version.read_bytes(), before_version)
            self.assertEqual(unit.read_bytes(), before_unit)
            self.assertEqual(target.read_text(encoding="utf-8"), "#!/bin/sh\nexit 17\n")

    def test_automatic_rollback_before_and_after_web_commit_restores_legacy_state(self):
        for flag in ("MIURA_TEST_FAIL_AFTER_ROLLBACK_TRAP", "MIURA_TEST_FAIL_AFTER_WEB_COMMIT"):
            with self.subTest(flag=flag), tempfile.TemporaryDirectory(prefix="miura-legacy-autorevert-") as temporary:
                prefix = self.base_install(Path(temporary))
                unit = prefix / "etc/systemd/system/server-dashboard-admin-local-update.service"
                unit.parent.mkdir(parents=True, exist_ok=True)
                unit.write_text(LEGACY_UNIT, encoding="utf-8")
                unit.chmod(0o644)
                bin_dir = prefix / "usr/local/sbin"
                target = bin_dir / "uninstall-server-dashboard.sh"
                target.write_text("#!/bin/sh\nprintf 'legacy uninstall fixture\\n'\n", encoding="utf-8")
                target.chmod(0o755)
                alias = bin_dir / "miura-panel-uninstall"
                alias.symlink_to(target.name)
                data = prefix / "var/www/server-dashboard/data.json"
                data.write_text('{"sentinel":"automatic-rollback"}\n', encoding="utf-8")
                before_data = data.read_bytes()
                before_unit = unit.read_bytes()

                result = self.run_installer(INSTALLER, prefix, "--upgrade", success=False,
                                            extra_env={flag: "1"})

                self.assertIn("Fallo de prueba", result.stderr)
                self.assertEqual(json.loads((prefix / "var/www/server-dashboard/version.json").read_text())["version"], "1.0.35")
                self.assertEqual(data.read_bytes(), before_data)
                self.assertEqual(unit.read_bytes(), before_unit)
                self.assertTrue(alias.is_symlink())
                self.assertEqual(os.readlink(alias), "uninstall-server-dashboard.sh")
                self.assertEqual(target.read_text(encoding="utf-8"), "#!/bin/sh\nprintf 'legacy uninstall fixture\\n'\n")


if __name__ == "__main__":
    unittest.main()
