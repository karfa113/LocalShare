"""LAN interface discovery, bind planning, optional mDNS advertisement."""
from __future__ import annotations

import ipaddress
import logging
import socket
import sys
from dataclasses import dataclass, field

log = logging.getLogger("localshare.network")

VIRTUAL_PREFIXES = ("docker", "br-", "veth", "virbr", "vmnet", "vboxnet", "vethernet", "tun", "tap", "wg", "utun", "lo", "zt", "tailscale", "ham")


@dataclass
class Iface:
    name: str
    ip: str
    netmask: str = ""
    private: bool = True
    virtual: bool = False
    default_route: bool = False
    score: int = 0

    def as_dict(self) -> dict:
        return {"name": self.name, "ip": self.ip, "netmask": self.netmask, "private": self.private,
                "virtual": self.virtual, "default_route": self.default_route, "score": self.score}


def is_private_lan(ip: str) -> bool:
    a = ipaddress.ip_address(ip)
    return a.is_private and not a.is_loopback and not a.is_link_local


def default_route_ip() -> str | None:
    """IP the OS would use to reach the outside; a UDP connect() sends no packets."""
    for target in ("10.255.255.255", "192.0.2.1"):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.settimeout(0.2)
            s.connect((target, 9))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
        except OSError:
            pass
        finally:
            s.close()
    return None


def list_interfaces() -> list[Iface]:
    found: list[Iface] = []
    try:
        import psutil

        stats = psutil.net_if_stats()
        for name, addrs in psutil.net_if_addrs().items():
            if name in stats and not stats[name].isup:
                continue
            for a in addrs:
                if a.family != socket.AF_INET or a.address.startswith("127.") or a.address.startswith("169.254."):
                    continue
                found.append(Iface(name, a.address, a.netmask or ""))
    except Exception:  # psutil missing/unsupported -> best-effort fallback
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                ip = info[4][0]
                if not ip.startswith("127.") and not ip.startswith("169.254.") and all(f.ip != ip for f in found):
                    found.append(Iface("host", ip))
        except OSError:
            pass
    dflt = default_route_ip()
    if dflt and all(f.ip != dflt for f in found):
        found.append(Iface("default", dflt))
    for f in found:
        f.private = is_private_lan(f.ip)
        f.virtual = f.name.lower().startswith(VIRTUAL_PREFIXES)
        f.default_route = f.ip == dflt
        f.score = (50 if f.private else 0) + (30 if f.default_route else 0) - (40 if f.virtual else 0)
        if f.ip.startswith("192.168."):
            f.score += 5
    found.sort(key=lambda f: -f.score)
    return found


def choose_interface(ifaces: list[Iface], preferred: str = "") -> tuple[Iface | None, bool]:
    """Returns (chosen, ambiguous)."""
    if preferred:
        for f in ifaces:
            if f.name == preferred or f.ip == preferred:
                return f, False
    if not ifaces:
        return None, False
    top = ifaces[0]
    close = [f for f in ifaces if f.score >= top.score - 5 and f.private and not f.virtual]
    return top, len(close) > 1


@dataclass
class BindPlan:
    addresses: list[str] = field(default_factory=lambda: ["127.0.0.1"])
    lan_ip: str | None = None
    iface: str | None = None
    ambiguous: bool = False
    warnings: list[str] = field(default_factory=list)


def plan_bind(mode: str, preferred_iface: str, allow_public: bool, sharing_active: bool, ifaces: list[Iface] | None = None) -> BindPlan:
    ifaces = list_interfaces() if ifaces is None else ifaces
    chosen, ambiguous = choose_interface(ifaces, preferred_iface)
    plan = BindPlan(lan_ip=chosen.ip if chosen else None, iface=chosen.name if chosen else None, ambiguous=ambiguous)
    if ambiguous:
        plan.warnings.append("Several network interfaces look like a LAN. Pick the one your other devices are on in Settings.")
    if not sharing_active:
        return plan  # stopped: loopback only, nothing reachable from the LAN
    if mode == "local":
        plan.warnings.append("Local-only mode: other devices cannot connect.")
        return plan
    if not chosen:
        plan.warnings.append("No LAN address found. Connect to Wi-Fi/Ethernet, then restart sharing.")
        return plan
    if not chosen.private and not allow_public:
        plan.warnings.append(
            f"Interface {chosen.name} ({chosen.ip}) has a public address. LocalShare refuses to listen on it. "
            "Enable 'Allow public bind' in Settings only if you really want this."
        )
        plan.lan_ip = None
        return plan
    if not chosen.private:
        plan.warnings.append(f"EXPOSED: listening on public address {chosen.ip}. Anyone on the internet who can reach it may connect. Use a password.")
    if mode == "all":
        plan.addresses = ["127.0.0.1"] + [f.ip for f in ifaces if f.private or allow_public]
        plan.warnings.append("Listening on EVERY private interface, including VPN, hotspot or virtual adapters.")
    else:
        plan.addresses = ["127.0.0.1", chosen.ip]
    return plan


def bind_sockets(addresses: list[str], port: int) -> tuple[list[socket.socket], int]:
    """Bind one listening socket per address. port=0 picks a free port (shared by all addresses)."""
    socks: list[socket.socket] = []
    try:
        for addr in addresses:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            if not sys.platform.startswith("win"):
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((addr, port))
            if port == 0:
                port = s.getsockname()[1]
            s.setblocking(False)
            socks.append(s)
    except OSError:
        for s in socks:
            s.close()
        raise
    return socks, port


class Mdns:
    """Optional Bonjour/mDNS advertisement (needs the `zeroconf` package; silently skipped otherwise)."""

    def __init__(self) -> None:
        self._zc = None
        self._info = None

    def start(self, ip: str, port: int) -> bool:
        try:
            from zeroconf import ServiceInfo, Zeroconf
        except Exception:
            return False
        try:
            self.stop()
            self._zc = Zeroconf()
            self._info = ServiceInfo(
                "_http._tcp.local.", "LocalShare._http._tcp.local.", addresses=[socket.inet_aton(ip)], port=port,
                properties={"path": "/"}, server="localshare.local.",
            )
            self._zc.register_service(self._info)
            return True
        except Exception as e:
            log.warning("mDNS failed: %s", e)
            self._zc = None
            return False

    def stop(self) -> None:
        try:
            if self._zc and self._info:
                self._zc.unregister_service(self._info)
            if self._zc:
                self._zc.close()
        except Exception:
            pass
        self._zc = self._info = None
