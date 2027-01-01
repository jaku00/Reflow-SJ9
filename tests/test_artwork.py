import json
import unittest
from unittest.mock import patch, AsyncMock

from musicflow.server import artwork as art


class ArtTests(unittest.IsolatedAsyncioTestCase):
    def test_labels_only(self):
        for name in ("https://example.org", "x\n", "a@b", "token=abc", [], ""):
            with self.assertRaises(ValueError):
                art.parameters(json.dumps(dict(kind="STATION", name=name, artist="")))

    def test_image_bounds(self):
        for data in (b"<html>", b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"+
                     b"\xff"*8+b"IDATIEND\xaeB\x60\x82"):
            with self.assertRaises(ValueError):
                art.encoded(b"image/png", data)

    async def test_logo(self):
        rows = [{"name": "Other", "favicon": "https://example.org/wrong"},
                {"name": "Sample (HLS)", "favicon": "https://example.org/logo"}]
        with patch.object(art.directory, "fetch", return_value=rows), patch.object(art, "get") as get:
            await art.lookup("STATION", "Sample", "")
            get.assert_awaited_once_with("example.org", "/logo", True)

    async def test_artist_host(self):
        with patch.object(art, "get", return_value={"title": "Sample", "description": "band",
                                                   "thumbnail": {"source": "https://example.org/image"}}) as get:
            self.assertEqual(await art.lookup("ARTIST", "Sample", ""), "")
            self.assertEqual(get.await_count, 1)

    async def test_wrong_artist(self):
        with patch.object(art, "get", return_value={"results": [{"artistName": "Other"}]}):
            self.assertEqual(await art.lookup("ALBUM", "Album", "Sample"), "")

    async def test_cache(self):
        client = art.Artwork()
        with patch.object(art, "lookup", new=AsyncMock(side_effect=["cover", OSError()])) as lookup:
            for _ in range(2):
                self.assertEqual(await client.resolve(("TRACK", "A", "B")), "cover")
                self.assertEqual(await client.resolve(("TRACK", "C", "B")), "")
            self.assertEqual(lookup.await_count, 2)

    async def test_reversed_credit_only_for_same_relay(self):
        client = art.Artwork()
        key = ("TRACK", "A and B", "Song")
        row = dict(trackName="Song", artistName="A & B",
                   artworkUrl100="https://is1-ssl.mzstatic.com/image/100x100bb.jpg")
        info = dict(path="relay", title=key[1], artist=key[2])
        with patch.object(art, "get", side_effect=[{"results": [row]}, "image"]):
            self.assertEqual(await client.resolve(key), "image")
        self.assertEqual(client.corrected(info), dict(path="relay", title="Song", artist="A and B"))
        for other in (None, dict(info, title="Next"), dict(info, path="music_assistant"), dict(path="relay")):
            self.assertEqual(client.corrected(other), other)

    def test_normal_and_ambiguous(self):
        row = dict(trackName="Song", artistName="A & B")
        self.assertEqual(art.match([row], "Song", "A and B"), row)
        with self.assertRaises(ValueError):
            art.match([row, dict(trackName="A and B", artistName="Song")], "Song", "A and B")

    def test_country_and_host(self):
        rows = [dict(name="Example", url="https://audio.example.eu/live", countrycode="EE",
                     favicon="https://example.org/favicon.png"),
                dict(name="Example", url="https://audio.example.eu/2", countrycode="EE",
                     favicon="https://example.org/logo.png"),
                dict(name="Example", url="https://example.fi", countrycode="FI",
                     favicon="https://example.fi/logo.png")]
        self.assertEqual(art.station_name("Example HQ"), "Example")
        self.assertEqual(art.logos(rows, "Example", ""), [])
        self.assertEqual(art.logos(rows, "Example", "audio.example.eu")[0], rows[1]["favicon"])
        self.assertEqual(art.logos(rows, "Example", "another.fi"), [rows[2]["favicon"]])

    async def test_collaboration_portrait(self):
        with patch.object(art, "portrait", side_effect=["", "portrait"]) as fetch:
            self.assertEqual(await art.lookup("ARTIST", "First and Second", ""), "portrait")
            fetch.assert_awaited_with("First")
