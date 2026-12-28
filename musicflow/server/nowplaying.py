"""Station name, track and stream format of the current session.

Everything a station sends is untrusted. Text is bounded and cleaned here, artwork and
StreamUrl values are ignored, and clients must render the result as plain text.
"""
import re
import time
import unicodedata

NAME_LIMIT = 80
TITLE_LIMIT = 200
CODECS = {"audio/mpeg": "MP3", "audio/aac": "AAC", "audio/aacp": "AAC+", "audio/flac": "FLAC", "audio/wav": "WAV"}
# Server software defaults that do not name a station.
UNNAMED = {"no name", "unnamed", "unnamed server", "unspecified name", "this is my server name"}
TITLE = re.compile(rb"StreamTitle='(.*?)'(?:;\s*[A-Za-z]\w*=|;?\s*$)", re.I | re.S)
SAMPLES = (16384, 65536)  # audio bytes inspected per station connection


def clean(value, limit):
    """Return one bounded line of printable text, or None if nothing readable is left."""
    value = "".join(c if c.isprintable() else "" if unicodedata.category(c) == "Cf" else " " for c in value)
    # Links and query strings can carry private addresses or tokens.
    value = " ".join(word for word in value.split() if "://" not in word and "=" not in word.partition("?")[2])
    if len(value) > limit:
        value = value[:limit - 1].rstrip() + "…"
    return value if any(c.isalnum() for c in value) else None


def decode(raw):
    """Stations declare no encoding. Most use UTF-8, older ones a Western 8-bit code page."""
    for encoding in ("utf-8", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            pass
    return raw.decode("latin-1")


# MPEG audio Layer III, in kbit/s
BITRATES = {True: (32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
            False: (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)}
RATES = (96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000, 7350)


def frame(data, pos):
    """Read one MP3 or ADTS AAC header: ((codec, sample rate, channels), length, kbit/s)."""
    if pos + 6 > len(data) or data[pos] != 0xFF:
        return None
    b1, b2, b3 = data[pos + 1:pos + 4]
    if b1 & 0xF6 == 0xF0:
        index, channels = b2 >> 2 & 15, (b2 & 1) << 2 | b3 >> 6
        length = (b3 & 3) << 11 | data[pos + 4] << 3 | data[pos + 5] >> 5
        if index >= len(RATES) or length < 7:
            return None
        return ("AAC", RATES[index], 8 if channels == 7 else channels or None), length, length * RATES[index] / 128000
    version, index = b1 >> 3 & 3, b2 >> 4
    if b1 & 0xE6 != 0xE2 or version == 1 or not 0 < index < 15 or b2 >> 2 & 3 == 3:
        return None
    rate = (44100, 48000, 32000)[b2 >> 2 & 3] >> {3: 0, 2: 1, 0: 2}[version]
    kbps = BITRATES[version == 3][index - 1]
    length = (144000 if version == 3 else 72000) * kbps // rate + (b2 >> 1 & 1)
    return ("MP3", rate, 1 if b3 >> 6 == 3 else 2), length, kbps


def inspect(data):
    """Find consecutive audio frames and average their bitrate. Bounded for hostile input."""
    budget = 20000
    start = data.find(b"\xff")
    while start >= 0 and budget > 0:
        pos, first, rates = start, None, []
        while found := frame(data, pos):
            budget -= 1
            form, length, kbps = found
            if budget <= 0 or form != (first := first or form):
                break
            rates.append(kbps)
            pos += length
        if len(rates) >= 8:
            return *first, round(sum(rates) / len(rates))
        budget -= 1
        start = data.find(b"\xff", start + 1)
    return None


def number(value, low, high):
    match = re.match(r"\s*(\d{1,7})(?!\d)", value or "")
    return int(match[1]) if match and low <= int(match[1]) <= high else None


class Report:
    """What one upstream connection says about its audio. A reconnect starts a new report."""

    def __init__(self, mime, headers):
        self.mime = mime
        name = clean(decode(headers.get("icy-name", "").encode("latin-1", "replace")), NAME_LIMIT)
        self.name = None if name is None or name.casefold() in UNNAMED else name
        extra = dict(re.findall(r"(bitrate|samplerate|channels)=(\d+)", headers.get("ice-audio-info", "").lower()))
        bitrate = number(headers.get("icy-br"), 1, 9999999) or number(extra.get("bitrate"), 1, 9999999)
        if bitrate and bitrate >= 8000:  # some servers send bit/s
            bitrate = round(bitrate / 1000)
        self.reported = {"bitrate": bitrate if bitrate and 8 <= bitrate <= 2000 else None,
                         "channels": number(extra.get("channels"), 1, 8),
                         "sample_rate": number(headers.get("icy-sr") or extra.get("samplerate"), 7000, 192000)}
        self.title = self.artist = None
        self.found = None
        self._sample = bytearray()

    def metadata(self, block):
        """Apply one ICY block. Blocks without a StreamTitle leave the current track unchanged."""
        block = block.rstrip(b"\0")
        if b"streamtitle=" not in block.lower():
            return
        match = TITLE.search(block)
        line = clean(decode(match[1]), TITLE_LIMIT) if match else None  # never keep a stale track
        self.title, self.artist = line, None
        if line is None or self.name and line.casefold() == self.name.casefold():
            self.title = None
            return
        # "Artist - Title" is a convention, not a format. Split only one clear separator.
        parts = [part.strip() for part in line.split(" - ")]
        if len(parts) == 2 and all(any(c.isalnum() for c in part) for part in parts):
            self.artist, self.title = parts

    def audio(self, data):
        """Look at the first frames without changing them."""
        if self._sample is None:
            return
        before = len(self._sample)
        self._sample += data[:SAMPLES[-1] - before]
        if any(before < size <= len(self._sample) for size in SAMPLES):
            self.found = inspect(bytes(self._sample)) or self.found
        if len(self._sample) >= SAMPLES[-1]:
            self._sample = None


def quality(mime, report):
    """Each value with its origin: reported by the station, detected in the audio, or estimated."""
    def value(content, origin):
        return None if content is None else {"value": content, "origin": origin}

    codec = CODECS.get(mime)
    result = {"codec": value(codec, "reported"), "bitrate": None, "channels": None, "sample_rate": None}
    if report is None:
        return result
    if report.found:
        found, rate, channels, bitrate = report.found
        if codec in ("MP3", "AAC", "AAC+") and found != codec.rstrip("+"):
            result["codec"] = value(found, "detected")
        # HE-AAC can double the sample rate and add stereo without saying so in this header.
        if found == "AAC" and (mime == "audio/aacp" or rate <= 24000):
            rate, channels = None, channels if channels != 1 else None
        result.update(bitrate=value(bitrate, "estimated"), channels=value(channels, "detected"),
                      sample_rate=value(rate, "detected"))
    result.update({key: value(content, "reported") for key, content in report.reported.items() if content})
    return result


class Playing:
    """The station session started by the latest playback command."""

    def __init__(self, speaker, relay=None, uri=None, label=None, host=None):
        self.speaker, self.relay, self.uri = speaker, relay, uri
        self.label = clean(label, NAME_LIMIT) if label else None
        self.host = host
        self.favorite = None
        self.started = time.monotonic()

    def settled(self):
        """The speaker still describes the previous source while a station starts."""
        return bool(self.relay.sent) if self.relay else time.monotonic() - self.started > 10

    def current(self):
        """False once this session ended or something else plays on the speaker."""
        state, relay = self.speaker.state, self.relay
        if not state["online"] or relay and relay.closed:
            return False
        if not self.settled():
            return True
        if state["function"] not in (0, 5):
            return False
        if self.uri and self.speaker.play_uri not in (None, "", self.uri):
            return False
        return state["play"].get("state") != "stopped" or bool(relay and relay.clients)

    def info(self):
        if not self.current():
            return None
        relay = self.relay
        report = relay.report if relay else None
        title, artist = (report.title, report.artist) if report else (None, None)
        if not relay and self.settled():  # only the speaker can see a direct stream
            play = self.speaker.state["play"]
            title, artist = (clean(str(play.get(key) or ""), TITLE_LIMIT) for key in ("title", "artist"))
        names = [("label", self.label), ("favorite", self.favorite),
                 ("station", relay.station if relay else None), ("host", self.host)]
        origin, name = next(((o, n) for o, n in names if n), (None, None))
        return {"path": "direct" if not relay else "music_assistant" if relay.ma else "relay",
                "station": name, "station_origin": origin,
                "title": title, "artist": artist,
                "quality": quality(relay.mime if relay else None, report)}
