"""Package a prebuilt web coordinator with locked CPython 3.12 Linux wheels."""
import argparse
import gzip
import hashlib
import io
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
PACK = ROOT / "packaging"
MODULES = (
    "office.py",
    "office_store.py",
    "app_maintenance.py",
    "source_cache.py",
    "version.json",
    "worlds.py",
    "world_hub.py",
    "world_snapshot.py",
    "nas_probe.py",
    "shared_project.py",
    "repository.py",
)


def _source_path(name):
    return ROOT / name if name == "version.json" else APP / name


def bundle(wheels, output):
    files = {name: _source_path(name).read_bytes() for name in MODULES}
    files["requirements-linux.lock"] = (ROOT / "requirements-linux.lock").read_bytes()
    files["NAS.md"] = (ROOT / "docs" / "NAS.md").read_bytes()
    lock = files["requirements-linux.lock"].decode()
    missing = {part.split(":")[1] for part in lock.split() if part.startswith("--hash=sha256:")}
    for wheel in sorted(wheels.glob("*.whl")):
        data = wheel.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest in missing:
            files["wheels/" + wheel.name] = data
            missing.remove(digest)
    if missing:
        raise ValueError(f"Missing verified wheels: {sorted(missing)}")
    dist = ROOT / "studio/dist"
    files["studio/dist/index.html"] = (dist / "index.html").read_bytes()
    for asset in sorted((dist / "assets").iterdir()):
        if asset.suffix in (".css", ".js", ".woff2", ".svg", ".png"):
            files[asset.relative_to(ROOT).as_posix()] = asset.read_bytes()
    compose = (PACK / "compose.office.yaml").read_text("utf8")
    tag = "agentrelay-office:preview-" + hashlib.sha256(
        b"".join(files[k] for k in sorted(files))
        + (PACK / "docker-bases.json").read_bytes()
        + (PACK / "build_images.py").read_bytes()
    ).hexdigest()[:16]
    offline = compose.replace(
        "    build:\n      context: ..\n      dockerfile: packaging/Dockerfile.office",
        f"    image: {tag}\n    pull_policy: never",
    )
    if "    build:" in offline or tag not in offline:
        raise ValueError("Unexpected Compose template")
    files["compose.offline.yaml"] = offline.encode()
    files["image-tag.txt"] = (tag + "\n").encode()
    files["nas.sh"] = (PACK / "nas.sh").read_text("utf-8-sig").encode()
    files["compose.yaml"] = compose.replace("context: ..", "context: .").replace(
        "dockerfile: packaging/Dockerfile.office", "dockerfile: Dockerfile"
    ).encode()
    docker = (PACK / "Dockerfile.office").read_text("utf8")
    docker = docker[docker.index("FROM python:"):]
    docker = docker.replace("RUN pip install", "COPY wheels /wheels\nRUN pip install --no-index --find-links=/wheels")
    docker = docker.replace("app/", "")
    docker = docker.replace("--from=web /ui/dist", "studio/dist")
    files["Dockerfile"] = docker.encode()
    files[".dockerignore"] = (
        "*\n"
        + "".join(
            "!" + f + "\n"
            for f in (*MODULES, "requirements-linux.lock", "Dockerfile", "wheels/", "studio/dist/")
        )
    ).encode()
    files["run.sh"] = b"""#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")"
test -r tls/cert.pem && test -r tls/key.pem || { echo 'Missing tls/cert.pem or tls/key.pem' >&2; exit 1; }
if ! test -x .venv/bin/python; then python3.12 -m venv .venv; fi
.venv/bin/python -I -m pip install --no-index --find-links=./wheels --require-hashes -r requirements-linux.lock
exec .venv/bin/python -B -E -s office.py serve --server-only --host "${OFFICE_BIND:-127.0.0.1}" --port "${OFFICE_PORT:-8765}" --data ./data --cert tls/cert.pem --key tls/key.pem
"""
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("wb") as out, gzip.GzipFile(filename="", fileobj=out, mode="wb", mtime=0) as gz, tarfile.open(
        fileobj=gz, mode="w"
    ) as tar:
        for name, data in sorted(files.items()):
            info = tarfile.TarInfo("AgentRelayNAS/" + name)
            info.size = len(data)
            info.mode = 0o755 if name.endswith(".sh") else 0o644
            tar.addfile(info, io.BytesIO(data))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("wheels", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "artifacts/lab/AgentRelayNAS.tar.gz")
    args = parser.parse_args()
    bundle(args.wheels, args.out)
