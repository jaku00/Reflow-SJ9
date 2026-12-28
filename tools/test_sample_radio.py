"""Offline contracts for the opt-in radio sampler."""
import asyncio
import json
import ssl
import unittest
from unittest.mock import AsyncMock, Mock, patch

from tools import sample_radio as radio


class SampleTests(unittest.IsolatedAsyncioTestCase):
    async def test_report(self):
        async def playlists(host, query):
            country = query[1].lower()
            return list(radio.directory.playlist(
                '#EXTM3U\n' + ''.join(
                    f'#EXTINF:-1 radio="true",Demo\nhttps://{sub}.example/live?private=SECRET\n'
                    for sub in ("shared", country, country)), "", country.upper()))

        with patch.object(radio.directory, "fetch", playlists), patch.object(
                radio, "probe", return_value="HTTP 405"):
            report = await radio.sample(164)
            self.assertEqual(await radio.sample(164), report)
        self.assertEqual(report["seed"], 164)
        self.assertEqual(report["sample_size"], 5)
        self.assertEqual(set(report["countries"]), {"EE", "FI", "DE", "SE"})
        self.assertEqual(report["results"], {"head_refused": 5})
        self.assertNotIn("SECRET", json.dumps(report))

    async def test_country_failure_and_station_failures_are_distinct(self):
        async def playlists(host, query):
            country = query[1].lower()
            if country == "ee":
                raise OSError("SECRET")
            return list(radio.directory.playlist(
                '#EXTM3U\n' + ''.join(f'#EXTINF:-1 radio="true",Demo\nhttps://{country}{i}.example/live\n'
                        for i in range(2)), "", country.upper()))

        malformed = (b"HTTP/1.1 200 OK\r\nContent-Type: audio/mpeg\r\nicy-metaint: bad\r\n\r\n", {"content-type": "audio/mpeg", "icy-metaint": "bad"})
        with patch.object(radio.directory, "fetch", playlists), patch.object(
                radio, "probe", side_effect=[TimeoutError(), ssl.SSLCertVerificationError(),
                                            "HTTP 451", "HTTP 405", malformed, "downgrade"]):
            report = await radio.sample(1)
        self.assertEqual(report["playlist_errors"], ["EE"])
        self.assertEqual(report["sample_size"], 6)
        self.assertEqual(report["results"], dict(timeout=1, certificate_error=1, http_451=1,
                                                head_refused=1, parser_error=1, downgrade=1))
        self.assertNotIn("SECRET", json.dumps(report))
        self.assertEqual(radio.exit_code(report), 1)

    async def test_supported_formats_and_unavailable_codec(self):
        for mime in ("audio/mpeg", "audio/aac", "audio/aacp", "audio/ogg"):
            fields = {"content-type": mime, "transfer-encoding": "chunked", "icy-metaint": "512"}
            head = ("HTTP/1.1 200 OK\r\n" + "".join(
                f"{k}: {v}\r\n" for k, v in fields.items()) + "\r\n").encode()
            result = await radio.replay(head, fields)
            self.assertEqual(result, "unsupported_media" if mime == "audio/ogg" else "pass")

    async def test_redirect_cannot_reach_private_address(self):
        reader = asyncio.StreamReader()
        reader.feed_data(b"HTTP/1.1 302 Found\r\nLocation: https://127.0.0.1/secret\r\n\r\n")
        writer = Mock(drain=AsyncMock())
        with patch.object(radio.relay, "connect", return_value=(reader, writer)) as dial:
            with self.assertRaises(radio.relay.StreamError):
                await radio.probe("https://radio.example/live")
            dial.assert_awaited_once()
        self.assertTrue(writer.write.call_args.args[0].startswith(b"HEAD "))
        writer.close.assert_called_once()
