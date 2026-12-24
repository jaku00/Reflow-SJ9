"""Validate Music Assistant streams without fetching them."""
from ipaddress import IPv4Address, IPv4Network
import re

ORIGIN = "music_assistant_origin"
_PRIVATE = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
_SEGMENT = r"(?!\.{1,2}(?:/|$))[A-Za-z0-9._~:@-]+"
_STREAM = re.compile(
    rf"/(?:flow|single|source)/{_SEGMENT}(?:/{_SEGMENT}){{1,4}}\.(?:mp3|flac|aac|wav)"
    r"(?:\?[A-Za-z0-9._~=&-]+)?"
)


def valid_origin(value):
    if not isinstance(value, str):
        return False
    match = re.fullmatch(r"http://([0-9.]{7,15}):([1-9][0-9]{0,4})", value)
    if not match or int(match[2]) > 65535:
        return False
    try:
        address = IPv4Address(match[1])
    except ValueError:
        return False
    return any(address in network for network in _PRIVATE)


def allowed_stream(origin, url):
    return (valid_origin(origin) and isinstance(url, str) and len(url) <= 4096
            and url.startswith(origin) and _STREAM.fullmatch(url[len(origin):]) is not None)
