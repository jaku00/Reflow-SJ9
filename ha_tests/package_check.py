"""Check the HACS custom repository layout without external dependencies."""
import ast
import json
from pathlib import Path

component = Path("custom_components/reflow_sj9")
manifest = json.loads((component / "manifest.json").read_text())
assert manifest["domain"] == component.name
assert manifest["config_flow"] and not manifest["requirements"]
assert manifest["name"] == json.loads(Path("hacs.json").read_text())["name"]
assert (component / "brand/icon.png").read_bytes().startswith(b"\x89PNG")
for source in component.glob("*.py"):
    ast.parse(source.read_text(encoding="utf-8"))
for lang in ["strings.json", "translations/en.json", "translations/fi.json"]:
    config = json.loads((component / lang).read_text(encoding="utf-8"))["config"]
    assert set(config["step"]["user"]["data"]) == {"host", "port"}
print("PASS HACS package layout", manifest["version"])
