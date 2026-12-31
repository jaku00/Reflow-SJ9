import io
import tarfile
import unittest

from manifest import manifest


def snapshot(content=b"lib", mode=0o755, timestamp=0):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        item = tarfile.TarInfo("usr/lib/example.so")
        item.size = len(content)
        item.mode = mode
        item.mtime = timestamp
        archive.addfile(item, io.BytesIO(content))
    stream.seek(0)
    return manifest(stream)


class RuntimeManifestTest(unittest.TestCase):
    def test_library_and_permission_changes_are_visible(self):
        self.assertNotEqual(snapshot(), snapshot(b"new"))
        self.assertNotEqual(snapshot(), snapshot(mode=0o644))
        self.assertEqual(snapshot(), snapshot(timestamp=42))


if __name__ == "__main__":
    unittest.main()
