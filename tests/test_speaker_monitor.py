"""Speaker monitoring and slow audio readers, against simulated devices on loopback."""
import asyncio
import contextlib
import socket
import unittest
from unittest.mock import Mock, patch

from musicflow import protocol as p
from musicflow.server import relay
from musicflow.server.manager import Speaker
from tests.fake_speaker import FakeSpeaker


class OddSpeaker(FakeSpeaker):
    """Answers the message names in `empty` once with null data."""
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.empty = set()

    def _reply(self, w, msg, data=None):
        if msg in self.empty:
            self.empty.discard(msg)
            w.write(p.encode_message({"msg": msg, "result": "OK", "data": None}, encrypt=self.encrypted))
        else:
            super()._reply(w, msg, data)


class MonitorTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.sleep = asyncio.sleep
        # Same polling logic, 20 times faster.
        self.enterContext(patch("asyncio.sleep", lambda delay: self.sleep(delay / 20)))
        self.fake = await OddSpeaker(tcp_port=19771, udp_port=19772).start()
        self.addAsyncCleanup(self.fake.stop)
        self.speaker = Speaker(Mock(), "127.0.0.1", 19771, None)

    async def begin(self):
        self.speaker.start()
        self.addAsyncCleanup(self.speaker.stop)
        await self.until(lambda: self.speaker.state["online"])

    async def until(self, condition):
        # A link lost during a query is noticed after the client's four-second timeout.
        async with asyncio.timeout(10):
            while not condition():
                await self.sleep(0.01)

    async def polls(self, count):
        def seen():
            return sum(m["msg"] == "PLAY_INFO_REQ" for m in self.fake.received)
        target = seen() + count
        await self.until(lambda: seen() >= target)

    async def test_replay_live_station_after_connection_loss(self):
        await self.check_reconnect(2)

    async def test_no_replay_after_volume_change(self):
        await self.check_reconnect(1, vol=60)

    async def test_no_replay_on_other_input(self):
        await self.check_reconnect(1, function=3)

    async def test_no_replay_if_already_playing(self):
        await self.check_reconnect(1, playing=0)

    async def test_no_replay_after_stop_during_outage(self):
        await self.check_reconnect(1, stop=True)

    async def test_no_replay_after_standby(self):
        await self.check_reconnect(1, standby=True)

    async def check_reconnect(self, count, stop=False, standby=False, **changes):
        from musicflow.server.http import HttpServer
        from tests.test_relay import DATA, HOSTS, URL

        async def source(url, hosts):
            yield relay.FORMATS["audio/mpeg"], DATA
            await asyncio.Event().wait()

        self.fake.state["playing"] = 0
        await self.begin()
        server = HttpServer(None)
        server.relay_hosts = HOSTS
        with patch.object(relay, "source", source):
            await server._command(self.speaker, "play_relay", URL)
            self.addCleanup(server.relay.close)
            server.relay.sent = 4096
            def plays():
                return [m["data"]["item"]["uri"] for m in self.fake.received
                        if m["msg"] == "LOCAL_PLAY_URL"]
            await self.until(lambda: len(plays()) == 1)
            self.fake.state["playing"] = 2
            self.fake.state.update(changes)
            if standby:
                for writer in self.fake._writers:
                    self.fake._reply(writer, "POWER_OFF", {})
                await self.until(lambda: not self.speaker.state["online"])
            for writer in list(self.fake._writers):
                writer.close()
            await self.until(lambda: not self.speaker.state["online"])
            if stop:
                with self.assertRaises(ConnectionError):
                    await server._command(self.speaker, "stop", None)
                self.assertFalse(self.speaker.state["recovering"])
            await self.until(lambda: self.speaker.state["online"])
            await self.polls(3)
            self.assertEqual(len(plays()), count)
            self.assertEqual(len(set(plays())), 1)

    @contextlib.asynccontextmanager
    async def lingering(self):
        """Reconnect while the relay still counts the client from before the outage."""
        from musicflow.server.http import HttpServer
        from tests.test_relay import DATA, HOSTS, URL

        async def source(url, hosts):
            yield relay.FORMATS["audio/mpeg"], DATA
            await asyncio.Event().wait()

        self.fake.state["playing"] = 0
        await self.begin()
        server = HttpServer(None)
        server.relay_hosts = HOSTS
        with patch.object(relay, "source", source):
            await server._command(self.speaker, "play_relay", URL)
            self.addCleanup(server.relay.close)
            await self.until(lambda: len(self.plays()) == 1)
            server.relay.sent, server.relay.clients = 4096, 1
            self.fake.state["playing"] = 2
            await self.drop()
            self.assertTrue(self.speaker.state["recovering"])
            await self.until(lambda: self.speaker.state["online"])
            await self.polls(2)
            self.assertEqual(len(self.plays()), 1)
            self.assertTrue(self.speaker.state["recovering"])  # still waiting for the old client
            yield server
            self.assertFalse(self.speaker.state["recovering"])
            sent = {m["msg"] for m in self.fake.received}
            self.assertFalse(sent & {"VOLUME_SETTING", "VOLUME_UP", "VOLUME_DOWN", "MUTE_SET"})

    def plays(self):
        return [m["data"]["item"]["uri"] for m in self.fake.received if m["msg"] == "LOCAL_PLAY_URL"]

    async def drop(self):
        for writer in list(self.fake._writers):
            writer.close()
        await self.until(lambda: not self.speaker.state["online"])

    async def settle(self, count):
        """The outcome must hold after the old client is gone and more polls have passed."""
        await self.polls(3)
        self.assertEqual(len(self.plays()), count)
        self.assertEqual(len(set(self.plays())), 1)

    async def test_replay_once_after_late_client_closes(self):
        async with self.lingering() as server:
            server.relay.clients = 0
            await self.until(lambda: len(self.plays()) == 2)
            await self.settle(2)

    async def test_second_drop_keeps_the_original_window(self):
        async with self.lingering() as server:
            deadline = self.speaker._pending[2]
            await self.drop()
            await self.until(lambda: self.speaker.state["online"])
            self.assertEqual(self.speaker._pending[2], deadline)
            server.relay.clients = 0
            await self.until(lambda: len(self.plays()) == 2)
            await self.settle(2)

    async def test_client_that_never_disconnects_expires(self):
        async with self.lingering() as server:
            self.speaker._pending = (*self.speaker._pending[:2], 0)
            await self.until(lambda: not self.speaker.state["recovering"])
            server.relay.clients = 0
            await self.settle(1)

    async def test_commands_cancel_while_waiting(self):
        for action in ("stop", "pause"):
            with self.subTest(action=action):
                async with self.lingering() as server:
                    old = server.relay
                    await server._command(self.speaker, action, None)
                    self.assertFalse(self.speaker.state["recovering"])
                    old.clients = 0
                    await self.settle(1)
                await self.speaker.stop()
                self.fake.received.clear()
                self.speaker = Speaker(Mock(), "127.0.0.1", 19771, None)

    async def test_new_session_cancels_while_waiting(self):
        async with self.lingering() as server:
            old = server.relay
            await server._command(self.speaker, "play_url", "http://radio.example/direct.mp3")
            old.clients = 0
            await self.polls(3)
            self.assertEqual(len(self.plays()), 2)
            self.assertEqual(self.plays()[1], "http://radio.example/direct.mp3")

    async def test_power_off_cancels_while_waiting(self):
        async with self.lingering() as server:
            for writer in self.fake._writers:
                self.fake._reply(writer, "POWER_OFF", {})
            await self.until(lambda: not self.speaker.state["recovering"])
            server.relay.clients = 0
            await self.until(lambda: self.speaker.state["online"])
            await self.settle(1)

    async def test_speaker_changes_cancel_while_waiting(self):
        # The gateway learns about these only from its own refresh before a replay.
        for changes in ({"vol": 60}, {"mute": True}, {"function": 3}, {"playing": 0}, {"playing": 1}):
            with self.subTest(changes=changes):
                before = dict(self.fake.state)
                async with self.lingering() as server:
                    self.fake.state.update(changes)
                    server.relay.clients = 0
                    await self.until(lambda: not self.speaker.state["recovering"])
                    await self.settle(1)
                await self.speaker.stop()
                self.fake.received.clear()
                self.fake.state = before
                self.speaker = Speaker(Mock(), "127.0.0.1", 19771, None)

    async def test_online_again_after_power_off_on_same_connection(self):
        await self.begin()
        client = self.speaker.client
        for writer in self.fake._writers:
            self.fake._reply(writer, "POWER_OFF", {})
        await self.until(lambda: not self.speaker.state["online"])
        await self.until(lambda: self.speaker.state["online"])
        self.assertIs(self.speaker.client, client)

    async def test_power_off_stays_offline_when_speaker_is_gone(self):
        await self.begin()
        for writer in self.fake._writers:
            self.fake._reply(writer, "POWER_OFF", {})
        await self.until(lambda: not self.speaker.state["online"])
        await self.fake.stop()
        await self.sleep(0.6)
        self.assertFalse(self.speaker.state["online"])

    async def test_empty_replies_keep_monitoring_and_state(self):
        await self.begin()
        before = dict(self.speaker.state)
        self.fake.empty = {"PLAY_INFO_REQ", "PRODUCT_INFO", "EQ_INFO_REQ"}
        await self.speaker._safe(self.speaker._refresh_info)
        await self.speaker._safe(self.speaker._refresh_eq)
        await self.polls(3)
        self.assertFalse(self.fake.empty)
        self.assertFalse(self.speaker._task.done())
        for key in ("online", "volume", "functions", "eq"):
            self.assertEqual(self.speaker.state[key], before[key])

    async def test_empty_first_reply_reconnects(self):
        self.fake.empty = {"PRODUCT_INFO"}
        with self.assertLogs("musicflow.server.manager", "ERROR"):
            await self.begin()
        self.assertFalse(self.speaker._task.done())


class SlowReaderTests(unittest.IsolatedAsyncioTestCase):
    async def test_track_survives_player_with_full_buffer(self):
        track = bytes(range(256)) * 32768  # 8 MiB, more than the socket buffers hold

        async def fast_source(url, hosts, ma=None):
            for pos in range(0, len(track), 16384):
                yield relay.FORMATS["audio/mpeg"], track[pos:pos + 16384]

        async def handle(reader, writer):
            await reader.readuntil(b"\r\n\r\n")
            await stream.serve(writer, "GET", None)
            writer.close()

        with patch.object(relay, "source", fast_source):
            stream = relay.Relay("http://10.1.2.3:8097/x", set(), "http://10.1.2.3:8097")
            self.addCleanup(stream.close)
            server = await asyncio.start_server(handle, "127.0.0.1", 0)
            self.addCleanup(server.close)
            await stream.ready.wait()
            sock = socket.socket()
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)
            sock.setblocking(False)
            await asyncio.get_running_loop().sock_connect(sock, server.sockets[0].getsockname())
            reader, writer = await asyncio.open_connection(sock=sock, limit=16384)
            self.addCleanup(writer.close)
            writer.write(b"GET / HTTP/1.0\r\n\r\n")
            await reader.readuntil(b"\r\n\r\n")
            await asyncio.sleep(6)  # the former limit was five seconds
            body = await asyncio.wait_for(reader.read(), 10)
        self.assertEqual(len(body), len(track))
        self.assertEqual(body, track)


if __name__ == "__main__":
    unittest.main()
