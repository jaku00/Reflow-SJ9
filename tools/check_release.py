"""Reject mismatched stable release tags before building or publishing."""
import json
import os
from pathlib import Path
import re
import sys

kind = sys.argv[1]
if kind == "hacs":
    version = json.loads(Path("custom_components/reflow_sj9/manifest.json").read_text())["version"]
    expected = version
elif kind == "gateway":
    version = sys.argv[2]
    expected = "gateway-v" + version
else:
    raise SystemExit("Unknown release type")

if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:[.](?:0|[1-9][0-9]*)){2}", version):
    raise SystemExit("Expected a stable major.minor.patch version")
if os.getenv("GITHUB_REF_TYPE") == "tag":
    if os.getenv("GITHUB_REF_NAME") != expected:
        raise SystemExit(f"Tag must match {expected}")
    if kind == "hacs" and not Path(f"releases/hacs-{version}.md").is_file():
        raise SystemExit("Missing HACS release notes")
    if kind == "gateway":
        lines = Path("compose.gateway.yml").read_text().splitlines()
        if f"image: ghcr.io/jaku00/reflow-sj9:{version}" not in {line.strip() for line in lines}:
            raise SystemExit("Update the gateway tag in compose.gateway.yml")
print(kind, version)
