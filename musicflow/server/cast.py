"""Short-lived, pinned Cast connection to an already running Spotify receiver."""
import asyncio
import hashlib
import json
import re
import secrets
import ssl
import struct

CONNECTION = "urn:x-cast:com.google.cast.tp.connection"
HEARTBEAT = "urn:x-cast:com.google.cast.tp.heartbeat"
RECEIVER = "urn:x-cast:com.google.cast.receiver"
MEDIA = "urn:x-cast:com.google.cast.media"


class CastError(Exception):
    pass


def _field(key, text):
    data = text.encode()
    size = len(data)
    prefix = bytearray([key])
    while size >= 128:
        prefix.append(128 | (size & 127))
        size >>= 7
    prefix.append(size)
    return bytes(prefix) + data


def _decode(frame):
    # CastMessage has single-byte field tags. Only accept text payloads.
    fields = {}
    pos = 0
    while pos < len(frame):
        tag = frame[pos]
        pos += 1
        value = 0
        for shift in range(0, 35, 7):
            part = frame[pos]
            pos += 1
            value |= (part & 127) << shift
            if part < 128:
                break
        else:
            raise ValueError
        if tag in (8, 40):
            if value:
                raise ValueError
        elif tag in (18, 26, 34, 50) and pos + value <= len(frame) and tag not in fields:
            fields[tag] = frame[pos:pos + value].decode()
            pos += value
        else:
            raise ValueError
    return fields[18], fields[26], fields[34], json.loads(fields[50])


class Channel:
    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.sender = "sender-" + secrets.token_hex(8)
        self.sequence = 0

    def send(self, destination, namespace, payload):
        frame = (b"\x08\x00" + _field(18, self.sender) + _field(26, destination)
                 + _field(34, namespace) + b"\x28\x00" + _field(50, json.dumps(payload)))
        self.writer.write(struct.pack(">I", len(frame)) + frame)

    async def request(self, destination, namespace, kind="GET_STATUS", **args):
        self.sequence += 1
        self.send(destination, namespace, dict(type=kind, requestId=self.sequence, **args))
        for _ in range(24):
            size, = struct.unpack(">I", await self.reader.readexactly(4))
            if not 0 < size <= 65536:
                raise ValueError
            source, target, ns, data = _decode(await self.reader.readexactly(size))
            if target not in (self.sender, "*"):
                continue
            if ns == HEARTBEAT and data.get("type") == "PING":
                self.send("receiver-0", HEARTBEAT, {"type": "PONG"})
            if source == destination and ns == namespace and data.get("requestId") == self.sequence:
                if data.get("type") not in ("MEDIA_STATUS", "RECEIVER_STATUS"):
                    raise CastError("Cast declined the request")
                return data["status"]
        raise CastError("No matching Cast response")

    async def session(self):
        self.send("receiver-0", CONNECTION, {"type": "CONNECT"})
        receiver = await self.request("receiver-0", RECEIVER)
        apps = receiver.get("applications", [])
        if (len(apps) != 1 or apps[0].get("displayName") != "Spotify"
                or apps[0].get("appId") != "CC32E753"):
            raise CastError("No active Spotify receiver")
        target = apps[0]["transportId"]
        if not re.fullmatch(r"[a-zA-Z0-9._:-]{1,128}", target):
            raise ValueError
        self.send(target, CONNECTION, {"type": "CONNECT"})
        status = await self.request(target, MEDIA)
        if len(status) != 1:
            raise CastError("No active Spotify media session")
        return target, status[0]


async def _open(host, ctx):
    return await asyncio.open_connection(host, 8009, ssl=ctx, ssl_shutdown_timeout=1)


async def connect(host, pin, device_pin=""):
    # Cast receivers use device certificates. Authenticate the exact DER pin
    # before sending any Cast messages, independent of the public CA store.
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    reader, writer = await _open(host, ctx)
    cert = writer.get_extra_info("ssl_object").getpeercert(binary_form=True)
    try:
        if cert and device_pin:
            from .device_auth import challenge
            await challenge(reader, writer, cert, device_pin)
        elif not cert or not secrets.compare_digest(hashlib.sha256(cert).hexdigest(), pin):
            raise CastError("Cast certificate mismatch")
    except BaseException:
        writer.close()
        raise
    return Channel(reader, writer)


COMMANDS = {"pause": ("PAUSE", 1), "play": ("PLAY", 1),
            "next": ("QUEUE_NEXT", 64), "previous": ("QUEUE_PREV", 128)}


def capabilities(status):
    flags = status.get("supportedMediaCommands", 0)
    state = status["playerState"]
    if type(flags) is not int or flags < 0 or state not in ("PLAYING", "PAUSED"):
        return []
    return [action for action, (_, bit) in COMMANDS.items()
            if flags & bit and action != ("play" if state == "PLAYING" else "pause")]


def _changed(action, before, after):
    if action in ("play", "pause"):
        return after["playerState"] == ("PLAYING" if action == "play" else "PAUSED")
    if after["playerState"] not in ("PLAYING", "PAUSED"):
        return False
    old = before.get("media", {}).get("contentId")
    new = after.get("media", {}).get("contentId")
    if old and new:
        return old != new
    for field in ("currentItemId", "mediaSessionId"):
        if field in before and field in after and before[field] != after[field]:
            return True
    return False


async def control(host, pin, action, device_pin=""):
    """Send at most one command. Acknowledgements may still describe the old track."""
    try:
        async with asyncio.timeout(7):
            channel = await connect(host, pin, device_pin)
            try:
                target, status = await channel.session()
                if action != "status":
                    session = status["mediaSessionId"]
                    if action not in capabilities(status) or type(session) is not int:
                        raise CastError("Control unavailable for this Spotify session")
                    await channel.request(target, MEDIA, COMMANDS[action][0], mediaSessionId=session)
                    for delay in (.25, .5, .75, 1, 1):
                        await asyncio.sleep(delay)
                        reply = await channel.request(target, MEDIA)
                        if len(reply) != 1:
                            continue
                        if _changed(action, status, reply[0]):
                            status = reply[0]
                            break
                    else:
                        raise CastError("Spotify did not confirm the change. Check playback before retrying.")
                return {"controls": capabilities(status)}
            finally:
                channel.writer.close()
    except (OSError, EOFError, ValueError, TypeError, IndexError, KeyError, AttributeError, RecursionError):
        raise CastError("Cast unavailable. Check the speaker and Spotify session.") from None
