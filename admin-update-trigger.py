#!/usr/bin/env python3
"""Fixed-purpose root socket helper for the authenticated local update action."""
import os
import pwd
import socket
import subprocess
import sys

SOCKET_FD = 0
UNIT = "server-dashboard-admin-local-update.service"
REQUEST = b"START\n"


def main() -> int:
    if os.geteuid() != 0:
        return 2
    try:
        expected_uid = pwd.getpwnam("sep-admin").pw_uid
        peer = socket.fromfd(SOCKET_FD, socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            _pid, uid, _gid = __import__("struct").unpack("3i", peer.getsockopt(
                socket.SOL_SOCKET, socket.SO_PEERCRED, __import__("struct").calcsize("3i")))
            request = bytearray()
            while len(request) <= len(REQUEST):
                chunk = peer.recv(len(REQUEST) + 1 - len(request))
                if not chunk:
                    break
                request.extend(chunk)
        finally:
            peer.close()
        if uid != expected_uid or bytes(request) != REQUEST:
            print("ERROR", flush=True)
            return 1
        result = subprocess.run(
            ["/usr/bin/systemctl", "start", "--no-block", UNIT],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=12, check=False)
        if result.returncode:
            print("ERROR", flush=True)
            return 1
        print("OK", flush=True)
        return 0
    except (OSError, KeyError, ValueError, subprocess.TimeoutExpired):
        print("ERROR", flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
