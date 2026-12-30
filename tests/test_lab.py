import io
import json
import tarfile
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import engineering
import individuals as people
import locked_packages as locks
from initiative import Studio,brief
from office_store import Board,Conflict
from tests.smoke.smoke_locked import fixture


class Lab(TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.b=Board(self.root/"demo.db")
        self.t=self.b.pair(self.b.pair_code("local"),{"Agent":"codex"})
        self.st=Studio(self.b)
        self.clock=self.enterContext(patch("time.time",return_value=1700000000))

    def set(self,key,**kw):
        with self.b.tx() as db:
            state=people.settings(db)
            val=people.BASE if key=="*" else people.INITIAL
            return people.update(db,key,{**val,**kw},state["version"])

    def start(self):
        self.st.change("start",self.t,["codex","codex-2"],mode="living",budget=12)

    def turn(self,**kw):
        self.clock.return_value+=4000
        t,p=self.st.take()
        self.st.finish(t,json.dumps({"message":"hi",**kw}))
        return p

    def test_defaults_undo_and_identity(self):
        self.set("*",persona="base")
        self.set("codex",follow=True,write=False,name="Luna")
        self.start()
        s=self.set("*",persona="later")
        self.assertEqual(s["profiles"]["codex"]["persona"],"later")
        self.assertFalse(s["profiles"]["codex"]["write"])
        self.assertEqual(s["profiles"]["codex-2"]["persona"],"base")
        self.assertEqual(self.turn()["identity"]["name"],"Luna")
        with self.b.tx() as db:
            old=people.history(db,"*")[1]
            people.update(db,"*",{},s["version"],old["seq"])
            self.assertEqual(people.settings(db)["profiles"]["codex"]["persona"],"base")
            with self.assertRaises(Conflict):
                people.update(db,"*",people.BASE,s["version"])

    def test_invitations_and_budget(self):
        self.set("codex",style="invited")
        self.start()
        self.assertEqual(self.turn()["next"],"codex-2")
        self.assertEqual(self.turn(invite="codex")["next"],"codex-2")
        self.assertEqual(self.turn()["next"],"codex")
        self.assertEqual(self.turn()["next"],"codex-2")
        self.set("codex-2",style="invited")
        self.clock.return_value+=4000
        self.assertIsNone(self.st.take())
        self.assertEqual(self.st.snapshot()["left"],8)

    def test_review_never_writes(self):
        self.set("codex",style="review")
        self.start()
        self.turn(files={"a.py":"oops"},memory="discard")
        state=self.st.snapshot()
        self.assertEqual(state["projects"][0]["revision"],0)
        self.assertEqual(state["projects"][0]["messages"][0]["action"],"AWAY")
        with self.b.tx() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM experiences").fetchone()[0],0)

    def test_memories_evolution_and_corrections(self):
        self.set("codex",persona="calm",portable="approved")
        self.set("codex-2",growth="adaptive",persona="seed")
        self.start()
        self.turn(memory="private case",trait="patient")
        other=self.turn(trait="different")
        self.assertNotIn("private case",brief(other))
        self.st=Studio(self.b)
        mine=self.turn()
        self.assertEqual(mine["identity"]["persona"],"calm")
        self.assertEqual(mine["identity"]["learned"],"patient")
        self.assertIn("private case",brief(mine))
        self.assertEqual(self.turn()["identity"]["persona"],"different")
        state=self.st.snapshot()
        self.assertNotIn("private case",json.dumps(state))
        with self.b.tx() as db:
            seq=mine["memories"][0]["seq"]
            people.remember(db,state["ids"]["codex"],mine,"memory","corrected",1,"owner",seq)
            with self.assertRaises(Conflict):
                people.remember(db,state["ids"]["codex-2"],mine,"memory","oops",1,"owner",seq)
        self.assertIn("corrected",brief(self.turn()))
        self.st.change("stop")
        self.start()
        p=self.turn()
        self.assertIn("approved",brief(p))
        self.assertNotIn("corrected",brief(p))
        self.assertNotIn("patient",brief(p))

    def test_pinned_and_untrusted(self):
        repo=fixture(self.root)
        (self.root/"requirements.lock").write_text("malformed")
        with patch("locked_packages.fetch") as get:
            result=engineering.execute(repo,lambda:False)
        self.assertEqual(result["code"],125)
        get.assert_not_called()
        for url in ("http://registry.npmjs.org/foo","https://localhost/npm","https://pypi.org@localhost/foo"):
            with self.assertRaises(ValueError):
                locks.fetch(url)
        with patch("locked_packages.fetch",return_value=b"unknown"):
            with self.assertRaises(ValueError):
                locks.archive("node","x","ignored","invalid")
        self.assertFalse((self.root/"node_modules").exists())

    def test_traversal_and_tar_links(self):
        repo=fixture(self.root)
        for i,path in enumerate(("package/../../x","package/file")):
            stream=io.BytesIO()
            with tarfile.open(fileobj=stream,mode="w:gz") as z:
                item=tarfile.TarInfo(path)
                if i:
                    item.type=tarfile.SYMTYPE
                    item.linkname="dest"
                z.addfile(item)
            with patch("locked_packages.archive",return_value=stream.getvalue()),self.assertRaises(ValueError):
                locks.restore(repo,"node",self.root/str(i),lambda:False)
        self.assertFalse((self.root/"x").exists())

    def test_world_clock_does_not_dispatch_or_repeat(self):
        import world_clock
        import project_work
        from office_store import Denied
        self.start()
        self.turn(place="cafe")
        self.turn(place="cafe")
        s=self.st.snapshot()
        p=s["projects"][0]
        self.assertEqual(set(p["encounter"]["members"]),set(p["team"]))
        with self.b.tx() as db:
            with self.assertRaises(Denied):
                world_clock.move(db,p,"outsider","meeting")
            state=world_clock.change(db,0,0)
            project_work.attach(db,p,{"code":1})
            self.assertEqual(world_clock.state(db)["pending"],1)
        self.clock.return_value+=10000
        self.assertEqual(self.st.snapshot()["world"]["at"],state["at"])
        with self.b.tx() as db:
            world_clock.change(db,1,1440)
            self.clock.return_value+=60
            self.assertEqual(world_clock.state(db)["at"],state["at"]+86400)
            world_clock.change(db,2,1)
            self.assertEqual(db.execute("SELECT count(*) FROM events WHERE kind='world_result'").fetchone()[0],1)
        self.assertEqual(self.st.snapshot()["left"],s["left"])
