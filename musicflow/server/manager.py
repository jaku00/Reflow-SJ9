"""Keeps a live connection and a state cache for every speaker found, and
turns speaker notifications into events for the web clients."""

import asyncio
import logging
import time

from .. import protocol as p
from ..client import MusicFlowClient
from ..discovery import discover

_LOG = logging.getLogger(__name__)
_BAD_REPLY = (KeyError, TypeError, ValueError, AttributeError)


def _data(message, key="data"):
    """Reject an empty reply so it can't overwrite the known state with defaults."""
    data = message.get(key)
    if not isinstance(data, dict):
        raise TypeError(f"speaker reply without {key}")
    return data


def _target(spec: str):
    host, _, port = spec.partition(":")
    return host, int(port or p.TCP_PORT)


class Speaker:
    """One speaker: connection + last known state (UI-friendly)."""

    def __init__(self, manager, host, port, info: p.DiscoveredSpeaker | None):
        self.manager, self.host, self.port = manager, host, port
        self.id = (info.uuid or info.uid) if info else f"{host}:{port}"
        self.encrypted = info.encrypted if info else True
        self.client: MusicFlowClient | None = None
        self.last_seen = time.time()
        self.state = {
            "id": self.id, "host": host, "online": False,
            "name": info.name if info else host, "model": info.model if info else "",
            "firmware": info.be_version if info else "",
            "volume": p.device_to_ui_volume(info.volume) if info else 0, "muted": info.muted if info else False,
            "function": info.function if info else 0,
            "functions": sorted(info.function_list) if info else [],
            "eq_presets": sorted(code for code in info.eq_list if code != p.ATMOS_EQ) if info else [],
            "eq": {}, "led": info.led if info else True, "play": {}, "sleep": 0,
            "network": p.NETWORK_TYPES.get(info.network, "") if info else "",
        }
        self._station = None
        self._pending = None  # (station session, volume, deadline) of an interrupted relay
        self.play_uri = None
        self._task = None

    @property
    def station(self):
        return self._station

    @station.setter
    def station(self, session):
        self._station = session
        if session is None:
            self._pending = None
            if self.state.get("recovering"):
                self._set(recovering=False)

    # ------------------------------------------------------------ lifecycle
    def start(self):
        if not self._task:
            self._task = asyncio.create_task(self._run())

    async def stop(self):
        if self._task:
            self._task.cancel()
        if self.client:
            await self.client.close()

    async def _run(self):
        delay = 2
        while True:
            try:
                self.client = MusicFlowClient(self.host, self.port, encrypt=self.encrypted)
                await self.client.connect()
                self.client.add_listener(self._on_message)
                await self._refresh_all()
                self._set(online=True)
                await self._recover(fresh=True)
                delay = 2
                missed = 0
                n = 0
                while self.client.connected:
                    await asyncio.sleep(1)
                    n += 1
                    if n % 3 == 0:  # light polling: not everything is pushed
                        try:
                            await self._refresh_play()
                            answered = True
                        except asyncio.TimeoutError:
                            answered = False
                            missed += 1
                            if missed >= 2:
                                raise ConnectionError("Speaker stopped responding") from None
                        except _BAD_REPLY as e:
                            answered = True
                            _LOG.debug("%s: invalid play info: %r", self.host, e)
                        if answered:
                            missed = 0
                            self._set(online=True)  # POWER_OFF can leave the connection open
                    if n % 30 == 0:
                        await self._safe(self._refresh_info)
                    await self._recover()
            except asyncio.CancelledError:
                raise
            except (OSError, ConnectionError, asyncio.TimeoutError) as e:
                _LOG.info("%s: %s", self.host, e)
            except Exception:  # noqa: BLE001 - monitoring must survive anything the speaker sends
                _LOG.exception("%s: unexpected error, reconnecting", self.host)
            finally:
                if self.client:
                    await self.client.close()
            # An attempt still waiting for the old client keeps its original deadline.
            if self.state["online"] and not self._pending:
                if self.station:
                    relay, url = self.station
                    if (not relay.closed and relay.sent and self.state["function"] == 0
                            and self.play_uri in (None, "", url)
                            and self.state["play"].get("state") == "playing"):
                        self._pending = self.station, self.state["volume"], time.monotonic() + 40
            if self._pending and self._expired():
                self._pending = None
            self._set(online=False, recovering=bool(self._pending))
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30)

    # ------------------------------------------------------------ recovery
    def _expired(self):
        session, _, deadline = self._pending
        return self.station is not session or session[0].closed or time.monotonic() >= deadline

    def _recovery(self):
        """Decide on the pending replay from the known state: "replay", "wait" or "cancel"."""
        (relay, url), volume, _ = self._pending
        play = self.state["play"].get("state")
        if (self._expired() or self.state["volume"] != volume or self.state["muted"]
                or self.state["function"] != 0 or self.play_uri not in (None, "", url)
                or play not in ("stopped", "offline")):
            return "cancel"
        # The audio connection from before the outage can close later than the speaker
        # returns. "offline" here means no playback reply since the reconnect.
        return "wait" if relay.clients or play == "offline" else "replay"

    async def _recover(self, fresh=False):
        """Replay an interrupted station at most once, when its old client is gone."""
        if not self._pending:
            return
        if not fresh and self._recovery() == "replay":
            try:  # polling can lag behind the speaker, so confirm just before replaying
                await self._refresh_info()
                await self._refresh_play()
            except (asyncio.TimeoutError, *_BAD_REPLY):
                return
            if not self._pending:  # stopped or replaced meanwhile
                return
        verdict = self._recovery()
        if verdict == "wait":
            self._set(recovering=True)
            return
        url = self._pending[0][1]
        self._pending = None
        if verdict == "cancel":
            self._set(recovering=False)
            return
        self._set(play={"state": "reconnecting"}, recovering=False)
        await asyncio.wait_for(self.client.play_url(url), 4)

    async def _safe(self, fn):
        try:
            await fn()
        except (asyncio.TimeoutError, *_BAD_REPLY) as e:
            _LOG.debug("%s refresh failed: %r", self.host, e)

    # ------------------------------------------------------------ state
    def _set(self, **changes):
        if changes.get("online") is False:
            changes["play"] = {"state": "offline"}
            self.play_uri = None
        changed = {k: v for k, v in changes.items() if self.state.get(k) != v}
        if changed:
            self.state.update(changed)
            self.manager.emit({"type": "state", "id": self.id, "state": self.state})

    async def _refresh_all(self):
        await self._refresh_info()
        await self._safe(self._refresh_play)
        await self._safe(self._refresh_eq)

    async def _refresh_info(self):
        d = _data(await self.client.product_info())
        i = _data(d, "info")
        self._set(name=i.get("name") or self.state["name"], model=d.get("modelname", self.state["model"]),
                  firmware=i.get("bever", self.state["firmware"]),
                  volume=p.device_to_ui_volume(i.get("vol", 0)), muted=bool(i.get("mute")),
                  function=i.get("function", 0), functions=i.get("functionlist", self.state["functions"]),
                  eq_presets=[code for code in i.get("eqlist", self.state["eq_presets"]) if code != p.ATMOS_EQ], led=bool(i.get("ledset", True)),
                  network=p.NETWORK_TYPES.get(d.get("network"), self.state["network"]))

    async def _refresh_play(self):
        d = _data(await self.client.play_info())
        if "playing" not in d:
            raise ValueError("Missing playback state")
        self.play_uri = d.get("uri")
        self._set(play=_play(d))

    async def _refresh_eq(self):
        self._set(eq=_data(await self.client.eq_info()))

    def _on_message(self, m):
        self.last_seen = time.time()
        msg, d = m.get("msg"), m.get("data") or {}
        if msg == "VOLUME_CHANGE":
            dev = d.get("vol", 0)
            # the two lookup tables aren't exact inverses: keep the user's value if it maps to this device value
            if p.ui_to_device_volume(self.state["volume"]) != dev:
                self._set(volume=p.device_to_ui_volume(dev))
        elif msg == "MUTE_CHANGE":
            self._set(muted=bool(d.get("mute")))
        elif msg in ("FUNC_INFO", "FUNC_INFO_REQ"):
            self._set(function=d.get("type", self.state["function"]))
        elif msg in ("PLAY_INFO", "PLAY_INFO_REQ") and "playing" in d:
            self.play_uri = d.get("uri")  # private, never include the session URL in API state
            self._set(play=_play(d))
        elif msg in ("EQ_NOTI_CHG", "EQ_INFO_REQ") and d:
            self._set(eq=d)
        elif msg == "LED_SET" and "stat" in d:
            self._set(led=bool(d["stat"]))
        elif msg == "SPK_NAME_CHANGE" and d.get("name"):
            self._set(name=d["name"])
        elif msg == "PRODUCT_INFO_UPDATE":
            asyncio.create_task(self._safe(self._refresh_info))
        elif msg == "POWER_OFF":
            self.station = None
            self._set(online=False, recovering=False)

    # ------------------------------------------------------------ commands
    async def command(self, action: str, value=None):
        c = self.client
        if not c or not c.connected:
            raise ConnectionError("speaker offline")
        if action == "volume":
            await c.set_volume(int(value))
            self._set(volume=int(value))  # optimistic; VOLUME_CHANGE isn't sent if unchanged
        elif action in ("volume_up", "volume_down", "play", "pause", "stop", "next", "previous"):
            await getattr(c, action)()
            if action in ("play", "pause", "stop", "next", "previous"):
                await asyncio.sleep(0.4)
                await self._safe(self._refresh_play)
        elif action == "mute":
            await c.set_mute(bool(value))
        elif action == "function":
            await c.set_function(int(value))
            self._set(function=int(value))
        elif action == "eq_preset":
            await c.set_eq(p.EqType.PRESET, int(value))
            await self._safe(self._refresh_eq)
        elif action in ("bass", "treble", "balance"):
            await c.set_eq(p.EqType[action.upper()], int(value))
            await self._safe(self._refresh_eq)
        elif action == "led":
            await c.set_led(bool(value))
        elif action == "sleep":
            await c.set_sleep(int(value))
            self._set(sleep=int(value))
        elif action == "rename":
            name = str(value).strip()[:30]
            await c.set_name(name)
            self._set(name=name)
        elif action == "play_url":
            await c.play_url(str(value))
        elif action == "refresh":
            await self._refresh_all()
        else:
            raise ValueError(f"unknown action {action!r}")


def _play(d):
    state = {0: "playing", 1: "paused", 2: "stopped", 3: "stopped", 4: "buffering", 5: "error"}
    return {"state": state.get(d.get("playing"), "unknown"), "title": d.get("title", ""),
            "artist": d.get("artist", ""), "album": d.get("albumtitle", ""), "art": d.get("albumart", ""),
            "duration": d.get("duration", 0), "app": d.get("c4aappname", "")}


class SpeakerManager:
    """Finds speakers (broadcast + configured subnets/hosts) every
    `rescan` seconds and keeps a Speaker per device."""

    def __init__(self, hosts=(), subnets=(), broadcast=True, rescan=60):
        self.hosts, self.subnets, self.broadcast, self.rescan = list(hosts), list(subnets), broadcast, rescan
        self.speakers: dict[str, Speaker] = {}
        self._by_addr: dict[tuple, Speaker] = {}
        self._subscribers: set[asyncio.Queue] = set()
        self._task = None

    def emit(self, event):
        for q in list(self._subscribers):
            if q.qsize() < 200:
                q.put_nowait(event)

    def subscribe(self) -> asyncio.Queue:
        q = asyncio.Queue()
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q):
        self._subscribers.discard(q)

    async def start(self):
        await self.scan()
        self._task = asyncio.create_task(self._loop())

    async def stop(self):
        if self._task:
            self._task.cancel()
        for s in self.speakers.values():
            await s.stop()

    async def _loop(self):
        while True:
            await asyncio.sleep(self.rescan)
            try:
                await self.scan()
            except OSError as e:
                _LOG.warning("scan failed: %s", e)

    async def scan(self):
        targets = {_target(h) for h in self.hosts}
        found = []
        if self.broadcast:
            found += await discover(timeout=2)
        unicast = self.subnets + [h for h, port in targets if port == p.TCP_PORT]
        if unicast:
            found += await discover(timeout=2, targets=unicast)
        seen = set()
        for info in found:
            self._add(info.ip, p.TCP_PORT, info)
            seen.add((info.ip, p.TCP_PORT))
        for addr in targets - seen:  # configured host without a discovery reply: try TCP anyway
            self._add(*addr, None)
        return list(self.speakers.values())

    def _add(self, host, port, info):
        if (host, port) in self._by_addr:
            return
        if info and info.uuid and info.uuid in self.speakers:  # same speaker, new IP (DHCP)
            old = self.speakers.pop(info.uuid)
            self._by_addr.pop((old.host, old.port), None)
            asyncio.create_task(old.stop())
        s = Speaker(self, host, port, info)
        _LOG.info("speaker %s at %s:%s", s.state["name"], host, port)
        self.speakers[s.id] = s
        self._by_addr[(host, port)] = s
        s.start()
        self.emit({"type": "state", "id": s.id, "state": s.state})
