"""Single live MP3/AAC relay. Only the configured speaker can read the current session."""
import asyncio
import ipaddress
import re
import secrets
import socket
import ssl
import time
import zlib
from urllib.parse import urljoin, urlsplit

from .. import __version__
from .ma_streams import allowed_stream

WINDOW = 1024 * 1024
MAX_RANGE = 256 * 1024
# A real-time player stops reading while its own buffer is full. Allow for that,
# and keep the kernel send buffer small so writes resume in short steps.
STALL_TIMEOUT = 45
SEND_BUFFER = 128 * 1024
FORMATS = {
    "audio/mpeg": ("audio/mpeg", ".mp3"),
    "audio/x-mpeg": ("audio/mpeg", ".mp3"),
    "audio/mpeg3": ("audio/mpeg", ".mp3"),
    "audio/aac-adts": ("audio/aac", ".aac"),
    "audio/x-aacp": ("audio/aacp", ".aac"),
    "audio/mp3": ("audio/mpeg", ".mp3"),
    "audio/x-mp3": ("audio/mpeg", ".mp3"),
    "audio/aac": ("audio/aac", ".aac"),
    "audio/aacp": ("audio/aacp", ".aac"),
    "audio/x-aac": ("audio/aac", ".aac"),
    "audio/aac+": ("audio/aacp", ".aac"),
}


class StreamError(Exception):
    pass


# Common Icecast/Shoutcast listener ports. Never turn this into an arbitrary TCP proxy.
RADIO_PORTS = frozenset({*range(8000, 8011), 8020, 8030, 8040, 8050, 8060, 8070,
                         8080, 8090, 8100, 8200, 8300, 8400, 8443, 8500, 8800, 8888, 9000})
DOMAIN = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


def public(ip):
    return (ip.is_global and not ip.is_multicast and not ip.is_reserved
            and not ip.is_loopback and not ip.is_link_local
            and ip.packed[:3] not in (b"\xc0\x00\x00", b"\xc0\x58\x63"))


def destination(url, hosts=None):
    if (not isinstance(url, str) or len(url) > 4096 or not url.isascii() or "\\" in url
            or "#" in url or any(ord(c) <= 32 or ord(c) == 127 for c in url)):
        raise StreamError("Invalid relay URL")
    try:
        u = urlsplit(url)
        default = {"http": 80, "https": 443}.get(u.scheme)
        port = default if u.port is None else u.port
        host = u.hostname
        if not default or not host or u.username is not None or u.netloc.endswith(":"):
            raise StreamError("Use HTTP or HTTPS without credentials")
        if not DOMAIN.fullmatch(host):
            if not public(ipaddress.IPv4Address(host)):
                raise StreamError("Private and special-use radio addresses are blocked")
        elif host.endswith((".local", ".lan", ".internal", ".localhost", ".home.arpa")):
            raise StreamError("Use a public radio hostname")
        if hosts is not None and host not in hosts:
            raise StreamError("Station blocked by the configured host list")
        if port != default and (hosts is not None or port not in RADIO_PORTS):
            raise StreamError("Unsupported radio port")
    except ValueError:
        raise StreamError("Invalid station address") from None
    return u, port


async def connect(host, port, *, secure=None):
    # Connect to the checked numeric address, without resolving the hostname again.
    results = await asyncio.get_running_loop().getaddrinfo(
        host, port, family=socket.AF_INET, type=socket.SOCK_STREAM)
    addresses = [ipaddress.IPv4Address(item[4][0]) for item in results]
    if not addresses or any(not public(ip) for ip in addresses):
        raise StreamError("Station must resolve to public IPv4 addresses")
    if secure is None:
        secure = port == 443
    tls = {"ssl": ssl.create_default_context(), "server_hostname": host} if secure else {}
    return await asyncio.open_connection(str(addresses[0]), port, limit=16384, **tls)


async def chunks(reader, chunked):
    while True:
        if not chunked:
            data = await reader.read(16384)
            if not data:
                return
            yield data
            continue
        line = await reader.readuntil(b"\r\n")
        size = line[:-2].split(b";", 1)[0]
        if not re.fullmatch(rb"[0-9a-fA-F]{1,8}", size):
            raise StreamError("Invalid HTTP audio framing")
        left = int(size, 16)
        if not left:
            return
        while left:
            data = await reader.read(min(left, 16384))
            if not data:
                raise StreamError("Station closed during a chunk")
            left -= len(data)
            yield data
        if await reader.readexactly(2) != b"\r\n":
            raise StreamError("Invalid HTTP audio framing")


async def decoded_body(reader, headers):
    """Undo HTTP chunk framing and optional compression before counting ICY bytes."""
    transfer = headers.get("transfer-encoding", "").lower()
    if transfer not in ("", "identity", "chunked"):
        raise StreamError("Unsupported HTTP transfer encoding")
    coding = headers.get("content-encoding", "").lower()
    if coding not in ("", "identity", "gzip", "x-gzip", "deflate"):
        raise StreamError("Unsupported HTTP content compression")
    decoder = None
    if coding in ("gzip", "x-gzip", "deflate"):
        decoder = zlib.decompressobj(15 if coding == "deflate" else 31)
    # Bound expansion even for mislabeled or hostile responses.
    budget = 65536
    async for data in chunks(reader, transfer == "chunked"):
        if decoder is None:
            yield data
            continue
        budget = min(1048576, budget + 32 * len(data))
        while data:
            try:
                block = decoder.decompress(data, 16384)
            except zlib.error:
                raise StreamError("Invalid compressed audio response") from None
            budget -= len(block)
            if budget < 0 or decoder.unused_data:
                raise StreamError("Unexpected compressed audio response")
            data = decoder.unconsumed_tail
            if block:
                yield block
    if decoder and not decoder.eof:
        raise StreamError("Truncated compressed audio response")


async def audio_body(reader, headers):
    """Discard ICY length bytes and metadata, independent of network read boundaries."""
    raw = headers.get("icy-metaint", "0")
    if not re.fullmatch(r"[0-9]{1,10}", raw):
        raise StreamError("Invalid ICY metadata interval")
    interval = remaining = int(raw)
    skip = 0
    async for block in decoded_body(reader, headers):
        if not interval:
            yield block
            continue
        audio = bytearray()
        pos = 0
        while pos < len(block):
            if skip:
                count = min(skip, len(block) - pos)
                pos += count
                skip -= count
            elif remaining:
                count = min(remaining, len(block) - pos)
                audio.extend(block[pos:pos + count])
                remaining -= count
                pos += count
            else:
                skip = block[pos] * 16
                pos += 1
                remaining = interval
        if audio:
            yield bytes(audio)
    if skip:
        raise StreamError("Truncated ICY metadata block")


async def source(url, hosts, ma=None):
    for _ in range(4):
        if ma:
            if not allowed_stream(ma, url):
                raise StreamError("Invalid Music Assistant destination")
            u = urlsplit(url)
            port = u.port
            reader, writer = await asyncio.open_connection(u.hostname, port, limit=16384)
        else:
            u, port = destination(url, hosts)
            reader, writer = await connect(u.hostname, port, secure=u.scheme == "https")
        try:
            path = (u.path or "/") + ("?" + u.query if u.query else "")
            writer.write((f"GET {path} HTTP/1.1\r\nHost: {u.netloc}\r\n"
                          f"User-Agent: Reflow-SJ9/{__version__}\r\nAccept: audio/mpeg, audio/aac, audio/aacp, */*\r\n"
                          "Accept-Encoding: identity\r\nConnection: close\r\n\r\n").encode("ascii"))
            await writer.drain()
            head = await reader.readuntil(b"\r\n\r\n")
            lines = head[:-4].decode("latin1").split("\r\n")
            code = int(lines[0].split()[1])
            headers = {}
            for line in lines[1:]:
                key, _, val = line.partition(":")
                headers[key.lower()] = val.strip()
            if code in (301, 302, 303, 307, 308) and headers.get("location"):
                if ma:
                    raise StreamError("Music Assistant redirects are disabled")
                url = urljoin(url, headers["location"])
                if u.scheme == "https" and urlsplit(url).scheme != "https":
                    raise StreamError("Refused insecure redirect")
                continue
            if code != 200:
                raise StreamError(f"Station returned HTTP {code}")
            mime = headers.get("content-type", "").split(";")[0].strip().lower()
            fmt = FORMATS.get(mime)
            if ma and mime in ("audio/flac", "audio/x-flac", "audio/wav", "audio/x-wav"):
                fmt = ("audio/flac", ".flac") if "flac" in mime else ("audio/wav", ".wav")
            if not fmt:
                raise StreamError("Use a direct MP3, AAC or AAC+ stream")
            async for data in audio_body(reader, headers):
                yield fmt, data
            return
        finally:
            writer.close()
    raise StreamError("Too many redirects")


class Relay:
    def __init__(self, url, hosts, ma=None):
        self.ma = ma
        self.consumed = 0
        self.eof = False
        self.progress = asyncio.Event()
        self.path = None
        self.mime = None
        self.buffer = bytearray()
        self.start_retries = 0
        self.received = self.sent = self.clients = self.retries = 0
        self.last = time.monotonic()
        self.changed = asyncio.Event()
        self.ready = asyncio.Event()
        self.error = None
        self.closed = False
        self.task = asyncio.create_task(self.run(url, hosts))

    def close(self):
        self.closed = True
        self.changed.set()
        self.ready.set()
        self.progress.set()
        self.task.cancel()

    def info(self):
        return dict(active=not self.closed, source="music_assistant" if self.ma else "station", mime=self.mime, received=self.received, sent=self.sent,
                    clients=self.clients, retries=self.retries, start_retries=self.start_retries, error=self.error)

    async def run(self, url, hosts):
        failures = 0
        try:
            while True:
                stream = source(url, hosts, self.ma) if self.ma else source(url, hosts)
                started = time.monotonic()
                try:
                    while True:
                        (mime, suffix), data = await asyncio.wait_for(anext(stream), 15)
                        if self.mime is None:
                            self.mime = mime
                            self.path = "/relay/" + secrets.token_hex(24) + suffix
                        elif self.mime != mime:
                            raise StreamError("Station changed format. Restart playback.")
                        if not self.clients and time.monotonic() - self.last > 45:
                            return
                        # MA may deliver an entire track faster than real time.
                        # Retain the beginning through probes, then pace reads by
                        # the continuous GET so no unread bytes are overwritten.
                        if self.ma:
                            while self.received + len(data) - self.consumed > WINDOW // 2:
                                self.progress.clear()
                                await asyncio.wait_for(self.progress.wait(), 45)
                        self.received += len(data)
                        self.buffer.extend(data)
                        if len(self.buffer) > WINDOW:
                            del self.buffer[:-WINDOW]
                        self.changed.set()
                        self.error = None
                        if self.received >= 2048:
                            self.ready.set()
                except StreamError as exc:
                    self.error = str(exc)
                    return
                except StopAsyncIteration:
                    if self.ma:
                        if not self.received:
                            self.error = "Empty Music Assistant stream"
                            return
                        self.eof = True
                        self.ready.set()
                        self.changed.set()
                        while self.consumed < self.received:
                            self.progress.clear()
                            try:
                                await asyncio.wait_for(self.progress.wait(), 45)
                            except TimeoutError:
                                self.error = "Speaker did not finish reading the stream"
                                return
                        return
                    self.error = "Stream disconnected or timed out" if self.ma else "Station disconnected or timed out"
                except (OSError, asyncio.IncompleteReadError, TimeoutError):
                    self.error = "Stream disconnected or timed out" if self.ma else "Station disconnected or timed out"
                finally:
                    await stream.aclose()
                if time.monotonic() - started > 60:
                    failures = 0
                if self.ma or not self.ready.is_set() or failures >= 3:
                    return
                failures += 1
                self.retries += 1
                await asyncio.sleep(failures)
        except Exception:
            self.error = "Invalid station response"
        finally:
            self.closed = True
            self.ready.set()
            self.changed.set()

    async def serve(self, writer, method, header):
        # SJ9 probes bounded byte ranges before opening the continuous GET.
        match = re.fullmatch(r"bytes=(\d{1,15})-(\d{0,15})", header) if header else None
        pos = int(match[1]) if match else 0
        end = int(match[2]) + 1 if match and match[2] else None
        if ((header and not match) or pos > self.received or (65536 <= pos < self.received - WINDOW)
                or (end and not 0 < end - pos <= MAX_RANGE)):
            writer.write(b"HTTP/1.0 416 Range Not Satisfiable\r\nConnection: close\r\n\r\n")
            await writer.drain()
            return
        if end:
            status = (f"206 Partial Content\r\nContent-Range: bytes {pos}-{end-1}/*\r\n"
                      f"Content-Length: {end-pos}")
        else:
            status = "200 OK"
        # A player reopening the URL after a long pause probes byte zero
        # again. Anchor its probes and continuous GET near the live edge.
        if self.received > WINDOW and pos < 65536:
            pos += self.received - 65536
            if end:
                end += self.received - 65536
        writer.write((f"HTTP/1.0 {status}\r\nContent-Type: {self.mime}\r\nAccept-Ranges: bytes\r\n"
                      "Cache-Control: no-store\r\nConnection: close\r\n\r\n").encode())
        self.clients += 1
        try:
            sock = writer.get_extra_info("socket")
            if sock is not None:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, SEND_BUFFER)
            await asyncio.wait_for(writer.drain(), 5)
            while method == "GET" and not self.closed and (not end or pos < end):
                offset = pos - (self.received - len(self.buffer))
                if offset < 0:
                    return
                if pos == self.received:
                    if self.eof:
                        break
                    self.changed.clear()
                    await self.changed.wait()
                    continue
                count = min(16384, end-pos) if end else 16384
                block = self.buffer[offset:offset+count]
                writer.write(block)
                await asyncio.wait_for(writer.drain(), STALL_TIMEOUT)
                pos += len(block)
                self.sent += len(block)
                if self.ma and not end and pos > self.consumed:
                    self.consumed = pos
                    self.progress.set()
        except (OSError, TimeoutError):
            pass
        finally:
            self.clients -= 1
            self.last = time.monotonic()

