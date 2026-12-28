"""Run each phase in a disposable gateway container using a shared test volume."""
import asyncio
import json
import os
import ssl
import sys
from pathlib import Path
import urllib.request

from musicflow.server.__main__ import FixedSpeakerManager
from musicflow.server.http import HttpServer


async def main(phase):
    assert os.getuid() == os.getgid() == 10001
    assert os.statvfs("/").f_flag & os.ST_RDONLY
    status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines())
    assert int(status["CapEff"], 16) == 0 and int(status["NoNewPrivs"]) == 1
    # HTTPS radio relays need the image's CA certificates.
    assert ssl.create_default_context().cert_store_stats()["x509_ca"]
    if phase == "seed":
        Path("/data/favorites.ini").write_text(
            "[Station1]\nname = Existing\nurl = https://radio.example/existing\n")
        return
    server = await HttpServer(FixedSpeakerManager("127.0.0.1"), port=0).start()
    url = f"http://127.0.0.1:{server.port}/api/favorites"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def request(action="", data=None):
        body = json.dumps(data).encode() if data else None
        req = urllib.request.Request(url + action, body, {"Content-Type": "application/json"})
        with opener.open(req, timeout=5) as response:
            return json.load(response)

    try:
        station = {"name": "Volume test", "url": "https://radio.example/test"}
        expected = [station]
        if phase in ("extend", "reread"):
            expected.insert(0, {"name": "Existing", "url": "https://radio.example/existing"})
        if phase in ("write", "extend"):
            before = await asyncio.to_thread(request)
            assert [{k: item[k] for k in station} for item in before] == expected[:-1]
            await asyncio.to_thread(request, "/add", station)
        saved = await asyncio.to_thread(request)
        key = lambda item: item["url"]
        assert sorted(({k: item[k] for k in station} for item in saved), key=key) == sorted(expected, key=key)
        assert Path("/data/favorites.ini.bak").is_file()
        assert "name = Volume test" in Path("/data/favorites.ini").read_text()
        print("PASS favorites volume", phase)
    finally:
        await server.stop()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
