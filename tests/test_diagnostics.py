"""Simulated playback failures and recovery. Loopback only, no station or speaker is contacted."""
import asyncio
import json
import socket
import ssl
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import urlsplit

from musicflow.server import relay
from musicflow.server.__main__ import FixedSpeakerManager
from musicflow.server.http import HttpServer, validate_command
from tests.fake_speaker import FakeSpeaker
from tests.test_server import http

URL = "https://radio.example/private-path.mp3?token=secret"
PRIVATE = ("radio.example", "private-path", "token", "secret", "10.0.0.5", "/relay/", "upstream-text")
AUDIO = bytes(range(256)) * 32


class DiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    def assert_private(self, value):
        for text in PRIVATE:
            self.assertNotIn(text, str(value))

    async def failed(self, *patches, ma=None, url=URL):
        for item in patches:
            item.start()
        try:
            stream = relay.Relay(url, None, ma)
            await asyncio.wait_for(stream.task, 5)
        finally:
            for item in patches:
                item.stop()
        info = stream.info()
        self.assertEqual((info["state"], info["active"]), ("failed", False))
        self.assert_private(info)
        return info["error_code"], info["error"]

    def reply(self, data):
        reader = asyncio.StreamReader()
        reader.feed_data(data)
        reader.feed_eof()
        return patch.object(relay, "connect", return_value=(reader, Mock(drain=AsyncMock())))

    async def test_connection_failures(self):
        certificate = ssl.SSLCertVerificationError(1, "upstream-text for radio.example")
        for exc, code, text in [
            (socket.gaierror(-2, "radio.example unknown"), "dns", "DNS settings"),
            (certificate, "tls", "certificate"),
            (ssl.SSLError(1, "upstream-text"), "tls", "secure connection"),
            (ConnectionRefusedError(111, "10.0.0.5 refused"), "connection", "Could not connect"),
            (TimeoutError("10.0.0.5"), "timeout", "did not respond"),
        ]:
            with self.subTest(code=code, text=text):
                result = await self.failed(patch.object(relay, "connect", side_effect=exc))
                self.assertEqual(result[0], code)
                self.assertIn(text, result[1])

    async def test_resolver_and_private_destination(self):
        loop = asyncio.get_running_loop()
        result = await self.failed(patch.object(loop, "getaddrinfo", side_effect=socket.gaierror(-2, "secret")))
        self.assertEqual(result[0], "dns")
        address = [(0, 0, 0, "", ("10.0.0.5", 443))]
        result = await self.failed(patch.object(loop, "getaddrinfo", return_value=address))
        self.assertEqual(result[0], "destination")
        self.assertIn("public IPv4", result[1])

    async def test_real_tls_handshake_with_plain_http_server(self):
        async def plain(r, w):
            w.write(b"HTTP/1.1 400 upstream-text\r\n\r\n")
            await w.drain()
            w.close()

        dial = asyncio.open_connection
        async with await asyncio.start_server(plain, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]

            async def local(host, _, **kwargs):
                return await dial("127.0.0.1", port, **kwargs)

            address = [(0, 0, 0, "", ("8.8.8.8", 443))]
            result = await self.failed(
                patch.object(asyncio.get_running_loop(), "getaddrinfo", return_value=address),
                patch.object(asyncio, "open_connection", local))
        self.assertEqual(result[0], "tls")

    async def test_http_and_format_failures(self):
        for status, hint in [(403, "login"), (404, "updated stream URL"), (503, "later"), (418, "Check")]:
            code, error = await self.failed(self.reply(f"HTTP/1.1 {status} upstream-text\r\n\r\n".encode()))
            self.assertEqual(code, "http")
            self.assertIn(hint, error)
            self.assertIn(str(status), error)
        for mime, hint in [("text/html", "web page"), ("audio/x-mpegurl", "playlist"),
                           ("audio/ogg", "MP3, AAC"), ("upstream-text/secret", "MP3, AAC")]:
            code, error = await self.failed(self.reply(f"HTTP/1.1 200 OK\r\nContent-Type: {mime}\r\n\r\n".encode()))
            self.assertEqual(code, "format")
            self.assertIn(hint, error)
        for data, code in [(b"upstream-text\r\n\r\n", "response"), (b"HTTP/1.1 999999 X\r\n\r\n", "response"),
                           (b"", "connection"), (b"HTTP/1.1 200 OK\r\nContent-Type: audio/mpeg\r\n\r\n", "connection")]:
            self.assertEqual((await self.failed(self.reply(data)))[0], code)

    async def test_music_assistant_is_named(self):
        origin = "http://10.0.0.5:8097"
        for exc, code in [(ConnectionRefusedError("10.0.0.5"), "connection"), (TimeoutError(), "timeout")]:
            result = await self.failed(patch.object(asyncio, "open_connection", side_effect=exc),
                                       ma=origin, url=origin + "/flow/s/q/i/p.mp3")
            self.assertEqual(result[0], code)
            self.assertIn("Music Assistant", result[1])

    async def test_destination_restrictions(self):
        for url, hosts in [("http://10.0.0.5/secret", None), ("http://secret.local/", None),
                           ("https://user:secret@radio.example/", None), ("https://radio.example:22/", None),
                           (URL, {"other.example"}), ("ftp://radio.example/", None), (URL + "#x", None)]:
            with self.assertRaises(relay.StreamError) as caught:
                relay.destination(url, hosts)
            self.assertEqual(caught.exception.code, "destination")
            self.assert_private(caught.exception)

    async def test_url_validation_does_not_quote_the_url(self):
        for url in ("http://radio.example:secret/", "http://[secret/", "http://secret\u2100.example/"):
            with self.assertRaises(ValueError) as caught:
                validate_command("play_relay", url)
            self.assert_private(caught.exception)

    async def test_states_follow_evidence(self):
        more = asyncio.Queue()

        async def station(url, hosts):
            while True:
                yield relay.FORMATS["audio/mpeg"], await more.get()

        with patch.object(relay, "source", station):
            stream = relay.Relay(URL, None)
            try:
                await asyncio.sleep(0)
                self.assertEqual(stream.state, "connecting")
                more.put_nowait(AUDIO)
                await stream.ready.wait()
                self.assertEqual(stream.state, "buffering")
                writer = Mock(drain=AsyncMock())
                writer.get_extra_info.return_value = None
                await stream.serve(writer, "HEAD", None)
                self.assertEqual(stream.state, "buffering")  # headers alone are not audio
                player = asyncio.create_task(stream.serve(writer, "GET", None))
                while not stream.sent:
                    await asyncio.sleep(0)
                self.assertEqual(stream.state, "transferring")
                stream.sent_at -= 20  # the player is draining its own buffer
                self.assertEqual(stream.state, "transferring")
                stream.sent_at -= 30
                self.assertEqual(stream.state, "buffering")
                player.cancel()
                await asyncio.gather(player, return_exceptions=True)
                stream.close()
                self.assertEqual(stream.state, "stopped")
            finally:
                stream.close()
                await asyncio.gather(stream.task, return_exceptions=True)

    async def expire(self, sent=0, paused=False):
        more = asyncio.Queue()

        async def station(url, hosts):
            while True:
                yield relay.FORMATS["audio/mpeg"], await more.get()

        with patch.object(relay, "source", station):
            stream = relay.Relay(URL, None)
            more.put_nowait(AUDIO)
            await stream.ready.wait()
            stream.sent, stream.paused = sent, paused
            stream.last -= 46
            more.put_nowait(AUDIO)
            await asyncio.wait_for(stream.task, 2)
            return stream

    async def test_speaker_never_requests_audio(self):
        stream = await self.expire()
        self.assertEqual((stream.state, stream.error_code), ("failed", "speaker"))
        self.assertIn("never requested audio", stream.error)
        for kwargs in ({"sent": 100}, {"paused": True}):
            stream = await self.expire(**kwargs)
            self.assertEqual((stream.state, stream.error), ("stopped", None))

    async def test_stalled_command_reports_the_speaker(self):
        server = HttpServer(None)
        spk = SimpleNamespace(client=object(), command=AsyncMock(), play_uri=None,
                              state={"online": True, "function": 0, "play": {"state": "buffering"}})
        r = server.relay = SimpleNamespace(sent=0, clients=0, start_retries=0, closed=False, close=Mock())
        with patch("musicflow.server.http.asyncio.sleep", new=AsyncMock()):
            await server._watch_start(spk, r, URL, spk.client)
        self.assertEqual((r.error, r.error_code), (relay.NEVER_REQUESTED, "speaker"))

    async def test_automatic_retry_shows_then_clears_error(self):
        resume, attempts = asyncio.Event(), 0

        async def intermittent(url, hosts):
            nonlocal attempts
            attempts += 1
            yield relay.FORMATS["audio/mpeg"], AUDIO
            if attempts == 1:
                raise ConnectionResetError("10.0.0.5")
            await resume.wait()

        with patch.object(relay, "source", intermittent):
            stream = relay.Relay(URL, None)
            try:
                async with asyncio.timeout(4):
                    while not stream.error:
                        await asyncio.sleep(.01)
                    self.assertEqual((stream.state, stream.error_code), ("connecting", "connection"))
                    self.assert_private(stream.info())
                    while stream.error:
                        await asyncio.sleep(.01)
                self.assertEqual((stream.state, stream.error_code, stream.retries), ("buffering", None, 1))
            finally:
                stream.close()
                await asyncio.gather(stream.task, return_exceptions=True)

    async def reconnect(self, *replies):
        """Play audio, lose the station, then answer each reconnect with the next reply."""
        audio = b"HTTP/1.1 200 OK\r\nContent-Type: audio/mpeg\r\n\r\n" + AUDIO
        replies, delays, errors, live = [audio, *replies], [], [], asyncio.Event()
        attempts = 0
        sleep = asyncio.sleep

        async def connect(*args, **kwargs):
            nonlocal attempts
            data = replies[attempts]
            attempts += 1
            reader = asyncio.StreamReader()
            if data is None:  # the station is back and stays connected
                reader.feed_data(audio)
                live.set()
            else:
                reader.feed_data(data)
                reader.feed_eof()
            return reader, Mock(drain=AsyncMock())

        async def record(delay):
            delays.append(delay)
            errors.append(stream.info())
            await sleep(0)

        with patch.object(relay, "connect", connect), patch.object(asyncio, "sleep", record):
            stream = relay.Relay(URL, None)
            try:
                async with asyncio.timeout(3):
                    recovered = asyncio.create_task(live.wait())
                    await asyncio.wait({stream.task, recovered}, return_when=asyncio.FIRST_COMPLETED)
                    recovered.cancel()
                    while live.is_set() and stream.received < 2 * len(AUDIO):
                        await sleep(0)
                info = stream.info()
            finally:
                stream.close()
                await asyncio.gather(stream.task, return_exceptions=True)
        for item in (info, *errors):
            self.assert_private(item)
        return info, attempts, delays, errors

    async def test_temporary_http_error_during_reconnect_recovers(self):
        for status in (429, 500, 503, 599):
            with self.subTest(status=status):
                busy = f"HTTP/1.1 {status} upstream-text\r\n\r\n".encode()
                info, attempts, delays, errors = await self.reconnect(busy, busy, None)
                self.assertEqual((attempts, info["retries"], delays), (4, 3, [1, 2, 3]))
                self.assertEqual((errors[1]["state"], errors[1]["error_code"]), ("connecting", "http"))
                self.assertIn(str(status), errors[1]["error"])
                self.assertEqual((info["state"], info["error"], info["error_code"]), ("buffering", None, None))

    async def test_temporary_http_error_stops_at_retry_limit(self):
        busy = b"HTTP/1.1 503 upstream-text\r\n\r\n"
        info, attempts, delays, _ = await self.reconnect(busy, busy, busy, None)
        self.assertEqual((attempts, info["retries"], delays), (4, 3, [1, 2, 3]))
        self.assertEqual((info["state"], info["error_code"]), ("failed", "http"))
        self.assertIn("503", info["error"])

    async def test_permanent_errors_during_reconnect_end_at_once(self):
        redirect = "HTTP/1.1 302 Found\r\nLocation: {}\r\n\r\n"
        for reply, code in [("HTTP/1.1 404 upstream-text\r\n\r\n", "http"),
                            ("HTTP/1.1 403 upstream-text\r\n\r\n", "http"),
                            (redirect.format("https://10.0.0.5/secret"), "destination"),
                            (redirect.format("http://radio.example/secret"), "destination"),
                            ("HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n", "format"),
                            ("HTTP/1.1 200 OK\r\nContent-Type: audio/aac\r\n\r\nabc", "format")]:
            with self.subTest(reply=reply):
                info, attempts, delays, _ = await self.reconnect(reply.encode(), None)
                self.assertEqual((attempts, info["retries"], delays), (2, 1, [1]))
                self.assertEqual((info["state"], info["error_code"]), ("failed", code))

    async def test_temporary_http_error_without_retry(self):
        busy = b"HTTP/1.1 503 upstream-text\r\n\r\n"
        origin = "http://10.0.0.5:8097"
        for ma, url in [(None, URL), (origin, origin + "/flow/s/q/i/p.mp3")]:
            connect = AsyncMock(side_effect=lambda *a, **k: (self.reader(busy), Mock(drain=AsyncMock())))
            target = patch.object(asyncio, "open_connection", connect) if ma else patch.object(relay, "connect", connect)
            code, error = await self.failed(target, ma=ma, url=url)
            self.assertEqual(code, "http")
            self.assertIn("503", error)
            self.assertEqual(connect.await_count, 1)

    @staticmethod
    def reader(data):
        reader = asyncio.StreamReader()
        reader.feed_data(data)
        reader.feed_eof()
        return reader

    async def test_failed_station_then_successful_retry(self):
        async with asyncio.timeout(12):
            await self.api_recovery()

    async def api_recovery(self):
        speaker = await FakeSpeaker(tcp_port=19781, udp_port=19782).start()
        self.addAsyncCleanup(speaker.stop)
        mgr = FixedSpeakerManager("127.0.0.1", 19781)
        self.addAsyncCleanup(mgr.stop)
        server = await HttpServer(mgr, "127.0.0.1", 0).start()
        self.addAsyncCleanup(server.stop)
        server.relay_hosts = None
        await mgr.start()
        spk = next(iter(mgr.speakers.values()))
        while not spk.state["online"]:
            await asyncio.sleep(.02)
        base = f"/api/speakers/{spk.id}/"

        async def post(action, body):
            status, _, data = await http(server.port, "POST", base + action, body)
            return status, json.loads(data)

        async def info():
            return json.loads((await http(server.port, "GET", "/api/info"))[2])["relay"]

        self.assertEqual(await info(), {"active": False, "state": "stopped"})
        with self.reply(b"HTTP/1.1 503 upstream-text\r\n\r\n"):
            status, body = await post("play_relay", {"value": URL})
        self.assertEqual((status, body["code"]), (502, "http"))
        self.assert_private(body)
        failed = await info()
        self.assertEqual((failed["state"], failed["error"]), ("failed", body["error"]))
        self.assertFalse(any(m["msg"] == "LOCAL_PLAY_URL" for m in speaker.received))

        reader = asyncio.StreamReader()
        reader.feed_data(b"HTTP/1.1 200 OK\r\nContent-Type: audio/mpeg\r\n\r\n" + AUDIO)
        with patch.object(relay, "connect", return_value=(reader, Mock(drain=AsyncMock()))):
            self.assertEqual((await post("play_relay", {"value": URL}))[0], 200)
        # The accepted command alone is not audio transfer.
        waiting = await info()
        self.assertEqual((waiting["state"], waiting["error"], waiting["error_code"]), ("buffering", None, None))
        uri = urlsplit(next(m for m in speaker.received if m["msg"] == "LOCAL_PLAY_URL")["data"]["item"]["uri"])
        r, w = await asyncio.open_connection("127.0.0.1", server.port)
        self.addCleanup(w.close)
        w.write(f"GET {uri.path} HTTP/1.0\r\nHost: {uri.netloc}\r\n\r\n".encode())
        await r.readuntil(b"\r\n\r\n")
        self.assertEqual(await r.readexactly(len(AUDIO)), AUDIO)
        playing = await info()
        self.assertEqual((playing["state"], playing["sent"]), ("transferring", len(AUDIO)))
        self.assert_private(playing)
        self.assertEqual((await post("stop", {}))[0], 200)
        self.assertEqual((await info())["state"], "stopped")


if __name__ == "__main__":
    unittest.main()
