from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from office_store import Board, Conflict, Denied, LEASE


class BoardTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name)/"board.sqlite"
        self.board = Board(self.db)
        self.code = self.board.pair_code("A")
        self.a = self.board.pair(self.code, {"Alex":"codex"})
        self.b = self.board.pair(self.board.pair_code("B"), {"Luna":"codex"})
        self.people = [m["id"] for m in self.board.snapshot()["members"]]
        self.wid = self.board.submit("first","write",self.people)

    def test_replay(self):
        self.assertEqual(self.wid,self.board.submit("first","write",self.people))
        with self.assertRaises(Conflict):
            self.board.submit("first","changed",self.people)
        with self.assertRaises(Denied):
            self.board.pair(self.code,{"X":"codex"})
        with self.assertRaises(Denied):
            self.board.claim("garbage")
        self.assertIsNone(self.board.claim(self.b))
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(self.board.claim,[self.a]*6))
        self.assertEqual(sum(r is not None for r in results),1)
        lease=next(r["lease"] for r in results if r)
        for token in [self.b,self.a]:
            with self.assertRaises(Conflict):
                self.board.finish(token,self.wid,lease+"invalid" if token==self.a else lease,"bad")
        self.board.finish(self.a,self.wid,lease,"one")
        with self.assertRaises(Conflict):
            self.board.finish(self.a,self.wid,lease,"repeat")
        restarted=Board(self.db)
        restarted.finish(self.a,self.wid,lease,"one")
        job=restarted.claim(self.b)
        self.assertEqual(job["history"],["one"])
        restarted.finish(self.b,self.wid,job["lease"],"review")
        restarted.resolve(self.wid,"revise",2)
        self.assertEqual(self.board.claim(self.a)["history"],["one","review"])

    def test_cleanup_never_replays_or_discards_delivery(self):
        import office
        from unittest.mock import Mock
        directory=Mock(name="locked")
        directory.name=str(self.db.parent)
        directory.cleanup.side_effect=[PermissionError("busy"),PermissionError("busy"),None]
        with patch("office.tempfile.TemporaryDirectory",return_value=directory), \
                patch("office.time.sleep"),patch("team.ask",return_value="paid result") as ask:
            result=office.execute(dict(goal="draft",history=[],step=0,total=1,client="codex"))
        self.assertEqual(result,("paid result",False))
        self.assertEqual(ask.call_count,1)
        self.assertEqual(directory.cleanup.call_count,3)

    def test_revoke(self):
        job=self.board.claim(self.a)
        self.board.revoke(self.board.snapshot()["members"][0]["device"])
        with self.assertRaises(Denied):
            self.board.finish(self.a,self.wid,job["lease"],"one")
        with self.assertRaises(Denied):
            self.board.claim(self.a)
        self.assertEqual(self.board.snapshot()["tasks"][0]["state"],"inspect")

    def test_public_notes_isolated(self):
        self.board.public(self.a,0,"hello","1")
        self.board.public(self.a,0,"hello","1")
        notes=self.board.public(self.b,0)
        self.assertEqual([n["text"] for n in notes],["hello"])
        self.assertFalse(notes[0]["own"])
        self.assertEqual(self.board.public(self.a,notes[0]["seq"]),[])
        with self.assertRaises(Conflict):
            self.board.public(self.a,0,"changed","1")
        with self.assertRaises(Denied):
            self.board.public("bad",0)

    def test_revoke_next(self):
        job=self.board.claim(self.a)
        self.board.revoke(self.board.snapshot()["members"][1]["device"])
        self.board.finish(self.a,self.wid,job["lease"],"one")
        self.assertEqual(self.board.snapshot()["tasks"][0]["state"],"inspect")
        with self.assertRaises(Conflict):
            self.board.resolve(self.wid,"retry",1)

    def test_timeout_and_cancel(self):
        with patch("office_store.time.time",return_value=1):
            job=self.board.claim(self.a)
        state=self.board.snapshot()
        self.assertEqual(state["tasks"][0]["state"],"inspect")
        self.assertIsNone(self.board.claim(self.a))
        self.board.resolve(self.wid,"retry",0)
        with self.assertRaises(Conflict):
            self.board.resolve(self.wid,"cancel",0)
        self.board.claim(self.a)
        with self.assertRaises(Conflict):
            self.board.finish(self.a,self.wid,job["lease"],"stale")
        self.board.resolve(self.wid,"cancel",1)
        self.assertEqual(self.board.snapshot(state["events"][-1]["seq"])["events"][-1]["kind"],"cancel")


    def test_lost_receipt_across_restart(self):
        import httpx
        import office
        import json
        profile=self.db.parent/"node.json"
        url="http://127.0.0.1"
        names={"Alex":"codex"}
        office.write_private(profile,dict(url=url,members=names,token=self.a))
        client=httpx.Client
        lost=True
        def dispatch(req):
            nonlocal lost
            body=json.loads(req.content)
            if req.url.path=="/api/claim":
                return httpx.Response(200,json=self.board.claim(self.a))
            self.board.finish(self.a,body["id"],body["lease"],body["result"],body["failed"])
            if lost:
                lost=False
                raise httpx.ReadTimeout("missing receipt")
            return httpx.Response(200,json={"ok":True})
        def mock(**kw):
            return client(transport=httpx.MockTransport(dispatch),**kw)
        with patch("httpx.Client",side_effect=mock),patch("office.execute",return_value=("delivered",False)) as run:
            with patch("office.time.sleep",side_effect=InterruptedError),self.assertRaises(InterruptedError):
                office.worker(url,profile,names,1,30)
            self.assertTrue(Path(str(profile)+".pending").exists())
            self.board=Board(self.db)
            self.assertEqual(office.worker(url,profile,names,1,30),1)
            run.assert_called_once()
        self.assertFalse(Path(str(profile)+".pending").exists())
        self.assertEqual(self.board.claim(self.b)["history"],["delivered"])

    def test_write_private_exclusive_vs_replace(self):
        import json, office
        target=self.db.parent/"cfg.json"
        office.write_private(target,{"v":1})
        self.assertEqual(json.loads(target.read_text("utf8")),{"v":1})
        with self.assertRaises(FileExistsError):
            office.write_private(target,{"v":2})
        self.assertEqual(json.loads(target.read_text("utf8")),{"v":1})
        office.write_private(target,{"v":2},replace=True)
        self.assertEqual(json.loads(target.read_text("utf8")),{"v":2})

    def test_attachments_and_interactive_question_flow(self):
        import base64
        # 1. Tiny valid 1x1 PNG image + UTF-8 text file attachment
        png = base64.b64encode(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR").decode("ascii")
        # Cancel the fixture task so claim(self.a) picks up our attachment task.
        self.board.resolve(self.wid, "cancel", 0)
        wid = self.board.submit(
            "att-key-01",
            "帮我看看截图",
            [self.people[0]],
            attachments=[
                {"kind": "image", "name": "shot.png", "mime": "image/png", "data": f"data:image/png;base64,{png}"},
                {"kind": "file", "name": "notes.txt", "mime": "text/plain", "data": "hello agent"},
            ],
        )
        job = self.board.claim(self.a)
        self.assertEqual(len(job["attachments"]), 2)
        self.assertEqual(job["attachments"][0]["kind"], "image")
        self.assertEqual(job["attachments"][1]["text"], "hello agent")
        aid = job["attachments"][0]["id"]
        mime, name, raw = self.board.get_attachment(aid)
        self.assertEqual((mime, name), ("image/png", "shot.png"))
        self.assertTrue(raw.startswith(b"\x89PNG"))

        # 2. Agent responds with structured ask_user JSON -> awaiting_input
        q_json = '```json\n{"ask_user":{"question":"需要保留旧配置吗？","options":["保留","清空"],"multi":false}}\n```'
        self.board.finish(self.a, wid, job["lease"], q_json)
        snap = self.board.snapshot()
        task = next(t for t in snap["tasks"] if t["id"] == wid)
        self.assertEqual(task["state"], "awaiting_input")
        self.assertEqual(task["question"]["question"], "需要保留旧配置吗？")
        self.assertEqual(task["question"]["options"], ["保留", "清空"])

        # 3. User answers -> task returns to open with answer in history
        self.board.answer_question(wid, task["version"], "保留")
        job2 = self.board.claim(self.a)
        self.assertEqual(job2["id"], wid)
        self.assertIn("用户答复：保留", job2["history"])
