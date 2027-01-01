"""Create offline Docker load archives from digest-verified official Python layers and the NAS kit."""
import argparse
import gzip
import hashlib
import io
import json
import tarfile
import zipfile
from pathlib import Path

def sha(data):
    return "sha256:"+hashlib.sha256(data).hexdigest()

def put(t,name,data,uid=0,mode=0o644):
    item=tarfile.TarInfo(name)
    item.mode=mode
    item.uid=item.gid=uid
    item.size=len(data)
    t.addfile(item,io.BytesIO(data))

def layer(kit,arch):
    out=io.BytesIO()
    with tarfile.open(fileobj=out,mode="w") as t,tarfile.open(kit) as src:
        data=tarfile.TarInfo("data")
        data.type=tarfile.DIRTYPE
        data.uid=data.gid=10001
        data.mode=0o700
        t.addfile(data)
        lock=src.extractfile("AgentRelayNAS/requirements-linux.lock").read().decode()
        expected={row.split("==")[0]:row.split("==")[1].split() for row in lock.splitlines()}
        for m in src:
            name=m.name.removeprefix("AgentRelayNAS/")
            if name.startswith("wheels/"):
                key,ver,*tags=Path(name).name.split("-")
                if not ("none-any.whl" in name or ("aarch64" if arch=="arm64" else "x86_64") in name):
                    continue
                raw=src.extractfile(m).read()
                version,*allowed=expected.pop(key.replace("_","-"))
                if ver!=version or "--hash="+sha(raw) not in allowed:
                    raise ValueError(name)
                with zipfile.ZipFile(io.BytesIO(raw)) as wheel:
                    for file in wheel.namelist():
                        if file.endswith("/"):continue
                        if ".data/" in file or ".." in Path(file).parts or file.startswith("/"):
                            raise ValueError(file)
                        put(t,"app/vendor/"+file,wheel.read(file))
            elif name.endswith(".py") or name.startswith("studio/dist/"):
                put(t,"app/"+name,src.extractfile(m).read())
        if expected:raise ValueError(expected)
    return out.getvalue()

def build(root,arch,kit,dest):
    def blob(entry):
        d=(root/entry["digest"].replace(":","_")).read_bytes()
        if sha(d)!=entry["digest"]:raise ValueError("Base layer checksum")
        return d
    manifest=json.loads(Path(__file__).with_name("docker-bases.json").read_text())[arch]
    with tarfile.open(kit) as archive:
        tag=archive.extractfile("AgentRelayNAS/image-tag.txt").read().decode().strip()
    cfg=json.loads(blob(manifest["config"]))
    if cfg["architecture"]!=arch or cfg["os"]!="linux":raise ValueError(arch)
    cfg["config"].pop("Cmd",None)
    cfg["config"]["Env"].append("PYTHONPATH=/app/vendor")
    cfg["config"].update(User="10001:10001",WorkingDir="/app",
        Entrypoint=["python","-B","office.py","serve","--server-only","--data","/data","--host","0.0.0.0","--cert","/tls/cert.pem","--key","/tls/key.pem"],
        Healthcheck=dict(Test=["CMD","python","-B","nas_probe.py"],Interval=30000000000,Timeout=10000000000,Retries=3,StartPeriod=20000000000))
    cfg["history"].append({"created_by":"AgentRelay Office offline kit"})
    names=[]
    with dest.open("wb") as raw,gzip.GzipFile(filename="",fileobj=raw,mode="wb",mtime=0,compresslevel=3) as out,tarfile.open(fileobj=out,mode="w") as tar:
        def add(data):
            name=sha(data)[7:]+"/layer.tar"
            put(tar,name,data)
            names.append(name)
        ids=cfg["rootfs"]["diff_ids"]
        for entry,digest in zip(manifest["layers"],ids,strict=True):
            payload=gzip.decompress(blob(entry))
            if sha(payload)!=digest:raise ValueError("Unpacked base layer checksum")
            add(payload)
        payload=layer(kit,arch)
        ids.append(sha(payload))
        add(payload)
        body=json.dumps(cfg,sort_keys=True).encode()
        name=sha(body)[7:]+".json"
        put(tar,name,body)
        put(tar,"manifest.json",json.dumps([dict(Config=name,RepoTags=[tag],Layers=names)]).encode())

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("cache",type=Path)
    parser.add_argument("--output",type=Path,default=Path("artifacts/lab"))
    args=parser.parse_args()
    for arch in ("arm64","amd64"):
        build(args.cache,arch,args.output/"AgentRelayNAS.tar.gz",args.output/("AgentRelayDocker-"+arch+".tar.gz"))
        print("Ready",arch,flush=True)
