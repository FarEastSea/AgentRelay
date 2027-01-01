"""Rebuild the app layer from a trusted, checksum-pinned local AgentRelay release."""
from pathlib import Path
import gzip
import io
import json
import tarfile
import tempfile
from hashlib import sha256

import sys
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "packaging") not in sys.path:
    sys.path.insert(0, str(ROOT / "packaging"))
from build_images import layer, put, sha
from build_nas import bundle
from tests.smoke.smoke_nas import check


def repack(src,dest,arch,kit):
    with tarfile.open(src) as source,tarfile.open(kit) as package:
        tag=package.extractfile("AgentRelayNAS/image-tag.txt").read().decode().strip()
        prev,=json.load(source.extractfile("manifest.json"))
        cfg=json.load(source.extractfile(prev["Config"]))
        if cfg["architecture"]!=arch or cfg["history"][-1].get("created_by")!="AgentRelay Office offline kit":
            raise ValueError("Expected a matching offline release")
        ids=cfg["rootfs"]["diff_ids"]
        names=prev["Layers"]
        with dest.open("wb") as raw,gzip.GzipFile(fileobj=raw,filename="",mode="wb",mtime=0,compresslevel=3) as out,tarfile.open(fileobj=out,mode="w") as t:
            for name,digest in zip(names[:-1],ids[:-1],strict=True):
                data=source.extractfile(name).read()
                if sha(data)!=digest:raise ValueError("Invalid base layer")
                put(t,name,data)
            payload=layer(kit,arch)
            ids[-1]=sha(payload)
            names[-1]=ids[-1][7:]+"/layer.tar"
            put(t,names[-1],payload)
            config=json.dumps(cfg,sort_keys=True).encode()
            config_name=sha(config)[7:]+".json"
            put(t,config_name,config)
            put(t,"manifest.json",json.dumps([dict(Config=config_name,RepoTags=[tag],Layers=names)]).encode())


def refresh(root):
    sums={name:digest for digest,name in (line.split() for line in (root/"SHA256SUMS.txt").read_text().splitlines())}
    def verified(name):
        path=root/name
        if sha256(path.read_bytes()).hexdigest()!=sums[name]:
            raise ValueError("Unexpected input "+name)
        return path
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage=Path(tmp)
        kit=stage/"AgentRelayNAS.tar.gz"
        with tarfile.open(verified(kit.name)) as old:
            for item in old:
                if item.name.endswith(".whl"):
                    (stage/Path(item.name).name).write_bytes(old.extractfile(item).read())
        bundle(stage,kit)
        files=[kit]
        for arch in ("arm64","amd64"):
            name=f"AgentRelayDocker-{arch}.tar.gz"
            repack(verified(name),stage/name,arch,kit)
            files.append(stage/name)
        check(stage)
        for file in files:
            file.replace(root/file.name)


if __name__=="__main__":
    refresh(Path("artifacts/lab"))
