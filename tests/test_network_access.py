import json
import pathlib
import subprocess
import tempfile
import unittest
import sys
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from unittest.mock import patch

from network_access import discover_access_candidates, select_candidates


class NetworkAccessTests(unittest.TestCase):
    def run_mock(self, ip_json, tailscale=None):
        def run(args, **kwargs):
            if args[0] == "ip":
                return subprocess.CompletedProcess(args, 0, json.dumps(ip_json), "")
            if args[0] == "tailscale":
                if tailscale is None:
                    raise FileNotFoundError
                return subprocess.CompletedProcess(args, 0, json.dumps(tailscale), "")
            raise AssertionError(args)
        with patch("network_access.subprocess.run", side_effect=run), patch("network_access.shutil.which", return_value=("/usr/bin/tailscale" if tailscale is not None else None)):
            return discover_access_candidates()

    def test_includes_lan_wireguard_and_zerotier_excludes_loopback_virtual_and_public(self):
        rows = [
            {"ifname": "lo", "addr_info": [{"local": "127.0.0.1", "prefixlen": 8}]},
            {"ifname": "enp1s0", "addr_info": [{"local": "192.168.4.18", "prefixlen": 24}]},
            {"ifname": "wg-home", "addr_info": [{"local": "10.40.0.2", "prefixlen": 24}]},
            {"ifname": "ztabc123", "addr_info": [{"local": "10.147.20.8", "prefixlen": 24}]},
            {"ifname": "docker0", "addr_info": [{"local": "172.17.0.1", "prefixlen": 16}]},
            {"ifname": "br-test", "addr_info": [{"local": "172.19.0.1", "prefixlen": 16}]},
            {"ifname": "vethabc", "addr_info": [{"local": "172.19.0.2", "prefixlen": 16}]},
            {"ifname": "podman0", "addr_info": [{"local": "10.88.0.1", "prefixlen": 16}]},
            {"ifname": "enp2s0", "addr_info": [{"local": "8.8.8.8", "prefixlen": 24}]},
        ]
        found = self.run_mock(rows)
        self.assertEqual([(x.kind, x.network) for x in found], [
            ("LAN", "192.168.4.0/24"), ("WireGuard", "10.40.0.0/24"), ("ZeroTier", "10.147.20.0/24")])

    def test_tailscale_peer_selection_is_per_peer_not_entire_cgnat_range(self):
        rows = [{"ifname": "tailscale0", "addr_info": [{"local": "100.64.0.2", "prefixlen": 32}]}]
        status = {"Self": {"TailscaleIPs": ["100.64.0.2"]}, "Peer": {
            "node-key-a": {"HostName": "laptop", "Online": True, "TailscaleIPs": ["100.64.0.9", "fd7a:115c:a1e0::9"]},
            "node-key-b": {"HostName": "offline", "Online": False, "TailscaleIPs": ["100.64.0.10"]},
        }}
        found = self.run_mock(rows, status)
        self.assertEqual([(x.kind, x.network, x.address, x.name) for x in found], [("Tailscale", "100.64.0.9/32", "100.64.0.2", "laptop")])
        self.assertNotIn("100.64.0.0/10", [x.network for x in found])

    def test_missing_vpn_and_tailscale_sources_are_a_clear_empty_result(self):
        def run(args, **kwargs):
            if args[0] == "ip": return subprocess.CompletedProcess(args, 0, "[]", "")
            raise FileNotFoundError
        with patch("network_access.subprocess.run", side_effect=run):
            self.assertEqual(discover_access_candidates(), [])

    def test_user_selection_keeps_only_selected_candidates_and_loopback(self):
        found = self.run_mock([{"ifname": "wg0", "addr_info": [{"local": "10.0.0.2", "prefixlen": 24}]}])
        selected = select_candidates(found, {"10.0.0.0/24"})
        self.assertEqual([x.network for x in selected], ["10.0.0.0/24"])
