"""Safe, opt-in discovery of LAN/VPN peers for the installer wizard."""
from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import json
import re
import shutil
import subprocess


@dataclass(frozen=True)
class AccessCandidate:
    kind: str
    iface: str
    network: str
    address: str = ""
    name: str = ""

    @property
    def label(self) -> str:
        peer = f" · {self.name}" if self.name else ""
        return f"{self.kind}{peer} · {self.iface} · {self.network}"


def _allowed_network(value: str) -> str | None:
    try:
        net = ipaddress.ip_network(value, strict=False)
    except ValueError:
        return None
    if net.version != 4:
        return None
    allowed = (ipaddress.ip_network("10.0.0.0/8"), ipaddress.ip_network("172.16.0.0/12"),
               ipaddress.ip_network("192.168.0.0/16"), ipaddress.ip_network("100.64.0.0/10"))
    return str(net) if any(net.subnet_of(a) for a in allowed) else None


def _interface_kind(name: str) -> str | None:
    low = name.lower()
    if low == "lo" or low.startswith(("docker", "br-", "veth", "podman", "cni", "virbr", "flannel", "lxc", "kube", "tailscale")):
        return None
    if low.startswith("wg"):
        return "WireGuard"
    if low.startswith("zt"):
        return "ZeroTier"
    return "LAN"


def _run(command: list[str], timeout: float = 3.0) -> str:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _addresses() -> list[dict]:
    raw = _run(["ip", "-j", "-4", "addr", "show", "scope", "global"])
    if raw:
        try:
            data = json.loads(raw)
            if isinstance(data, list):
                return data
        except (ValueError, TypeError):
            pass
    # Older iproute2 fallback; keep parsing local output only.
    raw = _run(["ip", "-o", "-4", "addr", "show", "scope", "global"])
    rows = []
    for line in raw.splitlines():
        m = re.match(r"\d+:\s+([^@\s]+)(?:@\S+)?\s+.*?\binet\s+(\d+\.\d+\.\d+\.\d+/\d+)", line)
        if m:
            rows.append({"ifname": m.group(1), "addr_info": [{"local": m.group(2).split("/")[0], "prefixlen": int(m.group(2).split("/")[1])}]})
    return rows


def _tailscale_peers(local_addresses: set[str]) -> list[AccessCandidate]:
    if not shutil.which("tailscale"):
        return []
    raw = _run(["tailscale", "status", "--json"])
    try:
        peers = json.loads(raw).get("Peer", {})
    except (ValueError, AttributeError, TypeError):
        return []
    found = []
    if not isinstance(peers, dict):
        return found
    for peer in peers.values():
        if not isinstance(peer, dict) or peer.get("Online") is False:
            continue
        ips = peer.get("TailscaleIPs", [])
        if not isinstance(ips, list):
            continue
        for raw_ip in ips:
            try:
                addr = ipaddress.ip_address(raw_ip)
            except ValueError:
                continue
            if addr.version == 4 and str(addr) not in local_addresses:
                found.append(AccessCandidate("Tailscale", "tailscale0", f"{addr}/32", next(iter(local_addresses), ""), str(peer.get("HostName") or "peer")))
                break
    return found


def discover_access_candidates() -> list[AccessCandidate]:
    found: list[AccessCandidate] = []
    local_tailscale: set[str] = set()
    for row in _addresses():
        iface = str(row.get("ifname", ""))
        # Tailscale's local address is needed to omit Self from the peer list;
        # it is never offered as a network to authorize.
        is_tailscale = iface.lower().startswith("tailscale")
        kind = _interface_kind(iface)
        if not kind and not is_tailscale:
            continue
        for addr in row.get("addr_info", []):
            try:
                ip = ipaddress.ip_address(addr.get("local", ""))
                prefix = int(addr.get("prefixlen"))
                if ip.version != 4:
                    continue
                if is_tailscale:
                    local_tailscale.add(str(ip))
                    continue
                if not kind:
                    continue
                network = _allowed_network(f"{ip}/{prefix}")
                if network:
                    found.append(AccessCandidate(kind, iface, network, str(ip)))
            except (TypeError, ValueError):
                continue
    found.extend(_tailscale_peers(local_tailscale))
    unique = {}
    for item in found:
        unique[(item.kind, item.iface, item.network, item.address, item.name)] = item
    return list(unique.values())


def select_candidates(candidates: list[AccessCandidate], selected: set[str]) -> list[AccessCandidate]:
    return [c for c in candidates if c.network in selected]
