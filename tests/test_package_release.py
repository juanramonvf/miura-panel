"""Safety tests for package_release.py's version/output preconditions."""

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PACKAGE_SCRIPT = ROOT / "scripts" / "release" / "package_release.py"


def next_candidate_version() -> str:
    stable = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))["version"]
    major, minor, patch = (int(part) for part in stable.split("."))
    return f"{major}.{minor}.{patch + 1}"


class PackageReleasePreconditionTests(unittest.TestCase):
    def test_version_mismatch_fails_before_creating_output_directory(self):
        with tempfile.TemporaryDirectory(prefix="miura-package-wrong-version-") as temp:
            output = pathlib.Path(temp) / "must-not-be-created"
            result = subprocess.run(
                [sys.executable, str(PACKAGE_SCRIPT), "9.9.9", str(output)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("no coincide", result.stderr)
            self.assertFalse(output.exists())

    def test_candidate_version_is_built_and_validated_without_changing_stable_manifest(self):
        stable_before = (ROOT / "version.json").read_bytes()
        candidate_version = next_candidate_version()
        with tempfile.TemporaryDirectory(prefix="miura-package-candidate-", dir="/tmp") as temp:
            output = pathlib.Path(temp) / "candidate"
            result = subprocess.run(
                [sys.executable, str(PACKAGE_SCRIPT), candidate_version, str(output), "--candidate"],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
                timeout=120,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            candidate = json.loads((output / "candidate.json").read_text(encoding="utf-8"))
            self.assertEqual(candidate["version"], candidate_version)
            self.assertTrue(candidate["candidate"])
            self.assertTrue((output / candidate["installer"]).is_file())
            self.assertFalse((output / "miura-panel-update-manifest.json").exists())
            self.assertFalse((output / "RELEASE_NOTES.md").exists())
        self.assertEqual((ROOT / "version.json").read_bytes(), stable_before)

    def test_candidate_must_be_newer_than_stable_and_output_outside_checkout(self):
        with tempfile.TemporaryDirectory(prefix="miura-package-candidate-invalid-", dir="/tmp") as temp:
            output = pathlib.Path(temp) / "output"
            result = subprocess.run(
                [sys.executable, str(PACKAGE_SCRIPT), "0.0.1", str(output), "--candidate"],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("superior", result.stderr)
            inside = ROOT / "candidate-output-test"
            try:
                result = subprocess.run(
                    [sys.executable, str(PACKAGE_SCRIPT), next_candidate_version(), str(inside), "--candidate"],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=10,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("fuera del checkout", result.stderr)
                self.assertFalse(inside.exists())
            finally:
                if inside.exists():
                    inside.rmdir()

    def test_nonempty_output_directory_is_rejected_without_changes(self):
        version = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))["version"]
        with tempfile.TemporaryDirectory(prefix="miura-package-nonempty-") as temp:
            output = pathlib.Path(temp) / "output"
            output.mkdir()
            sentinel = output / "do-not-overwrite.txt"
            sentinel.write_text("keep\n", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(PACKAGE_SCRIPT), version, str(output)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("no está vacío", result.stderr)
            self.assertEqual(list(output.iterdir()), [sentinel])
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep\n")


if __name__ == "__main__":
    unittest.main()
