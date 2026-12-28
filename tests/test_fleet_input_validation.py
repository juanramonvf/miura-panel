"""Pruebas locales de los validadores de entradas de fleet.py."""

from __future__ import annotations

import base64
import importlib.util
import io
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("fleet", ROOT / "fleet.py")
assert spec is not None and spec.loader is not None
fleet = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fleet)


def public_line(data: bytes) -> str:
    """Construye una entrada sintética sin leer ni generar claves SSH."""
    return "ssh-ed25519 " + base64.b64encode(data).decode("ascii")


KEY = public_line(b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20" + bytes(range(32)))


class FleetInputValidationTests(unittest.TestCase):
    def assert_rejected(self, validate: Callable[[str], str], value: str) -> None:
        error = io.StringIO()
        with redirect_stderr(error), self.assertRaises(SystemExit) as raised:
            validate(value)
        self.assertEqual(raised.exception.code, 1)
        self.assertTrue(error.getvalue().startswith("ERROR:"))

    def test_get_key_returns_only_type_and_data(self) -> None:
        for suffix in ("", " test.user+lab-1@example.test", " " + "a" * 80):
            with self.subTest(suffix=suffix):
                self.assertEqual(fleet.get_key(KEY + suffix), KEY)

    def test_get_key_rejects_invalid_lines(self) -> None:
        for line in (
            "",
            "ssh-ed25519",
            KEY.replace("ssh-ed25519", "ssh-rsa"),
            "restrict " + KEY,
            KEY + "\n",
            KEY + "\tcomment",
            "ssh-ed25519 invalid!",
            "ssh-ed25519 " + "A" * 45,  # Alfabeto correcto, base64 incompleto.
            KEY + " two words",
            KEY + " lab/one",
            KEY + " " + "a" * 81,
            KEY + " " * 2048,
        ):
            with self.subTest(line=line[:90], length=len(line)):
                self.assert_rejected(fleet.get_key, line)

    def test_get_key_checks_decoded_length(self) -> None:
        for size in (31, 32, 256, 257):
            with self.subTest(size=size):
                line = public_line(bytes(size))
                if size in (32, 256):
                    self.assertEqual(fleet.get_key(line), line)
                else:
                    self.assert_rejected(fleet.get_key, line)

    def test_validate_host_preserves_addresses_and_names(self) -> None:
        longest = ".".join(["a" * 63] * 3 + ["b" * 61])
        for host in ("192.0.2.7", "203.0.113.20", "a", "Lab-1.example.test", longest):
            with self.subTest(host=host):
                self.assertEqual(fleet.validate_host(host), host)

    def test_validate_host_rejects_invalid_input(self) -> None:
        for host in (
            "", "-host", "user@node", "a/b", "node:22", r"a\b",
            "two hosts", "bad_name", ".node", "node-", "a" * 254,
        ):
            with self.subTest(host=host):
                self.assert_rejected(fleet.validate_host, host)


if __name__ == "__main__":
    unittest.main()
