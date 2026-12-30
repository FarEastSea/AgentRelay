import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import engineering
import individuals as person
import office
import repository
import worlds
from office_install import deploy,APP,verify
from office_store import Board,Denied,Conflict,LEASE
from initiative import Studio


class Expansion(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()

    def board(self,world="default"):
        board=Board(worlds.folder(self.root,world)/"office.sqlite3")
        Studio(board)
        return board

    def test_world_transfer(self):
        a,b=self.board(),self.board("work")
        token=a.pair(a.pair_code("PC"),{"Alex":"codex"})
        a.public(token,0,"private","one")
        with self.assertRaises(Denied):
            b.public(token,0)
        with a.tx() as db:
            person.update(db,"codex",dict(person.INITIAL,persona="calm",name="Alex",portable="allowed"),0)
            person.remember(db,"id",dict(id="project",goal="g"),"trait","secret",1)
        worlds.transfer(self.root,"default","work","codex")
        with b.tx() as db:
            profile=person.settings(db)["profiles"]["codex"]
            self.assertEqual(profile["persona"],"calm")
            self.assertFalse(profile["write"] or profile["portable"])
            self.assertEqual(person.evolution(db,"id","project"),[])
        self.assertFalse(b.snapshot()["events"])
        with self.assertRaises(Conflict):
            worlds.transfer(self.root,"default","work","codex",True)
        self.board("third")
        worlds.transfer(self.root,"default","third","codex",True)
        with self.board("third").tx() as db:
            self.assertEqual(person.settings(db)["profiles"]["codex"]["portable"],"allowed")

    def test_world_ids(self):
        for key in ("CON","nul","com1","../x","X","default.","","x/y","x:y"):
            with self.assertRaises(ValueError):
                worlds.folder(self.root,key)

    def test_long_term(self):
        p=dict(goal="g",id="project")
        a=self.board()
        day=86400
        with a.tx() as db:
            for d in [1,2,3,3,3]:
                with patch("time.time",return_value=d*day):
                    person.remember(db,"id",p,"trait","steady",.8)
            with patch("time.time",return_value=4*day):
                person.remember(db,"id",p,"trait","novel",.9)
                for i in range(125):
                    person.remember(db,"id",p,"memory","event",.5)
        with self.board().tx() as db:
            with patch("time.time",return_value=4*day):
                person.recall(db,p,"id",dict(person.INITIAL,growth="adaptive"))
                self.assertEqual(p["identity"]["persona"],"steady")
                self.assertEqual(p["identity"]["evolution"][0]["days"],3)
            self.assertEqual(person.evolution(db,"id",p["id"],450*day),[])
            person.remember(db,"id",p,"trait","new",1,"owner",1)
            self.assertEqual([r["detail"] for r in person.evolution(db,"id",p["id"])],["new"])

    def test_leases(self):
        board=self.board()
        a=board.pair(board.pair_code("A"),{"Alex":"codex"})
        b=board.pair(board.pair_code("B"),{"Bee":"codex"})
        wid=board.submit("first","goal",[board.snapshot()["members"][0]["id"]])
        with patch("time.time",return_value=1000) as now:
            job=board.claim(a)
            now.return_value+=LEASE-1
            for token,key in [(a,"bad"),(b,job["lease"])]:
                with self.assertRaises(Conflict):
                    board.renew(token,wid,key)
            board.renew(a,wid,job["lease"])
            now.return_value+=5
            self.assertIsNone(board.claim(b))
            self.assertEqual(board.snapshot()["tasks"][0]["state"],"running")
            now.return_value+=LEASE
            with self.assertRaises(Conflict):
                board.renew(a,wid,job["lease"])

    def test_native_pin(self):
        for name in ("x.c","test.py"):
            (self.root/name).write_text("")
        plan=self.root/"math.native.json"
        plan.write_text('{"sources":["../x.c"]}')
        def config():
            return repository.configure(str(self.root),["."],[],"test.py",plan.name)
        with self.assertRaises(ValueError):
            config()
        plan.write_text('{"sources":["x.c"]}')
        repo=config()
        plan.write_text('{}')
        with patch("isolated_run.execute") as execute:
            result=engineering.execute(repo,lambda:False)
            self.assertEqual(result["code"],125)
            execute.assert_not_called()

    def test_install(self):
        source=self.root/"source.exe"
        target=self.root/"installed"
        source.write_bytes(b"one")
        deploy("install",source,target)
        deploy("install",source,target)
        source.write_bytes(b"two")
        deploy("install",source,target)
        self.assertEqual((target/APP).read_bytes(),b"two")
        deploy("rollback",source,target)
        self.assertEqual((target/APP).read_bytes(),b"one")
        extra=target/"notes.txt"
        extra.write_text("mine")
        with self.assertRaises(ValueError):
            deploy("uninstall",source,target)
        self.assertTrue(extra.is_file())
        extra.unlink()
        deploy("uninstall",source,target)
        self.assertFalse(target.exists())
        deploy("uninstall",source,target)

    def test_interrupted_switch(self):
        target=self.root/"installed"
        source=self.root/"source.exe"
        source.write_bytes(b"one")
        deploy("install",source,target)
        source.write_bytes(b"two")
        rename=Path.rename
        def partial(path,dest):
            if path.name=="payload":
                raise OSError
            return rename(path,dest)
        with patch.object(Path,"rename",partial),self.assertRaises(OSError):
            deploy("install",source,target)
        verify(target)
        self.assertEqual((target/APP).read_bytes(),b"one")
        (target/APP).write_bytes(b"modified")
        with self.assertRaises(ValueError):
            deploy("uninstall",source,target)
