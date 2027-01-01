"""Print a private device pin only after verifying the existing TLS pin."""
import asyncio
import ipaddress
import os
import re

from musicflow.server.cast import connect
from musicflow.server.device_auth import challenge


async def enroll(host, pin):
    ip = ipaddress.IPv4Address(host)
    if not any(ip in ipaddress.ip_network(net) for net in
               ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise ValueError("Expected private LAN address")
    if not re.fullmatch("[0-9a-f]{64}", pin):
        raise ValueError("Expected a verified Cast TLS pin")
    async with asyncio.timeout(8):
        channel = await connect(host, pin)
        try:
            leaf = channel.writer.get_extra_info("ssl_object").getpeercert(binary_form=True)
            return await challenge(channel.reader, channel.writer, leaf, None)
        finally:
            channel.writer.close()


if __name__ == "__main__":
    value = asyncio.run(enroll(os.environ["MUSICFLOW_SPEAKER"], os.environ["MUSICFLOW_CAST_SHA256"]))
    print(f'MUSICFLOW_CAST_DEVICE_SHA256: "{value}"')
