"""UDP discovery: broadcast b"____W" to port 9742, speakers answer (to the
sender's port) with a binary status block. Same as the official app's
com.lge.media.musicflow.route.a.c."""

import asyncio
import ipaddress
import socket

from .protocol import DISCOVERY_PORT, DISCOVERY_PROBE, DiscoveredSpeaker, parse_discovery_reply


def _broadcast_addresses():
    """255.255.255.255 plus each local /24 broadcast (helps on Windows/macOS
    hosts with several interfaces where the limited broadcast picks one)."""
    addrs = {"255.255.255.255"}
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                addrs.add(str(ipaddress.ip_network(f"{ip}/24", strict=False).broadcast_address))
    except OSError:
        pass
    return sorted(addrs)


def _expand(targets):
    out = []
    for t in targets:
        if "/" in t:
            out += [str(h) for h in ipaddress.ip_network(t, strict=False).hosts()]
        else:
            out.append(t)
    return out


class _Proto(asyncio.DatagramProtocol):
    def __init__(self, found, raw):
        self.found, self.raw = found, raw

    def datagram_received(self, data, addr):
        ip = addr[0]
        if data == DISCOVERY_PROBE:  # our own broadcast echoed back
            return
        if self.raw is not None:
            self.raw.append((ip, data))
        try:
            self.found[ip] = parse_discovery_reply(ip, data)
        except ValueError:
            pass


async def discover(timeout: float = 3.0, targets: list[str] | None = None, raw: list | None = None,
                   repeats: int = 3) -> list[DiscoveredSpeaker]:
    """Return speakers that answered within `timeout` seconds.
    `targets` lets you probe specific IPs or whole subnets ("192.168.20.0/24") by
    unicast instead of broadcasting: broadcasts don't cross VLANs/routers, a
    unicast probe does (the reply goes back to our source address).
    If `raw` is a list, (ip, bytes) of every reply is appended to it."""
    loop = asyncio.get_running_loop()
    found: dict[str, DiscoveredSpeaker] = {}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.bind(("0.0.0.0", 0))
    transport, _ = await loop.create_datagram_endpoint(lambda: _Proto(found, raw), sock=sock)
    try:
        dests = _expand(targets) if targets else _broadcast_addresses()
        for _ in range(repeats):
            for d in dests:
                try:
                    transport.sendto(DISCOVERY_PROBE, (d, DISCOVERY_PORT))
                except OSError:
                    pass
            await asyncio.sleep(timeout / repeats)
    finally:
        transport.close()
    return sorted(found.values(), key=lambda s: s.ip)
