"""Two bundled coordinators, independent ports, no models or GUI."""
from contextlib import ExitStack,contextmanager
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import httpx
import psutil
import worlds


@contextmanager
def start(base,world):
    exe=Path("artifacts/lab/AgentRelayOffice.exe").resolve()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    proc=subprocess.Popen([exe,"serve","--world",world,"--data",base,"--port",str(port)],
                          cwd=base,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        owner=worlds.folder(base,world)/"owner.json"
        with httpx.Client(base_url=f"http://127.0.0.1:{port}",trust_env=False,timeout=5) as c:
            for _ in range(300):
                if proc.poll() is not None:
                    raise RuntimeError("Coordinator stopped")
                if owner.exists():
                    c.headers["Authorization"]="Bearer "+json.loads(owner.read_text())
                    try:
                        response=c.get("/api/state")
                        if response.raise_for_status().json()["world"]==world:
                            break
                    except httpx.ConnectError:
                        pass
                time.sleep(.2)
            else:
                raise TimeoutError(world)
            yield c
    finally:
        if proc.poll() is None:
            children=psutil.Process(proc.pid).children()
            for child in children:
                if Path(child.exe())==exe:
                    child.terminate()
            if not children:
                proc.terminate()
            proc.wait(timeout=20)


def single():
    with tempfile.TemporaryDirectory() as folder:
        with start(Path(folder),"default") as manager, ExitStack() as stack:
            def join(name):
                token=manager.post("/api/worlds",json=dict(action="create",name=name)).raise_for_status().json()["token"]
                return stack.enter_context(httpx.Client(base_url=manager.base_url,trust_env=False,
                    headers={"Authorization":"Bearer "+token,"X-AgentRelay-World":name}))
            a,b=join("home"),join("lab")
            assert a.get("/api/state").json()["world"]=="home"
            assert b.get("/api/state").json()["world"]=="lab"
            for x,y in ((a,b),(b,a),(a,manager)):
                assert x.get("/api/state",headers={"Authorization":y.headers["Authorization"]}).status_code==403
            a.post("/api/submit",json=dict(text="only home",key="unique",people=[])).raise_for_status()
            assert "only home" in a.get("/api/state").text and "only home" not in b.get("/api/state").text
            code=a.post("/api/codes",json=dict(name="device",rights=1)).raise_for_status().json()["code"]
            data=dict(code=code,members={"Alex":"codex"})
            assert b.post("/api/pair",json=data).status_code==403
            token=a.post("/api/pair",json=data).raise_for_status().json()["token"]
            device={"Authorization":"Bearer "+token}
            assert b.get("/api/notes",headers=device).status_code==403
            assert a.get("/api/notes",headers=device).status_code==200
            assert a.post("/api/claim",headers=device,json={}).status_code==403
            revoked=a.get("/api/state").json()["devices"][0]["id"]
            a.post("/api/revoke/"+revoked,json={}).raise_for_status()
            assert a.get("/api/notes",headers=device).status_code==403
            reconnect=a.post("/api/rejoin/"+revoked,json=dict(rights=4)).raise_for_status().json()["code"]
            next_token=a.post("/api/pair",json=dict(code=reconnect,members={"Alex":"codex"})).raise_for_status().json()["token"]
            assert a.get("/api/notes",headers={"Authorization":"Bearer "+next_token}).status_code==403
            assert a.post("/api/claim",headers={"Authorization":"Bearer "+next_token},json={}).status_code==200
            state=a.get("/api/state").json()["studio"]["world"]
            a.post("/api/world",json=dict(revision=state["revision"],rate=0)).raise_for_status()
            assert b.get("/api/state").json()["studio"]["world"]["rate"]!=0
        archive=Path(folder)/"recovery.relay"
        exe=Path("artifacts/lab/AgentRelayOffice.exe").resolve()
        for action,world in [("backup","home"),("restore","clone")]:
            subprocess.run([exe,action,"--world",world,"--data",folder,"--archive",archive],
                           check=True,timeout=90,creationflags=subprocess.CREATE_NO_WINDOW)
        with start(Path(folder),"default") as manager:
            assert set(manager.get("/api/worlds").json()["worlds"])=={"home","lab","default"}
            proof=json.loads((Path(folder)/"worlds/clone/owner.json").read_text())
            manager.post("/api/worlds",json=dict(action="attach",name="clone",proof=proof)).raise_for_status()
            hdr={"X-AgentRelay-World":"clone","Authorization":"Bearer "+proof}
            assert "only home" in manager.get("/api/state",headers=hdr).text
            assert manager.post("/api/claim",json={},headers={**hdr,"Authorization":"Bearer "+next_token}).status_code==403
            print("Single EXE, three worlds, credentials, permissions, reconnect, clocks, restart, backup and independent restore OK")


def main():
    with tempfile.TemporaryDirectory() as folder,ExitStack() as stack:
        a,b=[stack.enter_context(start(Path(folder),k)) for k in ("home","lab")]
        for x,y in ((a,b),(b,a)):
            assert x.get("/api/state",headers={"Authorization":y.headers["Authorization"]}).status_code==403
        a.post("/api/submit",json=dict(text="only home",key="unique",people=[])).raise_for_status()
        assert "only home" in a.get("/api/state").text and "only home" not in b.get("/api/state").text
        code=a.post("/api/codes",json=dict(name="device")).raise_for_status().json()["code"]
        data=dict(code=code,members={"Alex":"codex"})
        assert b.post("/api/pair",json=data).status_code==403
        token=a.post("/api/pair",json=data).raise_for_status().json()["token"]
        assert b.get("/api/notes",headers={"Authorization":"Bearer "+token}).status_code==403
        state=a.get("/api/state").json()["studio"]["world"]
        a.post("/api/world",json=dict(revision=state["revision"],rate=0)).raise_for_status()
        assert b.get("/api/state").json()["studio"]["world"]["rate"]!=0
        print("Two EXE worlds, owner/pair/device rejection, independent messages and clocks OK")


if __name__=="__main__":
    import sys
    single() if "--single" in sys.argv else main()
