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
