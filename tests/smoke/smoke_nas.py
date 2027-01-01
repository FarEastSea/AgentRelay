"""Verify offline artifacts, without Docker, user data or network access."""
import gzip
import hashlib
import io
import json
import tarfile
from pathlib import Path

import sys
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "packaging") not in sys.path:
    sys.path.insert(0, str(ROOT / "packaging"))
from build_nas import MODULES


def check(root):
    with tarfile.open(root/"AgentRelayNAS.tar.gz") as kit:
        def read(name):
            return kit.extractfile("AgentRelayNAS/"+name).read()
        tag=read("image-tag.txt").decode().strip()
        assert tag.startswith("agentrelay-office:preview-")
        offline=read("compose.offline.yaml").decode()
        assert tag in offline and "build:" not in offline and "pull_policy: never" in offline
        assert "OFFICE_BIND:-127.0.0.1" in offline and "read_only: true" in offline
        assert "no-new-privileges:true" in offline and "cap_drop: [ALL]" in offline
        sources={f:read(f) for f in MODULES}
        assert all(((Path(".") if f=="version.json" else Path("app"))/f).read_bytes()==d for f,d in sources.items())
        assert read("nas.sh").startswith(b"#!/bin/sh\n")
        assert not any(p.endswith((".pem",".key",".json",".sqlite3",".exe")) for p in kit.getnames())
    for arch,cpu in [("amd64","x86_64"),("arm64","aarch64")]:
        with tarfile.open(root/("AgentRelayDocker-"+arch+".tar.gz")) as image:
            manifest,=json.load(image.extractfile("manifest.json"))
            assert manifest["RepoTags"]==[tag]
            body=image.extractfile(manifest["Config"]).read()
            assert hashlib.sha256(body).hexdigest()+".json"==manifest["Config"]
            cfg=json.loads(body)
            assert cfg["os"]=="linux" and cfg["architecture"]==arch
            assert cfg["config"]["User"]=="10001:10001"
            assert "--server-only" in cfg["config"]["Entrypoint"]
            for name,digest in zip(manifest["Layers"],cfg["rootfs"]["diff_ids"],strict=True):
                payload=image.extractfile(name).read()
                assert "sha256:"+hashlib.sha256(payload).hexdigest()==digest
            with tarfile.open(fileobj=io.BytesIO(payload)) as app:
                assert app.getmember("data").uid==10001
                assert all(app.extractfile("app/"+f).read()==d for f,d in sources.items())
                assert any(cpu in f and f.endswith(".so") for f in app.getnames())
                assert not any(f.startswith(("tls/","data/")) for f in app.getnames())
        print(tag,arch,"verified")


if __name__=="__main__":
    check(Path("artifacts/lab"))
