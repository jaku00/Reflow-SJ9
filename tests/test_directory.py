"""Radio Browser is mocked. No live stations or speaker requests."""
import asyncio
import json
import unittest
from unittest.mock import AsyncMock, Mock, patch

from musicflow.server import directory as d
from musicflow.server.http import HttpServer

ROW = dict(name="Test FM", codec="AAC+", countrycode="FI", lastcheckok=1, hls=0,
           url="https://radio.example/live")


class DirectoryTests(unittest.IsolatedAsyncioTestCase):
    def test_filter(self):
        rows = [ROW, ROW, dict(ROW, hls=1), dict(ROW, codec="FLAC"), dict(ROW, name=None)]
        for url in ["https://127.0.0.1/x", "http://localhost/x", "https://a@radio.example/x",
                    "https://radio.example/x.m3u8", "https://radio.example:9999/x", []]:
            rows.append(dict(ROW, url=url))
        rows.append(dict(ROW, url="https://other.example/live"))
        hosts = {"radio.example"}
        self.assertEqual([x["allowed"] for x in d.stations(rows, hosts)], [True, False])
        self.assertEqual(hosts, {"radio.example"})

    async def test_github_country(self):
        query = d.parameters(b'{"name":"Test","country":"ee"}', github=True)
        for country in ("", "e/", "../", "12"):
            with self.assertRaises(ValueError):
                d.parameters(json.dumps({"country": country, "name": ""}).encode(), github=True)
        reader = asyncio.StreamReader()
        reader.feed_data(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n"
                         b'#EXTM3U\n#EXTINF:-1 radio="true",Test FM\nhttps://radio.example:8888/live\n'
                         b'#EXTINF:-1 radio="true",Other\nhttps://example.org/foo\n'
                         b'#EXTINF:-1 radio="true",Test LAN\nhttp://10.0.0.1:8000/live\n')
        reader.feed_eof()
        writer = Mock(drain=AsyncMock())
        with patch.object(d, "connect", return_value=(reader, writer)) as dial:
            results = await d.search(query, None)
            dial.assert_awaited_once_with("raw.githubusercontent.com", 443)
            request = writer.write.call_args.args[0]
            self.assertIn(b"/countries/ee.m3u HTTP", request)
            self.assertNotIn(b"test", request.lower())
            self.assertEqual([x["name"] for x in results], ["Test FM"])
            self.assertTrue(results[0]["allowed"])

    async def test_api(self):
        server = HttpServer(None)
        server._send = AsyncMock()
        async def post(payload):
            await server._route("POST", "/api/radio/search", json.dumps(payload).encode(), None)
            return server._send.await_args.args[1:]
        query = {"name": "A&B", "country": "fi"}
        with patch.object(d, "fetch", side_effect=[OSError(), [ROW]]) as fetch:
            for bad in [None, dict(query, host="other"), dict(query, country="123"), dict(query, name="")]:
                self.assertEqual((await post(bad))[0], 400)
            fetch.assert_not_called()
            code, results = await post(query)
            self.assertEqual(code, 200)
            self.assertEqual(results[0]["url"], ROW["url"])
            self.assertIn("name=A%26B", fetch.await_args.args[1])
            self.assertIn("countrycode=FI", fetch.await_args.args[1])
            self.assertEqual((await post(query))[0], 429)
            self.assertEqual(fetch.await_count, 2)
            self.assertIsNone(server.relay)

    async def test_reject_redirect_and_large_response(self):
        for response in [b"302 Found", b"200 OK"]:
            reader = asyncio.StreamReader()
            reader.feed_data(b"HTTP/1.1 " + response + b"\r\nContent-Type: application/json\r\n\r\n"
                             + b"[]" + b" " * 262144)
            reader.feed_eof()
            writer = Mock(drain=AsyncMock())
            with patch.object(d, "connect", return_value=(reader, writer)):
                with self.assertRaises(ValueError):
                    await d.fetch(d.MIRRORS[0], "name=test")
                writer.close.assert_called_once()
