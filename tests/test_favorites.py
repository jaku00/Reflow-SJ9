import asyncio
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
import unittest

from musicflow.server.__main__ import FixedSpeakerManager
from musicflow.server.http import HttpServer
from tests.test_server import http

ITEM = {"name": "Ääni", "url": "https://radio.example/live"}


class FavoritesTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "favorites.ini"
        await self.start_server()

    async def start_server(self):
        self.server = await HttpServer(FixedSpeakerManager("127.0.0.1"), port=0).start()
        self.server.favorites_path = self.path
        self.addAsyncCleanup(self.server.stop)

    async def request(self, action="", data=None, expected=200, **kwargs):
        code, _, body = await http(self.server.port, "POST" if action else "GET",
                                   "/api/favorites" + action, data, **kwargs)
        self.assertEqual(code, expected, body)
        return json.loads(body)

    async def test_empty_add_edit_restart_delete(self):
        self.assertEqual(await self.request(), [])
        self.assertNotIn(b"data-station=", (await http(self.server.port, "GET", "/"))[2])
        first, = await self.request("/add", ITEM)
        await self.server.stop()
        await self.start_server()
        self.assertEqual(await self.request(), [first])
        changed, = await self.request("/edit", dict(first, name="New", url="http://radio.example/new"))
        self.assertEqual(changed["name"], "New")
        self.assertEqual(changed["url"], "http://radio.example/new")
        self.assertEqual(first["id"], changed["id"])
        await self.request("/edit", first, 409)
        key = {"id": first["id"], "revision": first["revision"]}
        await self.request("/delete", key, 409)
        key["revision"] = changed["revision"]
        self.assertEqual(await self.request("/delete", key), [])
        await self.server.stop()
        await self.start_server()
        self.assertEqual(await self.request(), [])

    async def test_concurrent_duplicate_and_conflict(self):
        async def create():
            return (await http(self.server.port, "POST", "/api/favorites/add", ITEM))[0]
        self.assertEqual(sorted(await asyncio.gather(create(), create())), [200, 409])
        items = await self.request("/add", dict(ITEM, url="http://radio.example/b"))
        await self.request("/edit", dict(items[1], url=ITEM["url"]), 409)
        self.assertEqual(await self.request(), items)

    async def test_acl_and_validation(self):
        await self.request("/add", ITEM, 403, host="bad.example")
        await self.request("/add", ITEM, 403, origin="http://bad.example")
        await self.request("/add", ITEM, 415, content_type="text/plain")
        for bad in (None, [], {}, dict(ITEM, host="other"), dict(ITEM, name=" "),
                    dict(ITEM, name="x"*81), dict(ITEM, name="x\n"),
                    dict(ITEM, url="javascript:bad"), dict(ITEM, url="https://user@radio.example/"),
                    dict(ITEM, url="https://radio.example:99999/")):
            await self.request("/add", bad, 400)
        await self.request("/delete", {"id": True, "revision": 1}, 400)
        await self.request("/edit", ITEM, 400)
        await self.request("/other", ITEM, 404)
        self.assertEqual(await self.request(), [])

    async def test_manual_edit_backup_and_conflict(self):
        before, = await self.request("/add", ITEM)
        manual = self.path.read_text(encoding="utf8").replace(ITEM["name"], "Manual")
        self.path.write_text(manual, encoding="utf-8-sig")
        raw = self.path.read_bytes()
        changed, = await self.request()
        self.assertEqual(changed["name"], "Manual")
        await self.request("/edit", before, 409)
        await self.request("/edit", dict(changed, name="Web"))
        self.assertEqual(self.path.with_suffix(".ini.bak").read_bytes(), raw)

    async def test_invalid_file_is_never_replaced(self):
        await self.request("/add", ITEM)
        backup = self.path.with_suffix(".ini.bak")
        saved = backup.read_bytes()
        for bad in [b"", b"bad", b"[Station1]\nname=x\nurl=file:///invalid",
                    b"[Station1]\nname=x\nurl=https://radio.example\n[Station1]",
                    b"[Station1]\nname=x\nurl=https://user@radio.example"]:
            self.path.write_bytes(bad)
            await self.request("/add", ITEM, 503)
            self.assertEqual(self.path.read_bytes(), bad)
            self.assertEqual(backup.read_bytes(), saved)
        self.path.unlink()
        await self.request(expected=503)
        self.assertFalse(self.path.exists())

    async def test_failed_replace_preserves_list(self):
        await self.request("/add", ITEM)
        raw = self.path.read_bytes()
        with patch("musicflow.server.favorites.os.replace", side_effect=OSError):
            await self.request("/add", dict(ITEM, url=ITEM["url"] + "2"), 503)
        self.assertEqual(self.path.read_bytes(), raw)

    async def test_standalone_without_sqlite(self):
        with patch.dict("sys.modules", {"sqlite3": None}):
            saved = await self.request("/add", ITEM)
            self.assertEqual(await self.request(), saved)

    async def test_storage_error(self):
        self.server.favorites_path = self.path / "missing" / "db"
        error = await self.request("/add", ITEM, 503)
        self.assertNotIn(ITEM["url"], str(error))
