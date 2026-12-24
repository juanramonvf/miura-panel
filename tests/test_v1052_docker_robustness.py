"""v1.0.52 Docker robustness regressions."""
from __future__ import annotations

import gzip
import hashlib
import importlib.util
import json
import os
import pathlib
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


updates = load_module("miura_docker_updates", "docker-updates.py")
action = load_module("miura_docker_action", "docker-action.py")
receiver = load_module("miura_fleet_receiver", "fleet-receiver.py")
fleet = load_module("miura_fleet", "fleet.py")
gateway = load_module("miura_fleet_docker", "fleet-docker.py")


class VersionClassificationTests(unittest.TestCase):
    def test_same_major_and_major_candidates_are_distinguished(self):
        same, overall = updates.choose_latest_versions(
            "1.2.3", ["1.2.4", "1.4.0", "2.0.0", "2.1.0"]
        )
        self.assertEqual(same, "1.4.0")
        self.assertEqual(overall, "2.1.0")

    def test_release_lookup_marks_new_major_as_manual(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = pathlib.Path(temp) / "backups.json"
            cfg.write_text(json.dumps({"containers": {}}), encoding="utf-8")
            row = {"name": "demo", "status": "Up", "image": "example/demo:1.2.3"}
            j = {
                "Config": {"Image": "example/demo:1.2.3", "Labels": {}},
                "State": {"Running": True},
            }
            with patch.dict(os.environ, {"MIURA_DOCKER_BACKUP_CONFIG": str(cfg)}), \
                    patch.object(updates, "local_image_info",
                                 return_value=(j, "example/demo:1.2.3", [], {})), \
                    patch.object(updates, "compose_source",
                                 return_value={"mode": "literal", "file": "/srv/demo/compose.yml",
                                               "value": "example/demo:1.2.3", "reason": None}), \
                    patch.object(updates, "skopeo_tags", return_value=["1.2.3", "1.2.4", "2.0.0"]), \
                    patch.object(updates, "skopeo_inspect",
                                 return_value={"Digest": "sha256:new", "Labels": {}, "Env": []}):
                result = updates.check_one(row)
        self.assertTrue(result["update"])
        self.assertFalse(result["actionable"])
        self.assertEqual(result["check"], "major")
        self.assertIn("mayor", result["reason"])

    def test_update_without_backup_plan_is_blocked(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = pathlib.Path(temp) / "backups.json"
            cfg.write_text(json.dumps({"containers": {}}), encoding="utf-8")
            row = {"name": "demo", "status": "Up", "image": "example/demo:latest"}
            j = {
                "Config": {"Image": "example/demo:latest", "Labels": {}},
                "State": {"Running": True},
            }
            with patch.dict(os.environ, {"MIURA_DOCKER_BACKUP_CONFIG": str(cfg)}), \
                    patch.object(updates, "local_image_info",
                                 return_value=(j, "example/demo:latest", ["example/demo@sha256:old"], {})), \
                    patch.object(updates, "compose_source",
                                 return_value={"mode": "literal", "file": "/srv/demo/compose.yml",
                                               "value": "example/demo:latest", "reason": None}), \
                    patch.object(updates, "skopeo_inspect",
                                 return_value={"Digest": "sha256:new", "Labels": {}, "Env": []}):
                result = updates.check_one(row)
        self.assertTrue(result["update"])
        self.assertFalse(result["actionable"])
        self.assertEqual(result["check"], "blocked")
        self.assertIn("backup", result["reason"].lower())

    def test_same_tag_digest_change_is_pull_only_and_requires_acknowledged_none(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = pathlib.Path(temp) / "backups.json"
            cfg.write_text(json.dumps({"containers": {
                "demo": {"strategy": "none", "acknowledge": True}
            }}), encoding="utf-8")
            row = {"name": "demo", "status": "Up", "image": "example/demo:latest"}
            j = {
                "Config": {"Image": "example/demo:latest", "Labels": {}},
                "State": {"Running": True},
            }
            with patch.dict(os.environ, {"MIURA_DOCKER_BACKUP_CONFIG": str(cfg)}), \
                    patch.object(updates, "local_image_info",
                                 return_value=(j, "example/demo:latest", ["example/demo@sha256:old"], {})), \
                    patch.object(updates, "compose_source",
                                 return_value={"mode": "literal", "file": "/srv/demo/compose.yml",
                                               "value": "example/demo:latest", "reason": None}), \
                    patch.object(updates, "skopeo_inspect",
                                 return_value={"Digest": "sha256:new", "Labels": {}, "Env": []}):
                result = updates.check_one(row)
        self.assertTrue(result["actionable"])
        self.assertEqual(result["action_mode"], "pull_only")
        self.assertTrue(result["bulk_allowed"])
        self.assertIn("digest nuevo", result["reason"])

    def test_stopped_container_is_manual_not_bulk(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = pathlib.Path(temp) / "backups.json"
            cfg.write_text(json.dumps({"containers": {
                "demo": {"strategy": "none", "acknowledge": True}
            }}), encoding="utf-8")
            row = {"name": "demo", "status": "Exited (0)", "image": "example/demo:latest"}
            j = {
                "Config": {"Image": "example/demo:latest", "Labels": {}},
                "State": {"Running": False},
            }
            with patch.dict(os.environ, {"MIURA_DOCKER_BACKUP_CONFIG": str(cfg)}), \
                    patch.object(updates, "local_image_info",
                                 return_value=(j, "example/demo:latest", ["example/demo@sha256:old"], {})), \
                    patch.object(updates, "compose_source",
                                 return_value={"mode": "literal", "file": "/srv/demo/compose.yml",
                                               "value": "example/demo:latest", "reason": None}), \
                    patch.object(updates, "skopeo_inspect",
                                 return_value={"Digest": "sha256:new", "Labels": {}, "Env": []}):
                result = updates.check_one(row)
        self.assertTrue(result["actionable"])
        self.assertFalse(result["bulk_allowed"])
        self.assertIn("detenido", result["reason"])


class RetryBudgetTests(unittest.TestCase):
    def test_transient_429_is_retried_bounded(self):
        calls = []
        def fake_run(cmd, timeout=45):
            calls.append((cmd, timeout))
            if len(calls) == 1:
                return 1, "", "429 Too Many Requests"
            return 0, "{}", ""
        with patch.object(updates, "run", side_effect=fake_run), \
                patch.object(updates.time, "sleep", return_value=None), \
                patch.object(updates, "_deadline", None), \
                patch.object(updates, "_net_retries", 2):
            rc, out, err = updates.run_retry(["skopeo"], timeout=3)
        self.assertEqual(rc, 0)
        self.assertEqual(len(calls), 2)

    def test_expired_deadline_skips_command(self):
        calls = []
        with patch.object(updates, "run", side_effect=lambda *a, **k: calls.append(a)), \
                patch.object(updates, "_deadline", 0.0):
            rc, _out, err = updates.run_retry(["skopeo"], timeout=3)
        self.assertEqual(rc, 124)
        self.assertIn("límite", err)
        self.assertEqual(calls, [])


class ComposeEnvironmentTests(unittest.TestCase):
    def test_external_env_file_is_passed_to_compose(self):
        with tempfile.TemporaryDirectory() as temp:
            base = pathlib.Path(temp)
            project = base / "project"
            project.mkdir()
            config = base / "server-dashboard.conf"
            config.write_text(f'DASHBOARD_COMPOSE_ROOTS="{base}"\n', encoding="utf-8")
            env_file = base / "external.env"
            env_file.write_text("TAG=1\n", encoding="utf-8")
            compose = project / "compose.yaml"
            compose.write_text("services:\n  demo:\n    image: example/demo:1\n", encoding="utf-8")
            labels = {
                "com.docker.compose.project": "demo",
                "com.docker.compose.service": "demo",
                "com.docker.compose.project.working_dir": str(project),
                "com.docker.compose.project.config_files": str(compose),
                "com.docker.compose.project.environment_file": str(env_file),
            }
            inspect = {"Config": {"Image": "example/demo:1", "Labels": labels},
                       "State": {"Running": True}}
            with patch.object(action, "CONFIG_FILE", config), \
                    patch.object(action, "docker_inspect", return_value=inspect), \
                    patch.object(action, "run", return_value=(0, "demo\n")):
                info = action.compose_info("demo")
        self.assertIn("--env-file", info["base"])
        self.assertIn(str(env_file.resolve()), info["base"])
        self.assertEqual(info["env_files"], [str(env_file.resolve())])

    def test_env_file_outside_allowed_roots_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp, tempfile.TemporaryDirectory() as outside:
            base = pathlib.Path(temp)
            project = base / "project"
            project.mkdir()
            config = base / "server-dashboard.conf"
            config.write_text(f'DASHBOARD_COMPOSE_ROOTS="{base}"\n', encoding="utf-8")
            env_file = pathlib.Path(outside) / "external.env"
            env_file.write_text("TAG=1\n", encoding="utf-8")
            compose = project / "compose.yaml"
            compose.write_text("services:\n  demo:\n    image: example/demo:1\n", encoding="utf-8")
            labels = {
                "com.docker.compose.project": "demo",
                "com.docker.compose.service": "demo",
                "com.docker.compose.project.working_dir": str(project),
                "com.docker.compose.project.config_files": str(compose),
                "com.docker.compose.project.environment_file": str(env_file),
            }
            inspect = {"Config": {"Image": "example/demo:1", "Labels": labels},
                       "State": {"Running": True}}
            with patch.object(action, "CONFIG_FILE", config), \
                    patch.object(action, "docker_inspect", return_value=inspect):
                with self.assertRaisesRegex(RuntimeError, "environment_file fuera de rutas"):
                    action.compose_info("demo")

    def test_compose_rejects_invalid_project_or_service_and_dotenv_symlink(self):
        with tempfile.TemporaryDirectory() as temp, tempfile.TemporaryDirectory() as outside:
            base = pathlib.Path(temp)
            project = base / "project"
            project.mkdir()
            config = base / "server-dashboard.conf"
            config.write_text(f'DASHBOARD_COMPOSE_ROOTS="{base}"\n', encoding="utf-8")
            compose = project / "compose.yaml"
            compose.write_text("services:\n  demo:\n    image: example/demo:1\n", encoding="utf-8")
            labels = {
                "com.docker.compose.project": "demo",
                "com.docker.compose.service": "demo",
                "com.docker.compose.project.working_dir": str(project),
                "com.docker.compose.project.config_files": str(compose),
            }
            inspect = {"Config": {"Image": "example/demo:1", "Labels": labels},
                       "State": {"Running": True}}
            with patch.object(action, "CONFIG_FILE", config), \
                    patch.object(action, "docker_inspect", return_value=inspect):
                for key, bad in (("com.docker.compose.project", "../escape"),
                                 ("com.docker.compose.service", "demo;id")):
                    bad_labels = dict(labels)
                    bad_labels[key] = bad
                    bad_inspect = {"Config": {"Image": "example/demo:1", "Labels": bad_labels},
                                   "State": {"Running": True}}
                    with patch.object(action, "docker_inspect", return_value=bad_inspect):
                        with self.assertRaisesRegex(RuntimeError, "proyecto o servicio Compose inválido"):
                            action.compose_info("demo")
                secret = pathlib.Path(outside) / "secret.env"
                secret.write_text("TOKEN=secret\n", encoding="utf-8")
                (project / ".env").symlink_to(secret)
                with self.assertRaisesRegex(RuntimeError, "enlace simbólico"):
                    action.compose_info("demo")
                (project / ".env").unlink()
                external = pathlib.Path(outside) / "external-compose.yml"
                external.write_text("services:\n  demo:\n    image: example/demo:1\n", encoding="utf-8")
                compose.unlink()
                compose.symlink_to(external)
                with self.assertRaisesRegex(RuntimeError, "compose file fuera del proyecto"):
                    action.compose_info("demo")

    def test_external_env_file_symlink_outside_allowed_roots_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp, tempfile.TemporaryDirectory() as outside:
            base = pathlib.Path(temp)
            project = base / "project"
            project.mkdir()
            config = base / "server-dashboard.conf"
            config.write_text(f'DASHBOARD_COMPOSE_ROOTS="{base}"\n', encoding="utf-8")
            secret = pathlib.Path(outside) / "secret.env"
            secret.write_text("TOKEN=secret\n", encoding="utf-8")
            link = base / "linked.env"
            link.symlink_to(secret)
            compose = project / "compose.yaml"
            compose.write_text("services:\n  demo:\n    image: example/demo:1\n", encoding="utf-8")
            labels = {
                "com.docker.compose.project": "demo",
                "com.docker.compose.service": "demo",
                "com.docker.compose.project.working_dir": str(project),
                "com.docker.compose.project.config_files": str(compose),
                "com.docker.compose.project.environment_file": str(link),
            }
            inspect = {"Config": {"Image": "example/demo:1", "Labels": labels},
                       "State": {"Running": True}}
            with patch.object(action, "CONFIG_FILE", config), \
                    patch.object(action, "docker_inspect", return_value=inspect):
                with self.assertRaisesRegex(RuntimeError, "environment_file fuera de rutas"):
                    action.compose_info("demo")


class BackupTests(unittest.TestCase):
    def test_database_backup_rejects_option_like_identifiers(self):
        with tempfile.TemporaryDirectory() as temp:
            base = pathlib.Path(temp)
            cfg = base / "backups.json"
            cfg.write_text(json.dumps({"containers": {
                "demo": {"strategy": "mariadb", "database": "--result-file=/tmp/x",
                         "user": "dump"}
            }}), encoding="utf-8")
            with patch.dict(os.environ, {
                "MIURA_DOCKER_BACKUP_CONFIG": str(cfg),
                "MIURA_DOCKER_BACKUP_DIR": str(base / "backups"),
            }):
                with self.assertRaisesRegex(RuntimeError, "requiere database"):
                    action.prepare_update_backup("demo", "jobfixture")

    def test_sqlite_backup_is_consistent_and_manifested(self):
        with tempfile.TemporaryDirectory() as temp:
            base = pathlib.Path(temp)
            data = base / "data"
            data.mkdir()
            db = data / "service.db"
            conn = sqlite3.connect(db)
            conn.execute("create table items(id integer primary key, value text)")
            conn.execute("insert into items(value) values ('a'),('b')")
            conn.commit()
            conn.close()
            cfg = base / "backups.json"
            cfg.write_text(json.dumps({"containers": {
                "demo": {"strategy": "sqlite", "path": str(db)}
            }}), encoding="utf-8")
            backup_root = base / "backups"
            with patch.dict(os.environ, {
                "MIURA_DOCKER_BACKUP_CONFIG": str(cfg),
                "MIURA_DOCKER_BACKUP_DIR": str(backup_root),
            }):
                manifest = action.prepare_update_backup(
                    "demo", "jobfixture",
                    container_info={"Mounts": [{
                        "Type": "bind", "Source": str(data), "Destination": "/data", "RW": True
                    }]},
                )
            self.assertEqual(manifest["strategy"], "sqlite")
            self.assertEqual(manifest["restore"]["target_path"], str(db.resolve()))
            self.assertEqual(manifest["coverage"]["covered"], [str(db.resolve())])
            bdir = pathlib.Path(manifest["path"])
            restored = sqlite3.connect(bdir / "database.sqlite")
            try:
                rows = restored.execute("select count(*) from items").fetchone()[0]
            finally:
                restored.close()
            self.assertEqual(rows, 2)
            saved = json.loads((bdir / "manifest.json").read_text(encoding="utf-8"))
            digest = hashlib.sha256((bdir / "database.sqlite").read_bytes()).hexdigest()
            self.assertEqual(saved["files"][0]["sha256"], digest)
            self.assertEqual(saved["restore"]["target_path"], str(db.resolve()))

    def test_none_strategy_with_persistent_mount_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            base = pathlib.Path(temp)
            cfg = base / "backups.json"
            cfg.write_text(json.dumps({"containers": {
                "demo": {"strategy": "none", "acknowledge": True}
            }}), encoding="utf-8")
            with patch.dict(os.environ, {
                "MIURA_DOCKER_BACKUP_CONFIG": str(cfg),
                "MIURA_DOCKER_BACKUP_DIR": str(base / "backups"),
            }):
                with self.assertRaisesRegex(RuntimeError, "none no cubre datos persistentes"):
                    action.prepare_update_backup(
                        "demo", "jobfixture",
                        container_info={"Mounts": [{
                            "Type": "bind", "Source": str(base), "Destination": "/data", "RW": True
                        }]},
                    )

    def test_sqlite_coverage_rejects_extra_files_and_foreign_mounts(self):
        with tempfile.TemporaryDirectory() as temp:
            base = pathlib.Path(temp)
            data = base / "data"
            data.mkdir()
            db = data / "service.db"
            sqlite3.connect(db).close()
            (data / "uploads").mkdir()
            cfg = base / "backups.json"
            cfg.write_text(json.dumps({"containers": {
                "demo": {"strategy": "sqlite", "path": str(db)}
            }}), encoding="utf-8")
            with patch.dict(os.environ, {
                "MIURA_DOCKER_BACKUP_CONFIG": str(cfg),
                "MIURA_DOCKER_BACKUP_DIR": str(base / "backups"),
            }):
                with self.assertRaisesRegex(RuntimeError, "datos no cubiertos"):
                    action.prepare_update_backup(
                        "demo", "jobfixture",
                        container_info={"Mounts": [{
                            "Type": "bind", "Source": str(data), "Destination": "/data", "RW": True
                        }]},
                    )
                (data / "uploads").rmdir()
                with self.assertRaisesRegex(RuntimeError, "no cubre los montajes persistentes"):
                    action.prepare_update_backup(
                        "demo", "jobfixture",
                        container_info={"Mounts": [
                            {"Type": "bind", "Source": str(data), "Destination": "/data", "RW": True},
                            {"Type": "bind", "Source": str(base), "Destination": "/extra", "RW": True},
                        ]},
                    )
                elsewhere = base / "elsewhere"
                elsewhere.mkdir()
                with self.assertRaisesRegex(RuntimeError, "no está dentro de un montaje persistente"):
                    action.prepare_update_backup(
                        "demo", "jobfixture",
                        container_info={"Mounts": [{
                            "Type": "bind", "Source": str(elsewhere),
                            "Destination": "/data", "RW": True
                        }]},
                    )

    def test_database_strategy_rejects_target_with_persistent_mounts(self):
        with tempfile.TemporaryDirectory() as temp:
            base = pathlib.Path(temp)
            cfg = base / "backups.json"
            cfg.write_text(json.dumps({"containers": {
                "app": {"strategy": "postgres", "container": "app-db",
                        "database": "app", "user": "app"}
            }}), encoding="utf-8")
            with patch.dict(os.environ, {
                "MIURA_DOCKER_BACKUP_CONFIG": str(cfg),
                "MIURA_DOCKER_BACKUP_DIR": str(base / "backups"),
            }):
                with self.assertRaisesRegex(RuntimeError, "solo cubre la base"):
                    action.prepare_update_backup(
                        "app", "jobfixture",
                        container_info={"Mounts": [{
                            "Type": "bind", "Source": str(base), "Destination": "/uploads", "RW": True
                        }]},
                    )

    def test_missing_backup_plan_blocks_update(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = pathlib.Path(temp) / "backups.json"
            cfg.write_text(json.dumps({"containers": {}}), encoding="utf-8")
            with patch.dict(os.environ, {
                "MIURA_DOCKER_BACKUP_CONFIG": str(cfg),
                "MIURA_DOCKER_BACKUP_DIR": str(pathlib.Path(temp) / "backups"),
            }):
                with self.assertRaisesRegex(RuntimeError, "bloqueada"):
                    action.prepare_update_backup("demo", "jobfixture")

    def test_none_strategy_requires_explicit_acknowledgement(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = pathlib.Path(temp) / "backups.json"
            cfg.write_text(json.dumps({"containers": {
                "demo": {"strategy": "none"}
            }}), encoding="utf-8")
            with patch.dict(os.environ, {
                "MIURA_DOCKER_BACKUP_CONFIG": str(cfg),
                "MIURA_DOCKER_BACKUP_DIR": str(pathlib.Path(temp) / "backups"),
            }):
                with self.assertRaisesRegex(RuntimeError, "acknowledge"):
                    action.prepare_update_backup("demo", "jobfixture")

    def test_stream_backup_is_gzip_checked(self):
        with tempfile.TemporaryDirectory() as temp:
            out = pathlib.Path(temp) / "dump.sql.gz"
            info = action._stream_command_gzip(
                ["/usr/bin/python3", "-c", "print('select 1;')"],
                out, timeout=10,
            )
            self.assertTrue(info["size"] > 0)
            self.assertEqual(gzip.open(out, "rt", encoding="utf-8").read().strip(), "select 1;")
            self.assertEqual(info["sha256"], hashlib.sha256(out.read_bytes()).hexdigest())


class HealthTests(unittest.TestCase):
    def test_health_starting_then_healthy(self):
        states = [
            {"State": {"Running": True, "Health": {"Status": "starting"}}},
            {"State": {"Running": True, "Health": {"Status": "healthy"}}},
        ]
        with patch.object(action, "docker_inspect", side_effect=states), \
                patch.object(action.time, "sleep", return_value=None):
            result = action.wait_container_health("demo", True, "jobfixture")
        self.assertEqual(result["health"], "healthy")

    def test_unhealthy_update_is_rejected(self):
        with patch.object(action, "docker_inspect", return_value={
            "State": {"Running": True, "Health": {"Status": "unhealthy", "Log": [{"Output": "bad"}]}}
        }):
            with self.assertRaisesRegex(RuntimeError, "unhealthy"):
                action.wait_container_health("demo", True, "jobfixture")

    def test_stopped_container_is_not_started(self):
        with patch.object(action, "docker_inspect", return_value={
            "State": {"Running": True}
        }), patch.object(action, "run", return_value=(0, "")):
            result = action.wait_container_health("demo", False, "jobfixture")
        self.assertEqual(result["health"], "skipped-stopped")


class ProbeStateTests(unittest.TestCase):
    def test_probe_uses_root_owned_nonsecret_indicator_and_existing_read_group(self):
        expected = pathlib.Path("/var/lib/miura-panel-status/docker-updater-enabled")
        self.assertEqual(receiver.UPDATER_STATUS, expected)
        self.assertEqual(gateway.UPDATER_STATUS, expected)
        self.assertEqual(fleet.DOCKER_UPDATER_STATUS, expected)
        self.assertEqual(action.WEB_GROUP, "server-dashboard-read")
        with tempfile.TemporaryDirectory() as temp:
            target = pathlib.Path(temp) / "docker-updater-enabled"
            account = SimpleNamespace(pw_uid=1111, pw_gid=2222)
            with patch.object(fleet, "DOCKER_UPDATER_STATUS", target), \
                    patch.object(fleet.pwd, "getpwnam", return_value=account), \
                    patch.object(fleet.os, "chown") as chown:
                fleet._write_updater_status("1\n")
            chown.assert_called_with(target.with_name(target.name + ".tmp"), 1111, 2222)
            self.assertEqual(target.read_text(encoding="utf-8"), "1\n")
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)

    def test_allow_secures_receiver_group_without_changing_other_credentials(self):
        account = SimpleNamespace(pw_gid=12345)
        with tempfile.TemporaryDirectory() as temp:
            receiver_path = pathlib.Path(temp) / "receiver"
            receiver_path.write_text("#!/bin/sh\n", encoding="utf-8")
            with patch.object(fleet, "RECEIVER", str(receiver_path)), \
                    patch.object(fleet.Path, "is_symlink", return_value=False), \
                    patch.object(fleet.Path, "is_file", return_value=True), \
                    patch.object(fleet.Path, "lstat",
                                 return_value=SimpleNamespace(st_uid=0)), \
                    patch.object(fleet.os, "chown") as chown:
                fleet._ensure_receiver_for_account(account)
            chown.assert_called_once_with(receiver_path, 0, 12345)

    def test_probe_distinguishes_disabled_permission_and_remote_authorization(self):
        with tempfile.TemporaryDirectory() as temp:
            status = pathlib.Path(temp) / "docker-updater-enabled"
            with patch.object(receiver.shutil, "which", return_value="/usr/bin/docker"), \
                    patch.object(receiver, "DOCKER", str(pathlib.Path(temp) / "helper")), \
                    patch.object(receiver, "UPDATER_STATUS", status), \
                    patch.object(receiver, "CONFIG", pathlib.Path(temp) / "conf"), \
                    patch.object(receiver.subprocess, "run",
                                 side_effect=PermissionError("sudo denied")):
                (pathlib.Path(temp) / "helper").write_text("x", encoding="utf-8")
                status.write_text("0\n", encoding="utf-8")
                doc = receiver.probe_docker()
                self.assertEqual(doc["state"], "not_authorized")
                self.assertIn("docker-local-enable", doc["command"])
                status.write_text("1\n", encoding="utf-8")
                doc = receiver.probe_docker()
                self.assertEqual(doc["state"], "not_authorized")
                self.assertIn("docker-enable", doc["command"])
                status.unlink()
                doc = receiver.probe_docker()
                self.assertEqual(doc["state"], "permission")

    def test_probe_passes_through_helper_result(self):
        answer = {"ok": True, "state": "authorized", "label": "Autorizado", "detail": "ok"}
        class Result:
            stdout = (json.dumps(answer) + "\n").encode()
        with tempfile.TemporaryDirectory() as temp:
            helper = pathlib.Path(temp) / "helper"
            helper.write_text("x", encoding="utf-8")
            with patch.object(receiver.shutil, "which", return_value="/usr/bin/docker"), \
                    patch.object(receiver, "DOCKER", str(helper)), \
                    patch.object(receiver.subprocess, "run", return_value=Result()):
                doc = receiver.probe_docker()
        self.assertEqual(doc, answer)


class FleetFlagTests(unittest.TestCase):
    def test_updater_flag_rewrite_preserves_other_lines(self):
        with tempfile.TemporaryDirectory() as temp:
            conf = pathlib.Path(temp) / "server-dashboard.conf"
            conf.write_text('DASHBOARD_TITLE="Demo"\nDASHBOARD_DOCKER_UPDATER="0"\nX=1\n',
                            encoding="utf-8")
            with patch.object(fleet, "CONFIG_FILE", conf):
                self.assertFalse(fleet._read_updater_flag())
                fleet._set_updater_flag(True)
                self.assertTrue(fleet._read_updater_flag())
                text = conf.read_text(encoding="utf-8")
                self.assertIn('DASHBOARD_DOCKER_UPDATER="1"', text)
                self.assertIn('DASHBOARD_TITLE="Demo"', text)
                self.assertEqual(text.count("DASHBOARD_DOCKER_UPDATER="), 1)


if __name__ == "__main__":
    unittest.main()


class UpdateFlowTests(unittest.TestCase):
    def test_health_failure_triggers_rollback_and_records_result(self):
        row = {
            "name": "demo", "update": True, "actionable": True, "action_mode": "pull_only",
            "latest": "2.0.0", "remote_tag": None,
        }
        info = {"name": "demo", "service": "demo", "workdir": "/srv/demo",
                "base": ["docker", "compose"], "running": True, "files": [], "env_files": []}
        before = {"Id": "old-container", "Image": "sha256:oldid", "Config": {"Image": "example/demo:1.0.0"},
                  "State": {"Running": True}}
        calls = []
        with tempfile.TemporaryDirectory() as temp:
            config = pathlib.Path(temp) / "server-dashboard.conf"
            config.write_text('DASHBOARD_DOCKER_HEALTH_TIMEOUT="5"\n', encoding="utf-8")
            action.jobs.clear()
            action.jobs["job1"] = {
                "job_id": "job1", "action": "update_one", "container": "demo",
                "state": "queued", "created_at": 0, "started_at": None,
                "finished_at": None, "current": None, "done": 0, "total": 1,
                "failures": [], "results": [], "log": [],
            }
            def fake_recreate(*_args, **_kwargs):
                calls.append("recreate")
            def fake_wait(*_args, **_kwargs):
                calls.append("health")
                raise RuntimeError("healthcheck unhealthy")
            def fake_rollback(*args, **kwargs):
                calls.append("rollback")
            with patch.object(action, "CONFIG_FILE", config), \
                    patch.object(action, "version_row", return_value=row), \
                    patch.object(action, "compose_info", return_value=info), \
                    patch.object(action, "docker_inspect", return_value=before), \
                    patch.object(action, "prepare_update_backup",
                                 return_value={"strategy": "none", "path": None}), \
                    patch.object(action, "append_job", return_value=None), \
                    patch.object(action, "recreate", side_effect=fake_recreate), \
                    patch.object(action, "wait_container_health", side_effect=fake_wait), \
                    patch.object(action, "rollback_service", side_effect=fake_rollback), \
                    patch.object(action, "_current_container_id", return_value="new-container"), \
                    patch.object(action, "_container_exists", return_value=True), \
                    patch.object(action, "RECOVERY_DIR", pathlib.Path(temp) / "recovery"):
                with self.assertRaisesRegex(RuntimeError, "unhealthy"):
                    action.update_service("demo", "job1")
        self.assertEqual(calls, ["recreate", "health", "rollback"])
        self.assertEqual(len(action.jobs["job1"]["results"]), 1)
        self.assertFalse(action.jobs["job1"]["results"][0]["ok"])
        self.assertEqual(action.jobs["job1"]["results"][0]["stage"], "update")
        self.assertTrue(action.jobs["job1"]["results"][0]["rollback_ok"])

    def test_data_migration_failure_stops_service_and_requires_manual_recovery(self):
        row = {
            "name": "demo", "update": True, "actionable": True, "action_mode": "pull_only",
            "latest": "2.0.0", "remote_tag": None,
        }
        info = {"name": "demo", "service": "demo", "workdir": "/srv/demo",
                "base": ["docker", "compose"], "running": True, "files": [], "env_files": []}
        before = {"Id": "old-container", "Image": "sha256:oldid",
                  "Config": {"Image": "example/demo:1.0.0"}, "State": {"Running": True}}
        calls = []
        with tempfile.TemporaryDirectory() as temp:
            base = pathlib.Path(temp)
            config = base / "server-dashboard.conf"
            config.write_text('DASHBOARD_DOCKER_HEALTH_TIMEOUT="5"\n', encoding="utf-8")
            recovery_dir = base / "recovery"
            bdir = base / "backup"
            bdir.mkdir()
            (bdir / "manifest.json").write_text('{"ok": true}\n', encoding="utf-8")
            manifest = {
                "strategy": "sqlite", "path": str(bdir),
                "restore": {"strategy": "sqlite", "file": "database.sqlite",
                            "target_path": "/data/app.db"},
                "coverage": {"covered": ["/data/app.db"]},
            }
            action.jobs.clear()
            action.jobs["job1"] = {
                "job_id": "job1", "action": "update_one", "container": "demo",
                "state": "queued", "created_at": 0, "started_at": None,
                "finished_at": None, "current": None, "done": 0, "total": 1,
                "failures": [], "results": [], "log": [],
            }
            def fake_recreate(*_args, **_kwargs):
                calls.append("recreate")
            def fake_wait(*_args, **_kwargs):
                calls.append("health")
                raise RuntimeError("healthcheck unhealthy")
            def fake_stop(*_args, **_kwargs):
                calls.append("stop")
                return True
            def fake_restore(*_args, **_kwargs):
                calls.append("restore-artifacts")
            with patch.object(action, "CONFIG_FILE", config), \
                    patch.object(action, "version_row", return_value=row), \
                    patch.object(action, "compose_info", return_value=info), \
                    patch.object(action, "docker_inspect", return_value=before), \
                    patch.object(action, "prepare_update_backup", return_value=manifest), \
                    patch.object(action, "append_job", return_value=None), \
                    patch.object(action, "recreate", side_effect=fake_recreate), \
                    patch.object(action, "wait_container_health", side_effect=fake_wait), \
                    patch.object(action, "_current_container_id", return_value="new-container"), \
                    patch.object(action, "_container_exists", return_value=True), \
                    patch.object(action, "_stop_service_for_recovery", side_effect=fake_stop), \
                    patch.object(action, "restore_update_artifacts", side_effect=fake_restore), \
                    patch.object(action, "rollback_service",
                                 side_effect=AssertionError("no debe arrancar la versión anterior")), \
                    patch.object(action, "RECOVERY_DIR", recovery_dir):
                with self.assertRaisesRegex(RuntimeError, "unhealthy"):
                    action.update_service("demo", "job1")
            marker = recovery_dir / "demo.json"
            record = json.loads(marker.read_text(encoding="utf-8"))
            self.assertEqual(record["status"], "manual_recovery_required")
            self.assertEqual(record["backup"], str(bdir))
            self.assertTrue(record["service_stopped"])
            self.assertTrue(any(str(bdir) in step for step in record["instructions"]))
            self.assertTrue(any("PRAGMA integrity_check" in step for step in record["instructions"]))
            result = action.jobs["job1"]["results"][0]
            self.assertFalse(result["ok"])
            self.assertEqual(result["status"], "manual_recovery_required")
            self.assertTrue(result["manual_recovery"])
            self.assertFalse(result["data_recovered"])
            self.assertFalse(result["rollback_ok"])
            self.assertEqual(result["backup"], str(bdir))
            self.assertEqual(result["recovery_marker"], str(marker))
            self.assertEqual(calls, ["recreate", "health", "stop", "restore-artifacts"])
            with patch.object(action, "RECOVERY_DIR", recovery_dir), \
                    patch.object(action, "version_row",
                                 side_effect=AssertionError("no debe continuar con marcador")):
                with self.assertRaisesRegex(RuntimeError, "Recuperación manual requerida"):
                    action.update_service("demo", "job1")
        action.jobs.clear()

    def test_worker_marks_manual_recovery_state(self):
        with tempfile.TemporaryDirectory() as temp:
            action.jobs.clear()
            action.jobs["job1"] = {
                "job_id": "job1", "action": "update_one", "container": "demo",
                "state": "queued", "created_at": 0, "started_at": None,
                "finished_at": None, "current": None, "done": 0, "total": 1,
                "failures": [], "results": [], "log": [],
            }
            def fake_update(name, job_id):
                action.append_result(job_id, name, False, status="manual_recovery_required",
                                     manual_recovery=True)
                raise RuntimeError("healthcheck unhealthy")
            with patch.object(action, "LOG", pathlib.Path(temp) / "docker-actions.log"), \
                    patch.object(action, "update_service", side_effect=fake_update), \
                    patch.object(action, "refresh_versions", return_value=None):
                action.worker("job1", "update_one", "demo")
            self.assertEqual(action.jobs["job1"]["state"], "manual_recovery")
            action.jobs.clear()

    def test_docker_updates_marks_inventory_manual_recovery_from_marker(self):
        with tempfile.TemporaryDirectory() as temp:
            recdir = pathlib.Path(temp)
            marker = recdir / "demo.json"
            marker.write_text(json.dumps({
                "status": "manual_recovery_required",
                "backup": "/var/backups/miura-docker/20261224-1-demo",
                "backup_strategy": "sqlite",
                "previous_image": "example/demo:1.0.0",
                "failed_image": "example/demo:2.0.0",
                "instructions": ["Mantén detenido el servicio", "Restaura la base"],
            }), encoding="utf-8")
            (recdir / "immich_server.json").write_text(marker.read_text(encoding="utf-8"), encoding="utf-8")
            with patch.object(updates, "RECOVERY_DIR", recdir):
                row = updates.check_one({"name": "demo", "status": "Exited (1)",
                                         "image": "example/demo:2.0.0"})
                group = updates.check_immich_group()
            self.assertEqual(row["check"], "manual_recovery")
            self.assertFalse(row["actionable"])
            self.assertEqual(row["recovery_backup"], "/var/backups/miura-docker/20261224-1-demo")
            self.assertEqual(len(row["recovery_instructions"]), 2)
            self.assertEqual(group["check"], "manual_recovery")
            self.assertFalse(group["actionable"])

    def test_second_concurrent_job_is_rejected(self):
        action.jobs.clear()
        action.jobs["existing"] = {"state": "running"}
        try:
            with self.assertRaisesRegex(RuntimeError, "Ya hay una actualización"):
                action.new_job("update_all")
        finally:
            action.jobs.clear()

    def test_order_targets_respects_compose_depends_on(self):
        graph = {
            "app": {"Config": {"Labels": {
                "com.docker.compose.project": "p",
                "com.docker.compose.service": "app",
                "com.docker.compose.depends_on": "db:service_healthy:false",
            }}},
            "db": {"Config": {"Labels": {
                "com.docker.compose.project": "p",
                "com.docker.compose.service": "db",
            }}},
        }
        with patch.object(action, "docker_inspect", side_effect=lambda n: graph[n]), \
                patch.object(action, "append_job", return_value=None):
            self.assertEqual(action.order_targets(["app", "db"], "jobfixture"), ["db", "app"])


class InstallerDockerUnitTests(unittest.TestCase):
    def test_installer_installs_docker_units_without_activating_by_default(self):
        version = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))["version"]
        installer = pathlib.Path(os.environ.get(
            "MIURA_INSTALLER_PATH", ROOT / "dist" / f"install-spanish-empire-panel-v{version}.sh"
        ))
        if not installer.is_file():
            self.skipTest("instalador candidato no construido")
        import subprocess
        with tempfile.TemporaryDirectory(prefix="miura-docker-units-") as temp:
            prefix = pathlib.Path(temp) / "root"
            env = os.environ.copy()
            env["MIURA_ROOT_PREFIX"] = str(prefix)
            result = subprocess.run(["bash", str(installer), "--demo"], cwd=ROOT, env=env,
                                    capture_output=True, text=True, timeout=90)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            unit_dir = prefix / "etc/systemd/system"
            for name in ("server-dashboard-docker-action.service",
                         "server-dashboard-docker-updates.service",
                         "server-dashboard-docker-updates.timer"):
                unit = unit_dir / name
                self.assertTrue(unit.is_file(), name)
                self.assertNotIn("multi-user.target.wants", str(unit.parent))
            action_unit = (unit_dir / "server-dashboard-docker-action.service").read_text()
            self.assertIn("ProtectSystem=strict", action_unit)
            self.assertIn("ReadWritePaths=/run/server-dashboard /var/lib/server-dashboard", action_unit)
            self.assertIn("NoNewPrivileges=true", action_unit)
            self.assertFalse((unit_dir / "multi-user.target.wants/server-dashboard-docker-action.service").exists())
            self.assertFalse((unit_dir / "timers.target.wants/server-dashboard-docker-updates.timer").exists())

    def test_installer_restarts_broker_and_stops_collector_around_swap(self):
        text = (ROOT / "install-spanish-empire-panel.sh").read_text(encoding="utf-8")
        self.assertIn("systemctl restart server-dashboard-docker-action.service", text)
        self.assertIn("systemctl stop \"$unit\"", text)
        self.assertIn("server-dashboard-collector.timer server-dashboard-collector.service", text)
        self.assertIn("HTTPS administrativo está configurado, pero server-dashboard-admin.service no está activo", text)


class LocalEnableTests(unittest.TestCase):
    def test_local_enable_and_disable_manage_units_and_status_without_remote_grant(self):
        import socket as socket_module
        with tempfile.TemporaryDirectory() as temp:
            base = pathlib.Path(temp)
            conf = base / "server-dashboard.conf"
            conf.write_text('DASHBOARD_TITLE="Test"\nDASHBOARD_DOCKER_UPDATER="0"\n', encoding="utf-8")
            updater_status = base / "docker-updater-enabled"
            remote_mark = base / "fleet-docker-enabled"
            legacy_mark = base / "legacy-marker"
            sudoers = base / "sudoers-docker"
            helper = base / "helper"
            helper.write_text("x", encoding="utf-8")
            import os as _os
            sock_path = pathlib.Path(f"/tmp/miura-docker-test-{_os.getpid()}-{id(self)}.sock")
            server = socket_module.socket(socket_module.AF_UNIX, socket_module.SOCK_STREAM)
            server.bind(str(sock_path))
            calls = []
            def fake_systemctl(*args, check=True, timeout=60):
                calls.append(args)
                return None
            try:
                with patch.object(fleet, "CONFIG_FILE", conf), \
                        patch.object(fleet, "DOCKER_UPDATER_STATUS", updater_status), \
                        patch.object(fleet, "DOCKER_STATUS_MARK", remote_mark), \
                        patch.object(fleet, "DOCKER_MARK", legacy_mark), \
                        patch.object(fleet, "DOCKER_SUDO", sudoers), \
                        patch.object(fleet, "DOCKER_HELPER", str(helper)), \
                        patch.object(fleet, "DOCKER_ACTION_SOCKET", sock_path), \
                        patch.object(fleet.shutil, "which", return_value="/usr/bin/docker"), \
                        patch.object(fleet, "_unit_installed", return_value=True), \
                        patch.object(fleet, "_systemctl", side_effect=fake_systemctl), \
                        patch.object(fleet.os, "chown", return_value=None), \
                        patch.object(fleet.os, "geteuid", return_value=0):
                    fleet.docker_local_permission(True)
                self.assertIn('DASHBOARD_DOCKER_UPDATER="1"', conf.read_text())
                self.assertEqual(updater_status.read_text(), "1\n")
                self.assertTrue(any("enable" in c and "server-dashboard-docker-action.service" in c for c in calls))
                self.assertTrue(any("restart" in c and "server-dashboard-docker-action.service" in c for c in calls))
                # Remote authorization remains independent from local enable.
                self.assertFalse(remote_mark.exists())
                sudoers.write_text(fleet.DOCKER_SUDO_CONTENT, encoding="utf-8")
                remote_mark.write_text("enabled\n", encoding="utf-8")
                legacy_mark.write_text("enabled\n", encoding="utf-8")
                with patch.object(fleet, "CONFIG_FILE", conf), \
                        patch.object(fleet, "DOCKER_UPDATER_STATUS", updater_status), \
                        patch.object(fleet, "DOCKER_STATUS_MARK", remote_mark), \
                        patch.object(fleet, "DOCKER_MARK", legacy_mark), \
                        patch.object(fleet, "DOCKER_SUDO", sudoers), \
                        patch.object(fleet, "_systemctl", side_effect=fake_systemctl), \
                        patch.object(fleet.os, "chown", return_value=None), \
                        patch.object(fleet.os, "geteuid", return_value=0):
                    fleet.docker_local_permission(False)
                self.assertIn('DASHBOARD_DOCKER_UPDATER="0"', conf.read_text())
                self.assertEqual(updater_status.read_text(), "0\n")
                self.assertFalse(sudoers.exists())
                self.assertFalse(remote_mark.exists())
                self.assertFalse(legacy_mark.exists())
            finally:
                server.close()
                try:
                    sock_path.unlink()
                except OSError:
                    pass
