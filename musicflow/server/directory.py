"""On-demand Radio Browser metadata. Never fetch station URLs here."""
import asyncio
import json
import re
from urllib.parse import urlencode, urlsplit

from .. import __version__
from .relay import StreamError, chunks, connect, destination

MIRRORS = ("de1.api.radio-browser.info", "at1.api.radio-browser.info")
DOMAIN = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


def parameters(body):
    data = json.loads(body.decode("utf-8"))
    if not isinstance(data, dict) or set(data) != {"name", "country"}:
        raise ValueError
    name, country = data["name"], data["country"]
    if (not isinstance(name, str) or not name.isprintable() or not 2 <= len(name.strip()) <= 80
            or not isinstance(country, str) or not re.fullmatch("[a-zA-Z]{2}|", country)):
        raise ValueError
    params = dict(name=name.strip(), limit=40, hidebroken="true", order="clickcount", reverse="true")
    if country:
        params["countrycode"] = country.upper()
    return urlencode(params)


async def fetch(host, query):
    reader, writer = await connect(host, 443)
    try:
        writer.write((f"GET /json/stations/search?{query} HTTP/1.1\r\nHost: {host}\r\n"
                      f"User-Agent: Reflow-SJ9/{__version__}\r\nAccept: application/json\r\n"
                      "Accept-Encoding: identity\r\nConnection: close\r\n\r\n").encode("ascii"))
        await writer.drain()
        lines = (await reader.readuntil(b"\r\n\r\n")).split(b"\r\n")
        headers = {k.lower(): v.strip().lower() for k, v in
                   (line.split(b":", 1) for line in lines[1:] if line)}
        if (lines[0].split()[1:2] != [b"200"]
                or headers.get(b"content-type", b"").split(b";")[0] != b"application/json"):
            raise ValueError
        body = bytearray()
        async for part in chunks(reader, headers.get(b"transfer-encoding") == b"chunked"):
            body.extend(part)
            if len(body) > 262144:
                raise ValueError
        rows = json.loads(body.decode("utf-8"))
        if not isinstance(rows, list):
            raise ValueError
        return rows
    finally:
        writer.close()


def stations(rows, hosts):
    result, seen = [], set()
    for row in rows[:40]:
        if not isinstance(row, dict) or row.get("hls") != 0 or row.get("lastcheckok") != 1:
            continue
        name, codec, country = (row.get(k) for k in ("name", "codec", "countrycode"))
        if (not isinstance(name, str) or not name.isprintable() or not 1 <= len(name.strip()) <= 80
                or codec not in ("MP3", "AAC", "AAC+") or not isinstance(country, str)
                or not re.fullmatch("[A-Z]{2}|", country)):
            continue
        for url in (row.get("url_resolved"), row.get("url")):
            if not isinstance(url, str) or len(url) > 4096:
                continue
            try:
                host = urlsplit(url).hostname
                if not host or not DOMAIN.fullmatch(host) or host.endswith((".local", ".internal", ".localhost", ".lan")):
                    continue
                parsed, _ = destination(url, {host})
                if parsed.path.lower().endswith((".m3u8", ".pls", ".m3u")):
                    continue
            except (ValueError, StreamError):
                continue
            if url not in seen:
                seen.add(url)
                result.append(dict(name=name.strip(), country=country, codec=codec, url=url,
                                   host=host, allowed=host in hosts))
            break
    return sorted(result, key=lambda row: not row["allowed"])[:20]


async def search(query, hosts):
    for host in MIRRORS:
        try:
            rows = await asyncio.wait_for(fetch(host, query), 5)
            return stations(rows, hosts)
        except (OSError, ValueError, RecursionError, StreamError, asyncio.TimeoutError,
                asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            continue
    raise StreamError("Radio Browser unavailable. Try again later.")
