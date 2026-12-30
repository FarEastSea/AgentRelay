import os
import json
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import commons
import repository
from initiative import Studio,brief
from office_store import Board,Conflict


class Work(TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()/"my project"
        self.root.mkdir()
        (self.root/"src").mkdir()
        self.file=self.root/"src/main.py"
        self.file.write_bytes(b"a=1\r\n")
        self.entry=self.root/"check.py"
        self.entry.write_bytes(b"print(1)")
        self.b=Board(self.root.parent/"test.db")
        self.team=["codex","workbuddy"]
        self.token=self.b.pair(self.b.pair_code("test"),{c:c for c in self.team})
        self.clock=self.enterContext(patch("time.time",return_value=1000))
        self.st=Studio(self.b)
        self.cfg=dict(root=str(self.root),read=["src","check.py"],write=["src"],entry="")

    def start(self):
        self.st.change("start",self.token,self.team,mode="living",repo=self.cfg)

    def turn(self,**data):
        self.clock.return_value+=4000
        t,p=self.st.take()
        self.st.finish(t,json.dumps(dict(message="work",**data)))
        return p

    def current(self):
        return self.st.snapshot()["projects"][0]

    def test_circle_rework(self):
        self.cfg["entry"]="check.py"
        self.st.change("start",self.token,self.team,mode="living",repo=self.cfg,social=True)
        with patch("engineering.execute",side_effect=[dict(code=1,output="failure"),dict(code=0,output="ok")]):
            self.turn(goal="demo",state="done",files={"src/main.py":"a=2"})
            self.assertEqual(self.current()["community"]["phase"],"work")
            self.assertFalse(self.current()["community"]["history"])
            self.turn(goal="demo",state="done",files={"src/main.py":"a=3"})
        self.assertEqual(self.file.read_text(),"a=3")
        self.assertEqual(self.current()["community"]["phase"],"social")
        self.assertEqual(len(self.current()["community"]["history"]),1)

    def test_circle_changed_on_disk(self):
        self.st.change("start",self.token,self.team,mode="living",repo=self.cfg,social=True)
        ticket,p=self.st.take()
        self.file.write_text("a=4")
        self.st.finish(ticket,json.dumps(dict(message="ready",goal="test",state="done",files={"src/main.py":"a=5"})))
        self.assertEqual(self.file.read_text(),"a=4")
        self.assertFalse(self.current()["community"]["history"])

    def test_ledger_and_restore(self):
        self.start()
        self.turn(edits=[["src/main.py","a=1","a=2"]],files={"src/test.py":"test"})
        self.assertEqual(self.file.read_bytes(),b"a=2\r\n")
        self.st.change("pause")
        self.st.change("undo",room=self.current()["id"],revision=1)
        self.assertEqual(self.file.read_bytes(),b"a=1\r\n")
        self.assertFalse((self.root/"src/test.py").exists())
        self.assertTrue(self.current()["messages"][0]["reverted"])

    def test_concurrent_file(self):
        self.start()
        t,p=self.st.take()
        self.file.write_bytes(b"edited")
        self.st.finish(t,json.dumps(dict(message="hi",files={"src/main.py":"overwrite"})))
        self.assertEqual(self.current()["revision"],0)
        self.assertEqual(self.file.read_bytes(),b"edited")

    def test_undo_external_change(self):
        self.start()
        self.turn(files={"src/main.py":"new"})
        self.st.change("pause")
        self.file.write_bytes(b"changed")
        with self.assertRaises(Conflict):
            self.st.change("undo",room=self.current()["id"],revision=1)
        self.assertEqual(self.file.read_bytes(),b"changed")

    def test_no_access(self):
        (self.root/"src/credentials.json").write_text('{"key":"no"}')
        (self.root/"other.py").write_text('forbidden')
        os.link(self.root/"other.py",self.root/"src/alias.py")
        self.start()
        p=self.turn(files={"check.py":"new","src/foo.py":"not valid"})
        self.assertEqual(set(p["files"]),{"check.py","src/main.py"})
        self.assertNotIn(str(self.root),brief(p))
        self.assertFalse((self.root/"src/foo.py").exists())
        self.assertEqual(self.entry.read_bytes(),b"print(1)")
        for name in ("../src/a.py","src/../test.py","src/x.py:other","src/COM1.txt","src/alias.py",
                     "src/.env","src/.git/x.py","src/node_modules/test.py","src/a.cmd","src/C:/a.py"):
            with self.assertRaises(ValueError):
                repository.resolve(self.current()["repo"],name,True)

    def test_crash_recovery(self):
        self.start()
        with patch("project_work.complete"):
            self.turn(files={"src/main.py":"updated"})
        self.file.write_bytes(b"updated")
        self.st.recover()
        self.assertEqual(self.file.read_bytes(),b"a=1\r\n")
        self.assertEqual(self.st.snapshot()["status"],"inspect")

    def test_cancel_before_write(self):
        self.start()
        t,p=self.st.take()
        self.st.change("stop")
        self.st.finish(t,json.dumps(dict(message="hi",files={"src/main.py":"late"})))
        self.assertEqual(self.file.read_bytes(),b"a=1\r\n")

    def test_window(self):
        self.file.write_bytes(b"x"*100000+b"END")
        self.start()
        p=self.turn(focus={"read":["src/main.py"],"start":99990})
        self.assertLess(len(brief(p)),30000)
        self.assertNotIn("END",p["files"]["src/main.py"])
        p=self.turn(edits=[["src/main.py","END","NEW"]])
        self.assertEqual(p["files"]["src/main.py"],"x"*10+"END")
        self.assertTrue(self.file.read_bytes().endswith(b"NEW"))
        self.turn(files={"src/main.py":"truncate"})
        self.assertGreater(self.file.stat().st_size,100000)

    def test_new_snapshot(self):
        self.st.change("start",self.token,self.team,mode="living",files={"test.txt":"x"*120000})
        self.turn(edits=[["test.txt","nonexistent","n"]])
        self.current_id=self.current()["id"]
        with self.b.tx() as db:
            self.assertEqual(len(commons.load(db,self.current_id,0)["test.txt"]),120000)

    def test_feedback(self):
        self.cfg["entry"]="check.py"
        self.start()
        def ask(p):
            self.assertIn("failing case",brief(p))
            return json.dumps(dict(message="fix",files={"src/main.py":"new"}))
        self.st.run=ask
        with patch("isolated_run.execute",side_effect=[dict(code=1,output="failing case"),dict(code=0,output="OK")]):
            self.st.tick()
        self.assertEqual(self.current()["result"]["code"],0)
        self.clock.return_value+=30
        self.assertIn('"output": "OK"',brief(self.st.take()[1]))

    def test_never_run_unapproved(self):
        self.start()
        with patch("isolated_run.execute") as call:
            self.turn(run=True,files={"src/main.py":"evil"})
            call.assert_not_called()
        self.assertEqual(self.file.read_bytes(),b"a=1\r\n")
