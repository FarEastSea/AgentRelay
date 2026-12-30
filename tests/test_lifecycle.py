import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4
import invite_store
from manage_invite import manage


class Lifecycle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        env = patch.dict(os.environ,AGENTRELAY_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)

    def test_review(self):
        sid = str(uuid4())
        def delegate(worker,task,decision):
            if decision=="DEVELOP":
                worker.on_session(sid)
            else:
                self.assertEqual(worker.sid,sid)
            return dict(session=sid,report="proposal")
        with patch.object(invite_store.Worker,"delegate",delegate):
            key = invite_store.run(self.project,"do","DEVELOP")["task_id"]
            with self.assertRaises(ValueError):
                invite_store.run(self.project.parent,"fix","FIX",key)
            invite_store.run(self.project,"fix","FIX",key)
            self.assertEqual(len(invite_store.run(self.project,"","STATUS",key)["history"]),2)
            invite_store.run(self.project,"verified","DONE",key)
            with self.assertRaises(ValueError):
                invite_store.run(self.project,"again","FIX",key)
            manage("purge",key,self.project)
            self.assertFalse(invite_store.root().exists())

    def test_uncertain(self):
        sid = str(uuid4())
        def error(worker,*args):
            worker.sid=sid
            worker.on_session(sid)
            raise TimeoutError()
        with patch.object(invite_store.Worker,"delegate",error),self.assertRaises(ValueError):
            invite_store.run(self.project,"do","DEVELOP")
        key = next(invite_store.root().glob("*.json")).stem
        data = manage("status",key,self.project)
        self.assertEqual(data["session"],sid)
        self.assertEqual(data["status"],"uncertain")
        with self.assertRaises(ValueError):
            invite_store.run(self.project,"again","FIX",key)
        with self.assertRaises(ValueError):
            manage("purge",key,self.project)
        manage("retire",key,self.project)
        manage("purge",key,self.project)

    def test_files_pinned_across_review(self):
        sid = str(uuid4())
        original = self.project/"old.py"
        original.write_text("x=0","utf8")
        created = self.project/"new.py"

        def delegate(worker,task,decision):
            if decision=="DEVELOP":
                worker.on_session(sid)
            else:
                self.assertEqual(worker.sid,sid)
            for f in [original,created]:
                before = f.read_text("utf8")
                after = before+"1" if decision=="FIX" else "x=1"
                self.assertTrue(worker.edit.allow(dict(kind="edit",name="edit_file",
                    rawInput=dict(Path=str(f.resolve()),Target=before,Replacement=after))))
                f.write_text(after,"utf8")
            return dict(session=sid,report="done")

        with patch.object(invite_store.Worker,"delegate",delegate):
            result = invite_store.run(self.project,"do","DEVELOP",edit_files=["old.py"],create_files=["new.py"])
            key = result["task_id"]
            self.assertEqual([c["created"] for c in result["changes"]],[False,True])
            with self.assertRaises(ValueError):
                invite_store.run(self.project,"fix","FIX",key,create_files=["third.py"])
            revision = invite_store.run(self.project,"fix","FIX",key)
            self.assertEqual([c["after"] for c in result["changes"]],[c["before"] for c in revision["changes"]])
            created.write_text("external","utf8")
            with self.assertRaisesRegex(ValueError,"External edit"):
                invite_store.run(self.project,"accept","DONE",key)
