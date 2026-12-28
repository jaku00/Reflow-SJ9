"""Station names, ICY tracks and stream quality. Synthetic streams on loopback only."""
import asyncio
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from musicflow.server import favorites, relay
from musicflow.server.__main__ import FixedSpeakerManager
from musicflow.server.http import HttpServer
from musicflow.server.nowplaying import NAME_LIMIT, TITLE_LIMIT, Playing, Report, inspect, quality
from tests.fake_speaker import FakeSpeaker
from tests.test_server import http

URL = "https://www.radio.example/private-path.mp3?token=secret"
MA = "http://10.1.2.3:8097"
MA_URL = MA + "/flow/session/queue/item/player.flac"
AUDIO = bytes(range(256)) * 32


def icy(text):
    raw = text if isinstance(text, bytes) else text.encode()
    raw += bytes(-len(raw) % 16)
    return bytes([len(raw) // 16]) + raw


def title(text):
    return icy(b"StreamTitle='" + (text if isinstance(text, bytes) else text.encode()) + b"';")


def mp3(kbps, mono=False):
    index = (32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320).index(kbps) + 1
    return bytes([0xFF, 0xFB, index << 4, 0xC0 if mono else 0x40]) + bytes(144000 * kbps // 44100 - 4)


def adts(length, rate_index=4, channels=2):
    return bytes([0xFF, 0xF1, 0x40 | rate_index << 2 | channels >> 2, (channels & 3) << 6 | length >> 11,
                  length >> 3 & 255, (length & 7) << 5 | 31, 0xFC]) + bytes(length - 7)


def reply(body, headers="", mime="audio/mpeg"):
    return f"HTTP/1.1 200 OK\r\nContent-Type: {mime}\r\n{headers}\r\n".encode() + body


class Station:
    """Answers each connection with the next response. None keeps the last one open."""
    def __init__(self, *responses, step=None):
        self.responses, self.step, self.writers = list(responses), step, []

    async def connect(self, *args, **kwargs):
        data = self.responses.pop(0)
        reader, writer = asyncio.StreamReader(), Mock(drain=AsyncMock())
        self.writers.append(writer)
        reader.feed_data(data)
        self.reader = reader
        if self.responses:
            reader.feed_eof()
        return reader, writer

    def requests(self):
        return [w.write.call_args.args[0] for w in self.writers]


class MetadataTests(unittest.IsolatedAsyncioTestCase):
    async def collect(self, *responses, chunk=None):
        """Return (audio, distinct (title, artist) values in order, station)."""
        station = Station(*responses, b"")
        original = relay.chunks

        async def small(reader, chunked):
            async for data in original(reader, chunked):
                for i in range(0, len(data), chunk or len(data)):
                    yield data[i:i + (chunk or len(data))]

        audio, seen = b"", []
        with patch.object(relay, "connect", station.connect), patch.object(relay, "chunks", small):
            async for fmt, data in relay.source(URL, None):
                audio += data
                now = (fmt.report.title, fmt.report.artist)
                if not seen or seen[-1] != now:
                    seen.append(now)
        return audio, seen, station

    async def test_audio_is_identical_for_every_block_layout(self):
        layouts = {
            "absent": ("", AUDIO),
            "zero interval": ("icy-metaint: 0\r\n", AUDIO),
            "zero blocks": ("icy-metaint: 1024\r\n", b"".join(AUDIO[i:i + 1024] + b"\0" for i in range(0, 8192, 1024))),
            "changing": ("icy-metaint: 1024\r\n", b"".join(
                AUDIO[i:i + 1024] + title(f"Artist - Song {i}") for i in range(0, 8192, 1024))),
            "malformed": ("icy-metaint: 1024\r\n", b"".join(
                AUDIO[i:i + 1024] + icy(bytes(range(1, 256)) * 15) for i in range(0, 8192, 1024))),
        }
        for name, (header, body) in layouts.items():
            for chunk in (None, 1, 7, 1025):
                with self.subTest(name, chunk=chunk):
                    audio, _, station = await self.collect(reply(body, header), chunk=chunk)
                    self.assertEqual(audio, AUDIO)
                    self.assertIn(b"\r\nIcy-MetaData: 1\r\n", station.requests()[0])

    async def test_track_changes_duplicates_and_empty_blocks(self):
        blocks = [title("One - First"), title("One - First"), b"\0", icy("StreamUrl='http://10.0.0.5/x?token=secret';"),
                  title("Two - Second"), title(""), title("Three - Third"), icy("StreamTitle='broken")]
        body = b"abc" + b"".join(block + b"abc" for block in blocks)
        for chunk in (None, 1):
            audio, seen, _ = await self.collect(reply(body, "icy-metaint: 3\r\n"), chunk=1 if chunk else 3)
            self.assertEqual(audio, b"abc" * 9)
            self.assertEqual(seen, [(None, None), ("First", "One"), ("Second", "Two"), (None, None),
                                    ("Third", "Three"), (None, None)])

    async def test_unusable_interval_plays_without_metadata(self):
        for interval in ("-1", "abc", "99999999999"):
            audio, seen, station = await self.collect(
                reply(b"unframed", f"icy-metaint: {interval}\r\n"), reply(AUDIO))
            self.assertEqual((audio, seen), (AUDIO, [(None, None)]))
            first, second = station.requests()
            self.assertIn(b"Icy-MetaData", first)
            self.assertNotIn(b"Icy-MetaData", second)

    async def test_music_assistant_is_not_asked_for_metadata(self):
        station = Station(reply(AUDIO, mime="audio/flac"), b"")
        with patch.object(asyncio, "open_connection", station.connect):
            data = b"".join([block async for _, block in relay.source(MA_URL, None, MA)])
        self.assertEqual(data, AUDIO)
        self.assertNotIn(b"Icy-MetaData", station.requests()[0])

    async def test_reconnect_inside_a_block_clears_then_updates_the_track(self):
        header = "icy-metaint: 4096\r\nicy-name: Example FM\r\nicy-br: 128\r\n"
        lost = reply(AUDIO[:4096] + title("Old - Track") + AUDIO[4096:] + b"\x05StreamTitle='Ha", header)
        back = reply(AUDIO[:4096] + title("New - Track") + AUDIO[4096:], header)
        station, during, sleep = Station(lost, back), [], asyncio.sleep

        async def pause(delay):
            during.append((stream.report, stream.station, stream.error_code, stream.closed))
            await sleep(0)

        with patch.object(relay, "connect", station.connect), patch.object(asyncio, "sleep", pause):
            stream = relay.Relay(URL, None)
            try:
                async with asyncio.timeout(3):
                    while stream.received < 2 * len(AUDIO):
                        await sleep(0)
                self.assertEqual(during, [(None, "Example FM", "connection", False)])
                self.assertEqual((stream.report.title, stream.report.artist, stream.retries), ("Track", "New", 1))
                self.assertEqual(bytes(stream.buffer), AUDIO * 2)
            finally:
                stream.close()
                await asyncio.gather(stream.task, return_exceptions=True)
        self.assertIsNone(stream.report)


class TextTests(unittest.TestCase):
    def track(self, raw, **headers):
        report = Report("audio/mpeg", headers)
        report.metadata(icy(raw)[1:])
        return report.title, report.artist

    def test_only_a_clear_separator_splits_the_artist(self):
        for line, expected in [
            ("Aava Lane - Northern Lights", ("Northern Lights", "Aava Lane")),
            ("Morning show", ("Morning show", None)),
            ("A - B - C", ("A - B - C", None)),
            ("Jay-Z", ("Jay-Z", None)),
            ("- Song", ("- Song", None)),
            ("Rock'n'Roll; it's - Don't Stop", ("Don't Stop", "Rock'n'Roll; it's")),
            (" - ", (None, None)), ("", (None, None)),
        ]:
            with self.subTest(line):
                self.assertEqual(self.track(f"StreamTitle='{line}';StreamUrl='';"), expected)
        self.assertEqual(self.track("streamtitle='No semicolon'"), ("No semicolon", None))
        self.assertEqual(self.track("StreamTitle='Example FM';", **{"icy-name": "Example fm"}), (None, None))

    def test_character_encodings(self):
        for encoding in ("utf-8", "cp1252"):
            self.assertEqual(self.track("StreamTitle='Pätkä - Öö “é”';".encode(encoding)), ("Öö “é”", "Pätkä"))
            name = "Räikkä €".encode(encoding).decode("latin-1")  # as the header parser returns it
            self.assertEqual(Report("audio/mpeg", {"icy-name": name}).name, "Räikkä €")
        self.assertEqual(self.track(b"StreamTitle='A\x81\xff';"), ("A ÿ", None))

    def test_untrusted_text_is_bounded_and_carries_no_links(self):
        long, _ = self.track(b"StreamTitle='" + b"x" * 4000 + b"';")
        self.assertEqual((len(long), long[-1]), (TITLE_LIMIT, "…"))
        self.assertEqual(len(Report("audio/mpeg", {"icy-name": "n" * 60000}).name), NAME_LIMIT)
        self.assertEqual(self.track("StreamTitle='a\r\n\tb\x1b[0m\u202ec\u200b';"), ("a b [0mc", None))
        for text in ("https://10.0.0.5/x?token=secret", "radio.example/live?token=secret", "x http://u:secret@h/ y"):
            result = self.track(f"StreamTitle='Song {text}';StreamUrl='http://10.0.0.5/art?token=secret';")
            self.assertNotIn("secret", str(result))
            self.assertTrue(result[0].startswith("Song"))
        self.assertEqual(self.track("StreamTitle='<img src=x onerror=alert(1)>';")[0], "<img src=x onerror=alert(1)>")
        for name in ("no name", "Unnamed Server", "-", " ", "https://10.0.0.5/?token=secret"):
            self.assertIsNone(Report("audio/mpeg", {"icy-name": name}).name)


class QualityTests(unittest.TestCase):
    def quality(self, mime="audio/mpeg", audio=b"", **headers):
        report = Report(mime, {key.replace("_", "-"): value for key, value in headers.items()})
        for i in range(0, len(audio), 1000):
            report.audio(audio[i:i + 1000])
        return {key: item and (item["value"], item["origin"]) for key, item in quality(mime, report).items()}

    def test_reported_values(self):
        self.assertEqual(self.quality("audio/aacp", icy_br="64", ice_audio_info="ice-samplerate=48000;ice-channels=2"), {
            "codec": ("AAC+", "reported"), "bitrate": (64, "reported"),
            "channels": (2, "reported"), "sample_rate": (48000, "reported")})
        for value, expected in [("128, 128", 128), ("128000", 128), ("0", None), ("Quality 5", None), ("-1", None),
                                ("9" * 5000, None), ("4000", None)]:
            result = self.quality(icy_br=value)["bitrate"]
            self.assertEqual(result, expected and (expected, "reported"), value[:20])
        self.assertEqual(self.quality(), {"codec": ("MP3", "reported"), "bitrate": None, "channels": None, "sample_rate": None})

    def test_values_read_from_the_audio(self):
        self.assertEqual(self.quality(audio=b"\xff\xfb junk" + mp3(192) * 200), {
            "codec": ("MP3", "reported"), "bitrate": (192, "estimated"),
            "channels": (2, "detected"), "sample_rate": (44100, "detected")})
        variable = self.quality(audio=(mp3(128, True) + mp3(320, True)) * 80)
        self.assertEqual((variable["bitrate"], variable["channels"]), ((224, "estimated"), (1, "detected")))
        aac = self.quality("audio/aac", adts(372) * 100, icy_br="96")
        self.assertEqual((aac["bitrate"], aac["sample_rate"]), ((96, "reported"), (44100, "detected")))
        self.assertEqual(self.quality("audio/aac", adts(372) * 100)["bitrate"], (128, "estimated"))
        self.assertEqual(self.quality("audio/mpeg", adts(372) * 100)["codec"], ("AAC", "detected"))

    def test_he_aac_header_is_not_taken_literally(self):
        for mime in ("audio/aac", "audio/aacp"):
            result = self.quality(mime, adts(200, rate_index=7, channels=1) * 200)
            self.assertEqual((result["sample_rate"], result["channels"]), (None, None))

    def test_no_guess_without_frames_and_bounded_work(self):
        self.assertIsNone(inspect(bytes(range(256)) * 256))
        self.assertIsNone(inspect(adts(372) * 5))
        started = time.perf_counter()
        for hostile in (b"\xff" * 65536, b"\xff\xfb\x10\x00" * 16384, b"\xff\xf1\x50\x80\x00\xff\xf1" * 9362):
            inspect(hostile)
        self.assertLess(time.perf_counter() - started, 2)


class SessionTests(unittest.IsolatedAsyncioTestCase):
    def session(self, relayed=True, **kwargs):
        spk = SimpleNamespace(play_uri=None, state={"online": True, "function": 0, "play": {"state": "playing"}})
        fake = SimpleNamespace(closed=False, sent=1, clients=1, ma=None, mime="audio/mpeg", report=None, station="Example FM")
        return spk, fake, Playing(spk, fake if relayed else None, "http://gateway/relay/x", **kwargs)

    def test_ended_or_replaced_session_shows_nothing(self):
        def offline(s, r): s.state["online"] = False
        def other_input(s, r): s.state["function"] = 6
        def other_sender(s, r): s.play_uri = "http://other/"
        def closed(s, r): r.closed = True
        def stopped(s, r): s.state["play"], r.clients = {"state": "stopped"}, 0
        for change in (offline, other_input, other_sender, closed, stopped):
            spk, fake, playing = self.session()
            self.assertEqual(playing.info()["station"], "Example FM")
            change(spk, fake)
            self.assertIsNone(playing.info(), change.__name__)

    def test_starting_session_ignores_the_previous_source(self):
        spk, fake, playing = self.session()
        fake.sent = fake.clients = 0
        spk.state.update(function=6, play={"state": "stopped", "title": "Old"})
        spk.play_uri = "http://previous/"
        self.assertEqual((playing.info()["station"], playing.info()["title"]), ("Example FM", None))

    def test_direct_track_comes_from_the_speaker_after_it_settled(self):
        spk, _, playing = self.session(relayed=False, label="Example FM")
        spk.state["play"].update(title="Song https://x.example/?token=secret", artist="Artist")
        self.assertIsNone(playing.info()["title"])
        playing.started -= 11
        info = playing.info()
        self.assertEqual((info["path"], info["title"], info["artist"]), ("direct", "Song", "Artist"))
        self.assertEqual(set(info["quality"].values()), {None})

    async def test_api_names_switches_and_clears_the_session(self):
        speaker = await FakeSpeaker(tcp_port=19801, udp_port=19802).start()
        self.addAsyncCleanup(speaker.stop)
        mgr = FixedSpeakerManager("127.0.0.1", 19801)
        self.addAsyncCleanup(mgr.stop)
        with patch.dict("os.environ", MUSICFLOW_MA_ORIGIN=MA):
            server = await HttpServer(mgr, "127.0.0.1", 0).start()
        self.addAsyncCleanup(server.stop)
        folder = self.enterContext(tempfile.TemporaryDirectory())
        server.favorites_path = Path(folder) / "favorites.ini"
        server.relay_hosts = None
        await mgr.start()
        spk = next(iter(mgr.speakers.values()))
        async with asyncio.timeout(5):
            while not spk.state["online"]:
                await asyncio.sleep(.02)

        async def post(action, body):
            return (await http(server.port, "POST", f"/api/speakers/{spk.id}/{action}", body))[0]

        async def now():
            raw = (await http(server.port, "GET", "/api/info"))[2].decode()
            for private in ("secret", "private-path", "/relay/", "10.0.0.5", "10.1.2.3"):
                self.assertNotIn(private, raw)
            info = json.loads(raw)
            self.assertNotIn("radio.example", str(info["relay"]))
            return info["now_playing"]

        async def play(headers="", body=URL, name=None, track="Artist - Song"):
            framed = AUDIO[:4096] + title(track) + AUDIO[4096:]
            station = Station(reply(framed, "icy-metaint: 4096\r\n" + headers))
            with patch.object(relay, "connect", station.connect):
                self.assertEqual(await post("play_relay", {"value": body, **({"name": name} if name else {})}), 200)
            info = await now()
            return info["station"], info["station_origin"], info["title"]

        self.assertIsNone(await now())
        # Without any better name, only the public host of the requested URL is shown.
        self.assertEqual(await play(), ("radio.example", "host", "Song"))
        self.assertEqual(await play("icy-name: Example FM\r\n"), ("Example FM", "station", "Song"))
        self.assertFalse(server.favorites_path.exists())
        favorites.update(server.favorites_path, "add", {"name": "Saved", "url": URL})
        self.assertEqual(await play("icy-name: Example FM\r\n"), ("Saved", "favorite", "Song"))
        self.assertEqual(await play(name="Directory name", track=""), ("Directory name", "label", None))
        # The other station has no track yet, so nothing of the previous one may remain.
        other = "http://8.8.8.8/live"
        self.assertEqual(await play(body=other, track=""), (None, None, None))
        for bad in ("", " ", "x" * 81, "a\nb", 5, ["x"]):
            self.assertEqual(await post("play_relay", {"value": URL, "name": bad}), 400)
        self.assertEqual(await post("volume", {"value": 5, "name": "x"}), 400)
        self.assertIsNotNone(await now())  # a rejected request does not end the session
        self.assertEqual(await post("stop", {}), 200)
        self.assertIsNone(await now())

        self.assertEqual(await post("play_url", {"value": URL}), 200)
        direct = await now()
        self.assertEqual((direct["path"], direct["station"], direct["quality"]["codec"]), ("direct", "Saved", None))
        self.assertEqual(await post("play_url", {"value": "http://nas.example/private-path"}), 200)
        self.assertIsNone((await now())["station"])  # direct hosts can be private, so they are not shown

        station, dial = Station(reply(AUDIO, mime="audio/flac")), asyncio.open_connection

        async def local(host, port, **kwargs):
            return await (station.connect() if host == "10.1.2.3" else dial(host, port, **kwargs))

        with patch.object(asyncio, "open_connection", local):
            self.assertEqual(await post("play_url", {"value": MA_URL}), 200)
            assistant = await now()
        self.assertEqual((assistant["path"], assistant["station"], assistant["title"]), ("music_assistant", None, None))
        self.assertEqual(assistant["quality"]["codec"], {"value": "FLAC", "origin": "reported"})
        await speaker.stop()
        async with asyncio.timeout(5):
            while spk.state["online"]:
                await asyncio.sleep(.02)
        self.assertIsNone(await now())


if __name__ == "__main__":
    unittest.main()
