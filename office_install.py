"""Self-contained per-user deployment. Data and client settings are never touched."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

APP="AgentRelayOffice.exe"
RECEIPT="office-install.json"
OLD="previous.exe"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def verify(target):
    if target.resolve()!=target or not target.is_dir():
        raise ValueError("Invalid installation directory")
    names=set()
    for p in target.iterdir():
        if p.name not in (APP,OLD,RECEIPT) or not p.is_file() or p.is_symlink() or p.stat().st_nlink!=1:
            raise ValueError("Unknown installation content, preserving directory")
        names.add(p.name)
    if not {APP,RECEIPT}<=names:
        raise ValueError("Missing installation receipt")
    expected=json.loads((target/RECEIPT).read_text("utf8"))
    if expected!={name:digest(target/name) for name in names-{RECEIPT}}:
        raise ValueError("Modified installation, preserving files")
    return expected


def require_idle(target):
    if os.name!="nt":
        return
    import ctypes
    from ctypes import wintypes
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    open_file=kernel.CreateFileW
    open_file.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p,
                        wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
    open_file.restype=wintypes.HANDLE
    for path in target.iterdir():
        handle=open_file(str(path),0x40000000|0x10000,0,None,3,0,None)
        if handle==wintypes.HANDLE(-1).value:
            raise OSError("Close the installed program before changing versions")
        kernel.CloseHandle(wintypes.HANDLE(handle))


def remove_verified(folder):
    checked=verify(folder)
    for name in sorted(checked):
        (folder/name).unlink()
    (folder/RECEIPT).unlink()
    folder.rmdir()


def deploy(action,source,target):
    if action not in ("install","rollback","uninstall") or target.resolve()!=target or target.is_symlink():
        raise ValueError("Invalid action or installation path")
    if source.resolve().is_relative_to(target):
        raise ValueError("Use the external package for maintenance")
    retired=target.with_name(target.name+".switching")
    if retired.exists() or retired.is_symlink():
        # Never delete an unrelated sibling. Recovery is explicit if both exist.
        verify(retired)
        if target.exists():
            raise ValueError("Interrupted switch, inspect both directories")
        retired.rename(target)
    current=verify(target) if target.exists() else {}
    if current:
        require_idle(target)
    if action=="uninstall":
        if current:
            remove_verified(target)
        return
    if action=="rollback":
        if OLD not in current:
            raise ValueError("No previous version")
        source=target/OLD
    checksum=digest(source)
    if current.get(APP)==checksum:
        return
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage=Path(tmp)/"payload"
        stage.mkdir()
        manifest={APP:checksum}
        shutil.copyfile(source,stage/APP)
        if current:
            shutil.copyfile(target/APP,stage/OLD)
            manifest[OLD]=current[APP]
        (stage/RECEIPT).write_text(json.dumps(manifest),"utf8")
        verify(stage)
        if current:
            if verify(target)!=current:
                raise ValueError("Concurrent installation change")
            target.rename(retired)
        try:
            stage.rename(target)
        except BaseException:
            if current:
                retired.rename(target)
            raise
        if current:
            remove_verified(retired)


def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["install","uninstall","rollback"])
    parser.add_argument("--target",type=Path,default=Path(os.environ["LOCALAPPDATA"])/"Programs"/"AgentRelayOffice")
    args=parser.parse_args()
    if not getattr(sys,"frozen",False):
        parser.error("Run from the external EXE")
    deploy(args.action,Path(sys.executable),args.target.absolute())
    print(args.action,"OK",args.target,"World data retained.")
