import asyncio
import hashlib
import json
import struct
import unittest
from unittest.mock import Mock, patch

from musicflow.server import cast
from musicflow.server.__main__ import FixedSpeakerManager
from musicflow.server.http import HttpServer
from tests.test_server import http


class CastTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        manager = FixedSpeakerManager("127.0.0.1")
        self.state = dict(online=True, function=14, play=dict(app="Spotify", state="playing"))
        manager.speakers["test"] = Mock(host="127.0.0.1", state=self.state)
        with patch.dict("os.environ", MUSICFLOW_CAST_SHA256=hashlib.sha256(b"device").hexdigest()):
            self.server = await HttpServer(manager, port=0).start()
        self.addAsyncCleanup(self.server.stop)
        self.reader = asyncio.StreamReader()
        self.writer = Mock()
        self.writer.get_extra_info.return_value.getpeercert.return_value = b"device"
        self.writer.write.side_effect = self.receive
        self.commands = []
        self.media = dict(playerState="PLAYING", supportedMediaCommands=193,
                          mediaSessionId=17, currentItemId=3)
        self.app = "Spotify"
        self.transport = self.enterContext(patch.object(cast, "_open", return_value=(self.reader, self.writer)))

    def receive(self, frame):
        sender, target, namespace, body = cast._decode(frame[4:])
        kind = body["type"]
        if kind == "CONNECT":
            return
        if target == "receiver-0":
            response = dict(type="RECEIVER_STATUS", status={"applications": [
                dict(displayName=self.app, appId="CC32E753", transportId="session")]})
        else:
            response = dict(type="MEDIA_STATUS", status=[self.media.copy()])
            if kind == "GET_STATUS" and self.media["playerState"] == "BUFFERING":
                self.media["playerState"] = "PLAYING"
            if kind != "GET_STATUS":
                self.commands.append(body)
                if kind in ("PAUSE", "PLAY"):
                    self.media["playerState"] = "PAUSED" if kind == "PAUSE" else "PLAYING"
                else:
                    self.media["currentItemId"] += 1 if kind == "QUEUE_NEXT" else -1
                    self.media["playerState"] = "BUFFERING"
        response["requestId"] = body["requestId"]
        message = (b"\x08\x00" + cast._field(18, target) + cast._field(26, sender)
                   + cast._field(34, namespace) + b"\x28\x00" + cast._field(50, json.dumps(response)))
        self.reader.feed_data(struct.pack(">I", len(message)) + message)

    async def request(self, action, payload=None):
        return await http(self.server.port, "POST", "/api/speakers/test/cast_" + action, payload or {})

    async def test_control_existing_session_and_check_state_after_stale_ack(self):
        for action, expected in [("pause", "PAUSE"), ("play", "PLAY"),
                                 ("next", "QUEUE_NEXT"), ("previous", "QUEUE_PREV")]:
            code, _, body = await self.request(action)
            self.assertEqual(code, 200, body)
            self.assertIn("play" if action == "pause" else "pause", json.loads(body)["controls"])
            self.assertEqual(self.commands[-1], dict(type=expected, mediaSessionId=17, requestId=3))
        self.assertEqual(len(self.commands), 4)

    async def test_invalid_request_and_disabled_control_never_connect(self):
        for action, payload in [("launch", {}), ("pause", {"value": "other"}), ("play", {"host": "other"})]:
            self.assertEqual((await self.request(action, payload))[0], 400)
        self.state["function"] = 0
        self.assertEqual((await self.request("play"))[0], 409)
        self.state["function"] = 14
        self.server.cast_pin = ""
        self.assertEqual((await self.request("status"))[0], 409)
        self.transport.assert_not_called()

    async def test_wrong_device_or_app_or_missing_flag(self):
        self.writer.get_extra_info.return_value.getpeercert.return_value = b"other"
        self.assertEqual((await self.request("pause"))[0], 502)
        self.writer.write.assert_not_called()
        self.writer.get_extra_info.return_value.getpeercert.return_value = b"device"
        self.app = "Other"
        self.assertEqual((await self.request("pause"))[0], 502)
        self.app = "Spotify"
        self.media["supportedMediaCommands"] = 1
        self.assertEqual((await self.request("next"))[0], 502)
        self.assertEqual(self.commands, [])

    async def test_oversized_frame_fails_closed(self):
        self.reader.feed_data(struct.pack(">I", 65537))
        self.assertEqual((await self.request("pause"))[0], 502)
        self.writer.close.assert_called_once()
        self.assertEqual(self.commands, [])

    async def test_no_blind_retry_if_receiver_acknowledges_without_changing(self):
        self.media["media"] = {"contentId": "unchanged-private-id"}
        with patch.object(cast.asyncio, "sleep", return_value=None):
            code, _, body = await self.request("next")
        self.assertEqual(code, 502)
        self.assertNotIn(b"unchanged-private-id", body)
        self.assertEqual(len(self.commands), 1)

    async def test_status_returns_only_controls(self):
        self.media["media"] = {"contentId": "private"}
        code, _, body = await self.request("status")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body), {"controls": ["pause", "next", "previous"]})
        self.assertEqual(self.commands, [])
