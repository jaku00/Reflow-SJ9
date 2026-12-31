"""Compare docker export streams without extracting files or comparing timestamps."""
import hashlib
import json
import sys
import tarfile


def manifest(stream):
    rows = []
    with tarfile.open(fileobj=stream, mode="r|") as archive:
        for item in archive:
            digest = None
            if item.isfile():
                with archive.extractfile(item) as data:
                    digest = hashlib.file_digest(data, "sha256").hexdigest()
            attrs = {k: v for k, v in item.pax_headers.items() if k.startswith("SCHILY.xattr.")}
            rows.append(json.dumps([item.name, item.type.hex(), item.mode, item.uid, item.gid,
                                    item.linkname, item.devmajor, item.devminor, attrs, digest],
                                   sort_keys=True))
    if not rows:
        raise ValueError("Empty filesystem export")
    return sorted(rows)


if __name__ == "__main__":
    for row in manifest(sys.stdin.buffer):
        print(row)
