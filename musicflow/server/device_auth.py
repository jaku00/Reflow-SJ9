"""Verify Cast DeviceAuth proofs against a previously enrolled device certificate.

Protocol: chromium.googlesource.com/openscreen/+/refs/heads/main/cast/common/channel/proto/cast_channel.proto
"""
import hashlib
import secrets
import struct
from datetime import datetime, timezone

from .cast import CastError, _field

NAMESPACE = "urn:x-cast:com.google.cast.tp.deviceauth"


def _fields(data, *, intermediates=False):
    pos = 0
    fields = {}
    while pos < len(data):
        tag = data[pos]
        pos += 1
        if tag < 8 or tag >= 128 or (tag in fields and not (intermediates and tag == 26)):
            raise ValueError
        value = 0
        for shift in range(0, 35, 7):
            if pos >= len(data):
                raise ValueError
            part = data[pos]
            pos += 1
            value |= (part & 127) << shift
            if part < 128:
                break
        else:
            raise ValueError
        if tag % 8 == 2:
            if pos + value > len(data):
                raise ValueError
            fields[tag] = data[pos:pos + value]
            pos += value
        elif tag % 8 == 0:
            fields[tag] = value
        else:
            raise ValueError
    return fields


def _verify(frame, nonce, leaf, expected):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    envelope = _fields(frame)
    if (envelope[8] != 0 or envelope[18] != b"receiver-0" or envelope[26] != b"sender-0"
            or envelope[34] != NAMESPACE.encode() or envelope[40] != 1):
        raise ValueError
    message = _fields(envelope[58])
    if set(message) != {18}:
        raise ValueError
    response = _fields(message[18], intermediates=True)
    if response[42] != nonce or response[48] != 1 or response.get(32, 1) != 1:
        raise ValueError
    fingerprint = hashlib.sha256(response[18]).hexdigest()
    if expected is not None and not secrets.compare_digest(fingerprint, expected):
        raise CastError("Cast device identity mismatch")
    device = x509.load_der_x509_certificate(response[18])
    now = datetime.now(timezone.utc)
    if not device.not_valid_before_utc <= now <= device.not_valid_after_utc:
        raise ValueError
    key = device.public_key()
    if not isinstance(key, rsa.RSAPublicKey) or key.key_size < 2048:
        raise ValueError
    key.verify(response[10], nonce + leaf, padding.PKCS1v15(), hashes.SHA256())
    return fingerprint


async def challenge(reader, writer, leaf, expected):
    # The only pre-auth message. No app, media, or account information.
    nonce = secrets.token_bytes(16)
    frame = (b"\x08\x00" + _field(18, "sender-0") + _field(26, "receiver-0")
             + _field(34, NAMESPACE) + b"\x28\x01\x3a\x18\x0a\x16\x08\x01\x12\x10"
             + nonce + b"\x18\x01")
    writer.write(struct.pack(">I", len(frame)) + frame)
    size = int.from_bytes(await reader.readexactly(4), "big")
    if not 0 < size <= 65536:
        raise CastError("Invalid Cast authentication frame")
    reply = await reader.readexactly(size)
    try:
        return _verify(reply, nonce, leaf, expected)
    except CastError:
        raise
    except Exception:
        raise CastError("Cast device authentication failed") from None
