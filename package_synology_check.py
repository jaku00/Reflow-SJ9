"""Build the isolated DSM project without the live deployment configuration."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parent
output = root / "reflow-sj9-check.zip"
with ZipFile(output, "w", ZIP_DEFLATED) as archive:
    for name in ("Dockerfile", ".dockerignore", "LICENSE"):
        archive.write(root / name, name)
    archive.write(root / "synology-check.yml", "docker-compose.yml")
    archive.write(root / "SYNOLOGY-CHECK.md", "README.md")
    archive.writestr("check/Dockerfile", (root / "Dockerfile").read_text() + """
COPY tests ./tests
HEALTHCHECK NONE
CMD ["python", "-S", "-m", "tests.synology_check"]
""")
    for folder in ("musicflow", "tests"):
        for path in sorted((root / folder).rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            name = path.relative_to(root).as_posix()
            if path.suffix not in {".py", ".css", ".js", ".svg", ".png", ".html", ".webmanifest", ".bin"}:
                continue
            if folder == "musicflow":
                archive.write(path, name)
            archive.write(path, "check/" + name)
with ZipFile(output) as archive:
    if archive.testzip() is not None:
        raise ValueError("ZIP integrity check failed")
    print(output, len(archive.namelist()), "files")
