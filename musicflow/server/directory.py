"""On-demand Radio Browser and GitHub playlist metadata. Never fetch station URLs here."""
import asyncio
import json
import re
from urllib.parse import urlencode

from .. import __version__
from .relay import StreamError, chunks, connect, destination

MIRRORS = ("de1.api.radio-browser.info", "at1.api.radio-browser.info")


GITHUB = "raw.githubusercontent.com"


def parameters(body, github=False):
    data = json.loads(body.decode("utf-8"))
    if not isinstance(data, dict) or set(data) != {"name", "country"}:
        raise ValueError
    name, country = data["name"], data["country"]
    if (not isinstance(name, str) or not name.isprintable() or not (0 if github else 2) <= len(name.strip()) <= 80
            or not isinstance(country, str) or not re.fullmatch("[a-zA-Z]{2}|", country)):
        raise ValueError
    if github:
        if not country:
            raise ValueError
        return name.strip().casefold(), country.upper()
    params = dict(name=name.strip(), limit=40, hidebroken="true", order="clickcount", reverse="true")
    if country:
        params["countrycode"] = country.upper()
    return urlencode(params)


def playlist(text, name, country):
    if not text.startswith("#EXTM3U"):
        raise ValueError
    title = None
    for line in text.splitlines():
        if line.startswith("#EXTINF:"):
            title = line.partition('radio="true",')[2].strip()
        elif line and not line.startswith("#"):
            if title and name in title.casefold():
                yield dict(name=title, countrycode=country, url=line.strip(), codec="Unverified",
                           hls=0, lastcheckok=1)
            title = None


async def fetch(host, query):
    github = host == GITHUB
    if github:
        name, country = query
        if not re.fullmatch("[A-Z]{2}", country):
            raise ValueError
        path = f"/AlonDrilich/radio-playlists/main/countries/{country.lower()}.m3u"
    else:
        path = f"/json/stations/search?{query}"
    accept = "text/plain" if github else "application/json"
    reader, writer = await connect(host, 443)
    try:
        writer.write((f"GET {path} HTTP/1.1\r\nHost: {host}\r\n"
                      f"User-Agent: Reflow-SJ9/{__version__}\r\nAccept: {accept}\r\n"
                      "Accept-Encoding: identity\r\nConnection: close\r\n\r\n").encode("ascii"))
        await writer.drain()
        lines = (await reader.readuntil(b"\r\n\r\n")).split(b"\r\n")
        headers = {k.lower(): v.strip().lower() for k, v in
                   (line.split(b":", 1) for line in lines[1:] if line)}
        if (lines[0].split()[1:2] != [b"200"]
                or headers.get(b"content-type", b"").split(b";")[0] != accept.encode()):
            raise ValueError
        body = bytearray()
        async for part in chunks(reader, headers.get(b"transfer-encoding") == b"chunked"):
            body.extend(part)
            if len(body) > (4194304 if github else 262144):
                raise ValueError
        if github:
            return playlist(body.decode("utf-8-sig"), name, country)
        rows = json.loads(body.decode("utf-8"))
        if not isinstance(rows, list):
            raise ValueError
        return rows
    finally:
        writer.close()


def stations(rows, hosts, github=False):
    result, seen = [], set()
    codecs = ("Unverified",) if github else ("MP3", "AAC", "AAC+")
    for row in (rows if github else rows[:40]):
        if not isinstance(row, dict) or row.get("hls") != 0 or row.get("lastcheckok") != 1:
            continue
        name, codec, country = (row.get(k) for k in ("name", "codec", "countrycode"))
        if (not isinstance(name, str) or not name.isprintable() or not 1 <= len(name.strip()) <= 80
                or codec not in codecs or not isinstance(country, str)
                or not re.fullmatch("[A-Z]{2}|", country)):
            continue
        for url in (row.get("url_resolved"), row.get("url")):
            if not isinstance(url, str) or len(url) > 4096:
                continue
            try:
                parsed, _ = destination(url)
                host = parsed.hostname
                if parsed.path.lower().endswith((".m3u8", ".pls", ".m3u", ".opus", ".ogg", ".flac", ".wav")):
                    continue
            except (ValueError, StreamError):
                continue
            if url not in seen:
                seen.add(url)
                try:
                    destination(url, hosts)
                    allowed = True
                except StreamError:
                    allowed = False
                result.append(dict(name=name.strip(), country=country, codec=codec, url=url,
                                   host=host, allowed=allowed))
                if github and len(result) >= 20:
                    return result
            break
    return sorted(result, key=lambda row: not row["allowed"])[:20]


async def search(query, hosts):
    github = isinstance(query, tuple)
    for host in ((GITHUB,) if github else MIRRORS):
        try:
            rows = await asyncio.wait_for(fetch(host, query), 5)
            return stations(rows, hosts, github)
        except (OSError, ValueError, RecursionError, StreamError, asyncio.TimeoutError,
                asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            continue
    if github:
        raise StreamError("GitHub country list unavailable. Try Radio Browser.")
    raise StreamError("Radio Browser unavailable. Try again later.")
