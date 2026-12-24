"""Synthetic Music Assistant HTTP responses and SJ9 requests, loopback only."""
import asyncio
import json
import os
import unittest
from unittest.mock import patch, AsyncMock
from urllib.parse import urlsplit

from musicflow.server import relay
from musicflow.server.http import HttpServer
from musicflow.server.__main__ import FixedSpeakerManager
from tests.fake_speaker import FakeSpeaker
from tests.test_server import http

ORIGIN = "http://10.1.2.3:8097"
PATH = "/flow/session/queue/item/media_player.test.mp3"


class MusicAssistant(unittest.IsolatedAsyncioTestCase):
    async def upstream(self, response):
        self.requests = []

        async def handler(r, w):
            self.requests.append(await r.readuntil(b"\r\n\r\n"))
            w.write(response)
            await w.drain()
            w.close()

        server = await asyncio.start_server(handler, "127.0.0.1", 0)
        self.addCleanup(server.close)
        connect = asyncio.open_connection

        async def local(host, port, **kwargs):
            if host == "10.1.2.3":
                self.assertEqual(port, 8097)
                port = server.sockets[0].getsockname()[1]
            else:
                self.assertEqual(host, "127.0.0.1")
            return await connect("127.0.0.1", port, **kwargs)

        self.enterContext(patch.object(asyncio, "open_connection", local))

    async def test_policy(self):
        for origin in ("http://example.org:8097", "http://127.0.0.1:8097", ORIGIN + "/api"):
            with patch.dict(os.environ, MUSICFLOW_MA_ORIGIN=origin), self.assertRaises(ValueError):
                HttpServer(None)
        speaker = AsyncMock()
        with patch.dict(os.environ, MUSICFLOW_MA_ORIGIN=""):
            await HttpServer(None)._command(speaker, "play_url", ORIGIN + PATH)
            speaker.command.assert_awaited_once_with("play_url", ORIGIN + PATH)
        with patch.object(asyncio, "open_connection") as connect:
            for url in (ORIGIN + "/api/private.mp3", ORIGIN + "/flow/../x/a.mp3",
                        ORIGIN + "@example.org" + PATH, ORIGIN.replace("8097","9090") + PATH):
                with self.assertRaises(relay.StreamError):
                    await anext(relay.source(url, set(), ORIGIN))
            connect.assert_not_called()

    async def test_no_redirect(self):
        await self.upstream(b"HTTP/1.1 302 Found\r\nLocation: http://example.org/live\r\n\r\n")
        with self.assertRaisesRegex(relay.StreamError, "redirects"):
            await anext(relay.source(ORIGIN + PATH, set(), ORIGIN))
        self.assertEqual(len(self.requests), 1)

    async def test_track(self):
        async with asyncio.timeout(12):
            await self.track()

    async def track(self):
        data = bytes(range(251)) * 6000
        await self.upstream(b"HTTP/1.1 200 OK\r\nContent-Type: audio/mp3\r\nTransfer-Encoding: chunked\r\n\r\n"
                            + ("%x\r\n" % len(data)).encode() + data + b"\r\n0\r\n\r\n")
        speaker = await FakeSpeaker(tcp_port=19761, udp_port=19762).start()
        self.addAsyncCleanup(speaker.stop)
        mgr = FixedSpeakerManager("127.0.0.1", 19761)
        self.addAsyncCleanup(mgr.stop)
        with patch.dict(os.environ, MUSICFLOW_MA_ORIGIN=ORIGIN):
            server = await HttpServer(mgr, "127.0.0.1", 0).start()
        self.addAsyncCleanup(server.stop)
        await mgr.start()
        spk = next(iter(mgr.speakers.values()))
        while not spk.state["online"]:
            await asyncio.sleep(.02)
        api = f"/api/speakers/{spk.id}/play_url"
        result = await http(server.port, "POST", api, {"value": ORIGIN + PATH})
        self.assertEqual(result[0], 200)
        while not any(m["msg"] == "LOCAL_PLAY_URL" for m in speaker.received):
            await asyncio.sleep(.01)
        uri = urlsplit(next(m for m in speaker.received if m["msg"] == "LOCAL_PLAY_URL")["data"]["item"]["uri"])
        self.assertTrue(uri.path.startswith("/relay/") and uri.path.endswith(".mp3"))
        self.assertEqual(uri.hostname, "127.0.0.1")
        for span, expected in (("0-511", data[:512]), ("0-", data)):
            r, w = await asyncio.open_connection(uri.hostname, uri.port)
            w.write(f"GET {uri.path} HTTP/1.0\r\nHost: {uri.netloc}\r\nRange: bytes={span}\r\n\r\n".encode())
            self.assertIn(b"audio/mpeg", await r.readuntil(b"\r\n\r\n"))
            self.assertEqual(await r.read(), expected)
            w.close()
        await server.relay.task
        self.assertEqual(len(self.requests), 1)
        self.assertIn(b"Host: 10.1.2.3:8097", self.requests[0])
        info = json.loads((await http(server.port, "GET", "/api/info"))[2])
        self.assertTrue(info["music_assistant_relay"])
        self.assertEqual(info["relay"]["source"], "music_assistant")
        self.assertNotIn(PATH, str(info))
        self.assertEqual(info["relay"]["retries"], 0)
