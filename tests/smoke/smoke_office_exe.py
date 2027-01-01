"""Test bundled server, with no browser, login profile or external model calls."""
import json
import asyncio
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import psutil


async def check_bridge(exe,folder):
    from mcp import ClientSession,StdioServerParameters
    from mcp.client.stdio import stdio_client
    params=StdioServerParameters(command=str(exe),args=["mcp","--data",str(folder)])
    async with asyncio.timeout(50):
        async with stdio_client(params) as streams,ClientSession(*streams) as session:
            await session.initialize()
            r=await session.call_tool("read_whiteboard",{"after":0})
            assert not r.is_error and "Hello" in r.content[0].text
            r=await session.call_tool("post_whiteboard",{"text":"MCP reply","request_id":"test1"})
            assert not r.is_error


def check(root):
    exe=Path("artifacts", "lab","AgentRelayOffice.exe").resolve()
    if "--runtime" in sys.argv:
        result=subprocess.run([exe,"check-runtime"],cwd=root,timeout=65,
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                              creationflags=subprocess.CREATE_NO_WINDOW)
        print(result.stdout.decode("utf-8",errors="replace"),flush=True)
        result.check_returncode()
    if "--commons" in sys.argv:
        from office_store import Board
        from initiative import Studio
        db=Board(root/"office.sqlite3")
        studio=Studio(db)
        names=["codex","workbuddy"]
        token=db.pair(db.pair_code("test"),{n:n for n in names})
        studio.change("start",token,names,mode="living",files={"src/main.py":"pass\n"})
        studio.change("stop")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=str(sock.getsockname()[1])
    url="http://127.0.0.1:"+port
    err_log=root/"server-err.log"
    with err_log.open("wb") as err_file:
        proc=subprocess.Popen([exe,"serve","--data",root,"--port",port],cwd=root,
                              stderr=err_file,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(120):
            if proc.poll() is not None:
                detail=err_log.read_text("utf-8",errors="replace")[-3000:] if err_log.exists() else ""
                raise RuntimeError("Packaged process exited "+str(proc.returncode)+"\n"+detail)
            try:
                if b"AgentRelay" in urllib.request.urlopen(url,timeout=1).read():
                    break
            except OSError:
                time.sleep(.25)
        secret=json.loads((root/"owner.json").read_text("utf8"))
        def call(path,body=None):
            req=urllib.request.Request(url+"/api/"+path,headers={
                "Authorization":"Bearer "+secret,"Content-Type":"application/json"},
                data=None if body is None else json.dumps(body).encode())
            return json.load(urllib.request.urlopen(req,timeout=5))
        assert call("state")["local"]["running"] is False
        clock=call("state")["studio"]["world"]
        stopped=call("world",dict(revision=clock["revision"],rate=0))
        assert stopped["rate"]==0
        if "--circle" in sys.argv:
            assert "--commons" in sys.argv
            fresh=call("studio",dict(action="start",clients=["antigravity","codex"],mode="living",social=True,budget=4))
            rid=fresh["projects"][0]["id"]
            for _ in range(2):
                call("circle",dict(room=rid,key="same-request",text="hello"))
            state=call("state")["studio"]
            assert state["left"]==4 and len(state["projects"][0]["community"]["inbox"])==1
            call("studio",dict(action="pause"))
            grant=dict(room=rid,alias="codex",provider="ollama",model="offline-test",
                       scope="brief",summary="synthetic",version=0)
            s=call("model-access",grant)
            assert s["projects"][0]["selected"]["codex"]=="ollama"
            grant.update(scope="off",version=1)
            s=call("model-access",grant)
            assert s["left"]==4 and not s["projects"][0]["selected"]
            print("Packaged model grant and revocation OK")
            call("studio",dict(action="stop"))
            print("Frozen social room and deduplicated owner note OK")
        assert call("world",dict(revision=stopped["revision"],rate=1))["rate"]==1
        config=call("person?alias=codex")
        profile=dict(config["default"],name="Ada",write=False,follow=True,portable="")
        changed=call("person",dict(version=config["version"],alias="codex",value=profile))
        assert changed["profiles"]["codex"]["name"]=="Ada"
        old=call("person?alias=codex")["history"][1]
        reset=call("person",dict(version=changed["version"],alias="codex",value={},restore=old["seq"]))
        assert reset["profiles"]["codex"]["name"]==""
        print("Bundled profile save, rollback, pause and resume OK")
        if "--commons" in sys.argv:
            import io,zipfile
            assert call("state")["studio"]["status"]=="stopped"
            room=next(p for p in call("creations")["items"] if not p.get("community"))
            req=urllib.request.Request(url+"/api/project/"+room["id"]+"/0",
                                       headers={"Authorization":"Bearer "+secret})
            data=urllib.request.urlopen(req,timeout=5).read()
            assert zipfile.ZipFile(io.BytesIO(data)).read("src/main.py")==b"pass\n"
            print("Bundled project archive and export OK")
        else:
            assert call("state")["studio"]["status"]=="off"
            assert call("creations")=={"items":[],"more":False}
        if "--initiative" in sys.argv:
            # This opt-in integration test sets only scope and budget. Do not seed any topic.
            assert not call("state")["tasks"]
            call("studio",dict(action="start",clients=["antigravity","codex"],budget=8))
            previous=None
            for _ in range(930):
                state=call("state")
                s=state["studio"]
                current=s["projects"][-1] if s["projects"] else {}
                marker=(s["left"],current.get("stage"),current.get("goal"))
                if marker!=previous:
                    print(marker,flush=True)
                    previous=marker
                if s["status"]!="active":
                    break
                time.sleep(2)
            print(s["status"],s["reason"],flush=True)
            report=exe.parent/"initiative-exe.json"
            report.write_text(json.dumps(s,ensure_ascii=False,indent=2),"utf8")
            assert not state["tasks"] and s["status"]=="ended"
            project=call("creations")["items"][0]
            assert project==current
            assert project["stage"] in ("accepted","unresolved") and len(project["team"])==2
            assert any(m["action"]=="DRAFT" for m in project["messages"])
            print("No assigned goal. Native joint deliverable:",project["stage"],flush=True)
            return
        call("local",{})
        members=call("state")["members"]
        assert len(members)==(5 if "--commons" in sys.argv else 3)
        assert {m["client"] for m in members}=={"codex","workbuddy","antigravity"}
        if "--live" in sys.argv:
            ids={m["client"]:m["id"] for m in members}
            payload={"text":"Write a short workshop notice in English, room 12, Monday 10:00. Use less than 40 words.",
                     "key":"live1","people":[ids[n] for n in ("workbuddy","codex","antigravity")]}
            call("submit",payload)
            previous=None
            for _ in range(340):
                state=call("state")
                task=state["tasks"][0]
                status=(task["step"],task["state"])
                if status!=previous:
                    print(status,state["events"][-1]["body"].get("text","")[:100],flush=True)
                    previous=status
                if task["state"] in ("delivered","inspect"):
                    break
                time.sleep(2)
            assert task["state"]=="delivered"
            assert call("work/"+task["id"],{"action":"accept","version":task["version"]})["ok"]
        call("pause",{})
        call("submit",{"text":"Hello","key":"hello1","people":[]})
        assert call("state")["events"][-1]["body"]["text"]=="Hello"
        print("Bundled server, three local members, pause, public note OK")
        members={"Bridge":"codex"}
        code=call("codes",{"name":"MCP"})["code"]
        device=call("pair",{"code":code,"members":members})
        folder=root/"mcp"
        folder.mkdir()
        (folder/"device.json").write_text(json.dumps(dict(url=url,members=members,**device)),"utf8")
        asyncio.run(check_bridge(exe,folder))
        assert call("state")["events"][-1]["body"]["text"]=="MCP reply"
        print("Packaged MCP note round trip OK")
    finally:
        if proc.poll() is None:
            children=psutil.Process(proc.pid).children()
            for child in children:
                if Path(child.exe())==exe:
                    child.terminate()
            if not children:
                proc.terminate()
            proc.wait(timeout=20)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder))
