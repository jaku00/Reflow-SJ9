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


def parameters(body):
    item = json.loads(body)
    if not isinstance(item, dict) or set(item) != {"kind", "name", "artist"}:
        raise ValueError
    kind, name, artist = item["kind"], item["name"], item["artist"]
    if kind not in ("ALBUM", "TRACK", "ARTIST", "STATION"):
        raise ValueError
    for label in (name, artist):
        if (not isinstance(label, str) or len(label) > 180 or not label.isprintable()
                or re.search(r"[/\\@?#=]|[.]\w{2,}\b", label)):
            raise ValueError
    if not name.strip() or bool(artist.strip()) != (kind in ("ALBUM", "TRACK")):
        raise ValueError
    return kind, name.strip(), artist.strip()


async def get(host, path, image=False):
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
        data = bytearray()
        async for part in chunks(reader, headers.get(b"transfer-encoding") == b"chunked"):
            data.extend(part)
            if len(data) > 262144:
                raise ValueError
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


async def lookup(kind, name, artist):
    if kind == "STATION":
        query = urlencode(dict(name=name, limit=10))
        for mirror in directory.MIRRORS:
            try:
                rows = await asyncio.wait_for(directory.fetch(mirror, query), 3)
                break
            except (OSError, ValueError, asyncio.TimeoutError):
                continue
        else:
            return ""
        url = next((r["favicon"] for r in rows if r.get("name", "").strip().casefold() in (name.casefold(), name.casefold()+" (hls)")
                    and str(r.get("favicon")).startswith("https://")), "")
    elif kind == "ARTIST":
        page = await get("en.wikipedia.org", "/api/rest_v1/page/summary/" + quote(name.replace(" ", "_")))
        if (page["title"].casefold() != name.casefold() or
                not re.search("singer|musician|rapper|band|artist|songwriter|group|producer|dj", page.get("description", ""), re.I)):
            return ""
        url = page["thumbnail"]["source"].split("?")[0]
        if urlsplit(url).hostname not in ("upload.wikimedia.org", "thumb.wikimedia.org"):
            return ""
    else:
        album = kind == "ALBUM"
        query = urlencode(dict(term=artist+" "+name, entity="album" if album else "song", limit=10))
        rows = (await get("itunes.apple.com", "/search?" + query))["results"]
        url = next((r["artworkUrl100"] for r in rows
                    if r["artistName"].casefold() == artist.casefold() and
                    r["collectionName" if album else "trackName"].casefold() == name.casefold()), "")
        if not re.fullmatch(r"is\d+-ssl\.mzstatic\.com", urlsplit(url).hostname or ""):
            return ""
        url = url.replace("/100x100bb.jpg", "/600x600bb.jpg")
    target = urlsplit(url)
    if (target.scheme != "https" or target.netloc.lower() != target.hostname
            or target.query or target.fragment or not target.path or "\\" in url):
        return ""
    return await get(target.hostname, target.path, True)


class Artwork:
    def __init__(self):
        self.cache = {}
        self.slots = asyncio.Semaphore(2)
        self.starts = []

    async def resolve(self, key):
        now = time.monotonic()
        expires, data = self.cache.get(key, (0, ""))
        if expires > now:
            return data
        self.starts = [t for t in self.starts if now-t < 60]
        if self.slots.locked() or len(self.starts) >= 30:
            return ""
        self.starts.append(now)
        async with self.slots:
            try:
                data = await asyncio.wait_for(lookup(*key), 8)
            except Exception:
                # Provider failures must never expose URLs or break playback.
                data = ""
            if len(self.cache) >= 24:
                self.cache.pop(next(iter(self.cache)))
            self.cache[key] = (now + (3600 if data else 60), data)
            return data
