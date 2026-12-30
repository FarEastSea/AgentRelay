"""Restore pinned public archives to temporary staging only. No install hooks or shell."""
import base64
import hashlib
import io
import json
from pathlib import Path
import re
import stat
import tarfile
import urllib.request
import zipfile

import repository

LOCK={"python":"requirements.lock","node":"package-lock.json"}
MAX_DOWNLOAD=64*1024*1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise ValueError("redirect rejected")


def fetch(url,limit=MAX_DOWNLOAD):
    if not re.fullmatch(r"https://(pypi\.org|files\.pythonhosted\.org|registry\.npmjs\.org)/[A-Za-z0-9@_.+%/-]+",url):
        raise ValueError("unsupported registry")
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with opener.open(url,timeout=15) as response:
        data=response.read(limit+1)
    if len(data)>limit:
        raise ValueError("archive too large")
    return data


def packages(kind,text):
    if kind=="python":
        for line in text.replace("\\\n"," ").splitlines():
            line=line.partition("#")[0].strip()
            if not line:
                continue
            match=re.fullmatch(r"([a-zA-Z0-9][\w.-]*)==([a-zA-Z0-9][\w.+-]*)((?:\s+--hash=sha256:[a-f0-9]{64})+)",line,re.ASCII)
            if not match:
                raise ValueError("require exact wheel hashes")
            yield match[1],match[2],re.findall("[a-f0-9]{64}",match[3])
    else:
        lock=json.loads(text)
        if not isinstance(lock,dict) or lock.get("lockfileVersion") not in (2,3) or not isinstance(lock.get("packages"),dict):
            raise ValueError("npm lock required")
        for path,pkg in lock["packages"].items():
            if not path:
                continue
            if not isinstance(pkg,dict) or not re.fullmatch(r"(?:node_modules/(?:@[\w.-]+/)?[\w-][\w.-]*/?)+",path,re.ASCII):
                raise ValueError("unsupported npm layout")
            if pkg.get("os") and "win32" not in pkg["os"] and pkg.get("optional"):
                continue
            if pkg.get("cpu") and "x64" not in pkg["cpu"] and pkg.get("optional"):
                continue
            url=pkg.get("resolved","")
            integrity=pkg.get("integrity","")
            if not isinstance(url,str) or not re.fullmatch(r"https://registry\.npmjs\.org/(?:@[\w.-]+/)?[\w.-]+/-/[\w.+-]+\.tgz",url,re.ASCII):
                raise ValueError("only npm public archives allowed")
            if not isinstance(integrity,str) or not re.fullmatch(r"sha512-[a-zA-Z0-9+/]{86}==",integrity):
                raise ValueError("npm SHA512 required")
            yield path.removeprefix("node_modules/"),url,integrity[7:]


def manifest(repo,kind):
    root=repository.checked_root(repo)
    f=root/LOCK[kind]
    if repository.normal(f):
        raise ValueError("missing lock")
    return f.read_bytes().decode("utf-8-sig").replace("\r\n","\n")


def pin(repo,kind):
    text=manifest(repo,kind)
    items=list(packages(kind,text))
    if not items or len(items)>1000:
        raise ValueError("invalid lock size")
    return dict(hash=repository.digest(text),count=len(items))


def archive(kind,name,source,expected):
    if kind=="python":
        metadata=json.loads(fetch(f"https://pypi.org/pypi/{name}/{source}/json",4*1024*1024))
        for item in metadata["urls"]:
            if (item["filename"].endswith(("-py3-none-any.whl","-py2.py3-none-any.whl","-cp312-cp312-win_amd64.whl"))
                    and item["digests"]["sha256"] in expected):
                raw=fetch(item["url"])
                if hashlib.sha256(raw).hexdigest() not in expected:
                    raise ValueError("wheel digest mismatch")
                return raw
        raise ValueError("no matching wheel")
    raw=fetch(source)
    if base64.b64encode(hashlib.sha512(raw).digest()).decode()!=expected:
        raise ValueError("npm digest mismatch")
    return raw


def unpack(kind,name,data):
    if kind=="python":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for item in z.infolist():
                if item.is_dir():
                    continue
                if stat.S_ISLNK(item.external_attr>>16) or item.file_size>MAX_DOWNLOAD:
                    raise ValueError("unsupported wheel entry")
                if item.filename.endswith(".pth") or ".data/" in item.filename:
                    raise ValueError("wheel requires installation")
                yield item.filename,z.read(item)
    else:
        with tarfile.open(fileobj=io.BytesIO(data),mode="r|gz") as tar:
            for item in tar:
                if item.isdir():
                    continue
                if (not item.isfile() or not item.name.startswith("package/") or
                        item.size>MAX_DOWNLOAD or item.linkname):
                    raise ValueError("unsupported npm entry")
                yield name+"/"+item.name[8:],tar.extractfile(item).read()


def restore(repo,kind,root,abort):
    text=manifest(repo,kind)
    if repository.digest(text)!=repo["locks"][kind]["hash"]:
        raise ValueError("lock changed")
    root.mkdir()
    total=downloaded=count=0
    for name,source,expected in packages(kind,text):
        if abort():
            raise InterruptedError()
        data=archive(kind,name,source,expected)
        downloaded+=len(data)
        if downloaded>256*1024*1024:
            raise ValueError("download limit")
        for path,body in unpack(kind,name,data):
            total+=len(body)
            count+=1
            if total>512*1024*1024 or count>30000:
                raise ValueError("unpacked limit")
            if not all(re.fullmatch(r"[\w@.+ -]+",k) and not k.endswith((" ","."))
                       and not re.match(r"^(con|nul|prn|aux|com\d|lpt\d)(\.|$)",k,re.I) for k in path.split("/")):
                raise ValueError("invalid package path")
            f=root/path
            if not f.resolve().is_relative_to(root):
                raise ValueError("path escape")
            f.parent.mkdir(parents=True,exist_ok=True)
            with f.open("xb") as out:
                out.write(body)
