"""Exercise an already running test gateway on container loopback."""
import asyncio
import json
from urllib.parse import quote

from musicflow.protocol import PlayCtrl
from tests.fake_speaker import FakeSpeaker
from tests.test_server import http


async def check_gateway(port, speaker):
    async def request(method, path, body=None, expected=200, **kwargs):
        status, _, data = await asyncio.wait_for(
            http(port, method, path, body, **kwargs), 5)
        if status != expected:
            raise RuntimeError(f"{path} returned {status}, expected {expected}")
        return data

    await request("GET", "/api/info")
    await request("GET", "/", host="foreign.example", expected=403)
    if b"Music Flow" not in await request("GET", "/"):
        raise RuntimeError("Missing web UI")
    # After a long test run the gateway may wait up to 30 seconds between connection attempts.
    for _ in range(140):
        states = json.loads(await request("GET", "/api/speakers"))
        if len(states) == 1 and states[0]["online"] and states[0]["host"] == "127.0.0.1":
            break
        await asyncio.sleep(.25)
    else:
        raise RuntimeError("Loopback speaker did not come online")
    base = "/api/speakers/" + quote(states[0]["id"], safe="") + "/"
    await request("POST", base + "volume", {"value": 10}, origin="http://foreign.example",
                  expected=403)
    url = "http://radio.example/test.mp3"
    await request("POST", base + "play_url", {"value": url})
    await request("POST", base + "stop", {})
    for _ in range(20):
        played = False
        for message in speaker.received:
            data = message.get("data", {})
            if message["msg"] == "LOCAL_PLAY_URL" and data["item"]["uri"] == url:
                played = True
            if played and message["msg"] == "PLAY_CMD" and data["playctrl"] == PlayCtrl.STOP:
                return
        await asyncio.sleep(.1)
    raise RuntimeError("Mock did not receive play URL followed by stop")


async def main():
    speaker = await FakeSpeaker().start()
    try:
        await check_gateway(8080, speaker)
    finally:
        await speaker.stop()


if __name__ == "__main__":
    asyncio.run(main())
