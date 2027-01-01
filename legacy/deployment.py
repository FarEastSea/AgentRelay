"""Per-user installation from the distribution. Remove only verified package files."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from uuid import UUID
import integration
import client_links

RECEIPT = "agentrelay-install.json"


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def check_path(path):
    if path.resolve()!=path or path.is_symlink():
        raise ValueError("Linked installation path refused")


def inventory(folder):
    check_path(folder)
    files = {}
    for path in folder.rglob("*"):
        check_path(path)
        if path.is_file():
            files[path.relative_to(folder).as_posix()] = digest(path)
    return files


def install(source,target):
    check_path(target)
    if target.exists():
        verify(target)
        if inventory(source)!=json.loads((target/RECEIPT).read_text("utf8")):
            raise ValueError("Existing version differs. Uninstall from the original package first.")
        return
    manifest = inventory(source)
    if RECEIPT in manifest or not {"AgentRelay.exe","AgentRelayHost.exe"}<=manifest.keys():
        raise ValueError("Invalid package")
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp)/"payload"
        shutil.copytree(source,stage)
        if inventory(stage)!=manifest:
            raise ValueError("Incomplete copy")
        (stage/RECEIPT).write_text(json.dumps(manifest),"utf8")
        stage.rename(target)


def verify(target):
    files = inventory(target)
    manifest = json.loads((target/RECEIPT).read_text("utf8"))
    if not {"AgentRelay.exe","AgentRelayHost.exe"}<=manifest.keys():
        raise ValueError("Invalid receipt")
    if any(files.get(k)!=v for k,v in manifest.items()):
        raise ValueError("Modified installation. Preserving files.")
    return manifest,files


def owned_data(rel):
    if rel in {"user-data/link-"+n+".json" for n in client_links.PATHS}:
        return True
    p = Path(rel)
    if rel in ("user-data/file-limit.json","user-data/workspaces.json"):
        return True
    if p.parent!=Path("user-data/invites") or p.suffix not in (".lock",".json",".tmp"):
        return False
    try:
        name = p.stem.removeprefix("invite-") if p.suffix==".lock" else p.stem
        return str(UUID(name))==name
    except ValueError:
        return False


def uninstall(source,target,keep=False):
    if not target.exists():
        return
    manifest,files = verify(target)
    if inventory(source)!=manifest:
        raise ValueError("Use the same version of the distribution to uninstall")
    extra = files.keys()-manifest.keys()-{RECEIPT}
    if any(not owned_data(name) for name in extra):
        raise ValueError("Unrecognized files. Move your files out of the installation first.")
    host = target/"AgentRelayHost.exe"
    removed = set()
    for name in client_links.PATHS:
        receipt = "user-data/link-"+name+".json"
        if receipt in extra:
            client_links.link(name,"disable",home=target/"user-data",executable=host)
            removed.add(receipt)
    extra -= removed
    integration.update(None,"disable",executable=host)
    if keep and extra:
        archive = target.parent/"AgentRelay-history"
        if archive.exists():
            raise ValueError("History destination already exists")
        (target/"user-data").rename(archive)
    # A running Windows executable cannot be removed. Do not kill other clients.
    for name in ("AgentRelay.exe","AgentRelayHost.exe"):
        file = target/name
        probe = file.with_suffix(".probe")
        file.rename(probe)
        probe.rename(file)
    for name in [*manifest,*(() if keep else extra),RECEIPT]:
        path = target/name
        check_path(path)
        if digest(path)!=files[name]:
            raise ValueError("Concurrent change detected")
        path.unlink()
    for folder in sorted(target.rglob("*"),key=lambda p:len(p.parts),reverse=True):
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
    target.rmdir()


def main(mode):
    source = Path(sys.executable).parent
    target = Path(os.environ["LOCALAPPDATA"])/"Programs/AgentRelay"
    if source==target:
        raise ValueError("Run setup from the extracted distribution")
    if mode=="install":
        install(source,target)
    elif mode=="uninstall":
        uninstall(source,target,"--keep" in sys.argv)
    else:
        verify(target)
    print(mode,"OK",target)
