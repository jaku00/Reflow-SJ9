"""Simulated relay and connection failure tests."""
import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from musicflow.server.manager import Speaker

from musicflow.client import MusicFlowClient
from musicflow.server import relay
from musicflow.server.http import HttpServer
from tests.test_relay import DATA, HOSTS, URL


class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.server = HttpServer(None)
        self.spk = SimpleNamespace(client=object(), command=AsyncMock(), play_uri=None,
                                   state={"online": True, "function": 0, "play": {"state": "buffering"}})

    async def test_two_timeouts_reconnect(self):
        speaker = Speaker(Mock(), "127.0.0.1", 19751, None)
        speaker.state["play"] = {"state": "playing"}
        speaker._refresh_all = AsyncMock()
        speaker._refresh_play = AsyncMock(side_effect=asyncio.TimeoutError)
        client = Mock(connected=True, connect=AsyncMock(), close=AsyncMock())
        with patch("musicflow.server.manager.MusicFlowClient",
                   side_effect=[client, asyncio.CancelledError]), patch("asyncio.sleep", new=AsyncMock()):
            with self.assertRaises(asyncio.CancelledError):
                await speaker._run()
        self.assertEqual(speaker._refresh_play.await_count, 2)
        client.close.assert_awaited()
        self.assertFalse(speaker.state["online"])
        self.assertEqual(speaker.state["play"], {"state": "offline"})

    async def test_invalid_length(self):
        writer = Mock(drain=AsyncMock(), wait_closed=AsyncMock())
        writer.get_extra_info.return_value = ("127.0.0.1", 1234)
        reader = asyncio.StreamReader()
        reader.feed_data(b"POST / HTTP/1.1\r\nHost: 127.0.0.1:8080\r\nContent-Length: +2\r\n\r\n{}")
        reader.feed_eof()
        await self.server._handle(reader, writer)
        self.assertIn(b" 400 ", writer.write.call_args.args[0])

    async def test_timeout_removes_waiter(self):
        client = MusicFlowClient("127.0.0.1")
        client.send = AsyncMock()
        with self.assertRaises(asyncio.TimeoutError):
            await client.query("PLAY_INFO_REQ", timeout=0.001)
        self.assertFalse(client._waiters)

    async def test_one_retry_only_for_stalled_session(self):
        spk = self.spk
        r = self.server.relay = SimpleNamespace(sent=0, clients=0, start_retries=0,
                                                closed=False, close=Mock())
        with patch("musicflow.server.http.asyncio.sleep", new=AsyncMock()):
            for r.sent, r.clients, spk.play_uri in [(1, 0, None), (0, 1, None), (0, 0, "other")]:
                await self.server._watch_start(spk, r, URL, spk.client)
            spk.command.assert_not_called()
            spk.play_uri = URL
            await self.server._watch_start(spk, r, URL, spk.client)
            spk.command.assert_awaited_once_with("play_url", URL)
            r.close.assert_called_once()
            self.assertEqual(r.start_retries, 1)

    async def test_station_ma_station(self):
        async def synthetic(url, hosts, ma=None):
            yield relay.FORMATS["audio/mpeg"], DATA
            await asyncio.Event().wait()

        server = self.server
        server.relay_hosts = HOSTS
        server.ma_origin = "http://10.1.2.3:8097"
        with patch.object(relay, "source", synthetic):
            try:
                await server._command(self.spk, "play_relay", URL)
                first = server.relay
                await server._command(self.spk, "play_url", server.ma_origin + "/flow/s/q/i/p.mp3")
                self.assertTrue(first.closed)
                second = server.relay
                await server._command(self.spk, "play_relay", URL)
                self.assertTrue(second.closed)
                await server._command(self.spk, "pause", None)
                self.assertIsNone(server._watch)
            finally:
                await server.stop()
