"""Explicit live test: three paid official CLI calls, temporary local board."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import secrets
import socket
from tempfile import TemporaryDirectory
import threading
import time
import uvicorn
import httpx
from office import Board,create_app,worker


def check(root):
    secret=secrets.token_urlsafe(24)
    board=Board(root/"office.db")
    server=uvicorn.Server(uvicorn.Config(create_app(board,secret),log_level="error",proxy_headers=False))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        url="http://127.0.0.1:"+str(sock.getsockname()[1])
        thread=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(.05)
            with httpx.Client(base_url=url,headers={"Authorization":"Bearer "+secret},trust_env=False) as c:
                with ThreadPoolExecutor(max_workers=2) as pool:
                    workers=[]
                    for name,members,rounds in [("one",{"A":"workbuddy","C":"antigravity"},2),
                                                 ("two",{"B":"codex"},1)]:
                        code=c.post("/api/codes",json={"name":name}).raise_for_status().json()["code"]
                        workers.append(pool.submit(worker,url,root/name,members,rounds,240,code))
                    for _ in range(50):
                        people={m["name"]:m["id"] for m in c.get("/api/state").json()["members"]}
                        if len(people)==3:
                            break
                        time.sleep(.2)
                    args=dict(key="demo1",text="Draft a two-line public workshop notice. Include Thursday 14:00 and Room 7. Keep responses under 60 words.",people=[people[n] for n in "ABC"])
                    wid=c.post("/api/submit",json=args).raise_for_status().json()["id"]
                    assert wid==c.post("/api/submit",json=args).json()["id"]
                    for f in workers:
                        print("turns",f.result(),flush=True)
                snapshot=c.get("/api/state").json()
                for e in snapshot["events"]:
                    if e["kind"] in ("deliver","failure"):
                        print(e["body"]["text"][:250],flush=True)
                assert snapshot["tasks"][0]["state"]=="delivered"
                assert len([e for e in snapshot["events"] if e["kind"]=="deliver"])==3
        finally:
            server.should_exit=True
            thread.join(5)


if __name__=="__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
