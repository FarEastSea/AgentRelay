import json
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from office import create_app
from office_store import Board,Conflict,Denied
from initiative import Studio
import individuals
import office
import httpx


class Worlds(TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name).resolve()
        self.board=Board(self.root/"office.sqlite3")
        self.admin="owner-test-123456"

    def center(self):
        return TestClient(create_app(self.board,self.admin,local=True),
                          headers={"Authorization":"Bearer "+self.admin})

    def test_switch(self):
        with self.center() as c:
            def add(name):
                return c.post("/api/worlds",json=dict(action="create",name=name)).raise_for_status().json()["token"]
            first=add("a")
            second=add("b")
            headers={"X-AgentRelay-World":"a","Authorization":"Bearer "+first}
            self.assertEqual(c.get("/api/state",headers={"X-AgentRelay-World":"a"}).status_code,403)
            self.assertEqual(c.get("/api/state",headers={**headers,"X-AgentRelay-World":"b"}).status_code,403)
            self.assertEqual(c.get("/api/worlds",headers=headers).status_code,404)
            self.assertEqual(c.get("/api/state",headers={"X-AgentRelay-World":"unknown"}).status_code,404)
            self.assertEqual(c.post("/api/worlds",json=dict(action="create",name="../v")).status_code,422)
            c.post("/api/submit",json=dict(text="secret",key="note1",people=[]),headers=headers).raise_for_status()
            self.assertNotIn("secret",c.get("/api/state").text)
            self.assertNotIn("secret",c.get("/api/state",headers={"X-AgentRelay-World":"b","Authorization":"Bearer "+second}).text)
            c.post("/api/worlds",json=dict(action="detach",name="b")).raise_for_status()
        with self.center() as c:
            self.assertEqual(c.get("/api/worlds").json()["worlds"],["default","a"])
            self.assertIn("secret",c.get("/api/state",headers=headers).text)
            self.assertEqual(c.post("/api/worlds",json=dict(action="attach",name="b",proof="wrong")).status_code,403)
            c.post("/api/worlds",json=dict(action="attach",name="b",proof=second)).raise_for_status()

    def test_access(self):
        b=self.board
        t=b.pair(b.pair_code("mobile",1),{"Ana":"codex"})
        self.assertEqual(b.public(t,0),[])
        with self.assertRaises(Denied):
            b.public(t,0,"write","one")
        with self.assertRaises(Denied):
            b.claim(t)
        mid=b.snapshot()["members"][0]["id"]
        with self.assertRaises(Conflict):
            b.submit("first","private",[mid])
        def change(rights):
            d=b.snapshot()["devices"][0]
            b.permissions(d["id"],rights,d["revision"])
            with self.assertRaises(Conflict):
                b.permissions(d["id"],7,d["revision"])
        change(4)
        with self.assertRaises(Denied):
            b.public(t,0)
        wid=b.submit("second","private",[mid])
        job=b.claim(t)
        change(1)
        self.assertEqual(b.snapshot()["tasks"][0]["state"],"inspect")
        change(7)
        with self.assertRaises(Conflict):
            b.finish(t,wid,job["lease"],"late")
        b.public(t,0,"ok","one")

    def test_claim_receipt(self):
        b=self.board
        t=b.pair(b.pair_code("worker"),{"Bob":"codex"})
        mid=b.snapshot()["members"][0]["id"]
        b.submit("first","a",[mid])
        b.submit("second","b",[mid])
        lost=b.claim(t,"abc")
        self.assertEqual(Board(b.path).claim(t,"abc"),lost)
        self.assertEqual(len([e for e in b.snapshot()["events"] if e["kind"]=="claimed"]),1)
        b.finish(t,lost["id"],lost["lease"],"ok")
        with self.assertRaises(Conflict):
            b.claim(t,"abc")
        self.assertEqual(b.claim(t,"def")["goal"],"b")

    def test_real_worker_resume_before_execution(self):
        b=self.board
        t=b.pair(b.pair_code("worker"),{"Bob":"codex"})
        b.submit("first","a",[b.snapshot()["members"][0]["id"]])
        profile=self.root/"node.json"
        url="http://127.0.0.1"
        office.write_private(profile,dict(token=t,url=url,members={"Bob":"codex"},remote_world="a"))
        received=[]
        def send(req):
            self.assertEqual(req.headers["X-AgentRelay-World"],"a")
            if req.url.path=="/api/claim":
                received.append(req.headers["Idempotency-Key"])
                job=b.claim(t,received[-1])
                if len(received)==1:
                    raise httpx.ReadError("lost")
                return httpx.Response(200,json=job)
            payload=json.loads(req.content)
            b.finish(t,payload["id"],payload["lease"],payload["result"])
            return httpx.Response(200,json={"ok":True})
        client=httpx.Client
        with patch("httpx.Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(send),**kw)),patch("office.execute",return_value=("ok",False)) as fn:
            with self.assertRaises(ValueError):
                office.worker(url,profile,{"Bob":"codex"},1,15)
            with patch("office.time.sleep",side_effect=InterruptedError),self.assertRaises(InterruptedError):
                office.worker(url,profile,{"Bob":"codex"},1,15,remote_world="a")
            office.worker(url,profile,{"Bob":"codex"},1,15,remote_world="a")
            fn.assert_called_once()
        self.assertEqual(received[0],received[1])

    def test_meeting_and_retry(self):
        b=self.board
        t=b.pair(b.pair_code("work"),{"Bob":"codex"})
        s=Studio(b)
        with b.tx() as db:
            individuals.update(db,"codex",dict(individuals.INITIAL,meeting=False),0)
        s.change("start",t,["codex","codex-2"],mode="living",budget=6)
        def turn(**data):
            with b.tx() as db:
                state=s.read(db)
                state["due"]=0
                s.save(db,state)
            ticket,p=s.take()
            s.finish(ticket,json.dumps(data))
            return p
        turn(message="x"*1201,files={"a.py":"bad"})
        p=s.snapshot()["projects"][0]
        self.assertEqual(p["revision"],0)
        self.assertEqual(p["messages"][-1]["action"],"REVISE")
        turn(message="ok",place="meeting")
        actor=turn(message="ok",place="meeting")
        self.assertEqual(actor["next"],"codex")
        self.assertEqual(s.snapshot()["projects"][0]["places"],{"codex-2":"meeting"})


    def test_overlapping_repos(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(Studio,"start"),self.center() as c:
            child=c.post("/api/worlds",json=dict(action="create",name="lab")).raise_for_status().json()
            headers={"Authorization":"Bearer "+child["token"],"X-AgentRelay-World":"lab"}
            root=Path(tmp).resolve()
            (root/"sub").mkdir()
            (root/"sub/main.py").write_text("print(42)")
            def start(path,scope):
                return c.post("/api/studio",headers=scope,json=dict(action="start",mode="living",
                    clients=["codex","antigravity"],repo=dict(root=str(path),read=["."],write=[],entry="")))
            start(root,{}).raise_for_status()
            self.assertEqual(start(root/"sub",headers).status_code,409)
            c.post("/api/studio",json={"action":"stop"}).raise_for_status()
            start(root/"sub",headers).raise_for_status()
            self.assertEqual(start(root,{}).status_code,409)
            self.assertEqual(start(self.root,{}).status_code,409)

    def test_permission_rollback_during_dispatch(self):
        s=Studio(self.board)
        token=self.board.pair(self.board.pair_code("local"),{"User":"codex"})
        s.change("start",token,["codex","codex-2"],mode="living")
        ticket,p=s.take()
        device=self.board.snapshot()["devices"][0]
        self.board.permissions(device["id"],1,device["revision"])
        s.finish(ticket,json.dumps(dict(message="no",files={"x.py":"42"})))
        self.assertEqual(s.snapshot()["status"],"stopped")
        self.assertEqual(s.snapshot()["projects"][0]["revision"],0)

    def test_notify_after_commit_only(self):
        import asyncio
        b=self.board
        async def run():
            start=b.version
            waiting=asyncio.create_task(b.wait_for_change(start,3))
            await asyncio.sleep(0)
            self.assertEqual(len(b._waiting),1)
            with self.assertRaises(ValueError),b.tx() as db:
                db.execute("INSERT INTO requests VALUES('query','bad','bad')")
                raise ValueError
            self.assertEqual(b.version,start)
            self.assertFalse(waiting.done())
            b.submit("test123","changed",[])
            await asyncio.wait_for(waiting,.5)
            self.assertNotEqual(b.version,start)
            await asyncio.wait_for(b.wait_for_change(start,4),.5)
            cancelled=asyncio.create_task(b.wait_for_change(b.version,4))
            await asyncio.sleep(0)
            cancelled.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await cancelled
            self.assertFalse(b._waiting)
        asyncio.run(run())

    def test_waiting_reader_revoked(self):
        import time
        from concurrent.futures import ThreadPoolExecutor
        b=self.board
        t=b.pair(b.pair_code("reader",1),{"Read":"codex"})
        device=b.snapshot()["devices"][0]["id"]
        with self.center() as c,ThreadPoolExecutor(max_workers=1) as pool:
            response=pool.submit(c.get,"/api/notes?wait=5",headers={"Authorization":"Bearer "+t})
            for _ in range(100):
                if b._waiting:
                    break
                time.sleep(.01)
            self.assertTrue(b._waiting)
            b.revoke(device)
            self.assertEqual(response.result(timeout=2).status_code,403)
            self.assertFalse(b._waiting)
