"""Single-speaker Reflow API. The only HTTP destination is the configured gateway."""
import asyncio
from ipaddress import IPv4Address, IPv4Network
from urllib.parse import quote

from aiohttp import ClientError

DOMAIN = "reflow_sj9"
NETWORKS = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8")))


class GatewayError(Exception):
    """No response or command failure."""


class Incompatible(GatewayError):
    """Not a supported Reflow endpoint."""


class Gateway:
    def __init__(self, session, host, port):
        address = IPv4Address(host)
        if not any(address in net for net in NETWORKS) or not 1 <= port <= 65535:
            raise ValueError("Invalid local gateway")
        self.base = f"http://{address}:{port}"
        self.session = session

    async def request(self, path, body=None):
        try:
            async with asyncio.timeout(25 if body is not None else 5):
                async with self.session.request(
                    "POST" if body is not None else "GET",
                    f"{self.base}/api/{path}", json=body, allow_redirects=False,
                ) as response:
                    if response.status != 200:
                        if body is None and response.status in (404, 503):
                            raise Incompatible("Check the Reflow version and favorites volume")
                        if response.status == 502 and path.endswith("/play_relay"):
                            raise GatewayError("Check the relay host list and stream format in Reflow")
                        raise GatewayError(f"Gateway returned HTTP {response.status}")
                    return await response.json()
        except (ClientError, TimeoutError, ValueError):
            raise GatewayError("Cannot read the Reflow gateway") from None

    async def favorites(self):
        rows = await self.request("favorites")
        if not isinstance(rows, list) or len(rows) > 100:
            raise Incompatible("Invalid favorites list")
        result = {}
        for row in rows:
            if (not isinstance(row, dict) or type(row.get("id")) is not int
                    or type(row.get("revision")) is not int or not isinstance(row.get("name"), str)
                    or not isinstance(row.get("url"), str)):
                raise Incompatible("Invalid favorite")
            result[row["id"]] = row
        return result

    async def snapshot(self):
        info = await self.request("info")
        if not isinstance(info, dict) or info.get("name") != "Reflow Local" or not info.get("version"):
            raise Incompatible("Unexpected gateway")
        rows = await self.request("speakers")
        if not isinstance(rows, list) or len(rows) > 1:
            raise Incompatible("Expected one speaker")
        if not rows:
            raise GatewayError("Gateway is still discovering the speaker")
        speaker = rows[0]
        if (not isinstance(speaker, dict) or not isinstance(speaker.get("id"), str)
                or speaker["id"] in ("", ".", "..") or type(speaker.get("online")) is not bool):
            raise Incompatible("Invalid speaker")
        meta = await self.request("meta")
        if not isinstance(meta, dict) or not all(isinstance(meta.get(k), dict) for k in ("functions", "eq_presets")):
            raise Incompatible("Missing speaker capabilities")
        return {"speaker": speaker, "info": info, "meta": meta, "favorites": await self.favorites()}

    async def send(self, speaker_id, action, value=None):
        sid = quote(speaker_id, safe="")
        await self.request(f"speakers/{sid}/{action}", {} if value is None else {"value": value})
