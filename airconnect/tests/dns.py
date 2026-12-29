"""Just enough mDNS for the tests. Never contacts anything but the isolated test network."""
import socket
import struct

GROUP = ("224.0.0.251", 5353)
A, PTR, TXT, SRV = 1, 12, 16, 33


def open_socket(address):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    sock.bind(("", 5353))
    member = socket.inet_aton(GROUP[0]) + socket.inet_aton(address)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, member)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(address))
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
    return sock


def name(labels):
    return b"".join(bytes([len(x)]) + x for x in labels) + b"\0"


def service(text):
    return name([part.encode() for part in text.split(".")])


def question(text, kind=PTR):
    return struct.pack("!6H", 0, 0, 1, 0, 0, 0) + service(text) + struct.pack("!HH", kind, 1)


def record(owner, kind, data, ttl=120):
    return owner + struct.pack("!HHIH", kind, 1, ttl, len(data)) + data


def answer(*records):
    return struct.pack("!6H", 0, 0x8400, 0, len(records), 0, 0) + b"".join(records)


def read_name(packet, offset):
    labels, end = [], None
    for _ in range(64):
        size = packet[offset]
        if size >= 0xC0:
            end = end or offset + 2
            offset = (size & 0x3F) << 8 | packet[offset + 1]
        elif size:
            labels.append(packet[offset + 1:offset + 1 + size])
            offset += 1 + size
        else:
            return labels, end or offset + 1
    raise ValueError("name does not end")


def records(packet):
    """Yields (labels, type, data offset, data) of all answers."""
    _, _, questions, *counts = struct.unpack_from("!6H", packet)
    offset = 12
    for _ in range(questions):
        _, offset = read_name(packet, offset)
        offset += 4
    for _ in range(sum(counts)):
        labels, offset = read_name(packet, offset)
        kind, _, _, size = struct.unpack_from("!HHIH", packet, offset)
        offset += 10
        yield labels, kind, offset, packet[offset:offset + size]
        offset += size
