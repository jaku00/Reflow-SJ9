"""Shared UTF-8 favorites. One writer per gateway."""
import hashlib
import os
import re
import secrets
import stat
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

LIMIT = 1024 * 1024


class Conflict(Exception):
    pass


def validate_name(name):
    if not isinstance(name, str) or not name.isprintable() or not 1 <= len(name.strip()) <= 80:
        raise ValueError("Use a station name of 1-80 characters")


def validate(name, url):
    validate_name(name)
    if (not isinstance(url, str) or not url.isprintable() or len(url) > 4096
            or "\\" in url or "#" in url or any(c.isspace() for c in url)):
        raise ValueError("Invalid station URL")
    try:
        u = urlsplit(url)
        if u.scheme not in ("http", "https") or not u.hostname or u.username is not None or u.port == 0:
            raise ValueError
    except ValueError:
        raise ValueError("Use a direct HTTP(S) audio URL without credentials") from None


def entry(number, name, url):
    validate(name, url)
    if type(number) is not int or not 1 <= number < 2**53:
        raise ValueError
    # Manual edits must invalidate stale browser edits too.
    raw = f"{number}\0{name.strip()}\0{url}".encode()
    revision = int.from_bytes(hashlib.sha256(raw).digest()[:6], "big") + 1
    return dict(id=number, name=name.strip(), url=url, revision=revision)


def parse(raw):
    rows = {}
    current = None
    for line in raw.decode("utf-8-sig").split("\n"):
        line = line.strip()
        if not line or line.startswith((";", "#")):
            continue
        header = re.fullmatch(r"\[Station([1-9][0-9]{0,15})\]", line)
        if header:
            number = int(header[1])
            if number in rows or len(rows) >= 100:
                raise ValueError
            current = rows[number] = {}
            continue
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or current is None or key not in ("name", "url") or key in current:
            raise ValueError
        current[key] = value.strip()
    if not rows and raw.strip() != b"; Reflow favorites":
        raise ValueError
    items = [entry(i, row.get("name"), row.get("url")) for i, row in rows.items()]
    if len({r["url"] for r in items}) != len(items):
        raise ValueError
    return items


def encode(items):
    return ("; Reflow favorites\n" + "".join(
        f"\n[Station{r['id']}]\nname = {r['name']}\nurl = {r['url']}\n" for r in items
    )).encode()


def read(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise OSError
    with path.open("rb") as f:
        data = f.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise OSError
    return data


def name_for(path, url):
    """Name of the favorite with this URL. Never creates or repairs files."""
    try:
        return next((row["name"] for row in parse(read(path)) if row["url"] == url), None)
    except (OSError, ValueError):
        return None


def write(path, data):
    if len(data) > LIMIT:
        raise OSError
    f = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    tmp = Path(f.name)
    try:
        with f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def update(path, action, fields):
    backup = path.with_suffix(".ini.bak")
    try:
        try:
            raw = read(path)
        except FileNotFoundError:
            if backup.exists():
                raise OSError("Restore favorites.ini from backup")
            raw = encode([])
            parse(raw)
            write(path, raw)
            write(backup, raw)
        items = parse(raw)
    except ValueError as exc:
        raise OSError("Check favorites.ini") from exc
    if action == "list":
        return items
    if action == "add":
        if len(items) >= 100:
            raise Conflict("The shared list already has 100 favorites")
        # Do not reuse a deleted station ID referenced by an automation.
        used = {r["id"] for r in items}
        number = secrets.randbelow(2**48) + 1
        while number in used:
            number = secrets.randbelow(2**48) + 1
        items.append(entry(number, fields["name"], fields["url"]))
    elif action in ("edit", "delete"):
        for i, row in enumerate(items):
            if (row["id"], row["revision"]) == (fields["id"], fields["revision"]):
                if action == "delete":
                    items.pop(i)
                else:
                    items[i] = entry(row["id"], fields["name"], fields["url"])
                break
        else:
            raise Conflict("Favorite changed on another device. Refresh and retry.")
    else:
        raise ValueError("Invalid action")
    if len({r["url"] for r in items}) != len(items):
        raise Conflict("This URL is already saved")
    if read(path) != raw:
        raise Conflict("Favorites changed. Refresh and retry.")
    write(backup, raw)
    write(path, encode(items))
    return items
