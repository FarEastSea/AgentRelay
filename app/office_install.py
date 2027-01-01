"""Self-contained per-user deployment. Data and client settings are never touched unless explicitly requested."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

APP="AgentRelayOffice.exe"
RECEIPT="office-install.json"
OLD="previous.exe"
SHORTCUT_NAME="AgentRelay Office.lnk"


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


def _file_size(path):
    try:
        return path.stat().st_size if path.is_file() and not path.is_symlink() else 0
    except OSError:
        return 0


def _dir_size(path):
    if not path.is_dir() or path.is_symlink():
        return 0
    total=0
    for item in path.rglob("*"):
        if item.is_file() and not item.is_symlink():
            total+=_file_size(item)
    return total


def _desktop_shortcut_path():
    if os.name!="nt":
        return None
    return Path(os.environ.get("USERPROFILE",str(Path.home())))/"Desktop"/SHORTCUT_NAME


def remove_shortcut(target):
    """Remove the Desktop shortcut only if it actually points to this installation's EXE."""
    if os.name!="nt":
        return False
    link=_desktop_shortcut_path()
    if not link or not link.is_file():
        return False
    try:
        import subprocess
        expected=str((target/APP).resolve()).lower()
        script=(
            "$ws=New-Object -ComObject WScript.Shell;"
            "$s=$ws.CreateShortcut($args[0]);"
            "Write-Output $s.TargetPath"
        )
        out=subprocess.check_output(
            ["powershell","-NoProfile","-NonInteractive","-Command",script,str(link)],
            text=True,timeout=10,creationflags=0x08000000
        ).strip().lower()
        if out==expected:
            link.unlink(missing_ok=True)
            return True
    except Exception:
        pass
    return False


def create_shortcut(target):
    if os.name!="nt":
        return False
    exe=target/APP
    link=_desktop_shortcut_path()
    if not link or not exe.is_file():
        return False
    import subprocess
    script=(
        "$ws=New-Object -ComObject WScript.Shell;"
        "$s=$ws.CreateShortcut($args[0]);"
        "$s.TargetPath=$args[1];"
        "$s.WorkingDirectory=$args[2];"
        "$s.Description='AgentRelay Office';"
        "$s.Save()"
    )
    subprocess.run(
        ["powershell","-NoProfile","-NonInteractive","-Command",script,str(link),str(exe),str(target)],
        check=True,timeout=10,creationflags=0x08000000
    )
    return True


def cleanup_temp_payloads(min_age_seconds=3600, exclude=None):
    """Remove orphaned AgentRelay-*.exe / relay-run-* temp files from interrupted runs."""
    now=time.time()
    temp_root=Path(tempfile.gettempdir())
    exclude_resolved=Path(exclude).resolve() if exclude else None
    removed=0
    freed=0
    for pattern in ("AgentRelay-*.exe","relay-run-*","agentrelay-*"):
        for item in temp_root.glob(pattern):
            try:
                if item.is_symlink():
                    continue
                if exclude_resolved and item.resolve()==exclude_resolved:
                    continue
                if now-item.stat().st_mtime<min_age_seconds:
                    continue
                size=_dir_size(item) if item.is_dir() else _file_size(item)
                if item.is_dir():
                    shutil.rmtree(item,ignore_errors=True)
                else:
                    item.unlink(missing_ok=True)
                if not item.exists():
                    removed+=1
                    freed+=size
            except OSError:
                continue
    return {"removed":removed,"freed_bytes":freed}


def prune_previous(target):
    """Drop the single saved rollback binary to reclaim disk space while keeping the receipt valid."""
    current=verify(target)
    if OLD not in current:
        return 0
    require_idle(target)
    freed=_file_size(target/OLD)
    (target/OLD).unlink()
    updated={APP:current[APP]}
    (target/RECEIPT).write_text(json.dumps(updated),"utf8")
    verify(target)
    return freed


def purge_data(data_dir, mode="cache"):
    """Safely remove caches/updates ('cache') or the entire data folder ('all')."""
    root=Path(data_dir).absolute()
    if root.is_symlink() or not root.exists():
        return {"freed_bytes":0,"removed":False}
    if mode=="all":
        size=_dir_size(root)
        shutil.rmtree(root)
        return {"freed_bytes":size,"removed":True}
    freed=0
    worlds=root/"worlds"
    cache_files=[*root.glob("*.blocks.sqlite"),*(worlds.glob("*/*.blocks.sqlite") if worlds.is_dir() else [])]
    for cache_file in cache_files:
        size=_file_size(cache_file)
        try:
            cache_file.unlink()
            freed+=size
        except OSError:
            pass
    updates=root/"updates"
    if updates.is_dir() and not updates.is_symlink():
        freed+=_dir_size(updates)
        shutil.rmtree(updates,ignore_errors=True)
    win_profile=root/"window-profile"
    if win_profile.is_dir() and not win_profile.is_symlink():
        freed+=_dir_size(win_profile)
        shutil.rmtree(win_profile,ignore_errors=True)
    return {"freed_bytes":freed,"removed":False}


def storage_summary(target, data_dir):
    target=Path(target).absolute()
    data=Path(data_dir).absolute()
    installed=False
    has_previous=False
    app_bytes=0
    prev_bytes=0
    retired=target.with_name(target.name+".switching")
    switching_exists=retired.exists() or retired.is_symlink()
    if target.is_dir():
        try:
            manifest=verify(target)
            installed=True
            has_previous=OLD in manifest
            app_bytes=_file_size(target/APP)
            prev_bytes=_file_size(target/OLD)
        except Exception:
            app_bytes=_dir_size(target)
    worlds=data/"worlds"
    cache_files=[*data.glob("*.blocks.sqlite"),*(worlds.glob("*/*.blocks.sqlite") if worlds.is_dir() else [])] if data.is_dir() else []
    cache_bytes=sum(_file_size(p) for p in cache_files)
    update_bytes=_dir_size(data/"updates") if (data/"updates").is_dir() else 0
    temp_root=Path(tempfile.gettempdir())
    now=time.time()
    temp_bytes=0
    for pattern in ("AgentRelay-*.exe","relay-run-*","agentrelay-*"):
        for item in temp_root.glob(pattern):
            try:
                if not item.is_symlink() and now-item.stat().st_mtime>=3600:
                    temp_bytes+=_dir_size(item) if item.is_dir() else _file_size(item)
            except OSError:
                pass
    return {
        "target":str(target),
        "installed":installed,
        "has_previous":has_previous,
        "switching_exists":switching_exists,
        "app_bytes":app_bytes,
        "previous_bytes":prev_bytes,
        "data_dir":str(data),
        "data_bytes":_dir_size(data) if data.is_dir() else 0,
        "cache_bytes":cache_bytes,
        "update_bytes":update_bytes,
        "temp_bytes":temp_bytes,
    }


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
        remove_shortcut(target)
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
    parser.add_argument("action",choices=["install","uninstall","rollback","cleanup","status"])
    parser.add_argument("--target",type=Path,default=Path(os.environ.get("LOCALAPPDATA",str(Path.home())))/"Programs"/"AgentRelayOffice")
    parser.add_argument("--data",type=Path,default=Path.home()/".agentrelay-office")
    parser.add_argument("--mode",choices=["cache","previous","temp","all"],default="cache")
    parser.add_argument("--shortcut",action="store_true")
    parser.add_argument("--purge-cache",action="store_true")
    parser.add_argument("--purge-data",action="store_true")
    args=parser.parse_args()
    if not getattr(sys,"frozen",False):
        parser.error("Run from the external EXE")
    target=args.target.absolute()
    if args.action=="status":
        print(json.dumps(storage_summary(target,args.data),ensure_ascii=False))
        return
    if args.action=="cleanup":
        if args.mode=="previous":
            freed=prune_previous(target)
            print(json.dumps({"freed_bytes":freed,"mode":"previous"}))
        elif args.mode=="temp":
            print(json.dumps(cleanup_temp_payloads(0,exclude=sys.executable)))
        else:
            print(json.dumps(purge_data(args.data,mode=args.mode)))
        return
    deploy(args.action,Path(sys.executable),target)
    if args.action=="install" and args.shortcut:
        create_shortcut(target)
    if args.action=="uninstall":
        if args.purge_data:
            purge_data(args.data,mode="all")
        elif args.purge_cache:
            purge_data(args.data,mode="cache")
    cleanup_temp_payloads(3600,exclude=sys.executable)
    print(args.action,"OK",target,"World data purged." if (args.action=="uninstall" and args.purge_data) else "World data retained.")
