"""Shared station library. Only the server chooses the database path."""
import sqlite3
from contextlib import closing


class Conflict(Exception):
    pass


def update(path, action, fields):
    """Run one short transaction off the event loop, returning the latest list."""
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS favorites (
            id INTEGER PRIMARY KEY AUTOINCREMENT, revision INTEGER NOT NULL DEFAULT 1,
            name TEXT NOT NULL, url TEXT NOT NULL UNIQUE)""")
        if action != "list":
            db.execute("BEGIN IMMEDIATE")
        try:
            if action == "add":
                if db.execute("SELECT COUNT(*) FROM favorites").fetchone()[0] >= 100:
                    raise Conflict("The shared list already has 100 favorites")
                db.execute("INSERT INTO favorites(name,url) VALUES(:name,:url)", fields)
            elif action in ("edit", "delete"):
                sql = ("DELETE FROM favorites" if action == "delete" else
                       "UPDATE favorites SET name=:name, url=:url, revision=revision+1")
                result = db.execute(sql + " WHERE id=:id AND revision=:revision", fields)
                if result.rowcount != 1:
                    raise Conflict("Favorite changed on another device. Refresh and retry.")
        except sqlite3.IntegrityError:
            raise Conflict("This URL is already saved") from None
        return [dict(row) for row in db.execute("SELECT id,revision,name,url FROM favorites ORDER BY id")]
