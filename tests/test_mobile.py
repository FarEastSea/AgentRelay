from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from threading import Event

from fastapi.testclient import TestClient
from office import create_app
from office_store import Board,Conflict,Denied


class CompanionTests(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.board=b=Board(Path(temp.name)/"board.sqlite")
        self.client=self.enterContext(TestClient(create_app(b,"owner")))
        self.code=b.pair_code("phone",3,True)
        self.session=b.mobile(self.code)
        self.headers={"Authorization":"Bearer "+self.session["token"]}
        with b.tx() as db:
            self.did=b.device(db,self.session["token"],1)
            self.rev=b.access(db,self.did)[0]

    def test_pairing_scope(self):
        b=self.board
        with self.assertRaises(Denied):
            b.mobile(self.code)
        with self.assertRaises(Denied):
            b.mobile(b.pair_code("desktop"))
        with self.assertRaises(Denied):
            b.pair(b.pair_code("phone",1,True),{"name":"codex"})
        with self.assertRaises(Conflict):
            b.pair_code("phone",7,True)
        with self.assertRaises(Conflict):
            b.permissions(self.did,7,self.rev)
        with self.assertRaises(Conflict):
            b.submit("first","work",[b.snapshot()["members"][0]["id"]])
        self.assertEqual(self.client.get("/api/health").json(),{"ok":True})
        self.assertEqual(self.client.get("/api/state",headers=self.headers).status_code,403)
        self.assertEqual(self.client.post("/api/claim",headers=self.headers).status_code,403)

    def test_downgrade_and_logout(self):
        c=self.client
        def send():
            return c.post("/api/notes",headers=self.headers,json={"text":"hi","key":"a"*20})
        for _ in range(2):
            self.assertEqual(send().status_code,200)
        self.board.permissions(self.did,1,self.rev)
        state=c.get("/api/notes?mobile=true",headers=self.headers).json()
        self.assertEqual(state["rights"],1)
        self.assertEqual(len(state["notes"]),1)
        self.assertEqual(send().status_code,403)
        self.assertEqual(c.post("/api/mobile/leave",headers=self.headers).status_code,200)
        self.assertEqual(c.get("/api/notes",headers=self.headers).status_code,403)
        with self.assertRaises(Conflict):
            self.board.rejoin_code(self.did,7)

    def test_initial_recent_window_and_incremental_cursor(self):
        from office_store import event
        with self.board.tx() as db:
            for i in range(215):
                event(db,"note","owner",dict(text=str(i)))
        notes=self.client.get("/api/notes?mobile=true",headers=self.headers).json()["notes"]
        self.assertEqual([n["text"] for n in notes],list(map(str,range(15,215))))
        self.board.submit("latest","last",[])
        delta=self.client.get("/api/notes?mobile=true&after="+str(notes[-1]["seq"]),headers=self.headers)
        self.assertEqual([n["text"] for n in delta.json()["notes"]],["last"])

    def test_task_permissions_and_revision_roundtrip(self):
        b=self.board
        c=self.client
        worker=b.pair(b.pair_code("worker"),{"Dev":"antigravity"})
        headers=self.headers
        path="/api/mobile/tasks"
        self.assertEqual(c.get(path,headers=headers).status_code,403)
        with self.assertRaises(Conflict):
            b.pair_code("worker",27)
        b.permissions(self.did,27,self.rev)
        members=c.get(path,headers=headers).json()["members"]
        self.assertEqual([m["name"] for m in members],["Dev"])
        payload=dict(key="new-task",text="draft",people=[members[0]["id"]])
        wid=c.post(path,headers=headers,json=payload).json()["id"]
        self.assertEqual(c.post(path,headers=headers,json=payload).json()["id"],wid)
        self.assertEqual(c.post("/api/claim",headers=headers).status_code,403)
        self.assertEqual(c.get("/api/state",headers=headers).status_code,403)
        job=b.claim(worker)
        b.finish(worker,wid,job["lease"],"draft 1")
        url=path+"/"+wid
        def version():
            return c.get(path,headers=headers).json()["tasks"][0]["version"]
        decision=dict(action="revise",version=version(),feedback="add tests")
        self.assertEqual(c.post(url,headers=headers,json=decision).status_code,200)
        self.assertEqual(c.post(url,headers=headers,json=decision).status_code,409)
        job=b.claim(worker)
        self.assertEqual(job["feedback"],"add tests")
        b.finish(worker,wid,job["lease"],"draft 2")
        with b.tx() as db:
            revision=b.access(db,self.did)[0]
        b.permissions(self.did,9,revision)
        self.assertEqual([r["text"] for r in c.get(url,headers=headers).json()],["draft 2","add tests","draft 1"])
        self.assertEqual(c.post(url,headers=headers,json=dict(action="accept",version=version())).status_code,403)
        self.assertEqual(c.post(path,headers=headers,json=payload).status_code,403)
        with b.tx() as db:
            revision=b.access(db,self.did)[0]
        b.permissions(self.did,27,revision)
        self.assertEqual(c.post(url,headers=headers,json=dict(action="accept",version=version())).status_code,200)
        b.revoke(self.did)
        self.assertEqual(c.get(url,headers=headers).status_code,403)

    def test_expiry(self):
        with patch("office_store.time.time",return_value=self.session["expires"]):
            with self.assertRaises(Denied):
                self.board.public(self.session["token"],0)

    def test_wait_and_reconnect(self):
        b=self.board
        token=b.pair(b.pair_code("worker"),{"worker":"codex"})
        with b.tx() as db:
            mid=db.execute("SELECT id FROM members WHERE name='worker'").fetchone()[0]
        headers={"Authorization":"Bearer "+token,"Idempotency-Key":"x"*20}
        waiting=Event()
        original=b.wait_for_change
        async def watch(version,left):
            waiting.set()
            await original(version,left)
        with patch.object(b,"wait_for_change",watch),ThreadPoolExecutor(1) as pool:
            response=pool.submit(self.client.post,"/api/claim?wait=6",headers=headers)
            self.assertTrue(waiting.wait(3))
            wid=b.submit("first","do work",[mid])
            job=response.result(timeout=3).json()
            self.assertEqual(job["id"],wid)
            self.assertEqual(self.client.post("/api/claim",headers=headers).json()["lease"],job["lease"])
