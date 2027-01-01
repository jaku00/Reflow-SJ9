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


class SpotifyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from types import SimpleNamespace
        self.url = "https://i.scdn.co/image/" + "a"*40
        self.play = dict(app="Spotify", title="Song", album="Album", artist="Artist",
                         state="playing", art=self.url)
        self.state = dict(online=True, function=14, play=self.play)
        self.speakers = {"one": SimpleNamespace(state=self.state)}
        self.client = art.Artwork()

    async def picture(self, name="Album", kind="ALBUM"):
        body = json.dumps(dict(kind=kind, name=name, artist="Artist"))
        return await self.client.picture(body, art.parameters(body, direct=True), self.speakers)

    async def test_direct_and_cached(self):
        with patch.object(art, "get", return_value="image") as get:
            self.assertEqual(await self.picture(), "image")
            self.play["state"] = "paused"
            self.assertEqual(await self.picture("Song", "TRACK"), "image")
            get.assert_awaited_once_with("i.scdn.co", "/image/" + "a"*40, True, spotify=True)
            self.play["art"] = self.url[:-1] + "b"
            await self.picture()
            self.assertEqual(get.await_count, 2)

    async def test_stale_session(self):
        async def change(url, *, spotify):
            self.play["title"] = "Next track"
            return "old"
        with patch.object(art, "image_url", side_effect=change):
            self.assertEqual(await self.picture(), "")

    async def test_reject_reference_variants(self):
        for ref in (self.url+"?secret", self.url+"#x", self.url[:-1],
                    self.url.replace("https:", "http:"), self.url.replace("co/", "co.evil.example/"),
                    self.url.replace("co/", "co@localhost/"), self.url.replace("image", "other")):
            self.play["art"] = ref
            self.assertIsNone(art.spotify_session(self.speakers, ("ALBUM", "Album", "Artist")))

    async def test_inactive_and_mismatched(self):
        with patch.object(art, "lookup", return_value="fallback"), patch.object(art, "image_url") as direct:
            self.assertEqual(await self.picture("Different"), "fallback")
            for obj, field, value in [(self.state,"online",False),(self.state,"function",0),
                                      (self.play,"state","stopped"),(self.play,"app","Other"),
                                      (self.play,"artist","Other")]:
                with patch.dict(obj, {field:value}):
                    self.assertEqual(await self.picture(), "fallback")
            direct.assert_not_awaited()

    async def test_failure_falls_back_only_for_safe_labels(self):
        with patch.object(art, "image_url", side_effect=OSError()), patch.object(art, "lookup", return_value="catalog") as lookup:
            self.assertEqual(await self.picture(), "catalog")
            self.play["album"] = "Side A / B"
            with self.assertRaises(ValueError):
                await self.picture(self.play["album"])
            self.assertEqual(lookup.await_count, 1)


class SizeTests(unittest.IsolatedAsyncioTestCase):
    async def fetch(self, size, mode, spotify=True):
        import asyncio
        from unittest.mock import Mock
        reader = asyncio.StreamReader()
        writer = Mock(drain=AsyncMock())
        payload = b"x"*size
        header = b""
        if mode == "length":
            header = f"Content-Length: {size}\r\n".encode()
        elif mode == "chunked":
            header = b"Transfer-Encoding: chunked\r\n"
            payload = f"{size:x}\r\n".encode() + payload + b"\r\n0\r\n\r\n"
        reader.feed_data(b"HTTP/1.1 200 OK\r\nContent-Type: image/jpeg\r\n" + header + b"\r\n" + payload)
        reader.feed_eof()
        with patch.object(art, "connect", return_value=(reader, writer)), \
                patch.object(art, "encoded", side_effect=lambda mime, data: len(data)):
            return await art.image_url("https://i.scdn.co/image/" + "a"*40, spotify=spotify)

    async def test_reported_sizes(self):
        for size in (269913, 305288):
            self.assertEqual(await self.fetch(size, "length"), size)

    async def test_only_direct_cover_gets_larger_budget(self):
        for direct, limit in [(True, 1048576), (False, 262144)]:
            for mode in ("length", "chunked", "eof"):
                with self.subTest(direct=direct, mode=mode):
                    self.assertEqual(await self.fetch(limit, mode, direct), limit)
                    with self.assertRaises(ValueError):
                        await self.fetch(limit+1, mode, direct)

    async def test_wrong_host_or_path_never_connects(self):
        with patch.object(art, "connect") as connect:
            for host, path in [("example.org", "/image/" + "a"*40), ("i.scdn.co", "/other")]:
                with self.assertRaises(ValueError):
                    await art.get(host, path, True, spotify=True)
            connect.assert_not_called()

    async def test_cache_size(self):
        client = art.Artwork()
        with patch.object(art, "lookup", return_value="x"*350000):
            for i in range(24):
                await client.resolve(("STATION", str(i), ""))
        self.assertLessEqual(sum(len(v[1]) for v in client.cache.values()), 8*1024*1024)
        self.assertNotIn(("STATION", "0", ""), client.cache)
