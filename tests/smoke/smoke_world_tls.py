"""One coordinator and two worker processes over real loopback TLS, no model accounts."""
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

from office import create_app,worker,tls_options,Board
from tests.smoke.smoke_nodes import certs


def node(root,alias,url,live=False):
    profile=root/alias/"device.json"
    if live:
        client="antigravity" if alias=="Alpha" else "codex"
        assert worker(url,profile,{alias:client},1,60,ca=root/"test.crt",remote_world="lab")==1
        return
    def simulated(job):
        assert job["member"]==alias
        if alias=="Beta":
            assert job["history"]==["Alpha draft"]
        return alias+" draft",False
    with patch("office.execute",side_effect=simulated) as fn:
        assert worker(url,profile,{alias:"codex"},1,20,ca=root/"test.crt",remote_world="lab")==1
        fn.assert_called_once()


def serve(root,live=False):
    cert,key=certs(root)
    secret="temporary-test-manager"
    app=create_app(Board(root/"office.sqlite3"),secret)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        url="https://127.0.0.1:"+str(sock.getsockname()[1])
        server=uvicorn.Server(uvicorn.Config(app,log_level="error",proxy_headers=False,ws="none",
            ssl_certfile=str(cert),ssl_keyfile=str(key)))
        thread=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            for _ in range(250):
                if server.started:
                    break
                time.sleep(.05)
            assert server.started
            with httpx.Client(base_url=url,trust_env=False,**tls_options(url,cert)) as admin:
                admin.headers["Authorization"]="Bearer "+secret
                sub=admin.post("/api/worlds",json=dict(action="create",name="lab")).raise_for_status().json()
                admin.headers.update({"Authorization":"Bearer "+sub["token"],"X-AgentRelay-World":"lab"})
                for alias in ["Alpha","Beta"]:
                    code=admin.post("/api/codes",json=dict(name=alias,rights=4)).raise_for_status().json()["code"]
                    client="antigravity" if alias=="Alpha" and live else "codex"
                    worker(url,root/alias/"device.json",{alias:client},0,10,code,ca=cert,remote_world="lab")
                members=admin.get("/api/state").raise_for_status().json()["members"]
                ids={m["name"]:m["id"] for m in members}
                admin.post("/api/submit",json=dict(key="world1",text="仅依据文字给出两条检查整数加法实现的验收用例，各含输入与期望结果。一条含负数，一条含零。审核者核对计算和覆盖范围。不要调用工具。",people=[ids["Alpha"],ids["Beta"]])).raise_for_status()
                for alias in ["Alpha","Beta"]:
                    subprocess.run([sys.executable,"-B","-m","tests.smoke.smoke_world_tls","node",str(root),alias,url,str(int(live))],check=True,timeout=230,
                                   creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                state=admin.get("/api/state").raise_for_status().json()
                assert state["tasks"][0]["state"]=="delivered"
                if live:
                    answers=[e["body"]["text"] for e in state["events"] if e["kind"]=="deliver"]
                    assert len(answers)==2
                    print(json.dumps(answers,ensure_ascii=False))
                device=state["devices"][0]
                admin.post("/api/revoke/"+device["id"],json={}).raise_for_status()
                token=json.loads((root/device["name"]/"device.json").read_text())["token"]
                assert admin.post("/api/claim",json={},headers={"Authorization":"Bearer "+token}).status_code==403
                admin.headers.update({"Authorization":"Bearer "+secret,"X-AgentRelay-World":"default"})
                assert admin.get("/api/state").json()["tasks"]==[]
                print("HTTPS child world, separate worker processes, handoff, revocation OK")
        finally:
            server.should_exit=True
            thread.join(8)
            assert not thread.is_alive()


if __name__=="__main__":
    if len(sys.argv)==1 or sys.argv[1:]==["--live"]:
        with tempfile.TemporaryDirectory() as tmp:
            serve(Path(tmp),"--live" in sys.argv)
    else:
        node(Path(sys.argv[2]),sys.argv[3],sys.argv[4],sys.argv[5]=="1")
