"""Async TCP client for one Music Flow speaker (port 9741)."""

import asyncio
import logging
import uuid
from datetime import datetime

from . import protocol as p

_LOG = logging.getLogger(__name__)

# The app waits for a reply carrying the same "msg" as the request
# (com.lge.media.musicflow.route.a#b). Overrides go here once confirmed on hardware.
REPLY_OF: dict[str, str] = {}


class MusicFlowClient:
    """Keeps one TCP connection open, decodes every frame, dispatches them to
    listeners and to pending `query()` calls. Sends SPK_ALIVE every 5 s like
    the official app."""

    def __init__(self, host: str, port: int = p.TCP_PORT, encrypt: bool | None = True,
                 keepalive: float = 5.0):
        self.host, self.port = host, port
        self.encrypt = encrypt  # None = auto: answer in whatever mode the speaker uses
        self.keepalive = keepalive
        self._reader = self._writer = None
        self._task = self._ka_task = None
        self._decoder = p.FrameDecoder()
        self._waiters: dict[str, list[asyncio.Future]] = {}
        self._listeners = []
        self.connected = False
        self.client_id = "and" + uuid.uuid4().hex[:16]

    # ------------------------------------------------------------ plumbing
    async def connect(self, timeout: float = 5.0):
        self._reader, self._writer = await asyncio.wait_for(
            asyncio.open_connection(self.host, self.port), timeout)
        self.connected = True
        self._task = asyncio.create_task(self._read_loop())
        if self.keepalive:
            self._ka_task = asyncio.create_task(self._keepalive_loop())
        return self

    async def close(self):
        self.connected = False
        for t in (self._ka_task, self._task):
            if t:
                t.cancel()
        if self._writer:
            self._writer.close()
            try:
                await self._writer.wait_closed()
            except OSError:
                pass

    async def __aenter__(self):
        return await self.connect()

    async def __aexit__(self, *exc):
        await self.close()

    def add_listener(self, cb):
        """cb(message_dict) is called for every message received (incl. notifications)."""
        self._listeners.append(cb)
        return lambda: self._listeners.remove(cb)

    async def _read_loop(self):
        try:
            while True:
                data = await self._reader.read(65536)
                if not data:
                    break
                if self.encrypt is None and data[0] in (0x00, 0x10):
                    self.encrypt = data[0] == 0x10
                for msg in self._decoder.feed(data):
                    _LOG.debug("<< %s", msg)
                    name = msg.get("msg", "")
                    for fut in self._waiters.pop(name, []):
                        if not fut.done():
                            fut.set_result(msg)
                    for cb in list(self._listeners):
                        try:
                            cb(msg)
                        except Exception:  # noqa: BLE001
                            _LOG.exception("listener failed")
        except (asyncio.CancelledError, ConnectionError, OSError, ValueError):
            pass
        finally:
            self.connected = False
            for futs in self._waiters.values():
                for f in futs:
                    if not f.done():
                        f.set_exception(ConnectionError("connection closed"))
            self._waiters.clear()

    async def _keepalive_loop(self):
        try:
            while self.connected:
                await asyncio.sleep(self.keepalive)
                await self.send("SPK_ALIVE")
        except (asyncio.CancelledError, ConnectionError, OSError):
            pass

    async def send(self, msg: str, data: dict | None = None):
        m = p.request(msg, data)
        _LOG.debug(">> %s", m)
        self._writer.write(p.encode_message(m, encrypt=self.encrypt is not False))
        await self._writer.drain()

    async def query(self, msg: str, data: dict | None = None, reply: str | None = None,
                    timeout: float = 4.0) -> dict:
        """Send and wait for the reply message (by name)."""
        reply = reply or REPLY_OF.get(msg, msg)
        fut = asyncio.get_running_loop().create_future()
        self._waiters.setdefault(reply, []).append(fut)
        try:
            await self.send(msg, data)
            return await asyncio.wait_for(fut, timeout)
        finally:
            pending = self._waiters.get(reply)
            if pending and fut in pending:
                pending.remove(fut)
                if not pending:
                    self._waiters.pop(reply, None)

    # ------------------------------------------------------------ info
    async def product_info(self) -> dict:
        now = datetime.now()
        return await self.query("PRODUCT_INFO", {
            "hour": now.hour, "min": now.minute, "day": now.weekday(),  # Mon=0, as in the app
            "option": 0, "id": self.client_id})

    async def play_info(self):
        return await self.query("PLAY_INFO_REQ")

    async def function_info(self):
        return await self.query("FUNC_INFO_REQ")

    async def eq_info(self):
        return await self.query("EQ_INFO_REQ")

    async def setting_info(self):
        return await self.query("SETTING_INFO_REQ")

    async def system_version(self):
        return await self.query("SYSTEM_VER_REQ")

    async def network_info(self):
        return await self.query("NETWORK_INFO_REQ")

    async def sleep_info(self):
        return await self.query("SLEEP_INFO_REQ")

    async def alarm_list(self):
        return await self.query("ALARM_LIST_REQ")

    async def bluetooth_info(self):
        return await self.query("BLUETOOTH_INFO_REQ")

    # ------------------------------------------------------------ control
    async def set_volume(self, ui_volume: int, fadetime: int = 0, raw: bool = False):
        """0-100 as on the app slider (raw=True sends the device value as is)."""
        vol = int(ui_volume) if raw else p.ui_to_device_volume(ui_volume)
        await self.send("VOLUME_SETTING", {"vol": vol, "fadetime": fadetime})

    async def volume_up(self):
        await self.send("VOLUME_UP")

    async def volume_down(self):
        await self.send("VOLUME_DOWN")

    async def set_mute(self, mute: bool):
        await self.send("MUTE_SET", {"mute": bool(mute)})

    async def play_cmd(self, ctrl: p.PlayCtrl, repeat: p.Repeat = p.Repeat.NONE, shuffle: bool = False):
        await self.send("PLAY_CMD", {"playctrl": int(ctrl), "repeat": int(repeat), "shuffle": shuffle})

    async def play(self):
        await self.play_cmd(p.PlayCtrl.PLAY)

    async def pause(self):
        await self.play_cmd(p.PlayCtrl.PAUSE)

    async def stop(self):
        await self.play_cmd(p.PlayCtrl.STOP)

    async def next(self):
        await self.play_cmd(p.PlayCtrl.NEXT)

    async def previous(self):
        await self.play_cmd(p.PlayCtrl.PREV)

    async def set_function(self, function: int):
        """Switch input (see protocol.Function)."""
        await self.send("FUNCTION_SET", {"type": int(function)})

    async def set_eq(self, eq_type: p.EqType, value: int, confirm: bool = True):
        await self.send("EQ_SETTING", {"type": int(eq_type), "value": int(value)})
        if confirm and eq_type != p.EqType.CONFIRM:
            await self.send("EQ_SETTING", {"type": int(p.EqType.CONFIRM), "value": 1})

    async def set_led(self, on: bool):
        await self.send("LED_SET", {"stat": bool(on)})

    async def set_sleep(self, minutes: int):
        await self.send("SLEEP_SET", {"time": int(minutes)})

    async def set_name(self, name: str, icon: int = 0):
        await self.send("SPK_INFO_MODIFY", {"name": name, "icon": int(icon)})

    async def test_tone(self, on: bool = True):
        await self.send("TEST_TONE", {"stat": bool(on)})

    async def play_url(self, url: str, title: str = "", artist: str = "", album: str = "",
                       albumart: str = "", duration_s: int = 0, start_s: int = 0):
        """Make the speaker stream a URL itself (LOCAL_PLAY_URL, what the app
        uses for phone-hosted music). The URL must be reachable by the speaker."""
        item = {"title": title, "artist": artist, "uri": url, "albumart": albumart, "objID": "",
                "source": 0, "duration": int(duration_s), "albumtitle": album, "cptype": 0,
                "contentsType": "", "logon": "", "password": "", "cobrandId": "", "trackId": "",
                "clientType": "", "actionId": ""}
        await self.send("LOCAL_PLAY_URL", {"item": item, "add": False, "position": 0,
                                           "sync": False, "time": int(start_s)})
