"""A fake Music Flow speaker, built from the app's parsing code, for tests and
for developing UIs without the hardware:  python tests/fake_speaker.py"""

import asyncio
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from musicflow import protocol as p  # noqa: E402


def _s(text, size):
    return text.encode()[:size].ljust(size, b"\0")


def build_discovery_reply(name="Salon H5", model="NP8540", vol=30, enc=0x10) -> bytes:
    d = bytearray(366)
    struct.pack_into(">h", d, 8, 3)  # protover
    d[77] = 1  # basic speaker
    d[78] = 1  # wireless
    d[79] = 0  # individual
    d[85] = vol
    d[89] = p.Function.DLNA
    d[91] = 1
    d[92:96] = bytes([0b11000000, 0, 0, 0])  # functions 7,6 -> bit order as the app
    d[96:100] = bytes([0b00001111, 0, 0, 0])
    d[100] = enc
    pos = 120
    for text, size in [(model, 10), (name, 31), ("AA:BB:CC:00:00:01", 18), ("AA:BB:CC:00:00:02", 18),
                       ("AA:BB:CC:00:00:03", 18), ("", 20), ("LG H5(00)", 30), ("", 30),
                       ("NB8540-1.2.3", 30), ("1.01", 10), ("1.00", 10), ("EU", 3), ("", 9), ("", 9)]:
        d[pos:pos + size] = _s(text, size)
        pos += size
    return bytes(d)


class FakeSpeaker:
    def __init__(self, host="127.0.0.1", tcp_port=p.TCP_PORT, udp_port=p.DISCOVERY_PORT, encrypted=True,
                 name="Salon H5"):
        self.host, self.tcp_port, self.udp_port, self.encrypted = host, tcp_port, udp_port, encrypted
        self.name = name
        self.state = {"vol": 30, "mute": False, "function": 0, "playing": 1, "led": True,
                      "title": "Song", "artist": "Artist", "eq": {"currenteq": 0, "bass": 6, "treble": 6, "lrbal": 20}}
        self.received = []
        self._writers = set()

    async def start(self):
        loop = asyncio.get_running_loop()
        reply = build_discovery_reply(name=self.name, vol=self.state["vol"], enc=0x10 if self.encrypted else 0)

        class U(asyncio.DatagramProtocol):
            def connection_made(s, t):
                s.t = t

            def datagram_received(s, data, addr):
                if data == p.DISCOVERY_PROBE:
                    s.t.sendto(reply, addr)

        self._udp, _ = await loop.create_datagram_endpoint(U, local_addr=(self.host, self.udp_port))
        self._tcp = await asyncio.start_server(self._handle, self.host, self.tcp_port)
        return self

    async def stop(self):
        self._udp.close()
        self._tcp.close()
        for writer in self._writers:
            writer.close()
        await self._tcp.wait_closed()

    def _reply(self, w, msg, data=None):
        m = {"msg": msg, "result": "OK"}
        if data is not None:
            m["data"] = data
        w.write(p.encode_message(m, encrypt=self.encrypted))

    async def _handle(self, r, w):
        self._writers.add(w)
        try:
            await self._serve_client(r, w)
        finally:
            self._writers.discard(w)
            w.close()

    async def _serve_client(self, r, w):
        dec = p.FrameDecoder()
        st = self.state
        while data := await r.read(65536):
            for m in dec.feed(data):
                self.received.append(m)
                msg, d = m.get("msg"), m.get("data") or {}
                if msg == "PRODUCT_INFO":
                    self._reply(w, msg, {"modelname": "NP8540", "modeltype": 1, "network": 1, "petname": "",
                                         "protover": 3, "reg": True, "region": "EU", "modelnum": 0,
                                         "info": {"name": self.name, "vol": st["vol"], "mute": st["mute"],
                                                  "function": st["function"], "functionlist": [0, 1, 3],
                                                  "eqlist": [0, 1, 2, 3, 15], "ledset": st["led"]}})
                elif msg == "VOLUME_SETTING":
                    st["vol"] = d["vol"]
                    self._reply(w, msg)
                    self._reply(w, "VOLUME_CHANGE", {"vol": st["vol"]})
                elif msg in ("VOLUME_UP", "VOLUME_DOWN"):
                    st["vol"] = max(0, min(100, st["vol"] + (1 if msg == "VOLUME_UP" else -1)))
                    self._reply(w, "VOLUME_CHANGE", {"vol": st["vol"]})
                elif msg == "MUTE_SET":
                    st["mute"] = d["mute"]
                    self._reply(w, "MUTE_CHANGE", {"mute": st["mute"]})
                elif msg == "FUNCTION_SET":
                    st["function"] = d["type"]
                    self._reply(w, "FUNC_INFO", {"type": st["function"], "connect": 1, "mute": st["mute"]})
                elif msg == "FUNC_INFO_REQ":
                    self._reply(w, msg, {"type": st["function"], "connect": 1, "mute": st["mute"], "btname": ""})
                elif msg == "PLAY_CMD":
                    st["playing"] = {0: 0, 1: 1, 2: 2}.get(d["playctrl"], st["playing"])
                    self._reply(w, "PLAY_INFO", {"playing": st["playing"], "title": st["title"]})
                elif msg == "PLAY_INFO_REQ":
                    self._reply(w, msg, {"playing": st["playing"], "title": st["title"], "artist": st["artist"],
                                         "albumtitle": "", "duration": 200, "position": 10})
                elif msg == "EQ_INFO_REQ":
                    self._reply(w, msg, st["eq"])
                elif msg == "LED_SET":  # the real H5 echoes the data back
                    st["led"] = d["stat"]
                    self._reply(w, msg, {"stat": st["led"]})
                elif msg == "EQ_SETTING":
                    key = {0: "currenteq", 1: "bass", 2: "treble", 3: "lrbal"}.get(d["type"])
                    if key:
                        st["eq"][key] = d["value"]
                    self._reply(w, msg)
                elif msg == "SPK_ALIVE":
                    self._reply(w, msg)
                else:
                    self._reply(w, msg)
            await w.drain()


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=p.TCP_PORT)
    ap.add_argument("--udp-port", type=int, default=p.DISCOVERY_PORT)
    a = ap.parse_args()

    async def _main():
        await FakeSpeaker(host=a.host, tcp_port=a.port, udp_port=a.udp_port).start()
        print(f"fake speaker on {a.host} TCP {a.port} / UDP {a.udp_port}", flush=True)
        await asyncio.Event().wait()
    asyncio.run(_main())
