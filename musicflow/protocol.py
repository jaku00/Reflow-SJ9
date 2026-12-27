"""Wire format of the LG Music Flow local protocol (reverse-engineered from
Music Flow Player 1.9.94). See docs/PROTOCOL.md for the full write-up."""

import json
import struct
from dataclasses import dataclass, field
from enum import IntEnum

from . import crypto

TCP_PORT = 9741
DISCOVERY_PORT = 9742
DISCOVERY_PROBE = b"____W"

FLAG_PLAIN = 0x00
FLAG_ENCRYPTED = 0x10
HEADER = struct.Struct(">BI")  # flag, payload length (big-endian)


class Function(IntEnum):
    """Input / source ("function" in the protocol)."""
    DLNA = 0  # Wi-Fi / network playback
    BLUETOOTH = 1
    PORTABLE = 2
    AUX = 3
    OPTICAL1 = 4
    CP = 5  # online services
    HDMI1 = 6
    ARC = 7
    SPOTIFY = 8
    OPTICAL2 = 9
    HDMI2 = 10
    HDMI3 = 11
    LGTV = 12
    MIC = 13
    GOOGLE_CAST = 14
    OPTICAL_HDMIARC = 15
    LG_OPTICAL = 16
    USB = 17
    BLURAY = 100
    HOME_THEATER = 101
    SOUND_PLATE = 102
    SOUND_BAR = 103
    ALARM = 200


class PlayCtrl(IntEnum):
    PLAY = 0
    PAUSE = 1
    STOP = 2
    PREV = 3
    PREV_SCAN = 4
    NEXT = 5
    NEXT_SCAN = 6
    REPEAT = 7
    SHUFFLE = 8


class Repeat(IntEnum):
    NONE = 0
    ONE = 1
    ALL = 2


class EqType(IntEnum):
    PRESET = 0  # value = preset id (see eq_list)
    BASS = 1
    TREBLE = 2
    BALANCE = 3
    CONFIRM = 4  # value 1 = keep changes, 0 = revert


class PlayState(IntEnum):
    PLAYING = 0
    PAUSED = 1
    STOPPED = 2
    FULL_STOP = 3
    BUFFERING = 4
    ERROR = 5


# SJ9 selects Dolby Atmos automatically from the input signal (manual p. 44).
ATMOS_EQ = 15
EQ_PRESETS = {0: "Standard", 1: "Bass", 2: "Flat", 3: "Boost", 4: "Treble/Bass", 5: "User EQ", 6: "Music",
              7: "Cinema", 8: "Night", 9: "News", 10: "Voice", 11: "AI Sound", 12: "ASC", 13: "Movie",
              14: "Bass Blast", 15: "Dolby Atmos"}  # playback/a/a.java#b()
EQ_BASS_MAX = EQ_TREBLE_MAX = 12  # dialog_external_equalizer.xml, centre = 6
EQ_BALANCE_MAX = 40  # centre = 20

MODEL_TYPES = {0: "Bridge", 1: "Basic", 2: "Sound bar", 3: "Mono", 4: "Connector", 5: "Portable"}
NETWORK_TYPES = {0: "Wired", 1: "Wireless", 2: "Mesh"}
ROLES = {0: "INDIVIDUAL", 1: "MASTER", 2: "SLAVE", 3: "SURROUND_MASTER", 4: "SURROUND_SLAVE"}

# The app maps its 0-100 slider through a perceptual curve before sending
# (com.lge.media.musicflow.l.b). UI_TO_DEVICE[ui] -> device vol, and back.
UI_TO_DEVICE = [0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 10, 10, 11, 11, 12, 12, 13, 13, 14, 15,
                15, 16, 16, 17, 18, 18, 19, 19, 20, 21, 21, 22, 23, 23, 24, 25, 25, 26, 27, 27, 28, 29, 29, 30,
                31, 31, 32, 33, 34, 34, 35, 36, 37, 38, 38, 39, 40, 41, 42, 43, 44, 44, 45, 46, 47, 48, 49, 50,
                51, 52, 53, 54, 56, 57, 58, 59, 60, 62, 63, 65, 66, 68, 69, 71, 73, 75, 77, 79, 82, 85, 88, 94,
                100]
DEVICE_TO_UI = [0, 2, 4, 5, 7, 9, 11, 13, 15, 17, 19, 21, 22, 24, 26, 28, 29, 31, 33, 34, 36, 38, 39, 41, 42, 44,
                45, 47, 48, 50, 51, 52, 54, 55, 56, 58, 59, 60, 62, 63, 64, 65, 66, 67, 69, 70, 71, 72, 73, 74, 75,
                76, 77, 78, 79, 79, 80, 81, 82, 83, 84, 84, 85, 86, 87, 87, 88, 89, 89, 90, 91, 91, 92, 92, 93, 93,
                94, 94, 95, 95, 95, 96, 96, 97, 97, 97, 97, 98, 98, 98, 98, 99, 99, 99, 99, 99, 99, 99, 99, 99,
                100]


def _clamp(v):
    return max(0, min(100, int(v)))


def ui_to_device_volume(v: int) -> int:
    return UI_TO_DEVICE[_clamp(v)]


def device_to_ui_volume(v: int) -> int:
    return DEVICE_TO_UI[_clamp(v)]


# ---------------------------------------------------------------- framing

def encode_message(msg: dict, encrypt: bool = True) -> bytes:
    """JSON object -> wire frame. Field order/spacing doesn't matter (Gson on
    the app side; the speaker parses JSON)."""
    payload = json.dumps(msg, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if encrypt:
        payload = crypto.encrypt(payload)
    return HEADER.pack(FLAG_ENCRYPTED if encrypt else FLAG_PLAIN, len(payload)) + payload


class FrameDecoder:
    """Incremental decoder for the TCP stream (handles partial frames).

    Mirrors com.lge.media.musicflow.route.a#a(InetSocketAddress, k, i):
    flag 0x10/0x11 => AES payload, 0x00 => plain JSON, 0x01 => skipped."""

    def __init__(self):
        self._buf = bytearray()

    def feed(self, data: bytes):
        self._buf += data
        out = []
        while len(self._buf) >= HEADER.size:
            flag, length = HEADER.unpack_from(self._buf)
            if length > 1024 * 1024:
                self._buf.clear()
                raise ValueError("Oversized speaker frame")
            if len(self._buf) < HEADER.size + length:
                break
            payload = bytes(self._buf[HEADER.size:HEADER.size + length])
            del self._buf[:HEADER.size + length]
            encrypted = (flag & 0xF0) == 0x10
            kind = flag & 0x0F if encrypted else flag
            if kind == 1:  # keep-alive / ignored by the app
                continue
            if not payload:
                continue
            try:
                text = (crypto.decrypt(payload) if encrypted else payload).decode("utf-8")
                message = json.loads(text)
                if isinstance(message, dict):
                    out.append(message)
            except (ValueError, UnicodeDecodeError):
                out.append({"msg": "_UNDECODABLE", "raw": payload.hex(), "encrypted": encrypted})
        return out


def request(msg: str, data: dict | None = None) -> dict:
    m = {"msg": msg}
    if data is not None:
        m["data"] = data
    return m


# ---------------------------------------------------------------- discovery

def _bitmask(b: bytes):
    """4-byte bitmask -> list of ids (same bit order as the app)."""
    return [i * 8 + j for i in range(len(b)) for j in range(7, -1, -1) if b[i] & (1 << j)]


def _str(b: bytes) -> str:
    return b.replace(b"\0", b"").decode("utf-8", "replace").strip()


@dataclass
class DiscoveredSpeaker:
    ip: str
    uuid: str = ""
    name: str = ""
    model: str = ""
    model_type: int = 1
    network: int = 0
    role: int = 0
    volume: int = 0  # device scale
    muted: bool = False
    function: int = 0
    channel: int = 0
    icon: int = 0
    led: bool = False
    update_available: bool = False
    group_id: int = 0
    group_color: int = 0
    protocol_version: int = 0
    encryption_version: int = 0
    mesh_network: int = 0
    mesh_channel: int = 0
    function_list: list = field(default_factory=list)
    eq_list: list = field(default_factory=list)
    bt_mac: str = ""
    wired_mac: str = ""
    wireless_mac: str = ""
    pet_name: str = ""
    bt_name: str = ""
    homechat_id: str = ""
    be_version: str = ""
    micom_version: str = ""
    meq_version: str = ""
    region: str = ""
    extra1: str = ""
    extra2: str = ""
    is_soundbar_format: bool = False
    port: int = TCP_PORT

    @property
    def encrypted(self) -> bool:
        return (self.encryption_version & 0xF0) == 0x10

    @property
    def uid(self) -> str:
        return (self.wired_mac or self.wireless_mac or self.bt_mac or self.ip).upper()


def parse_discovery_reply(ip: str, d: bytes) -> DiscoveredSpeaker:
    """Parse the binary UDP reply (com.lge.media.musicflow.route.a.b#a).
    Big-endian, fixed offsets; 366 bytes for speakers, longer for sound bars."""
    if len(d) < 120:
        raise ValueError(f"discovery reply too short ({len(d)} bytes)")
    s = DiscoveredSpeaker(ip=ip)
    s.is_soundbar_format = len(d) > 366
    s.protocol_version = struct.unpack_from(">h", d, 8)[0]
    # 10: length of the UUID string at 11 (65-byte field, ignored by the app)
    s.uuid = _str(d[11:11 + min(d[10], 65)])
    s.model_type = d[77]
    s.network = d[78]
    s.role = d[79]
    s.group_id = struct.unpack_from(">h", d, 80)[0]
    s.group_color = d[82]
    s.update_available = d[84] == 1
    s.volume = d[85]
    s.muted = d[86] == 1
    s.icon = d[87]
    s.channel = d[88]
    s.function = d[89]
    s.led = d[91] == 1
    s.function_list = _bitmask(d[92:96])
    s.eq_list = _bitmask(d[96:100])
    s.encryption_version = d[100]
    s.mesh_network = (d[102] << 8) | d[103]
    s.mesh_channel = d[104]
    fields = [("model", 10), ("name", 31), ("bt_mac", 18), ("wired_mac", 18), ("wireless_mac", 18),
              ("pet_name", 20), ("bt_name", 30), ("homechat_id", 30), ("be_version", 30),
              ("micom_version", 10), ("meq_version", 10), ("region", 3), ("extra1", 9), ("extra2", 9)]
    pos = 120
    for name, size in fields:
        if pos + size > len(d):
            break
        setattr(s, name, _str(d[pos:pos + size]))
        pos += size
    if not s.name:
        s.name = "Music Flow"
    return s
