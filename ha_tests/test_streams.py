"""Run without a Home Assistant installation."""
import runpy
import unittest

allowed = runpy.run_path("custom_components/reflow_sj9/streams.py")["allowed_stream"]


class StreamTest(unittest.TestCase):
    def test_allowed(self):
        origin = "http://10.1.2.3:8097"
        for path in ("/flow/s/q/i/media_player.test.mp3", "/single/s/q/pos/2/p.flac",
                     "/source/s/r/p.aac", "/single/s/q/i/p.mp3?ts=1"):
            self.assertTrue(allowed(origin, origin + path))

    def test_disabled_or_wrong_origin(self):
        path = "/flow/s/q/i/p.mp3"
        for origin in (None, "", "http://example.org:8097", "http://127.0.0.1:8097",
                       "http://10.1.2.3:65536", "http://8.8.8.8:8097"):
            self.assertFalse(allowed(origin, str(origin) + path))
        origin = "http://10.1.2.3:8097"
        for bad in ("http://10.1.2.4:8097", origin+"@example.org", origin+"0"):
            self.assertFalse(allowed(origin, bad + path))

    def test_reject_other_paths(self):
        origin = "http://10.1.2.3:8097"
        for path in ("/api/a.mp3", "/flow/../a/p.mp3", "/flow/a/%2e%2e/p.mp3",
                     "/single/s/q/i/p.mp3#x", "/source/s/r/p.mp3\n", "/flow/s/q/i/p.m3u8"):
            self.assertFalse(allowed(origin, origin + path))


if __name__ == "__main__":
    unittest.main()
