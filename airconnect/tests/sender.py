"""Mock AirPlay sender and hostile clients, for the isolated test network only.

Usage: sender.py play|hostile|refused OWN_ADDRESS BRIDGE SPEAKER ROGUE
"""
import json
import math
import random
import socket
import struct
import sys
import threading
import time
import urllib.request

import dns

FMTP = "96 352 0 16 40 10 14 2 255 0 0 44100"
FRAMES = 352
RANDOM = random.Random(16)


def stats(address):
    with urllib.request.urlopen(f"http://{address}:8080/stats", timeout=5) as reply:
        return json.load(reply)


def wait_for(what, check, seconds=30):
    limit = time.monotonic() + seconds
    while time.monotonic() < limit:
        if result := check():
            return result
        time.sleep(0.25)
    raise SystemExit(f"FAIL: no {what} after {seconds} s")


def discover(own, bridge, seconds):
    """Asks for AirPlay receivers and returns {name: port} of the bridge."""
    found = {}
    with dns.open_socket(own) as sock:
        sock.settimeout(1)
        limit = time.monotonic() + seconds
        while time.monotonic() < limit and not found:
            sock.sendto(dns.question("_raop._tcp.local"), dns.GROUP)
            until = time.monotonic() + 1
            while time.monotonic() < until:
                try:
                    packet, peer = sock.recvfrom(9000)
                except TimeoutError:
                    break
                if peer[0] != bridge or not packet[2] & 0x80:
                    continue
                for labels, kind, _, data in dns.records(packet):
                    if kind == dns.SRV and b"_raop" in labels:
                        found[labels[0].decode()] = struct.unpack_from("!H", data, 4)[0]
    return found


class Rtsp:
    def __init__(self, address, port):
        self.sock = socket.create_connection((address, port), timeout=10)
        self.count = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.sock.close()

    def request(self, method, headers=(), body=b"", length=None):
        self.count += 1
        lines = [f"{method} rtsp://bridge/1 RTSP/1.0", f"CSeq: {self.count}"]
        lines += [f"{key}: {value}" for key, value in headers]
        if body or length is not None:
            lines.append(f"Content-Length: {len(body) if length is None else length}")
        self.sock.sendall("\r\n".join(lines).encode() + b"\r\n\r\n" + body)
        return self.read()

    def read(self):
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = self.sock.recv(4096)
            if not chunk:
                return 0, {}
            data += chunk
        lines = data.decode("latin-1").split("\r\n")
        return int(lines[0].split()[1]), dict(x.split(": ", 1) for x in lines[1:] if ": " in x)

    def announce(self, fmtp=FMTP, extra=""):
        sdp = f"v=0\r\nm=audio 0 RTP/AVP 96\r\na=rtpmap:96 AppleLossless\r\na=fmtp:{fmtp}\r\n{extra}"
        return self.request("ANNOUNCE", [("Content-Type", "application/sdp")], sdp.encode())[0]

    def setup(self, control, timing):
        status, headers = self.request("SETUP", [(
            "Transport", f"RTP/AVP/UDP;unicast;mode=record;control_port={control};timing_port={timing}")])
        ports = dict(x.split("=") for x in headers.get("Transport", "").split(";") if "=" in x)
        return status, {key: int(value) for key, value in ports.items() if key.endswith("port")}


def udp(own):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((own, 0))
    return sock


def answer_timing(sock):
    """Answers the clock requests of the bridge like an iPhone does."""
    while True:
        try:
            data, peer = sock.recvfrom(100)
        except OSError:
            return
        now = time.time()
        stamp = struct.pack("!II", int(now), int(now % 1 * 2**32))
        sock.sendto(b"\x80\xd3\0\x07\0\0\0\0" + data[24:32] + stamp + stamp, peer)


def alac(samples):
    """Uncompressed ALAC frame: a 23 bits header, then the samples."""
    bits = 1 << 20 | 1
    for sample in samples:
        bits = bits << 32 | (sample & 0xFFFF) << 16 | sample & 0xFFFF
    size = 23 + 32 * len(samples)
    return (bits << -size % 8).to_bytes((size + 7) // 8, "big")


def play(own, bridge, port, speaker, seconds=8):
    before = stats(speaker)
    data, control, timing = udp(own), udp(own), udp(own)
    threading.Thread(target=answer_timing, args=(timing,), daemon=True).start()
    with Rtsp(bridge, port) as rtsp:
        assert rtsp.request("OPTIONS", [("Apple-Challenge", "AAAAAAAAAAAAAAAAAAAAAA")])[1].get("Apple-Response")
        assert rtsp.announce() == 200, "ANNOUNCE"
        status, ports = rtsp.setup(control.getsockname()[1], timing.getsockname()[1])
        assert status == 200 and len(ports) == 3, "SETUP"
        assert rtsp.request("RECORD", [("RTP-Info", "seq=100;rtptime=1000")])[0] == 200, "RECORD"
        assert rtsp.request("SET_PARAMETER", [("Content-Type", "text/parameters")], b"volume: -15.0\r\n")[0] == 200
        items = b"".join(tag + struct.pack("!I", len(text)) + text for tag, text in (
            (b"minm", b"%n%s%x' \"<&>\r\n"), (b"asar", b"A" * 3000), (b"asal", b"\xff\xfe\0")))
        assert rtsp.request("SET_PARAMETER", [("Content-Type", "application/x-dmap-tagged")],
                            b"mlit" + struct.pack("!I", len(items)) + items)[0] == 200, "metadata"
        start = time.monotonic()
        for index in range(int(seconds * 44100 / FRAMES)):
            stamp = 1000 + index * FRAMES
            if index % 125 == 0:
                now = time.time()
                control.sendto(struct.pack("!BBHIIII", 0x90 if not index else 0x80, 0xD4, 7, stamp - 44100 & 0xFFFFFFFF,
                                           int(now), int(now % 1 * 2**32), stamp), (bridge, ports["control_port"]))
            tone = [int(9000 * math.sin((stamp + i) / 16)) for i in range(FRAMES)]
            data.sendto(struct.pack("!BBHII", 0x80, 0x60 if index else 0xE0, 100 + index, stamp, 1) + alac(tone),
                        (bridge, ports["server_port"]))
            time.sleep(max(0, start + index * FRAMES / 44100 - time.monotonic()))
        after = stats(speaker)
        assert rtsp.request("FLUSH", [("RTP-Info", f"seq={101 + index};rtptime={stamp + FRAMES}")])[0] == 200, "FLUSH"
        assert rtsp.request("TEARDOWN")[0] == 200, "TEARDOWN"
    for sock in (data, control, timing):
        sock.close()
    print({key: after[key] for key in ("plays", "bytes", "magic")}, flush=True)
    assert after["plays"] == before["plays"] + 1, "the speaker was not told to play"
    assert after["bytes"] - before["bytes"] > 50_000, "the speaker got no audio"
    assert after["magic"] == "fLaC", "the speaker got something else than FLAC"
    assert after["uris"][-1].startswith(f"http://{bridge}:461"), "stream port is outside of the range"
    wait_for("stop command", lambda: stats(speaker)["stops"] > before["stops"], 10)


def bad_requests(bridge, port):
    """Each entry gets its own connection. A refusal or a closed connection are both fine."""
    announce = "ANNOUNCE rtsp://x RTSP/1.0\r\n"
    dmap = [("Content-Type", "application/x-dmap-tagged")]
    nested = b""
    for _ in range(2000):
        nested = b"mlit" + struct.pack("!I", len(nested)) + nested
    formats = ["", "96", "96 0 0 16 40 10 14 2 255 0 0 44100", "96 1000000000 0 16 40 10 14 2 255 0 0 44100",
               "96 -1 0 16 40 10 14 2 255 0 0 44100", "96 352 0 16 40 10 99 2 255 0 0 44100",
               "96 352 0 24 40 10 14 8 255 0 0 44100", FMTP + " 1" * 5000, "9" * 5000]
    cases = [(f"format {i}", lambda r, f=f: (r.announce(f), r.setup(6001, 6002))) for i, f in enumerate(formats)]
    cases += [
        ("short key", lambda r: r.announce(extra="a=rsaaeskey:AAAA\r\na=aesiv:AAAA\r\n")),
        ("key without vector", lambda r: r.announce(extra="a=rsaaeskey:" + "A" * 342 + "\r\n")),
        ("empty key", lambda r: r.announce(extra="a=rsaaeskey\r\na=aesiv")),
        ("long key", lambda r: r.announce(extra="a=rsaaeskey:" + "A" * 9000 + "\r\na=aesiv:" + "B" * 9000 + "\r\n")),
        ("no body", lambda r: r.request("ANNOUNCE")),
        ("no session", lambda r: [r.request(x) for x in ("TEARDOWN", "FLUSH", "RECORD", "SETUP", "TEARDOWN")]),
        ("setup twice", lambda r: (r.announce(), [r.setup(6001, 6002) for _ in range(6)], r.request("TEARDOWN"))),
        ("announce twice", lambda r: [(r.announce(), r.setup(6001, 6002)) for _ in range(6)]),
        ("challenge", lambda r: [r.request("OPTIONS", [("Apple-Challenge", x)]) for x in ("=", "%n", "A" * 4000)]),
        ("remote", lambda r: r.request("ANNOUNCE", [("DACP-ID", "A" * 500), ("Active-Remote", "%n" * 200)],
                                       b"a=fmtp:" + FMTP.encode() + b"\r\n")),
        ("volume", lambda r: [r.request("SET_PARAMETER", [], x) for x in (
            b"volume", b"volume: nan\r\n", b"volume: 1e999\r\n", b"volume: -1e999\r\n", b"volume: %n\r\n")]),
        ("metadata depth", lambda r: r.request("SET_PARAMETER", dmap, nested)),
        ("metadata length", lambda r: r.request("SET_PARAMETER", dmap, b"minm\xff\xff\xff\xffabc")),
        ("metadata date", lambda r: r.request("SET_PARAMETER", dmap, b"asdm\0\0\0\x01\x01")),
        ("metadata cut", lambda r: r.request("SET_PARAMETER", dmap, b"min")),
        ("artwork", lambda r: r.request("SET_PARAMETER", [("Content-Type", "image/jpeg")], b"\xff" * 50000)),
        ("length over", lambda r: r.request("ANNOUNCE", length=2**31 - 1)),
        ("length wrap", lambda r: r.request("ANNOUNCE", length=2**32 + 1)),
        ("length negative", lambda r: r.request("ANNOUNCE", length=-1)),
        ("many headers", lambda r: r.request("OPTIONS", [(f"X{i}", "y") for i in range(500)])),
        ("long method", lambda r: (r.sock.sendall(b"A" * 5000 + b" x RTSP/1.0\r\n\r\n"), r.read())),
        ("long header", lambda r: (r.sock.sendall(announce.encode() + b"X: " + b"A" * 200000), r.read())),
        ("no colon", lambda r: (r.sock.sendall(announce.encode() + b"broken\r\n\r\n"), r.read())),
        ("folded", lambda r: (r.sock.sendall(announce.encode() + b" folded\r\n\r\n"), r.read())),
        ("binary", lambda r: (r.sock.sendall(RANDOM.randbytes(3000) + b"\r\n\r\n"), r.read())),
        ("cut off", lambda r: r.sock.sendall(b"ANNOUNCE")),
    ]
    for label, case in cases:
        with Rtsp(bridge, port) as rtsp:
            rtsp.sock.settimeout(15)
            try:
                case(rtsp)
            except (ConnectionError, TimeoutError) as error:
                print(f"{label}: {error!r}", flush=True)
        with Rtsp(bridge, port) as rtsp:
            rtsp.sock.settimeout(40)
            assert rtsp.request("OPTIONS")[0] == 200, f"no answer after: {label}"


def bad_packets(own, bridge, port):
    control, timing = udp(own), udp(own)
    threading.Thread(target=answer_timing, args=(timing,), daemon=True).start()
    with Rtsp(bridge, port) as rtsp:
        assert rtsp.announce() == 200
        _, ports = rtsp.setup(control.getsockname()[1], timing.getsockname()[1])
        rtsp.request("RECORD", [("RTP-Info", "seq=0;rtptime=1")])
        for index in range(6000):
            kind = RANDOM.choice((0x60, 0x60, 0x60, 0x56, 0x54, 0x53, 0x52, 0))
            sequence = index if RANDOM.random() < 0.9 else RANDOM.getrandbits(16)
            head = struct.pack("!BBHII", 0x80, kind | 0x80, sequence & 0xFFFF, index * FRAMES, 1)
            if kind == 0x56:
                head = b"\x80\xd6\0\1" + head
            # First two channels compressed, two channels uncompressed, and an explicit sample count.
            start = RANDOM.choice((b"\x20\0\0", b"\x20\0\x02", b"\x20\0\x10\xff\xff\xff\xff", b"\0\0\0", b""))
            body = start + RANDOM.randbytes(RANDOM.choice((0, 1, 15, 16, 40, 1408, 2100)))
            body = body if RANDOM.random() < 0.8 else start + b"\xff" * 1400
            control.sendto((head + body)[:RANDOM.choice((3000, 3000, 3000, 11, 17, 24))],
                           (bridge, RANDOM.choice(list(ports.values()))))
            if index % 50 == 0:
                time.sleep(0.01)
        rtsp.sock.settimeout(40)
        assert rtsp.request("OPTIONS")[0] == 200, "no answer after bad audio packets"
        rtsp.request("TEARDOWN")
    control.close()
    timing.close()


def bad_dns(own, bridge):
    head = struct.pack("!6H", 0, 0, 1, 0, 0, 0)
    reply = struct.pack("!6H", 0, 0x8400, 0, 1, 0, 0)
    good = dns.question("_raop._tcp.local")
    packets = [b"", b"\0", head, head + b"\0\0\x0c\0\x01", head + b"\xc0\x0c\0\x0c\0\x01", head + b"\xc0\xff\0\x0c\0\x01",
               head + b"\x01a\xc0\x0c\0\x0c\0\x01", head + b"\x3fabc", head + b"\xc0", head + b"\x80\x40",
               struct.pack("!6H", 0, 0, 65535, 65535, 65535, 65535) + good[12:],
               head + (b"\x3f" + b"a" * 63) * 100 + b"\0\0\x0c\0\x01",
               reply + b"\0\0\x0c\0\x01\0\0\0\x78\xff\xff", reply + b"\0\0\x21\0\x01\0\0\0\x78\0\x01\0",
               reply + dns.service("_googlecast._tcp.local") + b"\0\x0c\0\x01\0\0\0\x78\0\x02\xc0\x0c"]
    for _ in range(3000):
        packet = bytearray(good if RANDOM.random() < 0.5 else reply + good[12:] + RANDOM.randbytes(40))
        for _ in range(RANDOM.randint(1, 6)):
            packet[RANDOM.randrange(len(packet))] = RANDOM.choice((0, 1, 0x3F, 0xC0, 0xFF, RANDOM.getrandbits(8)))
        packets.append(bytes(packet[:RANDOM.randint(1, len(packet))]))
    with dns.open_socket(own) as sock:
        for index, packet in enumerate(packets):
            sock.sendto(packet, dns.GROUP if index % 2 else (bridge, 5353))
            if index % 50 == 0:
                time.sleep(0.01)


def main():
    action, own, bridge, speaker, rogue = sys.argv[1:]
    if action == "refused":
        # An address outside of AIRCONNECT_SENDERS, on the same network.
        assert not discover(own, bridge, 5), "a stranger can discover the bridge"
        refused = 0
        for port in range(46100, 46116):
            try:
                with socket.create_connection((bridge, port), timeout=3) as sock:
                    sock.sendall(b"OPTIONS * RTSP/1.0\r\nCSeq: 1\r\n\r\n")
                    assert not sock.recv(100), f"port {port} answered a stranger"
            except ConnectionRefusedError:
                continue
            except ConnectionResetError:
                pass
            refused += 1
        assert refused == 1, f"expected only the AirPlay control port to be open, not {refused}"
        print("strangers are turned away", flush=True)
        return

    found = discover(own, bridge, 40)
    print("receivers:", found, flush=True)
    assert len(found) == 1, "expected exactly the configured speaker"
    (label, port), = found.items()
    assert "Mock %s%n Room" in label and 46100 <= port <= 46115
    if action == "hostile":
        bad_dns(own, bridge)
        bad_requests(bridge, port)
        bad_packets(own, bridge, port)
        assert discover(own, bridge, 10) == found, "discovery stopped working"
    else:
        play(own, bridge, port, speaker)
    assert stats(rogue)["requests"] == 0, "the bridge contacted another device"
    print("ok:", action, flush=True)


if __name__ == "__main__":
    main()
