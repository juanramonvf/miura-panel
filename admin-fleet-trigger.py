#!/usr/bin/env python3
"""Fixed-purpose root socket helper for authenticated fleet web actions."""
from __future__ import annotations

import os
import pwd
import socket
import struct
import subprocess
import sys

SOCKET_FD = 0
EXPECTED_USER = "sep-admin"
OPCODES = {
    b"CHECK\n": "server-dashboard-admin-fleet-check.service",
    b"UPDATE\n": "server-dashboard-admin-fleet-update.service",
}
MAX_REQUEST = 16
PEER_TIMEOUT = 5.0
SYSTEMCTL_TIMEOUT = 12


def _read_request(peer: socket.socket) -> bytes:
    request = bytearray()
    while len(request) <= MAX_REQUEST:
        chunk = peer.recv(MAX_REQUEST + 1 - len(request))
        if not chunk:
            break
        request.extend(chunk)
    return bytes(request)


def main() -> int:
    if os.geteuid() != 0:
        return 2
    try:
        expected_uid = pwd.getpwnam(EXPECTED_USER).pw_uid
        peer = socket.fromfd(SOCKET_FD, socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            peer.settimeout(PEER_TIMEOUT)
            _pid, uid, _gid = struct.unpack(
                "3i",
                peer.getsockopt(
                    socket.SOL_SOCKET,
                    socket.SO_PEERCRED,
                    struct.calcsize("3i"),
                ),
            )
            request = _read_request(peer)
        finally:
            peer.close()
        if uid != expected_uid or request not in OPCODES:
            print("ERROR", flush=True)
            return 1
        unit = OPCODES[request]
        result = subprocess.run(
            ["/usr/bin/systemctl", "start", "--no-block", unit],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=SYSTEMCTL_TIMEOUT,
            check=False,
        )
        if result.returncode != 0:
            print("ERROR", flush=True)
            return 1
        print("OK", flush=True)
        return 0
    except (OSError, KeyError, ValueError, subprocess.TimeoutExpired):
        print("ERROR", flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
