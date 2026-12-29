"""Simulate coordinator polls with stale SJ9 metadata."""
import runpy
import unittest

metadata = runpy.run_path("custom_components/reflow_sj9/playback.py")["playback_metadata"]


class PlaybackTest(unittest.TestCase):
    def setUp(self):
        self.play = {"state": "playing", "title": "Previous queue title"}
        self.speaker = {"online": True, "play": self.play}

    def poll(self, **session):
        return metadata({"now_playing": session or None}, self.speaker)

    def test_queue_radio_queue_stop(self):
        ma = dict(path="music_assistant", station="Old")
        radio = dict(path="relay", station="New", station_origin="label")
        self.assertEqual(self.poll(**ma), ("Music Assistant", None))
        self.assertEqual(self.poll(**radio), ("New", "reflow_sj9:radio"))
        self.play["state"] = "paused"
        self.assertEqual(self.poll(**radio), ("New", "reflow_sj9:radio"))
        self.play["state"] = "playing"
        self.assertEqual(self.poll(**ma), ("Music Assistant", None))
        self.play["state"] = "stopped"
        self.assertEqual(self.poll(), (None, None))
        self.assertEqual(self.poll(**radio), (None, None))

    def test_direct_and_legacy(self):
        self.assertEqual(self.poll(path="direct", station_origin="favorite", station="News"),
                         ("News", "reflow_sj9:radio"))
        self.assertEqual(self.poll(path="direct"), (None, None))
        self.assertEqual(metadata({}, self.speaker), ("Previous queue title", None))

    def test_no_url(self):
        url = "Radio https://example.invalid/live?key=placeholder"
        self.play["title"] = url
        self.assertEqual(self.poll(), (None, None))
        self.assertEqual(self.poll(path="relay", station=url), ("Reflow radio", "reflow_sj9:radio"))
