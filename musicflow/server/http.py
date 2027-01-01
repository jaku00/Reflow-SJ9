"""Local JSON control API and UI. No writable settings or subprocess endpoints."""
import asyncio
import ipaddress
import json
import logging
import mimetypes
import os
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .. import __version__, protocol as p
from . import artwork, cast, directory, favorites
from .ma_streams import allowed_stream, valid_origin
from .nowplaying import Playing
from .relay import DOMAIN, NEVER_REQUESTED, Relay, StreamError, destination

_LOG = logging.getLogger(__name__)
WEB_ROOT = Path(__file__).parent / "web"
FUNCTION_LABELS = {
    0: "Network (DLNA)", 1: "Bluetooth", 2: "Jack", 3: "AUX", 4: "Optical", 5: "Online services",
    6: "HDMI", 7: "HDMI ARC", 8: "Spotify", 9: "Optical 2", 10: "HDMI 2", 11: "HDMI 3", 12: "LG TV",
    13: "Microphone", 14: "Google Cast", 15: "Optical / ARC", 16: "LG Optical", 17: "USB", 200: "Alarm",
}
REASONS = {200: "OK", 400: "Bad Request", 403: "Forbidden", 404: "Not Found", 409: "Conflict",
           405: "Method Not Allowed", 408: "Request Timeout", 413: "Payload Too Large",
           415: "Unsupported Media Type", 429: "Too Many Requests", 502: "Bad Gateway", 503: "Service Unavailable"}
SECURITY_HEADERS = (
    "X-Content-Type-Options: nosniff\r\nX-Frame-Options: DENY\r\nReferrer-Policy: no-referrer\r\n"
    "Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'\r\n"
)

def validate_command(action, value):
    ranges = {"volume": 100, "bass": p.EQ_BASS_MAX, "treble": p.EQ_TREBLE_MAX,
              "balance": p.EQ_BALANCE_MAX, "sleep": 1440}
    if action in ranges:
        if type(value) is not int or not 0 <= value <= ranges[action]:
            raise ValueError("Invalid numeric value")
    elif action in ("mute", "led"):
        if type(value) is not bool:
            raise ValueError("Expected boolean")
    elif action in ("function", "eq_preset"):
        if action == "eq_preset" and value == p.ATMOS_EQ:
            raise ValueError("Dolby Atmos is selected automatically by the SJ9")
        allowed = FUNCTION_LABELS if action == "function" else p.EQ_PRESETS
        if type(value) is not int or value not in allowed:
            raise ValueError("Unknown input or EQ preset")
    elif action == "rename":
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= 30 or any(ord(c) < 32 for c in value):
            raise ValueError("Invalid name")
    elif action in ("play_url", "play_relay"):
        if not isinstance(value, str) or not 1 <= len(value) <= 4096 or any(c.isspace() or ord(c) < 32 for c in value):
            raise ValueError("Invalid stream URL")
        try:
            url = urlsplit(value)
            _ = url.port  # validates malformed port
        except ValueError:  # the standard library quotes part of the URL here
            raise ValueError("Invalid stream URL") from None
        if url.scheme not in ("http", "https") or not url.hostname or url.username is not None or url.password is not None:
            raise ValueError("Use a direct HTTP(S) audio URL without embedded credentials")
    elif action in ("volume_up", "volume_down", "play", "pause", "stop", "next", "previous", "refresh",
                    "cast_status", "cast_play", "cast_pause", "cast_previous", "cast_next"):
        if value is not None:
            raise ValueError("This action takes no value")
    else:
        raise ValueError("Unknown action")
    return value


class HttpServer:
    def __init__(self, manager, host="127.0.0.1", port=8080, network="127.0.0.0/8"):
        self.manager, self.host, self.port = manager, str(ipaddress.IPv4Address(host)), port
        self.network = ipaddress.IPv4Network(network, strict=True)
        if self.host == "0.0.0.0":
            raise ValueError("Bind to a specific interface")
        self._server = None
        self._conns = set()
        self._events_count = 0
        self.favorites_path = Path("/data/favorites.ini")
        self._favorites_lock = asyncio.Lock()
        self.cast_pin = os.getenv("MUSICFLOW_CAST_SHA256", "").strip().lower()
        if self.cast_pin and not re.fullmatch("[0-9a-f]{64}", self.cast_pin):
            raise ValueError("Invalid MUSICFLOW_CAST_SHA256")
        self.device_pin = os.getenv("MUSICFLOW_CAST_DEVICE_SHA256", "").strip().lower()
        if self.device_pin and not re.fullmatch("[0-9a-f]{64}", self.device_pin):
            raise ValueError("Invalid MUSICFLOW_CAST_DEVICE_SHA256")
        if self.device_pin and self.cast_pin:
            raise ValueError("Configure only one Cast identity method")
        self._cast_lock = asyncio.Lock()
        self.ma_origin = os.getenv("MUSICFLOW_MA_ORIGIN", "").strip().removesuffix("/")
        if self.ma_origin and not valid_origin(self.ma_origin):
            raise ValueError("MUSICFLOW_MA_ORIGIN must be http://private-IPv4:port")
        self.artwork = artwork.Artwork() if os.getenv("MUSICFLOW_ARTWORK") == "true" else None
        self._search_lock = asyncio.Lock()
        self._next_search = 0
        self._watch = None
        # Absent means automatic. Preserve explicit restrictions on older deployments.
        configured = os.getenv("MUSICFLOW_RELAY_HOSTS")
        self.relay_hosts = None if configured is None else {
            h.strip().lower() for h in configured.split(",") if h.strip()
        }
        self.relay = None
        self.playing = None

    async def start(self):
        self._server = await asyncio.start_server(self._handle, self.host, self.port, limit=16384)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def stop(self):
        if self._watch:
            self._watch.cancel()
            await asyncio.gather(self._watch, return_exceptions=True)
        if self.relay:
            self.relay.close()
            await asyncio.gather(self.relay.task, return_exceptions=True)
        if self._server:
            self._server.close()
            tasks = list(self._conns)
            for task in tasks:
                task.cancel()
            await self._server.wait_closed()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _handle(self, reader, writer):
        task = asyncio.current_task()
        self._conns.add(task)
        try:
            if len(self._conns) > 48:
                return await self._send(writer, 429, {"error": "Too many connections"})
            peer = ipaddress.ip_address(writer.get_extra_info("peername")[0])
            if peer not in self.network:
                return await self._send(writer, 403, {"error": "LAN only"})
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 8)
            lines = head.decode("latin-1").split("\r\n")
            method, target, version = lines[0].split(" ", 2)
            if version not in ("HTTP/1.0", "HTTP/1.1") or not target.startswith("/") or target.startswith("//"):
                raise ValueError("Invalid request")
            headers = {}
            for line in filter(None, lines[1:]):
                key, sep, value = line.partition(":")
                key = key.lower()
                if not sep or not key or key in headers or key.strip() != key:
                    raise ValueError("Invalid headers")
                headers[key] = value.strip()
            host = f"{self.host}:{self.port}"
            allowed_hosts = {host}
            if self.port == 80:
                allowed_hosts.add(self.host)
            if headers.get("host") not in allowed_hosts:
                return await self._send(writer, 403, {"error": "Unexpected Host"})
            origin = headers.get("origin")
            if origin is not None and origin not in {f"http://{h}" for h in allowed_hosts}:
                return await self._send(writer, 403, {"error": "Unexpected Origin"})
            if headers.get("sec-fetch-site") in ("cross-site", "same-site"):
                return await self._send(writer, 403, {"error": "Cross-origin request rejected"})
            if "transfer-encoding" in headers:
                raise ValueError("Unsupported transfer encoding")
            raw_length = headers.get("content-length", "0")
            if not raw_length.isascii() or not raw_length.isdecimal():
                raise ValueError("Invalid content length")
            length = int(raw_length)
            if not 0 <= length <= 8192:
                return await self._send(writer, 413, {"error": "Invalid body length"})
            if method == "POST" and headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
                return await self._send(writer, 415, {"error": "JSON required"})
            if method != "POST" and length:
                raise ValueError("Unexpected body")
            body = await asyncio.wait_for(reader.readexactly(length), 8) if length else b""
            path = unquote(urlsplit(target).path)
            if path.startswith("/relay/"):
                relay = self.relay
                if (method not in ("GET", "HEAD") or str(peer) != self.manager.target[0]
                        or not relay or relay.closed or target != relay.path):
                    return await self._send(writer, 404, {"error": "Not found"})
                if relay.clients >= 8:
                    return await self._send(writer, 429, {"error": "Too many audio requests"})
                return await relay.serve(writer, method, headers.get("range"))
            await self._route(method, path, body, writer)
        except (ValueError, asyncio.LimitOverrunError):
            await self._safe_error(writer, 400, "Invalid request")
        except asyncio.TimeoutError:
            await self._safe_error(writer, 408, "Request timed out")
        except (asyncio.IncompleteReadError, ConnectionError, OSError):
            pass
        except Exception:
            _LOG.exception("Request failed")
            await self._safe_error(writer, 502, "Internal error")
        finally:
            self._conns.discard(task)
            writer.close()

    async def _safe_error(self, writer, status, message):
        try:
            await self._send(writer, status, {"error": message})
        except (ConnectionError, OSError, asyncio.TimeoutError):
            pass

    async def _send(self, writer, status, payload=None, ctype="application/json; charset=utf-8"):
        data = json.dumps(payload, ensure_ascii=False).encode() if isinstance(payload, (dict, list)) else (payload or b"")
        writer.write((f"HTTP/1.1 {status} {REASONS[status]}\r\nContent-Type: {ctype}\r\n"
                      f"Content-Length: {len(data)}\r\nConnection: close\r\nCache-Control: no-store\r\n"
                      f"{SECURITY_HEADERS}\r\n").encode() + data)
        await asyncio.wait_for(writer.drain(), 5)

    async def _watch_start(self, spk, relay, url, client):
        # Only retry this exact session, before the first byte goes out.
        for attempt in range(2):
            await asyncio.sleep(15)
            if (relay is not self.relay or relay.closed or relay.sent or relay.clients
                    or not spk.state["online"] or spk.client is not client
                    or spk.state["function"] != 0
                    or spk.state["play"].get("state") != "buffering"
                    or (spk.play_uri and spk.play_uri != url)):
                return
            if attempt:
                relay.error, relay.error_code = NEVER_REQUESTED, "speaker"
                relay.close()
                return
            relay.start_retries += 1
            try:
                await asyncio.wait_for(spk.command("play_url", url), 4)
            except OSError:
                if relay is self.relay and not relay.closed:
                    relay.error = "The speaker went offline before requesting audio. Check its power and network."
                    relay.error_code = "speaker"
                    relay.close()
                return

    async def _started(self, playing, url):
        """Name the session after its shared favorite, whichever client started it."""
        playing.favorite = await asyncio.to_thread(favorites.name_for, self.favorites_path, url)

    async def _command(self, spk, action, value, name=None):
        # HACS 1.1 uses play_url. Keep station redirects and direct playback
        # entirely separate from this opt-in private upstream.
        ma = None
        if action == "play_url" and self.ma_origin and urlsplit(value).netloc == urlsplit(self.ma_origin).netloc:
            if not allowed_stream(self.ma_origin, value):
                raise StreamError("Unsupported Music Assistant stream path or format", "destination")
            ma = self.ma_origin
            action = "play_relay"
        if action == "play_relay":
            if not ma:
                destination(value, self.relay_hosts)
            if not spk.state["online"]:
                raise ConnectionError
        replace = action in ("play_relay", "play_url", "stop", "function", "next", "previous")
        if replace or action == "pause":
            spk.station = None
        if (replace or action == "pause") and self._watch:
            self._watch.cancel()
            self._watch = None
        if self.relay and action in ("play", "pause"):
            self.relay.paused = action == "pause"
        if replace:
            if self.relay:
                self.relay.close()
                self.relay = None
            self.playing = None
        if action == "play_url":
            playing = self.playing = Playing(spk, uri=value, label=name)
            try:
                await spk.command(action, value)
            except BaseException:
                if self.playing is playing:
                    self.playing = None
                raise
            return await self._started(playing, value)
        if action != "play_relay":
            return await spk.command(action, value)
        relay = self.relay = Relay(value, self.relay_hosts, ma)
        host = urlsplit(value).hostname
        # A public DNS name is a last resort for the card. Addresses and Music Assistant are never named.
        playing = self.playing = Playing(spk, relay, label=name,
                                         host=None if ma or not DOMAIN.fullmatch(host) else host.removeprefix("www."))
        try:
            await self._started(playing, value)
            await asyncio.wait_for(relay.ready.wait(), 16)
            if relay.closed or relay is not self.relay:
                raise StreamError(relay.error or "Playback was stopped or replaced", relay.error_code or "stopped")
            url = playing.uri = f"http://{self.host}:{self.port}{relay.path}"
            client = spk.client
            await spk.command("play_url", url)
            if relay is self.relay and not relay.closed:
                if not ma:
                    spk.station = (relay, url)
                self._watch = asyncio.create_task(self._watch_start(spk, relay, url, client))
        except asyncio.TimeoutError:
            if relay.ready.is_set():
                relay.fail("The speaker did not accept the playback command. Check its power and network.", "speaker")
            else:
                relay.fail("The station sent too little audio to start. Try again or choose another stream.", "timeout")
            relay.close()
            raise StreamError(relay.error, relay.error_code) from None
        except BaseException:
            relay.close()
            raise

    async def _favorites(self, method, path, body, writer):
        routes = {"/api/favorites": ("GET", "list", set()),
                  "/api/favorites/add": ("POST", "add", {"name", "url"}),
                  "/api/favorites/edit": ("POST", "edit", {"id", "revision", "name", "url"}),
                  "/api/favorites/delete": ("POST", "delete", {"id", "revision"})}
        if path not in routes:
            return await self._send(writer, 404, {"error": "Not found"})
        expected, action, keys = routes[path]
        if method != expected:
            return await self._send(writer, 405, {"error": "Wrong method"})
        try:
            fields = json.loads(body.decode("utf-8")) if body else {}
            if not isinstance(fields, dict) or set(fields) != keys:
                raise ValueError("Invalid favorite fields")
            for key in ("id", "revision"):
                if key in fields and (type(fields[key]) is not int or not 1 <= fields[key] < 2**53):
                    raise ValueError("Invalid favorite identifier")
            if "url" in keys:
                favorites.validate(fields["name"], fields["url"])
            async with self._favorites_lock:
                result = await asyncio.to_thread(favorites.update, self.favorites_path, action, fields)
        except (json.JSONDecodeError, UnicodeError, RecursionError):
            return await self._send(writer, 400, {"error": "Invalid JSON"})
        except ValueError as exc:
            return await self._send(writer, 400, {"error": str(exc)})
        except favorites.Conflict as exc:
            return await self._send(writer, 409, {"error": str(exc)})
        except OSError:
            return await self._send(writer, 503, {"error": "Favorites unavailable. Check favorites.ini, and data folder permissions."})
        return await self._send(writer, 200, result)

    async def _route(self, method, path, body, writer):
        m = self.manager
        if path == "/api/artwork":
            if method != "POST":
                return await self._send(writer, 405, {"error": "Use POST"})
            if self.artwork is None:
                return await self._send(writer, 404, {"error": "Artwork disabled"})
            try:
                key = artwork.parameters(body, direct=True)
                if key[0] in ("TRACK", "ALBUM"):
                    image = await self.artwork.picture(body, key, m.speakers)
                    return await self._send(writer, 200, {"image": image})
                key = artwork.parameters(body)
            except (ValueError, RecursionError):
                return await self._send(writer, 400, {"error": "Invalid artwork labels"})
            if key[0] == "STATION":
                try:
                    items = await asyncio.to_thread(favorites.update, self.favorites_path, "list", {})
                    hosts = {urlsplit(item["url"]).hostname for item in items if item["name"] == key[1]}
                    if len(hosts) == 1:
                        key += (hosts.pop(),)
                except (OSError, ValueError):
                    pass
            return await self._send(writer, 200, {"image": await self.artwork.resolve(key)})
        if path in ("/api/radio/search", "/api/radio/github"):
            if method != "POST":
                return await self._send(writer, 405, {"error": "Use POST"})
            try:
                query = directory.parameters(body, github=path.endswith("/github"))
            except (ValueError, RecursionError):
                return await self._send(writer, 400, {"error": "Check station name and country code. GitHub requires a two-letter country."})
            now = asyncio.get_running_loop().time()
            if self._search_lock.locked() or now < self._next_search:
                return await self._send(writer, 429, {"error": "Wait a moment before searching again"})
            async with self._search_lock:
                self._next_search = now + 2
                try:
                    results = await directory.search(query, self.relay_hosts)
                except StreamError as exc:
                    return await self._send(writer, 502, {"error": str(exc)})
            return await self._send(writer, 200, results)
        if path == "/api/favorites" or path.startswith("/api/favorites/"):
            return await self._favorites(method, path, body, writer)
        if path == "/api/events" and method == "GET":
            if self._events_count >= 12:
                return await self._send(writer, 429, {"error": "Too many event streams"})
            return await self._events(writer)
        if path == "/api/info" and method == "GET":
            now = self.playing.info() if self.playing else None
            return await self._send(writer, 200, {"name": "Reflow Local", "version": __version__,
                "artwork": self.artwork is not None, "music_assistant_relay": bool(self.ma_origin),
                "airplay": False, "relay_enabled": self.relay_hosts is None or bool(self.relay_hosts),
                "relay": self.relay.info() if self.relay else {"active": False, "state": "stopped"},
                "now_playing": self.artwork.corrected(now) if self.artwork else now})
        if path == "/api/speakers" and method == "GET":
            return await self._send(writer, 200, [s.state for s in m.speakers.values()])
        if path == "/api/meta" and method == "GET":
            return await self._send(writer, 200, {"functions": FUNCTION_LABELS, "eq_presets": p.EQ_PRESETS,
                "spotify_cast": bool(self.cast_pin or self.device_pin),
                "eq_max": {"bass": p.EQ_BASS_MAX, "treble": p.EQ_TREBLE_MAX, "balance": p.EQ_BALANCE_MAX}})
        if path == "/api/scan" and method == "POST":
            if getattr(m, "_scan_lock", None) is not None and m._scan_lock.locked():
                return await self._send(writer, 429, {"error": "Discovery already active"})
            await m.scan()
            return await self._send(writer, 200, [s.state for s in m.speakers.values()])
        if path.startswith("/api/speakers/"):
            parts = path.split("/")
            if len(parts) != 5 or method != "POST":
                return await self._send(writer, 405, {"error": "Use POST /api/speakers/<id>/<action>"})
            spk = m.speakers.get(parts[3])
            if not spk:
                return await self._send(writer, 404, {"error": "Unknown speaker"})
            try:
                payload = json.loads(body or b"{}")
                extra = {"name"} if parts[4] in ("play_url", "play_relay") else set()
                if not isinstance(payload, dict) or set(payload) - {"value"} - extra:
                    raise ValueError("Expected JSON object with value")
                value = validate_command(parts[4], payload.get("value"))
                if parts[4].startswith("cast_"):
                    state = spk.state
                    if (not (self.cast_pin or self.device_pin) or not state.get("online") or spk.host != m.target[0]
                            or state.get("function") != 14 or state.get("play", {}).get("app") != "Spotify"):
                        return await self._send(writer, 409, {"error": "Spotify Cast is unavailable"})
                    if self._cast_lock.locked():
                        return await self._send(writer, 429, {"error": "Cast request in progress"})
                    async with self._cast_lock:
                        result = await cast.control(m.target[0], self.cast_pin, parts[4][5:], self.device_pin)
                    return await self._send(writer, 200, result)
                name = payload.get("name")
                if name is not None:
                    favorites.validate_name(name)
                await asyncio.wait_for(self._command(spk, parts[4], value, name), 20)
            except cast.CastError as e:
                return await self._send(writer, 502, {"error": str(e)})
            except StreamError as e:
                return await self._send(writer, 502, {"error": str(e), "code": e.code})
            except (ValueError, TypeError, AttributeError) as e:
                return await self._send(writer, 400, {"error": str(e)})
            except (ConnectionError, OSError, asyncio.TimeoutError):
                return await self._send(writer, 503, {"error": "Speaker unreachable or offline"})
            return await self._send(writer, 200, spk.state)
        if path.startswith("/api/"):
            return await self._send(writer, 404, {"error": "Not found"})
        if method != "GET":
            return await self._send(writer, 405, {"error": "Method not allowed"})
        return await self._static(path, writer)

    async def _static(self, path, writer):
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        f = (WEB_ROOT / rel).resolve()
        if WEB_ROOT.resolve() not in f.parents or not f.is_file():
            return await self._send(writer, 404, b"not found", "text/plain")
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if f.suffix == ".webmanifest":
            ctype = "application/manifest+json"
        if ctype.startswith("text/") or ctype.endswith(("javascript", "json")):
            ctype += "; charset=utf-8"
        await self._send(writer, 200, f.read_bytes(), ctype)

    async def _events(self, writer):
        self._events_count += 1
        q = self.manager.subscribe()
        try:
            writer.write(("HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n"
                          "Cache-Control: no-store\r\nConnection: keep-alive\r\n" + SECURITY_HEADERS
                          + "\r\nretry: 3000\n\n").encode())
            for s in list(self.manager.speakers.values()):
                q.put_nowait({"type": "state", "id": s.id, "state": s.state})
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), 15)
                    writer.write(b"data: " + json.dumps(ev, ensure_ascii=False).encode() + b"\n\n")
                except asyncio.TimeoutError:
                    writer.write(b": ping\n\n")
                await asyncio.wait_for(writer.drain(), 5)
        except (ConnectionError, OSError, asyncio.TimeoutError):
            pass
        finally:
            self.manager.unsubscribe(q)
            self._events_count -= 1
