"""Opt-in metadata-only compatibility sample. No station GETs or device commands."""
import asyncio
import argparse
import gzip
import random
import zlib
from collections import Counter
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import urljoin

from musicflow import __version__
from musicflow.server import directory, relay


async def probe(url):
    for _ in range(4):
        u, port = relay.destination(url)
        reader, writer = await relay.connect(u.hostname, port, secure=u.scheme == "https")
        try:
            path = (u.path or "/") + ("?" + u.query if u.query else "")
            writer.write((f"HEAD {path} HTTP/1.1\r\nHost: {u.netloc}\r\n"
                          f"User-Agent: Reflow-SJ9/{__version__}\r\nAccept-Encoding: identity\r\n"
                          "Connection: close\r\n\r\n").encode("ascii"))
            await writer.drain()
            head = await reader.readuntil(b"\r\n\r\n")
        finally:
            writer.close()
        lines = head.decode("latin1").split("\r\n")
        code = int(lines[0].split()[1])
        fields = {k.lower(): v.strip() for k, _, v in (line.partition(":") for line in lines[1:])}
        if code in (301, 302, 303, 307, 308) and fields.get("location"):
            url = urljoin(url, fields["location"])
            if u.scheme == "https" and not url.startswith("https://"):
                return "downgrade"
            continue
        if code != 200:
            return f"HTTP {code}"
        return head, fields
    return "redirect limit"


async def replay(head, fields):
    # Use the actual relay parser with a synthetic body, never a station audio request.
    audio = bytes(range(256)) * 32
    raw = audio
    interval = fields.get("icy-metaint", "0")
    if interval.isdecimal() and len(interval) <= 10 and int(interval):
        step = int(interval)
        raw = b"".join(audio[i:i+step] + (b"\1" + bytes(16) if i+step <= len(audio) else b"")
                       for i in range(0, len(audio), step))
    coding = fields.get("content-encoding", "").lower()
    if coding in ("gzip", "x-gzip"):
        raw = gzip.compress(raw)
    elif coding == "deflate":
        raw = zlib.compress(raw)
    if fields.get("transfer-encoding", "").lower() == "chunked":
        raw = f"{len(raw):x}\r\n".encode() + raw + b"\r\n0\r\n\r\n"
    reader = asyncio.StreamReader()
    reader.feed_data(head + raw)
    reader.feed_eof()
    writer = Mock(drain=AsyncMock())
    with patch.object(relay, "connect", return_value=(reader, writer)):
        got = b"".join([data async for _, data in relay.source("https://test.example/live", None)])
    return "pass" if got == audio else "mismatch"


async def main(seed):
    rng = random.Random(seed)
    selected = []
    used = set()
    for country in ("FI", "EE", "SE", "DE"):
        rows = list(await asyncio.wait_for(directory.fetch(directory.GITHUB, ("", country)), 12))
        rng.shuffle(rows)
        count = 0
        for row in rows:
            results = directory.stations([row], None, github=True)
            if results and results[0]["host"] not in used:
                selected.append(results[0])
                used.add(results[0]["host"])
                count += 1
                if count == 5:
                    break
    sem = asyncio.Semaphore(5)

    async def check(item):
        async with sem:
            try:
                return await asyncio.wait_for(probe(item["url"]), 7)
            except Exception as exc:
                return type(exc).__name__

    responses = await asyncio.gather(*(check(item) for item in selected))
    counts = Counter()
    for item, response in zip(selected, responses):
        extra = ""
        if isinstance(response, tuple):
            head, fields = response
            extra = ascii(fields.get("content-type", ""))[:50] + " icy=" + ascii(fields.get("icy-metaint", "-"))[:15]
            try:
                response = await replay(head, fields)
            except Exception as exc:
                response = "parser error: " + type(exc).__name__
        print(item["country"], item["host"], response, extra)
        counts[response] += 1
    print(dict(counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, help="Repeat a selection for unchanged playlists")
    asyncio.run(main(parser.parse_args().seed))
