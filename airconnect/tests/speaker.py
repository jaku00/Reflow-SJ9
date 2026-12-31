"""Mock speaker: a UPnP renderer (dlna), a Cast receiver (cast) or a stranger (rogue).

Usage: speaker.py ROLE ADDRESS. GET /stats on port 8080 tells what it has seen.
"""
import json
import re
import socket
import ssl
import struct
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import dns

ROLE, ADDRESS = sys.argv[1:3]
# Text that a careless program would use as a format string.
NAME = "Mock %s%n Room"
STATS = {"requests": 0, "plays": 0, "stops": 0, "bytes": 0, "magic": "", "volumes": 0, "uris": []}
SERVICES = ("AVTransport", "RenderingControl", "ConnectionManager")
state = "STOPPED"
uri = None

DESCRIPTION = """<?xml version="1.0"?><root xmlns="urn:schemas-upnp-org:device-1-0"><device>
<deviceType>urn:schemas-upnp-org:device:MediaRenderer:1</deviceType><friendlyName>%s</friendlyName>
<modelName>Mock</modelName><modelNumber>1</modelNumber><UDN>uuid:mock-%s</UDN><serviceList>%s</serviceList>
</device></root>""" % (NAME, ROLE, "".join(
    f"<service><serviceType>urn:schemas-upnp-org:service:{s}:1</serviceType>"
    f"<serviceId>urn:upnp-org:serviceId:{s}</serviceId><controlURL>/{s}/control</controlURL>"
    f"<eventSubURL>/{s}/event</eventSubURL><SCPDURL>/{s}.xml</SCPDURL></service>" for s in SERVICES))


def fetch(url):
    """Plays a stream the way a speaker would: reads it until it ends."""
    global state
    try:
        with urllib.request.urlopen(url, timeout=10) as stream:
            STATS["magic"] = ""
            while data := stream.read1(4096):
                if not STATS["magic"]:
                    STATS["magic"] = data[:4].decode("latin-1")
                STATS["bytes"] += len(data)
    except OSError as error:
        print("stream ended:", error, flush=True)
    state = "STOPPED"


def play(url):
    global state
    state = "PLAYING"
    STATS["plays"] += 1
    STATS["uris"].append(url)
    threading.Thread(target=fetch, args=(url,), daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, kind="text/xml", headers=()):
        body = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for key, value in headers:
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/stats":
            return self.reply(json.dumps(STATS), "application/json")
        STATS["requests"] += 1
        self.reply(DESCRIPTION)

    def do_SUBSCRIBE(self):
        STATS["requests"] += 1
        self.reply("", headers=(("SID", f"uuid:sid{self.path.replace('/', '-')}"), ("TIMEOUT", "Second-120")))

    do_UNSUBSCRIBE = do_SUBSCRIBE

    def do_POST(self):
        global state, uri
        STATS["requests"] += 1
        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        kind, action = re.search(r'"?(urn:[^#"]+)#(\w+)', self.headers["SOAPACTION"]).groups()
        result = ""
        if action == "SetAVTransportURI":
            uri = re.search("<CurrentURI>(.*?)</CurrentURI>", body)[1]
        elif action == "Play" and state != "PLAYING":
            play(uri)
        elif action == "Stop":
            state = "STOPPED"
            STATS["stops"] += 1
        elif action == "SetVolume":
            STATS["volumes"] += 1
        elif action == "GetVolume":
            result = "<CurrentVolume>20</CurrentVolume>"
        elif action == "GetTransportInfo":
            result = f"<CurrentTransportState>{state}</CurrentTransportState>"
        self.reply('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">'
                   f'<s:Body><u:{action}Response xmlns:u="{kind}">{result}</u:{action}Response></s:Body></s:Envelope>')


def ssdp():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("", 1900))
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                    socket.inet_aton("239.255.255.250") + socket.inet_aton(ADDRESS))
    while True:
        data, peer = sock.recvfrom(4096)
        target = re.search(rb"(?im)^ST:\s*(\S+)", data)
        if not data.startswith(b"M-SEARCH") or not target:
            continue
        sock.sendto(b"HTTP/1.1 200 OK\r\nCACHE-CONTROL: max-age=1800\r\nEXT:\r\nLOCATION: http://%s:8080/desc.xml\r\n"
                    b"SERVER: Mock/1 UPnP/1.0 Mock/1\r\nST: %s\r\nUSN: uuid:mock-%s::%s\r\n\r\n"
                    % (ADDRESS.encode(), target[1], ROLE.encode(), target[1]), peer)


def cast_discovery():
    sock = dns.open_socket(ADDRESS)
    kind = dns.service("_googlecast._tcp.local")
    instance = dns.name([b"mock-" + ROLE.encode(), b"_googlecast", b"_tcp", b"local"])
    host = dns.service("mock.local")
    text = [b"id=mock" + ROLE.encode(), b"md=Mock", b"fn=" + NAME.encode(), b"ca=4"]
    packet = dns.answer(
        dns.record(kind, dns.PTR, instance),
        dns.record(instance, dns.TXT, b"".join(bytes([len(x)]) + x for x in text)),
        dns.record(instance, dns.SRV, struct.pack("!HHH", 0, 0, 8009) + host),
        dns.record(host, dns.A, socket.inet_aton(ADDRESS)))
    sock.settimeout(1)
    announced = 0
    while True:
        try:
            data, _ = sock.recvfrom(9000)
            asked = b"_googlecast" in data and not data[2] & 0x80
        except TimeoutError:
            asked = False
        # A query sent before this container was ready is lost, so announce regularly as well.
        if asked or time.monotonic() - announced > 5:
            sock.sendto(packet, dns.GROUP)
            announced = time.monotonic()


def varint(value):
    out = b""
    while value > 127:
        out += bytes([value & 127 | 128])
        value >>= 7
    return out + bytes([value])


def cast_message(source, destination, namespace, payload):
    out = b"\x08\x00"
    for tag, text in ((2, source), (3, destination), (4, namespace), (6, json.dumps(payload))):
        if tag == 6:
            out += b"\x28\x00"
        out += bytes([tag << 3 | 2]) + varint(len(text)) + text.encode()
    return struct.pack("!I", len(out)) + out


def parse_cast(data):
    fields, offset = {}, 0

    def number():
        nonlocal offset
        value = shift = 0
        while True:
            byte = data[offset]
            offset += 1
            value |= (byte & 127) << shift
            shift += 7
            if byte < 128:
                return value

    while offset < len(data):
        key = number()
        value = number()
        if key & 7 == 2:
            value, offset = data[offset:offset + value].decode(), offset + value
        fields[key >> 3] = value
    return fields


def cast_session(sock):
    global state
    media = None

    def read(size):
        data = b""
        while len(data) < size:
            chunk = sock.recv(size - len(data))
            if not chunk:
                raise EOFError
            data += chunk
        return data

    while True:
        fields = parse_cast(read(struct.unpack("!I", read(4))[0]))
        message = json.loads(fields[6])
        kind = message["type"]
        reply = None
        if kind == "PING":
            reply = {"type": "PONG"}
        elif kind == "LAUNCH":
            reply = {"type": "RECEIVER_STATUS", "status": {"applications": [
                {"appId": message["appId"], "sessionId": "s%n1", "transportId": "t%s1"}]}}
        elif kind == "LOAD":
            media = message["media"]["contentId"]
            reply = {"type": "MEDIA_STATUS", "status": [{"mediaSessionId": 1, "playerState": "PAUSED"}]}
        elif kind == "PLAY":
            if media:
                play(media)
                media = None
            reply = {"type": "MEDIA_STATUS", "status": [{"mediaSessionId": 1, "playerState": "PLAYING"}]}
        elif kind == "STOP":
            STATS["stops"] += 1
            reply = {"type": "MEDIA_STATUS", "status": [{"mediaSessionId": 1, "playerState": "IDLE"}]}
        elif kind == "SET_VOLUME":
            STATS["volumes"] += 1
            reply = {"type": "RECEIVER_STATUS", "status": {"volume": {"level": 0.2}}}
        if reply:
            if "requestId" in message:
                reply["requestId"] = message["requestId"]
            sock.sendall(cast_message(fields[3], fields[2], fields[4], reply))
        if STATS["stops"] == 1 and kind == "STOP":
            # The first session ends with a frame that claims to be 4 GB long.
            sock.sendall(b"\xff\xff\xff\xff" + b"A" * 5000)
            time.sleep(1)
            return


def cast_server():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain("/certificate/cert.pem", "/certificate/key.pem")
    server = socket.create_server((ADDRESS, 8009))
    while True:
        plain, _ = server.accept()
        STATS["requests"] += 1
        try:
            with context.wrap_socket(plain, server_side=True) as sock:
                cast_session(sock)
        except (OSError, EOFError) as error:
            print("cast session ended:", repr(error), flush=True)


if __name__ == "__main__":
    workers = {"dlna": [ssdp], "cast": [cast_discovery, cast_server], "rogue": [ssdp, cast_discovery, cast_server]}
    for worker in workers[ROLE]:
        threading.Thread(target=worker, daemon=True).start()
    ThreadingHTTPServer((ADDRESS, 8080), Handler).serve_forever()
