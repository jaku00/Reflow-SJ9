"""Check a built image for SQLite remnants and broken package or module links.

Runs inside the container from stdin. It is not part of the offline unit suite.
"""
import importlib
import os
from pathlib import Path
import sysconfig
import warnings

# Kernel filesystems and the mounted favorites folder are not image content.
SKIP = {"/proc", "/sys", "/dev", "/data"}
# The base image ships this extension without its Tcl/Tk libraries.
UNAVAILABLE = {"_tkinter"}


def fail(error):
    raise error


def files(root="/"):
    for folder, names, entries in os.walk(root, onerror=fail):
        names[:] = [name for name in names if os.path.join(folder, name) not in SKIP]
        yield from (Path(folder, name) for name in names + entries)


def parse_packages(text):
    """Return {name: (version, dependencies, provided names)} from apk's database."""
    packages = {}
    for block in text.strip().split("\n\n"):
        fields = dict(line.split(":", 1) for line in block.splitlines() if line[1:2] == ":")
        packages[fields["P"]] = (fields["V"], fields.get("D", "").split(),
                                 [item.split("=")[0] for item in fields.get("p", "").split()])
    return packages


def package_problems(packages):
    provided = {name for _, _, names in packages.values() for name in names}
    problems = [f"package {name}" for name in packages if "sqlite" in name]
    for name, (_, needed, _) in packages.items():
        for item in needed:
            if "sqlite" in item:
                problems.append(f"{name} needs {item}")
            if item.startswith("so:") and item.split("=")[0] not in provided:
                problems.append(f"{name} is missing {item}")
    return problems


def main():
    database = next(path for path in map(Path, ("/usr/lib/apk/db/installed", "/lib/apk/db/installed"))
                    if path.is_file())
    packages = parse_packages(database.read_text(encoding="utf-8"))
    problems = package_problems(packages)
    if ".python-rundeps" not in packages:
        problems.append("Python runtime dependencies are not tracked by apk")
    if "sqlite" in Path("/etc/apk/world").read_text():
        problems.append("SQLite requested in /etc/apk/world")
    for path in files():
        if "sqlite" in path.name.lower():
            problems.append(f"file {path}")
        elif path.is_file() and not path.is_symlink():
            with path.open("rb") as source:
                if source.read(4) == b"\x7fELF" and b"libsqlite3" in source.read():
                    problems.append(f"{path} links to SQLite")
    modules = {path.name.split(".")[0] for path in
               Path(sysconfig.get_path("platstdlib"), "lib-dynload").glob("*.so")} - UNAVAILABLE
    warnings.simplefilter("ignore")
    for name in sorted(modules):
        try:
            importlib.import_module(name)
        except ImportError as error:
            problems.append(f"module {name}: {error}")
    print(len(packages), "packages:", *(f"{name}={item[0]}" for name, item in sorted(packages.items())))
    if problems or not modules:
        raise SystemExit("Image inventory failed:\n" + "\n".join(problems or ["no extension modules"]))
    print("PASS image inventory without SQLite,", len(modules), "extension modules load")


if __name__ == "__main__":
    main()
