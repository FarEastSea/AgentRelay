"""Explicit local scopes, windowed context and recoverable file replacements."""
import hashlib
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import stat
import tempfile
from office_store import Conflict

SOURCE={".py",".js",".jsx",".mjs",".cjs",".ts",".tsx",".vue",".css",".html",".rs",".go",".java",
        ".c",".cpp",".h",".hpp",".cc",".cmake",".cxx",".in",".hxx",".cs",".kt",".swift",".md",".txt",".json",".toml",".sql",".yaml",".yml",".csv"}
SKIP={"node_modules","__pycache__","venv","dist","build","target","artifacts","vendor","site-packages"}
SECRET=re.compile(r"(^|[._-])(secrets?|credentials?|passwords?|tokens?|private|auth|owner|desktop-node)([._-]|$)",re.I)
MAX=8*1024*1024


def safe(name):
    return (isinstance(name,str) and len(name)<=512 and all(
        re.fullmatch(r"[\w-][\w. -]*",part) and not part.endswith((" ",".")) and
        part.lower() not in SKIP and not SECRET.search(part) and
        not re.match(r"^(con|nul|prn|aux|com\d|lpt\d)(\.|$)",part,re.I)
        for part in name.split("/")))


def normal(path,maximum=MAX):
    st=path.lstat()
    if stat.S_ISLNK(st.st_mode) or getattr(st,"st_file_attributes",0)&1024:
        raise ValueError("Link")
    if stat.S_ISREG(st.st_mode):
        if st.st_nlink!=1 or st.st_size>maximum:
            raise ValueError("Unsupported source")
        return False
    if not stat.S_ISDIR(st.st_mode):
        raise ValueError("Unsupported path")
    return True


def inside(name,scopes):
    if isinstance(scopes,set):
        return name in scopes
    return any(s=="." or name==s or name.startswith(s+"/") for s in scopes)


def checked_root(repo):
    root=Path(repo["root"])
    if root.resolve(strict=True)!=root or not normal(root):
        raise ValueError("Root changed")
    st=root.stat()
    if repo.get("identity")!=[st.st_dev,st.st_ino]:
        raise ValueError("Project directory replaced")
    return root


def resolve(repo,name,write=False):
    native=repo.get("native")
    if write and native and (name.casefold()==native["file"].casefold() or native.get("generator") and
            (Path(name).name.lower()=="cmakelists.txt" or name.lower().endswith(".cmake"))):
        raise ValueError("Native plan is owner-managed")
    if write and repo.get("locks"):
        from locked_packages import LOCK
        if name.lower() in LOCK.values():
            raise ValueError("Dependency locks are owner-managed")
    if (not safe(name) or Path(name).suffix.lower() not in SOURCE or not inside(name,repo["read"])
            or write and not inside(name,repo["write"])):
        raise ValueError("Outside project scope")
    root=checked_root(repo)
    here=root
    for part in name.split("/"):
        here=here/part
        if here.name!=part or here.parent==here:
            raise ValueError("Invalid path")
        try:
            isdir=normal(here,repo.get("source_limit",MAX))
        except FileNotFoundError:
            if here==root/name and write:
                return here
            raise
        if isdir==(here==root/name):
            raise ValueError("Wrong path type")
    return here


def configure(root,read,write,entry,build="",mode="script",python_deps=False,node_deps=False,
              prepare=(),checks=(),restore=()):
    path=Path(root)
    if (not path.is_absolute() or path.parent==path or str(path).startswith("\\\\") or
            path.resolve(strict=True)!=path or not normal(path) or not read):
        raise ValueError("Invalid root")
    for scope in read+write:
        if scope!="." and not safe(scope):
            raise ValueError("Invalid scope")
    if any(not inside(s,read) for s in write):
        raise ValueError("Write outside read scope")
    st=path.stat()
    r=dict(root=str(path),read=read,write=write,entry=entry,identity=[st.st_dev,st.st_ino],
           build=build,mode=mode,python_deps=python_deps,node_deps=node_deps)
    if not entry and (build or mode!="script" or python_deps or node_deps or prepare or checks or restore):
        raise ValueError("Test entry required")
    if len(prepare)+len(checks)>10 or (prepare and not build):
        raise ValueError("Invalid stages")
    r.update(prepare=list(prepare),checks=list(checks),locks={})
    from locked_packages import pin
    for kind in restore:
        if kind not in ("python","node") or r[kind+"_deps"]:
            raise ValueError("Choose one dependency source")
        r["locks"][kind]=pin(r,kind)
    from isolated_run import command
    for file,kind in [(build,"script"),(entry,mode)]+[(x,"script") for x in [*prepare,*checks]]:
        if file:
            if file==build and (file.endswith(".native.json") or file=="CMakeLists.txt") and file!=entry and file not in prepare and file not in checks:
                import native_build
                r["native"]=native_build.pin(r,file)
            else:
                command(file,kind)
            if not resolve(r,file).is_file():
                raise ValueError("Invalid entry")
    return r


def names(repo):
    root=checked_root(repo)
    for folder,dirs,files in os.walk(root):
        def keep(n,directory):
            f=Path(folder)/n
            rel=f.relative_to(root).as_posix()
            if not safe(rel) or not (inside(rel,repo["read"]) or
                directory and any(s.startswith(rel+"/") for s in repo["read"])):
                return False
            try:
                return normal(f)==directory
            except (ValueError,OSError):
                return False
        dirs[:]=sorted(n for n in dirs if keep(n,True))
        for n in sorted(files):
            if Path(n).suffix.lower() in SOURCE and keep(n,False):
                yield (Path(folder)/n).relative_to(root).as_posix()


def read(repo,name):
    raw=resolve(repo,name).read_bytes()
    if b"\0" in raw or len(raw)>repo.get("source_limit",MAX):
        raise ValueError("Not a source")
    return raw.decode("utf8")


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def context(p,files=None):
    repo=p.get("repo")
    order=list(names(repo)) if repo else sorted(files)
    req=p.get("focus",{})
    term=req.get("search","").casefold()
    offset=req.get("offset",0)
    catalog=[k for k in order if term in k.casefold()]
    p["catalog"]=catalog[offset:offset+100]
    p["total"]=len(order)
    p["matches"]=len(catalog)
    wanted=req.get("read",[])
    priority=[repo.get("entry")] if repo else []
    priority+=p.get("paths",[])[-8:]+["README.md","main.py","index.html"]
    selected=list(dict.fromkeys(wanted+priority+p["catalog"]))
    window={}
    stamps={}
    left=20000
    known=set(order)
    for name in selected:
        if left<=0:
            break
        if name not in known:
            continue
        try:
            text=read(repo,name) if repo else files[name]
        except (ValueError,OSError):
            continue
        start=req.get("start",0) if name in wanted else 0
        chunk=text[start:start+min(left,12000)]
        window[name]=chunk
        stamps[name]=[digest(text),start,len(text),len(chunk)]
        left-=len(chunk)+len(name)+32
    p["files"]=window
    p["ranges"]={k:v[1:] for k,v in stamps.items()}
    return stamps


def write_file(repo,name,before,after):
    path=resolve(repo,name,True)
    if after is None:
        if read(repo,name)!=before:
            raise Conflict("File changed")
        path.unlink()
        return
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        temp=Path(tmp.name)
        tmp.write(after.encode())
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        if before is None:
            # Publish without overwriting a file created by another editor.
            if os.name=="nt":
                temp.rename(path)
            else:
                os.link(temp,path)
        else:
            temp.chmod(stat.S_IMODE(path.stat().st_mode))
            if read(repo,name)!=before:
                raise Conflict("File changed")
            os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)


def prepare(p,changes,edits,apply_edits):
    repo=p["repo"]
    stamps=p["stamps"]
    original={}
    targets=list(changes)+[e[0] for e in edits]
    if len(set(n.casefold() for n in targets))!=len(set(targets)):
        raise ValueError("Case collision")
    for name in set(targets):
        path=resolve(repo,name,True)
        if path.exists():
            text=read(repo,name)
            stamp=stamps.get(name)
            if not stamp or stamp[0]!=digest(text):
                raise ValueError("Read current version first")
            if name in changes and stamp[1:]!=[0,len(text),len(text)]:
                raise ValueError("Use exact edits")
            original[name]=text
    apply_edits(original,changes,edits)
    delta={}
    for name,new in changes.items():
        if not isinstance(new,str) or "\0" in new or len(new.encode())>repo.get("source_limit",MAX):
            raise ValueError("Invalid source")
        old=original.get(name)
        if old!=new:
            delta[name]=[old,new]
    return delta


@contextmanager
def writer():
    """Serialize AgentRelay publication and sync receipts across local processes.

    One short machine-wide critical section also covers overlapping root aliases.
    No persistent lock files. External editors still require baseline checks.
    """
    if os.name=="nt":
        import ctypes
        from ctypes import wintypes
        kernel=ctypes.WinDLL("kernel32",use_last_error=True)
        create=kernel.CreateMutexW
        create.argtypes=[ctypes.c_void_p,wintypes.BOOL,wintypes.LPCWSTR]
        create.restype=wintypes.HANDLE
        wait=kernel.WaitForSingleObject
        wait.argtypes=[wintypes.HANDLE,wintypes.DWORD]
        wait.restype=wintypes.DWORD
        kernel.ReleaseMutex.argtypes=[wintypes.HANDLE]
        kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        handle=create(None,False,r"Global\AgentRelay.Repository.Writer.v1")
        if not handle:
            raise Conflict("Writer lock unavailable")
        try:
            if wait(handle,0) not in (0,128):
                raise Conflict("Another publication in progress")
            try:
                yield
            finally:
                kernel.ReleaseMutex(handle)
        finally:
            kernel.CloseHandle(handle)
    elif os.uname().sysname=="Linux":
        import socket
        # Abstract name has no filesystem entry and dies with the last descriptor.
        with socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM) as sock:
            try:
                sock.bind(bytes([0])+b"AgentRelay.Repository.Writer.v1")
            except OSError as exc:
                raise Conflict("Writer lock unavailable") from exc
            yield
    else:
        import fcntl
        fd=os.open(__file__,os.O_RDONLY)
        try:
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise Conflict("Another publication in progress") from exc
            yield
        finally:
            os.close(fd)


def publish(repo,delta):
    with writer():
        publish_locked(repo,delta)


def publish_locked(repo,delta):
    done=[]
    try:
        for name,(old,new) in delta.items():
            write_file(repo,name,old,new)
            done.append(name)
    except (ValueError,OSError,Conflict):
        for name in reversed(done):
            old,new=delta[name]
            write_file(repo,name,new,old)
        raise


def sources(repo):
    for name in names(repo):
        try:
            yield name,read(repo,name).encode()
        except (UnicodeError,ValueError):
            continue
