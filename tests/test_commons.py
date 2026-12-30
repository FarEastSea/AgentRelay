import json
import io
import tempfile
import zipfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import commons
from initiative import Studio,brief
from office_store import Board,Conflict


class Projects(TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.board=Board(Path(tmp.name)/"board.db")
        self.clients=["codex","workbuddy","antigravity"]
        self.token=self.board.pair(self.board.pair_code("local"),{n:n for n in self.clients})
        self.service=Studio(self.board)
        self.clock=self.enterContext(patch("time.time",return_value=1000))

    def start(self,files=None,budget=12):
        self.service.change("start",self.token,self.clients,mode="living",files=files,budget=budget)

    def turn(self,**data):
        self.clock.return_value+=3601
        t,p=self.service.take()
        self.service.finish(t,json.dumps(dict(message="交流",**data)))
        return p

    def room(self):
        return self.service.snapshot()["projects"][0]

    def test_direct_commit_and_voluntary_groups(self):
        self.start()
        self.turn(goal="A",files={"main.py":"x=42"},invite="antigravity")
        self.assertEqual(self.room()["goals"][0]["members"],["codex"])
        p=self.turn(goal="B",invite="codex")
        self.assertEqual(p["next"],"antigravity")
        self.assertIn("x=42",brief(p))
        self.assertEqual(self.turn(goal="A",progress="next")["next"],"workbuddy")
        self.turn(goal="B")
        self.turn(goal="A",state="leave")
        self.turn(goal="A",state="done")
        a,b=self.room()["goals"]
        self.assertEqual(a["members"],["codex","antigravity"])
        self.assertEqual(b["members"],["antigravity","codex"])
        self.assertEqual(a["state"],"done")
        self.assertFalse(self.board.snapshot()["tasks"])

    def test_renew_after_reopening_db(self):
        self.start(budget=4)
        self.turn(goal="A",files={"app.py":"print(1)"})
        self.turn()
        self.turn()
        self.clock.return_value+=30
        self.assertIsNone(self.service.take())
        self.turn(goal="A",state="blocked")
        self.assertEqual(self.service.snapshot()["status"],"exhausted")
        self.service=Studio(self.board)
        self.service.change("resume",budget=5)
        p=self.turn(goal="A",state="open")
        self.assertEqual(p["files"],{"app.py":"print(1)"})
        self.assertEqual(p["goals"][0]["state"],"blocked")
        self.assertEqual(len(self.room()["messages"]),5)

    def test_invalid_turn_cannot_change_team_or_files(self):
        self.start()
        self.turn(goal="bad",files={"a.py":"y","../a.py":"x"})
        self.assertFalse(self.room()["goals"])
        self.assertEqual(self.room()["revision"],0)
        self.assertEqual(self.room()["absent"],["codex"])
        self.turn(files={"a.py":"a"})
        self.turn()
        self.assertEqual(self.turn()["next"],"workbuddy")

    def test_all_unavailable(self):
        self.start()
        for _ in range(3):
            self.turn(invite="absent")
        self.assertEqual(self.service.snapshot()["status"],"inspect")
        self.service.change("resume")
        self.assertFalse(self.room()["absent"])

    def test_immutable_archive_and_checks(self):
        original="  print(0)\r\n"
        self.start({"src/a.py":original})
        self.assertTrue(self.room()["errors"])
        self.turn(files={"src/a.py":"raise Exception()"})
        self.assertFalse(self.room()["errors"])
        self.turn(files={"src/a.py":"raise Exception()"})
        self.assertEqual(self.room()["revision"],1)
        self.service.change("stop")
        p=self.service.archive(0)["items"][0]
        self.assertNotIn("files",p)
        with self.board.tx() as db:
            z=zipfile.ZipFile(io.BytesIO(commons.bundle(db,p["id"],0)))
            self.assertEqual(z.read("src/a.py"),original.encode())
            self.assertEqual(commons.load(db,p["id"],1)["src/a.py"],"raise Exception()")

    def test_scope(self):
        for bad in ("CON.py","a/../b.py","/tmp/a.py","a\\b.py","b.exe","a:b.py",".env","NUL/test.py"):
            with self.assertRaises(Conflict):
                self.start({bad:"a"})
        for files in ({"a.py":"x"*(16*1024*1024)},{"A.py":"","a.py":""},{"a.py":"\0"}):
            with self.assertRaises(Conflict):
                self.start(files)
        self.assertEqual(self.service.snapshot()["status"],"off")

    def test_exact_edits_atomic_and_reopen(self):
        self.start({"app.py":"a=1\nb=1\n"})
        self.turn(goal="Long",edits=[["app.py","a=1","a=2"],["app.py","a=2","a=3"]])
        self.turn(edits=[["app.py","a=3","a=1"],["app.py","1","0"]])
        p=self.room()
        self.assertEqual(p["revision"],1)
        self.service.change("stop")
        with self.assertRaises(Conflict):
            self.service.change("start",self.token,self.clients[:2],mode="living",continue_id=p["id"])
        self.service.change("start",self.token,self.clients,mode="living",continue_id=p["id"])
        self.assertFalse(self.service.archive(0)["items"])
        self.assertEqual(self.turn()["files"]["app.py"],"a=3\nb=1\n")
        self.assertEqual(self.room()["goals"],p["goals"])
        self.service.change("stop")
        self.assertEqual(len(self.service.archive(0)["items"][0]["messages"]),3)

    def test_late_result(self):
        self.start()
        t,p=self.service.take()
        self.clock.return_value+=86400
        self.service.finish(t,json.dumps(dict(message="late",files={"a.py":"pass"})))
        self.assertEqual(self.room()["revision"],0)
        self.assertEqual(self.service.snapshot()["status"],"exhausted")

    def test_stale_ticket_and_revoke(self):
        self.start()
        t,p=self.service.take()
        self.service.recover()
        with self.assertRaises(Conflict):
            self.service.finish(t,'{"message":"late"}')
        self.service.change("resume")
        t,p=self.service.take()
        self.board.revoke(self.service.snapshot()["device"])
        self.service.finish(t,'{"message":"late"}')
        self.assertEqual(self.service.archive(0)["items"][0]["messages"],[])
