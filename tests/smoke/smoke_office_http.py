"""Exercise local and remote API boundaries without consuming model credits."""
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from fastapi.testclient import TestClient
from office import Board, create_app


def check():
    with TemporaryDirectory() as tmp:
        board=Board(Path(tmp)/"data"/"office.db")
        token="local-test-owner"
        remote=TestClient(create_app(board,token))
        assert remote.get("/api/state").status_code==401
        remote.headers["Authorization"]="Bearer "+token
        # When the bundled static site is mounted, its fallback rejects POST with 405.
        assert remote.post("/api/local",json={}).status_code in (404,405)
        assert remote.get("/api/state").json()["local"] is None
        assert remote.post("/api/studio",json={"action":"start","clients":["codex","workbuddy"]}).status_code in (404,405)
        app=TestClient(create_app(board,token,local=True))
        app.headers.update(remote.headers)
        assert app.post("/api/local",headers={"Origin":"https://other.invalid"},json={}).status_code==403
        with patch("office.run_job",side_effect=lambda job:"test "+job["client"]) as ask:
            assert app.post("/api/local",json={}).status_code==200
            assert app.post("/api/local",json={}).status_code==409
            assert not ask.called
            s=app.get("/api/state").json()
            people=[m["id"] for m in s["members"]]
            assert len(people)==3
            args={"key":"draft1","people":people,"text":"local test"}
            task=app.post("/api/submit",json=args).json()["id"]
            for _ in range(50):
                time.sleep(.1)
                s=app.get("/api/state").json()
                if not s["local"]["running"]:
                    break
            assert ask.call_count==3 and s["tasks"][0]["state"]=="delivered"
            assert s["local"]["left"]==0
            assert app.post("/api/work/"+task,json={"action":"accept","version":3}).status_code==200
            assert app.post("/api/work/"+task,json={"action":"revise","version":3}).status_code==409
            assert app.post("/api/revoke/"+s["devices"][0]["id"],json={}).is_success
        code=app.post("/api/codes",json={"name":"test"}).json()["code"]
        node=TestClient(app.app)
        profile={"code":code,"members":{"M":"codex"}}
        device=node.post("/api/pair",json=profile).json()
        assert node.post("/api/pair",json=profile).status_code==403
        node.headers["Authorization"]="Bearer "+device["token"]
        assert node.get("/api/state").status_code==403
        assert node.post("/api/studio",json={"action":"start","clients":["codex","workbuddy"]}).status_code==403
        assert node.get("/api/creations").status_code==403
        assert node.get("/api/person").status_code==403
        assert node.post("/api/world",json={"revision":0,"rate":0}).status_code==403
        assert app.post("/api/world",json={"revision":0,"rate":0}).is_success
        assert app.post("/api/world",json={"revision":0,"rate":1}).status_code==409
        assert app.post("/api/world",json={"revision":1,"rate":1}).is_success
        assert node.get("/api/notes").json()=={"notes":[]}
        assert node.post("/api/notes",json={"text":"hello","key":"a"}).is_success
        assert node.get("/api/notes").json()["notes"][0]["text"]=="hello"
        print("Local budget, approvals, revocation and public notes OK")
        import io,zipfile
        source="  example  \r\n"
        room=app.post("/api/studio",json=dict(action="start",clients=["codex","workbuddy"],
                      mode="living",files={"demo.txt":source})).json()["projects"][0]
        path="/api/project/"+room["id"]+"/0"
        assert node.get(path).status_code==403
        assert remote.get(path).status_code==404
        assert zipfile.ZipFile(io.BytesIO(app.get(path).content)).read("demo.txt")==source.encode()
        assert app.post("/api/studio",json={"action":"stop"}).is_success
        assert app.get(path).is_success
        import project_work
        build_result={"code":0,"_artifact":app.get(path).content}
        with board.tx() as db:
            project_work.attach(db,room,build_result)
        build_path="/api/build/"+room["id"]+"/"+build_result["artifact"]
        assert node.get(build_path).status_code==403
        assert remote.get(build_path).status_code==404
        assert app.get(build_path).content==app.get(path).content
        assert app.get(build_path+"old").status_code==404
        print("Owner-only build download and stale reference rejection OK")
        print("Private project import and archived export OK")
        src=Path(tmp)/"demo"
        src.mkdir()
        (src/"main.py").write_text("print(3)")
        payload=dict(action="start",clients=["codex","workbuddy"],mode="living",
                     repo=dict(root=str(src),read=["main.py"],write=[],entry="main.py"))
        forbidden={**payload,"repo":{**payload["repo"],"root":str(board.path.parent)}}
        assert app.post("/api/studio",json=forbidden).status_code==409
        assert node.post("/api/studio",json=payload).status_code==403
        assert app.post("/api/studio",json=payload).json()["projects"][0]["repo"]["entry"]=="main.py"
        assert app.post("/api/studio",json={"action":"stop"}).is_success

        docs=iter(["PROPOSE workbuddy Hello\nWelcome","JOIN Editor\nIntro","DRAFT\nText","ACCEPT\nOK"])
        # Exercise the real timer, login boundary and database; never start a CLI here.
        with patch("team.run_assignment",side_effect=lambda *_:next(docs)) as turns, app:
            args=dict(action="start",clients=["codex","workbuddy"],budget=4)
            assert app.post("/api/studio",json=dict(args,budget=25)).status_code==422
            assert app.post("/api/studio",json=args).is_success
            assert app.post("/api/studio",json=args).status_code==409
            assert app.post("/api/local",json={}).status_code==409
            for _ in range(100):
                s=app.get("/api/state").json()["studio"]
                if s["status"]!="active":
                    break
                time.sleep(.25)
            assert s["status"]=="ended" and turns.call_count==4
            assert app.get("/api/creations").json()["items"][0]["stage"]=="accepted"
            print("Local-only studio, owner controls and archive OK")


if __name__=="__main__":
    check()
