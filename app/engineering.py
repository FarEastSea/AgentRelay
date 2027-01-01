"""Offline build and test pipelines. Only the owner selects dependencies and commands."""
import io
import os
import stat
import zipfile
from pathlib import Path
from itertools import chain

import isolated_run
import repository
import locked_packages


def files(root,limit,abort,dependencies=False):
    """Never follow links out of a dependency or product directory."""
    total=0
    count=0
    def walk(folder):
        nonlocal count,total
        for path in sorted(folder.iterdir()):
            if path.name.startswith(".") or path.name=="__pycache__":
                continue
            st=path.lstat()
            if stat.S_ISLNK(st.st_mode) or getattr(st,"st_file_attributes",0)&1024:
                raise ValueError("Linked directory or file")
            if stat.S_ISDIR(st.st_mode):
                yield from walk(path)
                continue
            if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1:
                raise ValueError("Unexpected file")
            name=path.relative_to(root).as_posix()
            if dependencies:
                if path.suffix.lower() in {".pth",".pyc",".exe",".cmd",".bat",".ps1",".pem",".key",".pfx"}:
                    continue
            elif not repository.safe(name):
                raise ValueError("Unsafe product name")
            total+=st.st_size
            count+=1
            if total>limit or count>30000:
                raise ValueError("Step file budget exceeded")
            if count%256==0 and abort():
                raise InterruptedError()
            yield name,path.read_bytes()
    if root.resolve(strict=True)!=root or not repository.normal(root):
        raise ValueError("Invalid directory")
    yield from walk(root)


def collect(root):
    return {"dist/"+k:v for k,v in files(root,32*1024*1024,lambda:False)}


def dependencies(repo,entry,abort):
    key="python_deps" if entry.endswith(".py") else "node_deps"
    if not repo.get(key):
        return ()
    relative=".venv/Lib/site-packages" if key=="python_deps" else "node_modules"
    path=repository.checked_root(repo)
    for part in relative.split("/"):
        path=path/part
        if not repository.normal(path):
            raise ValueError("Missing dependencies")
    return files(path,512*1024*1024,abort,True)


def execute(repo,abort):
    build=repo.get("build")
    entry=repo["entry"]
    if (not build and not repo.get("node_deps") and not repo.get("python_deps")
            and not repo.get("locks") and not repo.get("checks") and repo.get("mode","script")=="script"):
        return isolated_run.execute(repository.sources(repo),entry,abort)
    results=[]
    products={}
    # Pin sources once so tests cannot accidentally verify a different working tree.
    import tempfile
    with tempfile.TemporaryDirectory(prefix="relay-source-") as folder:
        root=Path(folder).resolve()/"source"
        root.mkdir()
        paths=[]
        for name,data in repository.sources(repo):
            if len(paths)%256==0 and abort():
                raise InterruptedError()
            dest=root/name
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(data)
            paths.append(name)
        plans=[("build",p) for p in repo.get("prepare",[])]
        plans.extend([("build",build),("test",entry)])
        plans.extend(("check",p) for p in repo.get("checks",[]))
        staged={}
        for kind,path in plans:
            if not path:
                continue
            if abort():
                raise InterruptedError()
            sources=((name,(root/name).read_bytes()) for name in paths)
            try:
                if kind=="build" and path==build and repo.get("native"):
                    import native_build
                    result,products=native_build.build(root,paths,products,repo["native"],abort)
                    results.append(dict(kind=kind,**result))
                    if result["code"]:
                        break
                    continue
                language="python" if path.endswith(".py") else "node"
                if language not in staged:
                    dep_root=root.parent/language
                    if language in repo.get("locks",{}):
                        locked_packages.restore(repo,language,dep_root,abort)
                    else:
                        dep_root.mkdir()
                        for name,body in dependencies(repo,path,abort):
                            target=dep_root/name
                            target.parent.mkdir(exist_ok=True,parents=True)
                            target.write_bytes(body)
                    staged[language]=dep_root
                outputs={} if kind=="build" else None
                result=isolated_run.execute(chain(sources,products.items()),path,abort,
                    mode=repo.get("mode","script") if kind=="test" else "script",
                    deps=files(staged[language],512*1024*1024,abort,True),products=outputs,**({"_native":True} if repo.get("native") and language=="python" else {}))
                if outputs is not None:
                    products=outputs
            except (OSError,ValueError,RuntimeError,KeyError,zipfile.BadZipFile) as exc:
                reason=str(exc)[:120] if type(exc)==ValueError else type(exc).__name__
                result=dict(entry=path,code=125,output="隔离步骤不可用，请检查锁文件、依赖与入口 "+reason)
            results.append(dict(kind=kind,**result))
            if result["code"]:
                break
    output="\n".join(f"[{r['kind']} {r['entry']} exit {r['code']}]\n{r['output']}" for r in results)[-12000:]
    summary=dict(entry=entry,code=results[-1]["code"],output=output,
                 steps=[{k:v for k,v in r.items() if k!="output"} for r in results])
    if products and not summary["code"]:
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,"w",zipfile.ZIP_DEFLATED) as z:
            for name,data in products.items():
                z.writestr(name,data)
        summary["_artifact"]=stream.getvalue()
        summary["count"]=len(products)
    return summary
