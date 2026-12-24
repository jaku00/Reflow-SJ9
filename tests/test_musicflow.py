import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from musicflow import MusicFlowClient, crypto, discover  # noqa: E402
from musicflow import protocol as p  # noqa: E402
from tests.fake_speaker import FakeSpeaker, build_discovery_reply  # noqa: E402


class CryptoTest(unittest.TestCase):
    def test_fips197_aes256(self):
        if crypto.BACKEND != "pure-python":
            self.skipTest("using cryptography backend")
        rk = crypto._expand(bytes(range(32)))
        out = bytes(crypto._enc_block(rk, list(bytes.fromhex("00112233445566778899aabbccddeeff"))))
        self.assertEqual(out.hex(), "8ea2b7ca516745bfeafc49904b496089")

    def test_roundtrip(self):
        for n in (0, 1, 15, 16, 17, 300):
            m = bytes(range(256)) * 2
            self.assertEqual(crypto.decrypt(crypto.encrypt(m[:n])), m[:n])


class ProtocolTest(unittest.TestCase):
    def test_frame_split_and_coalesced(self):
        a = p.encode_message({"msg": "A"}, encrypt=True)
        b = p.encode_message({"msg": "B", "data": {"x": "é"}}, encrypt=False)
        dec = p.FrameDecoder()
        stream = a + b
        out = []
        for i in range(0, len(stream), 7):
            out += dec.feed(stream[i:i + 7])
        self.assertEqual(out, [{"msg": "A"}, {"msg": "B", "data": {"x": "é"}}])
        self.assertEqual(a[0], 0x10)
        self.assertEqual(b[0], 0x00)
        self.assertEqual(int.from_bytes(a[1:5], "big"), len(a) - 5)

    def test_discovery_parse(self):
        s = p.parse_discovery_reply("192.168.1.5", build_discovery_reply(name="Cuisine", vol=42))
        self.assertEqual((s.name, s.model, s.volume, s.be_version, s.region), ("Cuisine", "NP8540", 42, "NB8540-1.2.3", "EU"))
        self.assertEqual(s.function_list, [7, 6])
        self.assertEqual(s.eq_list, [3, 2, 1, 0])
        self.assertTrue(s.encrypted)
        self.assertEqual(s.wired_mac, "AA:BB:CC:00:00:02")

    def test_real_h5_reply(self):
        """Reply captured from a real NP8540 (H5); identifiers (UUID, MACs) anonymised."""
        data = (Path(__file__).parent / "data" / "discovery_h5_np8540.bin").read_bytes()
        s = p.parse_discovery_reply("192.168.20.40", data)
        self.assertEqual((s.model, s.name, s.bt_name), ("NP8540", "Music Flow", "Music Flow H5(AB:12)"))
        self.assertEqual(s.uuid, "00000000-0000-4000-8000-00000000ab12")
        self.assertEqual((s.volume, s.function, s.network, s.encryption_version), (72, 2, 0, 0x11))
        self.assertEqual(sorted(s.function_list), [0, 1, 2, 5, 14])  # same as PRODUCT_INFO functionlist
        self.assertEqual(sorted(s.eq_list), [0, 1, 2, 3, 4, 5])
        self.assertEqual((s.be_version, s.region), ("NS7.978.81011.C", "DE"))
        self.assertTrue(s.encrypted)

    def test_volume_curve(self):
        self.assertEqual(p.ui_to_device_volume(50), 29)
        self.assertEqual(p.device_to_ui_volume(100), 100)
        self.assertEqual(p.ui_to_device_volume(500), 100)


class ClientTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.spk = await FakeSpeaker(tcp_port=19741, udp_port=19742).start()

    async def asyncTearDown(self):
        await self.spk.stop()

    async def test_discover_unicast(self):
        old = p.DISCOVERY_PORT
        import musicflow.discovery as d
        d.DISCOVERY_PORT = 19742
        try:
            found = await discover(timeout=0.6, targets=["127.0.0.1"])
        finally:
            d.DISCOVERY_PORT = old
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].name, "Salon H5")

    async def test_commands(self):
        async with MusicFlowClient("127.0.0.1", 19741, encrypt=True, keepalive=0.2) as c:
            info = await c.product_info()
            self.assertEqual(info["data"]["info"]["name"], "Salon H5")
            changes = []
            c.add_listener(lambda m: m["msg"] == "VOLUME_CHANGE" and changes.append(m["data"]["vol"]))
            await c.set_volume(50)
            await c.set_mute(True)
            await c.set_function(p.Function.BLUETOOTH)
            await c.pause()
            fi = await c.function_info()
            self.assertEqual(fi["data"]["type"], 1)
            await asyncio.sleep(0.5)
            self.assertEqual(changes, [29])
            self.assertTrue(self.spk.state["mute"])
            self.assertEqual(self.spk.state["playing"], 1)
            self.assertIn({"msg": "SPK_ALIVE"}, self.spk.received)
            sent = {m["msg"]: m.get("data") for m in self.spk.received}
            self.assertEqual(sent["VOLUME_SETTING"], {"vol": 29, "fadetime": 0})
            self.assertEqual(sent["PLAY_CMD"], {"playctrl": 1, "repeat": 0, "shuffle": False})

    async def test_auto_mode_plain(self):
        self.spk.encrypted = False
        async with MusicFlowClient("127.0.0.1", 19741, encrypt=False) as c:
            r = await c.eq_info()
            self.assertEqual(r["data"]["bass"], 6)


if __name__ == "__main__":
    unittest.main()
