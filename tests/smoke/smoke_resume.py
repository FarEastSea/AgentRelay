"""Restart sync against a temporary HTTPS board after a sustained 503 outage."""
from pathlib import Path
import json
import socket
import subprocess
import sys
import tempfile
import threading
import time

from fastapi.responses import JSONResponse,Response
import uvicorn
import office
from shared_project import BLOCK
from tests.smoke.smoke_nodes import certs


def exercise(root,exe):
    db=office.Board(root/"board.sqlite")
    token=db.pair(db.pair_code("tester"),{"Writer":"codex","Reviewer":"antigravity"})
    ids={m["name"]:m["id"] for m in db.snapshot()["members"]}
    original="initial\n"
    final="".join(f"{i:04}"+("x"*(BLOCK-5))+"\n" for i in range(48))
    wid=db.submit("restart","transfer only",[ids["Writer"],ids["Reviewer"]],
        project=dict(files={"data.csv":original},entry="",write=["data.csv"]))
    for i in range(2):
        job=db.claim(token,projects=True,stream=True)
        db.finish(token,wid,job["lease"],"fixture",project=dict(base=job["project"]["head"],
            changes={} if i else {"data.csv":final},test=None,decision="approve" if i else "submit"))
    db.resolve(wid,"accept",2)
    app=office.create_app(db,"temporary-owner-only")
    sent=[]
    failures=[]
    down=True

    @app.middleware("http")
    async def outage(request,call_next):
        if not request.url.path.endswith("/blocks"):
            return await call_next(request)
        if sent and down:
            failures.append(503)
            return JSONResponse({},503)
        response=await call_next(request)
        body=b"".join([part async for part in response.body_iterator])
        if response.status_code==200:
            sent.extend(json.loads(body))
        return Response(body,status_code=response.status_code,headers=dict(response.headers))

    cert,key=certs(root)
    folder=root/"device"
    checkout=root/"checkout"
    checkout.mkdir()
    file=checkout/"data.csv"
    file.write_bytes(original.encode())
    def run(*args):
        cmd=[str(exe)] if exe else [sys.executable,"-B",str(Path(office.__file__))]
        return subprocess.run(cmd+list(args),capture_output=True,timeout=150,
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    sync=["sync","--data",str(folder),"--task",wid,"--root",str(checkout),"--allow","data.csv","--ca",str(cert)]
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        office.write_private(folder/"device.json",dict(url="https://127.0.0.1:"+str(sock.getsockname()[1]),token=token))
        server=uvicorn.Server(uvicorn.Config(app,ssl_certfile=str(cert),ssl_keyfile=str(key),proxy_headers=False,log_level="error"))
        thread=threading.Thread(target=server.run,kwargs=dict(sockets=[sock]))
        thread.start()
        try:
            for _ in range(200):
                if server.started:break
                time.sleep(.05)
            assert server.started
            first=run(*sync)
            assert first.returncode and len(failures)==5 and len(sent)==16,(first.returncode,len(failures),len(sent))
            assert file.read_bytes()==original.encode() and not list(folder.glob("sync-*.json"))
            down=False
            assert run(*sync).returncode==0
            assert len(sent)==len(set(sent))==48 and file.read_bytes()==final.encode()
        finally:
            server.should_exit=True
            thread.join(12)
    assert run("clear-cache","--data",str(folder)).returncode==0
    assert run(*sync,"--undo-sync").returncode==0
    assert file.read_bytes()==original.encode() and not list(folder.glob("sync-*.json"))
    print("HTTPS recovery OK: 16 blocks, 5 failures, new process, 32 remaining blocks, no duplicates, offline rollback")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(tmp).resolve(),Path(sys.argv[1]).resolve() if len(sys.argv)>1 else None)
