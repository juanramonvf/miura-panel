"""Regression checks for defects found while deploying v1.0.49."""
from __future__ import annotations

import importlib.util
import json
import pathlib
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import upgrade_state as state

TEMPLATE_UNIT = "server-dashboard-admin-update-trigger@.service"


class TemplateUnitStateTests(unittest.TestCase):
    def test_live_snapshot_does_not_query_is_active_on_template_name(self):
        calls = []

        def fake_systemctl(root_prefix, *args):
            calls.append(args)
            operation = args[0]
            if operation == "is-enabled":
                unit = args[1]
                return ("static", 0) if unit == TEMPLATE_UNIT else ("disabled", 0)
            if operation == "show":
                return ("LoadState=loaded\nUnitFileState=disabled\nActiveState=inactive\n", 0)
            return ("", 0)

        original_candidates = state._unit_file_candidates

        def candidates(root, unit):
            if unit == TEMPLATE_UNIT:
                return [pathlib.Path(temp) / "template-unit.service"]
            return original_candidates(root, unit)

        with tempfile.TemporaryDirectory(prefix="miura-template-unit-") as temp, \
                patch.object(state, "_unit_file_candidates", side_effect=candidates), \
                patch.object(state, "_systemctl", side_effect=fake_systemctl):
            (pathlib.Path(temp) / "template-unit.service").write_text("[Unit]\nDescription=fixture\n",
                                                                      encoding="utf-8")
            units = state._unit_snapshot(pathlib.Path(temp), root_prefix=False)
        self.assertEqual(units[TEMPLATE_UNIT], {"enabled": "static", "active": "inactive", "optional": True})
        self.assertFalse(any(call[0] == "is-active" for call in calls))
        self.assertFalse(any(call[0] == "show" and call[1] == TEMPLATE_UNIT for call in calls))

    def test_live_restore_never_passes_template_name_to_runtime_actions(self):
        payload = {"units": {
            unit: {"enabled": "static", "active": "inactive"}
            for unit in state.MANAGED_UNITS
        }}
        calls = []

        def fake_systemctl(root_prefix, *args):
            calls.append(args)
            return ("", 0)

        with tempfile.TemporaryDirectory(prefix="miura-template-restore-") as temp, \
                patch.object(state, "_load_manifest", return_value=payload), \
                patch.object(state, "_systemctl", side_effect=fake_systemctl):
            state.restore_unit_states(pathlib.Path(temp), pathlib.Path(temp), root_prefix=False)
        for call in calls:
            self.assertNotIn(TEMPLATE_UNIT, call)


class AdminFleetUpdaterPathTests(unittest.TestCase):
    def load_module(self):
        spec = importlib.util.spec_from_file_location("miura_admin_fleet", ROOT / "admin-fleet.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_prefers_current_updater_and_falls_back_to_legacy_path(self):
        module = self.load_module()
        with tempfile.TemporaryDirectory(prefix="miura-fleet-updater-") as temp:
            folder = pathlib.Path(temp)
            current = folder / "spanish-empire-panel-update"
            legacy = folder / "update.py"
            source = (
                "def check():\n"
                "    return {'status':'ok','current':'1.0.51','latest':'1.0.51','update_available':False}\n"
            )
            legacy.write_text(source, encoding="utf-8")
            with patch.object(module, "UPDATER", current), patch.object(module, "LEGACY_UPDATER", legacy):
                self.assertEqual(module.latest_local(), ("1.0.51", "1.0.51", False))
                current.write_text(source, encoding="utf-8")
                legacy.unlink()
                self.assertEqual(module.latest_local(), ("1.0.51", "1.0.51", False))
                current.unlink()
                with self.assertRaises(ValueError):
                    module.latest_local()


class InstallerAndUiRegressionTests(unittest.TestCase):
    def test_installer_preserves_sepfleet_group_for_current_upgrade(self):
        text = (ROOT / "install-spanish-empire-panel.sh").read_text(encoding="utf-8")
        self.assertIn('FLEET_GID="$(getent group sep-fleet 2>/dev/null | cut -d: -f3 || true)"', text)
        branch = re.search(
            r'\[\[ "\$src" == fleet-receiver\.py && -n "\$FLEET_GID" \]\].*?'
            r'install -o root -g "\$FLEET_GID" -m 0750 "\$SCRIPT_DIR/\$src"',
            text,
            re.S,
        )
        self.assertIsNotNone(branch, "falta la instalación del receptor con su grupo sep-fleet")

    def test_ui_uses_official_links_instead_of_legacy_feed_host(self):
        index = (ROOT / "index.html").read_text(encoding="utf-8")
        admin = (ROOT / "admin.html").read_text(encoding="utf-8")
        self.assertNotIn("sep.mundopeke.es", index)
        self.assertNotIn("sep.mundopeke.es", admin)
        self.assertIn("https://miura.srtgateway.ovh/help/", index)
        self.assertIn("https://miura.srtgateway.ovh/news/", index)
        anchors = set(re.findall(r'https://miura\.srtgateway\.ovh/help/#([a-z]+)', admin))
        self.assertTrue(anchors)
        self.assertLessEqual(anchors, {"actualizaciones", "docker", "https", "recuperacion", "servidores", "ssh"})

    def test_development_version_label_matches_version_json(self):
        version = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))["version"]
        index = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn(f'<span class="sep-ver">v{version}</span>', index)
        self.assertIn(f"const installedAtLoad='{version}';", index)


if __name__ == "__main__":
    unittest.main()
