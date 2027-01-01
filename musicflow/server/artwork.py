"""Opt-in catalog lookups. LAN callers supply labels only."""
import asyncio
import base64
import json
import re
import struct
import time
from urllib.parse import quote, urlencode, urlsplit

from .. import __version__
from . import directory
from .relay import DOMAIN, chunks, connect


SPOTIFY_COVER = re.compile(r"https://i[.]scdn[.]co/image/[a-fA-F0-9]{40}")
DEFAULT_LIMIT = 256 * 1024
SPOTIFY_LIMIT = 1024 * 1024
CACHE_LIMIT = 8 * 1024 * 1024  # Base64 text, across all providers.


def spotify_session(speakers, key):
    """Only the fixed speaker can supply an image ID. Snapshot before and after I/O."""
    kind, name, artist = key[:3]
    if kind not in ("ALBUM", "TRACK") or len(speakers) != 1:
        return None
    speaker = next(iter(speakers.values()))
    state = speaker.state
    play = state.get("play") or {}
    title = play.get("title")
    if (not state.get("online") or state.get("function") != 14
            or play.get("app") != "Spotify" or play.get("state") not in ("playing", "paused")
            or not isinstance(title, str) or not title.strip()
            or str(play.get("artist") or "").strip() != artist
            or str(play.get("album" if kind == "ALBUM" else "title") or "").strip() != name):
        return None
    ref = play.get("art")
    if not isinstance(ref, str) or not SPOTIFY_COVER.fullmatch(ref):
        return None
    return id(speaker), title, play.get("album"), ref


def parameters(body, *, direct=False):
    item = json.loads(body)
    if not isinstance(item, dict) or set(item) != {"kind", "name", "artist"}:
        raise ValueError
    kind, name, artist = item["kind"], item["name"], item["artist"]
    if kind not in ("ALBUM", "TRACK", "ARTIST", "STATION"):
        raise ValueError
    for label in (name, artist):
        if (not isinstance(label, str) or len(label) > 180 or not label.isprintable()
                or not direct and re.search(r"[/\\@?#=]|[.]\w{2,}\b", label)):
            raise ValueError
    if not name.strip() or bool(artist.strip()) != (kind in ("ALBUM", "TRACK")):
        raise ValueError
    return kind, name.strip(), artist.strip()


async def get(host, path, image=False, *, spotify=False):
    limit = DEFAULT_LIMIT
    if spotify:
        if not image or host != "i.scdn.co" or not SPOTIFY_COVER.fullmatch("https://" + host + path):
            raise ValueError
        limit = SPOTIFY_LIMIT
    if not DOMAIN.fullmatch(host) or not re.fullmatch(r"/[!-~]{0,2047}", path):
        raise ValueError
    reader, writer = await connect(host, 443)
    try:
        accept = "image/png,image/jpeg" if image else "application/json"
        writer.write((f"GET {path} HTTP/1.1\r\nHost: {host}\r\n"
                      f"User-Agent: Reflow-SJ9/{__version__} (https://github.com/jaku00/Reflow-SJ9)\r\n"
                      f"Accept: {accept}\r\nAccept-Encoding: identity\r\nConnection: close\r\n\r\n").encode("ascii"))
        await writer.drain()
        lines = (await reader.readuntil(b"\r\n\r\n")).split(b"\r\n")
        headers = {k.lower(): v.strip().lower() for k, v in
                   (line.split(b":", 1) for line in lines[1:] if line)}
        mime = headers.get(b"content-type", b"").split(b";")[0]
        if (lines[0].split()[1:2] != [b"200"] or b"content-encoding" in headers
                or mime not in ((b"image/jpeg", b"image/png") if image else
                                (b"application/json", b"text/javascript", b"application/javascript"))):
            raise ValueError
        if int(headers.get(b"content-length", 0)) > limit:
            raise ValueError
        data = bytearray()
        async for part in chunks(reader, headers.get(b"transfer-encoding") == b"chunked"):
            if len(data) + len(part) > limit:
                raise ValueError
            data.extend(part)
        if int(headers.get(b"content-length", len(data))) != len(data):
            raise ValueError
        return encoded(mime, bytes(data)) if image else json.loads(data.decode())
    finally:
        writer.close()


def encoded(mime, data):
    if (mime == b"image/png" and data.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR")
            and data.endswith(b"IEND\xaeB\x60\x82") and b"IDAT" in data and b"acTL" not in data):
        w, h = struct.unpack(">II", data[16:24])
    elif mime == b"image/jpeg" and data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"):
        offset = 2
        while offset + 9 < len(data) and data[offset] == 255:
            size = int.from_bytes(data[offset+2:offset+4], "big")
            if size < 2 or offset + size + 2 > len(data):
                raise ValueError
            if data[offset+1] in (192, 194) and size >= 8 and b"\xff\xda" in data[offset+size+2:]:
                h, w = struct.unpack(">HH", data[offset+5:offset+9])
                break
            offset += size + 2
        else:
            raise ValueError
    else:
        raise ValueError
    if not (1 <= w <= 2048 and 1 <= h <= 2048):
        raise ValueError
    return f"data:{mime.decode()};base64," + base64.b64encode(data).decode()


def station_name(label):
    return re.sub(r"\s+(?:HQ|HD|SQ|\(?(?:HLS|MP3|AAC\+?|\d{2,3}\s*kbps|HQ)\)?)$", "", label.strip(), flags=re.I)


def logos(rows, name, host):
    candidates = []
    for row in rows:
        label = row.get("name", "")
        icon = row.get("favicon") or ""
        if station_name(label).casefold() != name.casefold() or not icon.startswith("https://"):
            continue
        same = host and any(urlsplit(row.get(k) or "").hostname == host for k in ("url", "url_resolved"))
        country = (row.get("countrycode") or "").lower()
        region = host and country and host.endswith("." + country)
        candidates.append((2 if same else 1 if region else 0, country, icon))
    if not candidates:
        return []
    best = max(c[0] for c in candidates)
    matches = [(c, u) for score, c, u in candidates if score == best]
    if len({c for c, _ in matches}) > 1:
        return []
    urls = dict.fromkeys(u for _, u in matches)
    return sorted(urls, key=lambda u: "favicon" in u.lower())[:2]


async def logo(name, host):
    name = station_name(name)
    for exact in (True, False):
        query = urlencode(dict(name=name, nameExact=str(exact).lower(), limit=40))
        for mirror in directory.MIRRORS:
            try:
                rows = await asyncio.wait_for(directory.fetch(mirror, query), 3)
                break
            except (OSError, ValueError, asyncio.TimeoutError):
                continue
        else:
            return ""
        for url in logos(rows, name, host):
            try:
                result = await image_url(url)
                if result:
                    return result
            except (OSError, ValueError, asyncio.IncompleteReadError):
                continue
    return ""


def credit(value):
    return re.sub(r"\s+(?:and|&|feat\.?|ft\.?|featuring)\s+", " & ", value.casefold().strip())


def match(rows, name, artist):
    pairs = [(r.get("trackName", ""), r.get("artistName", ""), r) for r in rows]
    def find(title, performer):
        return next((r for t, a, r in pairs if t.casefold() == title.casefold()
                     and credit(a) == credit(performer)), None)
    forward = find(name, artist)
    reverse = find(artist, name)
    if forward and reverse and forward is not reverse:
        raise ValueError("Ambiguous track order")
    return forward or reverse


async def lookup(kind, name, artist, host="", corrections=None):
    if kind == "STATION":
        return await logo(name, host)
    if kind == "ARTIST":
        primary = re.split(r"\s+(?:and|&|feat\.?|ft\.?|featuring)\s+", name, flags=re.I)[0]
        if primary != name:
            try:
                result = await portrait(name)
                if result:
                    return result
            except (OSError, ValueError, KeyError):
                pass
        return await portrait(primary)
    album = kind == "ALBUM"
    terms = [artist+" "+name]
    if not album:
        terms.append(credit(name)+" "+credit(artist))
    for term in dict.fromkeys(terms):
        query = urlencode(dict(term=term, entity="album" if album else "song", limit=10))
        rows = (await get("itunes.apple.com", "/search?" + query))["results"]
        if album:
            row = next((r for r in rows if credit(r["artistName"]) == credit(artist)
                        and r["collectionName"].casefold() == name.casefold()), None)
        else:
            row = match(rows, name, artist)
        if row:
            if (not album and corrections is not None and name.casefold() != artist.casefold()
                    and row["trackName"].casefold() == artist.casefold()):
                corrections.append((artist, name))
            url = row.get("artworkUrl100", "")
            if not re.fullmatch(r"is\d+-ssl\.mzstatic\.com", urlsplit(url).hostname or ""):
                return ""
            return await image_url(url.replace("/100x100bb.jpg", "/600x600bb.jpg"))
    return ""


async def portrait(name):
    page = await get("en.wikipedia.org", "/api/rest_v1/page/summary/" + quote(name.replace(" ", "_")))
    if (page["title"].casefold() != name.casefold() or
            not re.search("singer|musician|rapper|band|artist|songwriter|group|producer|dj", page.get("description", ""), re.I)):
        return ""
    url = page["thumbnail"]["source"].split("?")[0]
    if urlsplit(url).hostname not in ("upload.wikimedia.org", "thumb.wikimedia.org"):
        return ""
    return await image_url(url)


async def image_url(url, *, spotify=False):
    target = urlsplit(url)
    if (target.scheme != "https" or target.netloc.lower() != target.hostname
            or target.query or target.fragment or not target.path or "\\" in url):
        return ""
    if spotify:
        return await get(target.hostname, target.path, True, spotify=True)
    return await get(target.hostname, target.path, True)


class Artwork:
    def __init__(self):
        self.cache = {}
        self.slots = asyncio.Semaphore(2)
        self.starts = []

    def corrected(self, info):
        if not info or info.get("path") != "relay":
            return info
        key = ("TRACK", info.get("title"), info.get("artist"))
        expires, _, changes = self.cache.get(key, (0, "", []))
        if changes and expires > time.monotonic():
            return dict(info, title=changes[0][0], artist=changes[0][1])
        return info

    async def picture(self, body, key, speakers):
        session = spotify_session(speakers, key)
        if session:
            data = await self.resolve(("SPOTIFY", session[-1]))
            if session != spotify_session(speakers, key):
                return ""
            if data:
                return data
        # Apply full catalog privacy rules even if a speaker image failed.
        data = await self.resolve(parameters(body))
        if session and session != spotify_session(speakers, key):
            return ""
        return data

    async def resolve(self, key):
        now = time.monotonic()
        expires, data, _ = self.cache.get(key, (0, "", []))
        if expires > now:
            return data
        self.starts = [t for t in self.starts if now-t < 60]
        if self.slots.locked() or len(self.starts) >= 30:
            return ""
        self.starts.append(now)
        changes = []
        async with self.slots:
            try:
                if key[0] == "SPOTIFY":
                    data = await asyncio.wait_for(image_url(key[1], spotify=True), 5)
                else:
                    data = await asyncio.wait_for(lookup(*key, corrections=changes), 8)
            except Exception:
                # Provider failures must never expose URLs or break playback.
                data = ""
            self.cache.pop(key, None)
            while self.cache and (len(self.cache) >= 24 or
                                  sum(len(v[1]) for v in self.cache.values()) + len(data) > CACHE_LIMIT):
                self.cache.pop(next(iter(self.cache)))
            self.cache[key] = (now + (3600 if data else 60), data, changes)
            return data
