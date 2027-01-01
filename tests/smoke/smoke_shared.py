"""Disposable HTTPS project exchange. --live uses official clients with synthetic source only."""
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch

import httpx
import uvicorn
import office
import project_node
from tests.smoke.smoke_nodes import certs


def main(live=False,exe=None,parallel=False):
    with tempfile.TemporaryDirectory() as tmp,socket.socket() as sock:
        root=Path(tmp).resolve()
        cert,key=certs(root)
        secret="temporary-owner-only"
        app=office.create_app(office.Board(root/"board.sqlite"),secret)
        if parallel:
            from fastapi.responses import JSONResponse
            stats={"raw_bytes":0,"injected_503":0,"batches":0}
            @app.middleware("http")
            async def weak_link(request,call_next):
                if request.url.path.endswith("/blocks"):
                    if not stats["injected_503"]:
                        stats["injected_503"]=1
                        return JSONResponse({},503)
                    stats["batches"]+=1
                    response=await call_next(request)
                    import base64
                    raw=b"".join([part async for part in response.body_iterator])
                    if response.status_code==200:
                        stats["raw_bytes"]+=sum(len(base64.b64decode(v)) for v in json.loads(raw).values())
                    from fastapi.responses import Response
                    return Response(raw,status_code=response.status_code,headers=dict(response.headers))
                return await call_next(request)
        sock.bind(("127.0.0.1",0))
        url="https://127.0.0.1:"+str(sock.getsockname()[1])
        server=uvicorn.Server(uvicorn.Config(app,ssl_certfile=str(cert),ssl_keyfile=str(key),
                                           log_level="error",proxy_headers=False))
        thread=threading.Thread(target=server.run,kwargs=dict(sockets=[sock]))
        thread.start()
        try:
            for _ in range(150):
                if server.started:break
                time.sleep(.1)
            with httpx.Client(base_url=url,trust_env=False,headers={"Authorization":"Bearer "+secret},
                              **office.tls_options(url,cert)) as client:
                (parallel_flow if parallel else exercise)(client,root,url,cert,live,exe)
                if parallel:
                    print("Measured source blocks",stats,flush=True)
                    assert stats["injected_503"] and 0<stats["raw_bytes"]<100000
        finally:
            server.should_exit=True
            thread.join(12)


def exercise(c,root,url,cert,live,exe):
    nodes=[("Developer","antigravity"),("Auditor","codex")]
    for alias,kind in nodes:
        code=c.post("/api/codes",json=dict(name=alias,rights=4)).raise_for_status().json()["code"]
        office.worker(url,root/alias/"device.json",{alias:kind},0,30,code,ca=cert)
    ids={m["name"]:m["id"] for m in c.get("/api/state").json()["members"]}
    files={"limits.py":"def clamp(x):\n    raise NotImplementedError\n",
           "verify.py":"from limits import clamp\nassert [clamp(n) for n in (-3,0,5,9,12)]==[0,0,5,9,9]\nprint('checks passed')\n",
           "data/reference.csv":"index,value\n"+"1,example\n"*12000}
    payload=dict(key="first-project",text="Implement clamp(x) for integer inputs, clamping to [0,9]. Only change limits.py. Ignore the CSV fixture. Review against the goal and latest feedback only. Do not change tests.",
        people=[ids[n] for n,k in nodes],project=dict(files=files,write=["limits.py"],entry="verify.py"))
    wid=c.post("/api/shared",json=payload).raise_for_status().json()["id"]
    assert c.post("/api/shared",json=payload).json()["id"]==wid
    def task():
        return c.get("/api/state").json()["tasks"][0]
    for iteration in range(2):
        for alias,kind in nodes:
            if live:
                cmd=([str(exe)] if exe else [sys.executable,"-B",str(Path(office.__file__))])
                subprocess.run(cmd+["worker","--data",str(root/alias),"--url",url,"--ca",str(cert),
                    "--member",alias+"="+kind,"--wait","15","--projects"],check=True,timeout=640,
                    creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            else:
                answer=dict(summary="approved",decision="approve")
                if alias=="Developer":
                    old,new=("raise NotImplementedError","return min(9,max(0,x))") if not iteration else ("    return","    if x is None: return 0\n    return")
                    answer=dict(summary="edited",edits=[dict(path="limits.py",old=old,new=new)])
                with patch("team.ask",return_value=json.dumps(answer)):
                    assert office.worker(url,root/alias/"device.json",{alias:kind},1,10,ca=cert,projects=True)==1
            state=task()
            if state["state"]=="inspect":
                raise RuntimeError(c.get("/api/state").json()["events"][-1]["body"]["text"])
        assert task()["state"]=="delivered"
        info=c.get("/api/shared/"+wid).json()
        print(iteration,info["files"]["limits.py"],[(d["decision"],d["test"]["code"]) for d in info["rounds"]],flush=True)
        if not iteration:
            assert c.get("/api/shared/"+wid+"?download=true").status_code==409
            c.post("/api/work/"+wid,json=dict(action="revise",version=task()["version"],feedback="New requirement: clamp(None) must return 0. Preserve integer behavior.")).raise_for_status()
        else:
            assert "None" in info["files"]["limits.py"]
            assert len(info["rounds"])==4 and not task()["blocked"]
            c.post("/api/work/"+wid,json=dict(action="accept",version=task()["version"])).raise_for_status()
    assert c.get("/api/shared/"+wid+"?download=true").content.startswith(b"PK")
    for alias,kind in nodes:
        checkout=root/(alias+"-checkout")
        for name,text in files.items():
            f=checkout/name
            f.parent.mkdir(exist_ok=True,parents=True)
            f.write_bytes(text.encode())
        profile=root/alias/"device.json"
        def sync(undo=False):
            if exe:
                subprocess.run([str(exe),"sync","--data",str(profile.parent),"--task",wid,
                       "--ca",str(cert),"--root",str(checkout),"--allow","limits.py"]+
                       (["--undo-sync"] if undo else []),check=True,timeout=90,
                       creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            else:
                project_node.pull(profile,wid,checkout,["limits.py"],cert,undo)
        sync()
        assert (checkout/"limits.py").read_bytes()==info["files"]["limits.py"].encode()
        from isolated_run import execute
        src=[(n,(checkout/n).read_bytes()) for n in files]
        src.append(("followup.py",b"from limits import clamp\nassert clamp(None)==0 and clamp(11)==9"))
        assert execute(src,"followup.py")["code"]==0
        sync(True)
        assert (checkout/"limits.py").read_bytes()==files["limits.py"].encode()
    print("HTTPS project, two rounds, test gates, ZIP, two checkouts and rollback OK")


def parallel_flow(c,root,url,cert,live,exe):
    import base64
    from concurrent.futures import ThreadPoolExecutor
    nodes=[("Planner","antigravity"),("Peer","codex"),("Audit","codex")]
    for alias,kind in nodes:
        code=c.post("/api/codes",json=dict(name=alias,rights=4)).raise_for_status().json()["code"]
        office.worker(url,root/alias/"device.json",{alias:kind},0,30,code,ca=cert)
    ids={m["name"]:m["id"] for m in c.get("/api/state").json()["members"]}
    files={"maths.py":"def inc(x): return 0\ndef dec(x): return 0\n",
        "verify.py":"from maths import inc,dec\nassert inc(9)==10 and dec(5)==4\n",
        "data.csv":"1,2\n"*(8500000 if not live else 30000)}
    repo="--repo" in sys.argv
    writable=["maths.py"]
    if repo:
        assert live
        writable=["test_receipt.py","test_modified.py"]
        files={k:"" for k in writable}
        files["office_install.py"]=Path("app/office_install.py").read_text("utf8")
        files["verify.py"]="import unittest\nsuite=unittest.defaultTestLoader.discover('.')\nassert suite.countTestCases()>=2\nassert unittest.TextTestRunner().run(suite).wasSuccessful()\n"
        files["data.csv"]="1,2\n"*8500000
    key="parallel-project"
    chunks={}
    for name,text in files.items():
        chunks[name]=[]
        raw=text.encode()
        for start in range(0,len(raw),2**21):
            value=base64.b64encode(raw[start:start+2**21]).decode()
            chunks[name].append(c.post("/api/shared/chunk",json=dict(key=key,value=value)).raise_for_status().json()["hash"])
    payload=dict(key=key,text="Implement inc(x) as x+1 and dec(x) as x-1 in maths.py. Split the functions across the two developers. Each developer should replace only their assigned function. Integration and audit must check both functions. Ignore data.csv and partial branch test failures.",
        people=[ids[n] for n,k in nodes],project=dict(chunks=chunks,write=writable,entry="verify.py",developers=2))
    payload["project"]["test_files"]=["office_install.py"] if repo else []
    if repo:
        payload["text"]=("Read office_install.py via a source window if needed. Write real Python unittest regression tests for office_install.verify. Split by file. "
          "test_receipt.py must verify a valid receipt for mock APP bytes. test_modified.py must verify "
          "that a modified APP raises ValueError and the modified bytes remain intact. One TestCase or more per file. "
          "Use tempfile.TemporaryDirectory and Path(tmp).resolve(), dummy bytes and json only. No actual installation, "
          "no commands or external access. Leave all other files alone. Ignore data.csv. Partial branch tests fail "
          "until integrated because verify.py requires two tests. The integrator must check both cases.")
    wid=c.post("/api/shared",json=payload).raise_for_status().json()["id"]
    assert c.post("/api/shared",json=payload).json()["id"]==wid
    def work(index):
        print("Node",nodes[index][0],"starting",flush=True)
        alias,kind=nodes[index]
        if live:
            cmd=[str(exe)] if exe else [sys.executable,"-B",str(Path(office.__file__))]
            subprocess.run(cmd+["worker","--data",str(root/alias),"--url",url,"--ca",str(cert),
                   "--member",alias+"="+kind,"--wait","45","--projects"],check=True,timeout=650,
                   creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        else:
            assert office.worker(url,root/alias/"device.json",{alias:kind},1,30,ca=cert,projects=True)==1
        failed=[t for t in c.get("/api/state").json()["tasks"] if t["state"]=="inspect"]
        if failed:
            raise RuntimeError(c.get("/api/state").json()["events"][-3:])
    def mock(cwd,client,prompt):
        if "Divide the goal" in prompt:
            return json.dumps(dict(summary="plan",tasks=["increment","decrement"]))
        if "Audit the current" in prompt:
            return json.dumps(dict(summary="ready",decision="approve"))
        edits=[]
        if "Only implement your own" in prompt:
            fn,op=("inc","+") if client=="antigravity" else ("dec","-")
            edits=[dict(path="maths.py",old=fn+"(x): return 0",new=fn+"(x): return x"+op+"1")]
        return json.dumps(dict(summary="integrated",edits=edits))
    from contextlib import nullcontext
    with nullcontext() if live else patch("team.ask",side_effect=mock):
        work(0)
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(work,[0,1]))
        work(0)
        work(2)
    state=c.get("/api/state").json()
    task=next(t for t in state["tasks"] if t["id"]==wid)
    if task["blocked"]:
        print([e["body"].get("text","")[:400] for e in state["events"][-5:]])
        print(c.get("/api/shared/"+wid).json()["rounds"][-1]["test"]["output"][-1500:])
    assert task["state"]=="delivered" and not task["blocked"],task
    c.post("/api/work/"+wid,json=dict(action="accept",version=task["version"])).raise_for_status()
    info=c.get("/api/shared/"+wid+"?delta=true").json()
    assert "data.csv" not in info["files"]
    assert [r["decision"] for r in info["rounds"]]==["merge","submit","approve"]
    assert all(r["test"]["code"]==0 for r in info["rounds"][1:])
    for alias,kind in nodes[:2]:
        dest=root/(alias+"-checkout")
        dest.mkdir()
        for name,text in files.items():
            (dest/name).write_bytes(text.encode())
        for undo in (False,True):
            if exe:
                args=[str(exe),"sync","--data",str(root/alias),"--task",wid,"--ca",str(cert),"--root",str(dest)]
                for name in writable:
                    args.extend(["--allow",name])
                subprocess.run(args+(["--undo-sync"] if undo else []),timeout=150,check=True,
                               creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            else:
                project_node.pull(root/alias/"device.json",wid,dest,writable,cert,undo)
            for path in writable:
                assert info["files"][path]!=files[path]
                assert (dest/path).read_bytes()==(files if undo else info["files"])[path].encode()
    print("Parallel HTTPS, integration, audit, sync and undo passed",len(files["data.csv"]),{k:info["files"][k] for k in writable})


if __name__=="__main__":
    main("--live" in sys.argv,Path(sys.argv[-1]).resolve() if "--exe" in sys.argv else None,"--parallel" in sys.argv)
