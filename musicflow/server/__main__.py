"""Radio-only gateway. AirPlay and Home Assistant bridge code are not loaded."""
import argparse
import asyncio
import ipaddress
import logging
import os
import signal

from . import favorites
from .http import HttpServer
from .manager import SpeakerManager
from .. import protocol as p


class FixedSpeakerManager(SpeakerManager):
    """Probe only configured address; ignore unrelated discovery replies."""
    def __init__(self, host, port=p.TCP_PORT):
        self.target = (str(ipaddress.IPv4Address(host)), int(port))
        super().__init__(hosts=[f"{self.target[0]}:{self.target[1]}"],
                         subnets=[], broadcast=False, rescan=60)
        self._scan_lock = asyncio.Lock()

    async def scan(self):
        async with self._scan_lock:
            return await super().scan()

    def _add(self, host, port, info):
        if (host, port) == self.target:
            super()._add(host, port, info)


async def serve(host, port, speaker, network):
    manager = FixedSpeakerManager(speaker)
    server = HttpServer(manager, host, port, network=network)
    stop = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    if server.favorites_path.parent.is_dir():
        try:
            await asyncio.to_thread(favorites.update, server.favorites_path, "list", {})
        except OSError:
            logging.error("Favorites unavailable. Check /data permissions and favorites.ini.")
    await server.start()
    try:
        await manager.start()
        logging.info("Reflow Local listening on http://%s:%s; speaker %s", host, port, speaker)
        await stop.wait()
    finally:
        await manager.stop()
        await server.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=os.environ.get("MUSICFLOW_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("MUSICFLOW_PORT", "8080")))
    parser.add_argument("--speaker", default=os.environ.get("MUSICFLOW_SPEAKER", "127.0.0.1"))
    parser.add_argument("--network", default=os.environ.get("MUSICFLOW_CLIENT_NETWORK", "127.0.0.0/8"))
    args = parser.parse_args()
    host = ipaddress.IPv4Address(args.host)
    network = ipaddress.IPv4Network(args.network, strict=True)
    speaker = ipaddress.IPv4Address(args.speaker)
    if host.is_unspecified or host not in network or speaker.is_unspecified or speaker.is_multicast:
        parser.error("Use a specific LAN bind address inside the allowed client network and a unicast speaker address")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    asyncio.run(serve(str(host), args.port, str(speaker), str(network)))


if __name__ == "__main__":
    main()
