import asyncio
import json
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from musicflow.server.http import HttpServer  # noqa: E402
from musicflow.server.__main__ import FixedSpeakerManager  # noqa: E402
from tests.fake_speaker import FakeSpeaker  # noqa: E402


async def http(port, method, path, body=None, host=None, origin=None, content_type="application/json"):
    r, w = await asyncio.open_connection("127.0.0.1", port)
    data = json.dumps(body).encode() if body is not None else b""
    header = f"{method} {path} HTTP/1.1\r\nHost: {host or f'127.0.0.1:{port}'}\r\nContent-Type: {content_type}\r\nContent-Length: {len(data)}\r\n"
    if origin is not None:
        header += f"Origin: {origin}\r\n"
    w.write((header + "\r\n").encode() + data)
    await w.drain()
    raw = await r.read()
    w.close()
    head, _, payload = raw.partition(b"\r\n\r\n")
    return int(head.split()[1]), head.decode(), payload


class StartupTest(unittest.TestCase):
    def test_unconfigured_gateway_stays_on_loopback(self):
        from musicflow.server import __main__ as gateway
        with patch.dict("os.environ", clear=True), patch.object(sys, "argv", ["gateway"]), \
                patch.object(gateway, "serve") as serve, patch.object(gateway.logging, "basicConfig"):
            gateway.main()
        serve.assert_awaited_once_with("127.0.0.1", 8080, "127.0.0.1", "127.0.0.0/8")


class ServerTest(unittest.IsolatedAsyncioTestCase):
    async def test_gateway_smoke(self):
        from tests.gateway_smoke import check_gateway
        await check_gateway(18080, self.spk)
        await asyncio.wait_for(self.spk.stop(), 2)

    async def asyncSetUp(self):
        self.spk = await FakeSpeaker(tcp_port=19751, udp_port=19752).start()
        self.mgr = FixedSpeakerManager("127.0.0.1", 19751)
        self.srv = await HttpServer(self.mgr, "127.0.0.1", 18080).start()
        await self.mgr.start()
        for _ in range(50):  # wait for the speaker to be online
            if any(s.state["online"] for s in self.mgr.speakers.values()):
                break
            await asyncio.sleep(0.1)
        self.sid = next(iter(self.mgr.speakers))

    async def asyncTearDown(self):
        await self.mgr.stop()
        await self.srv.stop()
        await self.spk.stop()

    async def test_list_and_commands(self):
        code, _, body = await http(18080, "GET", "/api/speakers")
        self.assertEqual(code, 200)
        state = json.loads(body)[0]
        self.assertTrue(state["online"])
        self.assertEqual(state["name"], "Salon H5")

        code, _, body = await http(18080, "POST", f"/api/speakers/{self.sid}/volume", {"value": 25})
        self.assertEqual((code, json.loads(body)["volume"]), (200, 25))
        await asyncio.sleep(0.3)
        self.assertEqual(self.spk.state["vol"], 13)
        self.assertEqual(self.mgr.speakers[self.sid].state["volume"], 25)  # not rounded to 24

        code, _, _ = await http(18080, "POST", f"/api/speakers/{self.sid}/function", {"value": 1})
        self.assertEqual(code, 200)
        self.assertEqual(self.spk.state["function"], 1)

        code, _, body = await http(18080, "POST", f"/api/speakers/{self.sid}/bass", {"value": 9})
        self.assertEqual(json.loads(body)["eq"]["bass"], 9)

        code, _, _ = await http(18080, "POST", f"/api/speakers/{self.sid}/nope", {})
        self.assertEqual(code, 400)
        code, _, _ = await http(18080, "POST", "/api/speakers/unknown/volume", {"value": 1})
        self.assertEqual(code, 404)

    async def test_static_and_traversal(self):
        code, head, body = await http(18080, "GET", "/")
        self.assertEqual(code, 200)
        self.assertIn("text/html", head)
        self.assertIn(b"Music Flow", body)
        code, head, _ = await http(18080, "GET", "/manifest.webmanifest")
        self.assertIn("application/manifest+json", head)
        code, _, _ = await http(18080, "GET", "/../../musicflow/crypto.py")
        self.assertEqual(code, 404)
        code, _, _ = await http(18080, "GET", "/%2e%2e/%2e%2e/protocol.py")
        self.assertEqual(code, 404)

    async def test_atmos_is_automatic(self):
        presets = self.mgr.speakers[self.sid].state["eq_presets"]
        self.assertIn(0, presets)
        self.assertNotIn(15, presets)
        code, _, _ = await http(18080, "POST", f"/api/speakers/{self.sid}/eq_preset", {"value": 15})
        self.assertEqual(code, 400)

    async def test_restricted_api(self):
        path = f"/api/speakers/{self.sid}/play_url"
        code, _, _ = await http(18080, "POST", "/api/settings", {"airplay": {"enabled": True}})
        self.assertEqual(code, 404)
        for kwargs, expected in [
            ({"host": "foreign.example"}, 403),
            ({"origin": "http://foreign.example"}, 403),
            ({"content_type": "text/plain"}, 415),
        ]:
            code, _, _ = await http(18080, "POST", path, {"value": "https://example.test/stream.mp3"}, **kwargs)
            self.assertEqual(code, expected)
        for invalid in ("file:///etc/passwd", "ftp://example.test/stream", "https://user:pass@example.test/radio", 42):
            code, _, _ = await http(18080, "POST", path, {"value": invalid})
            self.assertEqual(code, 400)
        code, _, _ = await http(18080, "POST", path, {"value": "https://example.test/stream.mp3"}, origin="http://127.0.0.1:18080")
        self.assertEqual(code, 200)
        await asyncio.sleep(.2)
        self.assertTrue(any(message.get("msg") == "LOCAL_PLAY_URL" and
                            message["data"]["item"]["uri"] == "https://example.test/stream.mp3"
                            for message in self.spk.received))
        self.mgr._add("192.0.2.1", 9741, None)
        self.assertEqual(len(self.mgr.speakers), 1)
        code, _, _ = await http(18080, "POST", f"/api/speakers/{self.sid}/volume", {"value": 500})
        self.assertEqual(code, 400)

    async def test_events_stream(self):
        r, w = await asyncio.open_connection("127.0.0.1", 18080)
        w.write(b"GET /api/events HTTP/1.1\r\nHost: 127.0.0.1:18080\r\n\r\n")
        await w.drain()
        await asyncio.wait_for(r.readuntil(b"retry: 3000\n\n"), 2)
        line = await asyncio.wait_for(r.readuntil(b"\n\n"), 2)
        ev = json.loads(line[len(b"data: "):])
        self.assertEqual((ev["type"], ev["id"]), ("state", self.sid))
        # a change on the speaker side is pushed live
        await http(18080, "POST", f"/api/speakers/{self.sid}/mute", {"value": True})
        line = await asyncio.wait_for(r.readuntil(b"\n\n"), 2)
        self.assertTrue(json.loads(line[6:])["state"]["muted"])
        w.close()


if __name__ == "__main__":
    unittest.main()
