"""Loopback-only SJ9 probe sequence and outbound policy tests."""
import asyncio
import json
import gzip
import zlib
import unittest
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import urlsplit

from musicflow.server import relay
from musicflow.server.__main__ import FixedSpeakerManager
from musicflow.server.http import HttpServer
from tests.fake_speaker import FakeSpeaker
from tests.test_server import http

HOSTS = {"radio.example"}
URL = "https://radio.example/live.mp3"
DATA = bytes(range(256)) * 128


class RelayTests(unittest.IsolatedAsyncioTestCase):
    async def test_reconnect_after_upstream_disconnect(self):
        attempts = 0

        async def intermittent(url, hosts):
            nonlocal attempts
            attempts += 1
            yield relay.FORMATS["audio/mpeg"], DATA
            if attempts == 2:
                await asyncio.Event().wait()

        with patch.object(relay, "source", intermittent):
            stream = relay.Relay(URL, HOSTS)
            try:
                async with asyncio.timeout(4):
                    while stream.received < len(DATA) * 2:
                        await asyncio.sleep(.05)
                self.assertEqual(stream.retries, 1)
                self.assertIsNone(stream.error)
            finally:
                stream.close()
                await asyncio.gather(stream.task, return_exceptions=True)

    async def test_automatic_policy(self):
        for url, port in (("http://new.example/live", 80), ("https://new.example/live", 443),
                          ("http://new.example:8000/radio", 8000), ("https://new.example:8888/live", 8888)):
            self.assertEqual(relay.destination(url)[1], port)
        for url in ("http://foo.local/", "http://host.internal/", "http://localhost/",
                    "http://127.1/", "http://[::1]/", "https://radio.example:80/",
                    "http://radio.example:22/", "http://radio.example:0/", "http://radio.example:8085/",
                    "http://192.168.1.1/", "http://radio.example:8097/", "http://user@radio.example/"):
            with self.assertRaises(relay.StreamError):
                relay.destination(url)
        with patch.dict("os.environ", {}, clear=True):
            self.assertIsNone(HttpServer(None).relay_hosts)
        with patch.dict("os.environ", MUSICFLOW_RELAY_HOSTS=""):
            self.assertEqual(HttpServer(None).relay_hosts, set())

    async def test_dns_checked_again_on_redirect(self):
        loop = asyncio.get_running_loop()
        public = (0, 0, 0, "", ("8.8.8.8", 8000))
        private = (0, 0, 0, "", ("10.0.0.5", 8000))
        reader = asyncio.StreamReader()
        reader.feed_data(b"HTTP/1.1 302 Found\r\nLocation: /other\r\n\r\n")
        writer = Mock(drain=AsyncMock())
        with patch.object(loop, "getaddrinfo", side_effect=[[public], [public, private]]), \
                patch.object(asyncio, "open_connection", return_value=(reader, writer)) as dial:
            with self.assertRaisesRegex(relay.StreamError, "public IPv4"):
                await anext(relay.source("http://radio.example:8000/live", None))
            dial.assert_awaited_once_with("8.8.8.8", 8000, limit=16384)
            self.assertIn(b"Host: radio.example:8000\r\n", writer.write.call_args.args[0])

    async def test_alternate_port_tls_and_downgrade(self):
        loop = asyncio.get_running_loop()
        reader = asyncio.StreamReader()
        reader.feed_data(b"HTTP/1.1 302 Found\r\nLocation: http://radio.example/live\r\n\r\n")
        writer = Mock(drain=AsyncMock())
        with patch.object(loop, "getaddrinfo", return_value=[(0, 0, 0, "", ("8.8.8.8", 8888))]), \
                patch.object(asyncio, "open_connection", return_value=(reader, writer)) as dial:
            with self.assertRaisesRegex(relay.StreamError, "insecure redirect"):
                await anext(relay.source("https://radio.example:8888/live", None))
            self.assertEqual(dial.await_args.kwargs["server_hostname"], "radio.example")
            self.assertTrue(dial.await_args.kwargs["ssl"].check_hostname)

    async def test_icy_zero_with_speaker_probes(self):
        async with asyncio.timeout(12):
            await self.exercise("audio/mpeg\r\nicy-metaint: 0\r\nContent-Encoding: identity")

    async def read_station(self, headers, body):
        reader = asyncio.StreamReader()
        reader.feed_data(b"ICY 200 OK\r\nContent-Type: audio/mpeg\r\n" + headers + b"\r\n" + body)
        reader.feed_eof()
        writer = Mock(drain=AsyncMock())
        with patch.object(relay, "connect", return_value=(reader, writer)):
            result = b"".join([data async for _, data in relay.source(URL, None)])
            self.assertIn(b"Accept-Encoding: identity", writer.write.call_args.args[0])
            return result

    async def test_metadata_across_http_chunks(self):
        # Split the audio, length byte, metadata and padding at every possible byte.
        raw = b"abc\x02" + b"StreamTitle='Example';".ljust(32, b"\0") + b"def\0ghi\x01" + bytes(16) + b"jk"
        framed = b"".join(b"1\r\n" + bytes([i]) + b"\r\n" for i in raw) + b"0\r\n\r\n"
        for headers, body in [(b"", raw), (b"Transfer-Encoding: chunked\r\n", framed),
                              (b"Content-Encoding: gzip\r\n", gzip.compress(raw)),
                              (b"Content-Encoding: deflate\r\n", zlib.compress(raw))]:
            self.assertEqual(await self.read_station(headers + b"Icy-MetaInt: 3\r\n", body), b"abcdefghijk")

    async def test_invalid_framing(self):
        for header, body in [(b"icy-metaint: -1", DATA), (b"icy-metaint: 3", b"abc\x01short"),
                             (b"Content-Encoding: gzip", b"bad"),
                             (b"Content-Encoding: gzip", gzip.compress(bytes(200000))),
                             (b"Transfer-Encoding: unknown", DATA)]:
            with self.assertRaises(relay.StreamError):
                await self.read_station(header + b"\r\n", body)

    async def test_policy(self):
        for url in ("http://other.example/", "https://radio.example:80/",
                    "http://user@radio.example/", "http://radio.example/#x",
                    "https://radio.example/\r\n", "file:///test"):
            with self.assertRaises(relay.StreamError):
                relay.destination(url, HOSTS)
        loop = asyncio.get_running_loop()
        for addr in ("127.0.0.1", "10.1.1.1", "169.254.169.254", "224.1.1.1", "192.168.1.1"):
            with patch.object(loop, "getaddrinfo", return_value=[(0, 0, 0, "", (addr, 80))]):
                with self.assertRaises(relay.StreamError):
                    await relay.connect("radio.example", 80)

    async def test_redirect_rechecked(self):
        async def redirect(r, w):
            await r.readuntil(b"\r\n\r\n")
            w.write(b"HTTP/1.1 302 Found\r\nLocation: https://other.example/test\r\n\r\n")
            w.close()

        async with await asyncio.start_server(redirect, "127.0.0.1", 0) as station:
            with patch.object(relay, "connect", self.connector(station)):
                with self.assertRaises(relay.StreamError):
                    await anext(relay.source(URL, HOSTS))

    @staticmethod
    def connector(server):
        async def local(host, port, *, secure):
            if not secure or (host, port) != ("radio.example", 443):
                raise AssertionError("Unexpected destination")
            return await asyncio.open_connection("127.0.0.1", server.sockets[0].getsockname()[1])
        return local

    async def test_chunked_live_station_and_sj9_probes(self):
        async with asyncio.timeout(12):
            await self.exercise()

    async def test_aac_live(self):
        async with asyncio.timeout(12):
            await self.exercise("audio/aac", "audio/aac", ".aac")

    async def test_aac_plus_live(self):
        async with asyncio.timeout(12):
            await self.exercise("Audio/AACP; codecs=he-aac", "audio/aacp", ".aac")

    async def test_codec_change_stops_session(self):
        async def changed(url, hosts):
            yield relay.FORMATS["audio/aac"], DATA
            yield relay.FORMATS["audio/mpeg"], DATA

        with patch.object(relay, "source", changed):
            stream = relay.Relay(URL, HOSTS)
            await asyncio.wait_for(stream.task, 2)
            self.assertTrue(stream.closed)
            self.assertIn("changed format", stream.error)
            self.assertEqual(stream.buffer, DATA)

    async def exercise(self, upstream_type="audio/mpeg", mime="audio/mpeg", suffix=".mp3"):
        more, closed = asyncio.Event(), asyncio.Event()

        async def station(r, w):
            await r.readuntil(b"\r\n\r\n")
            w.write(f"HTTP/1.1 200 OK\r\nContent-Type: {upstream_type}\r\nTransfer-Encoding: chunked\r\n\r\n".encode())
            w.write(b"8000\r\n" + DATA + b"\r\n")
            await more.wait()
            w.write(b"4\r\nnext\r\n")
            await r.read()
            w.close()
            closed.set()

        speaker = await FakeSpeaker(tcp_port=19761, udp_port=19762).start()
        self.addAsyncCleanup(speaker.stop)
        mgr = FixedSpeakerManager("127.0.0.1", 19761)
        self.addAsyncCleanup(mgr.stop)
        server = await HttpServer(mgr, "127.0.0.1", 0).start()
        self.addAsyncCleanup(server.stop)
        server.relay_hosts = None
        await mgr.start()
        spk = next(iter(mgr.speakers.values()))
        while not spk.state["online"]:
            await asyncio.sleep(.02)
        base = f"/api/speakers/{spk.id}/"
        port = server.port
        async with await asyncio.start_server(station, "127.0.0.1", 0) as upstream:
            with patch.object(relay, "connect", self.connector(upstream)):
                status, _, _ = await http(port, "POST", base+"play_relay", {"value": URL})
                self.assertEqual(status, 200)
                while not any(m["msg"] == "LOCAL_PLAY_URL" for m in speaker.received):
                    await asyncio.sleep(.01)
                msg = next(m for m in speaker.received if m["msg"] == "LOCAL_PLAY_URL")
                uri = urlsplit(msg["data"]["item"]["uri"])
                self.assertEqual(uri.netloc, f"127.0.0.1:{port}")
                self.assertEqual(uri.path, server.relay.path)
                self.assertTrue(uri.path.endswith(suffix))
                code, headers, body = await http(port, "HEAD", uri.path)
                self.assertEqual((code, body), (200, b""))
                self.assertIn("Content-Type: " + mime, headers)
                self.assertEqual((await http(port, "HEAD", uri.path, host="bad.example"))[0], 403)
                with patch.object(mgr, "target", ("127.0.0.2", 19761)):
                    self.assertEqual((await http(port, "HEAD", uri.path))[0], 404)

                async def request(span):
                    r, w = await asyncio.open_connection("127.0.0.1", port)
                    self.addCleanup(w.close)
                    w.write(f"GET {uri.path} HTTP/1.0\r\nHost: {uri.netloc}\r\nRange: bytes={span}\r\n\r\n".encode())
                    return await r.readuntil(b"\r\n\r\n"), r

                for last in (511, 31743):
                    head, r = await request(f"0-{last}")
                    self.assertIn(f"Content-Type: {mime}".encode(), head)
                    self.assertIn(f"Content-Range: bytes 0-{last}/*".encode(), head)
                    self.assertEqual(await r.read(), DATA[:last+1])
                for invalid in ("0-999999999", "11-3", "0-1,2-3"):
                    self.assertIn(b"416", (await request(invalid))[0])
                head, r = await request("0-")
                self.assertIn(f"Content-Type: {mime}".encode(), head)
                self.assertNotIn(b"Content-Length", head)
                self.assertEqual(await r.readexactly(len(DATA)), DATA)
                more.set()
                self.assertEqual(await r.readexactly(4), b"next")
                info = json.loads((await http(port, "GET", "/api/info"))[2])
                self.assertEqual(info["relay"]["received"], len(DATA)+4)
                self.assertEqual(info["relay"]["mime"], mime)
                self.assertNotIn(uri.path, str(info))
                self.assertEqual((await http(port, "POST", base+"stop", {}))[0], 200)
                self.assertEqual(await r.read(), b"")
                await closed.wait()
                self.assertEqual((await http(port, "HEAD", uri.path))[0], 404)
