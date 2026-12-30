import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from initiative import Studio
from office import write_private
from office_store import Board,Denied,Conflict
import individuals
from world_snapshot import backup,restore


class Recovery(TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base=Path(folder.name).resolve()
        self.source=self.base/"source"
        self.dest=self.base/"recovered"
        self.path=self.base/"sample.relay"
        self.b=Board(self.source/"office.sqlite3")
        self.s=Studio(self.b)
        self.desktop=self.b.pair(self.b.pair_code("本机 CLI"),{"Local":"codex"})
        write_private(self.source/"desktop-node.json",self.desktop)
        self.peer=self.b.pair(self.b.pair_code("remote"),{"Peer":"antigravity"})
        self.member=next(m for m in self.b.snapshot()["members"] if m["name"]=="Peer")

    def test_live_export_and_restore(self):
        self.s.change("start",self.desktop,["codex","codex-2"],mode="living")
        ticket,p=self.s.take()
        self.s.finish(ticket,json.dumps(dict(message="ok",trait="careful",files={"case.py":"x=1"})))
        self.b.submit("remote","review",[self.member["id"]])
        old=self.b.claim(self.peer)
        one_time=self.b.pair_code("unused")
        backup(self.source,self.path)
        self.assertEqual(self.s.snapshot()["status"],"active")
        self.assertEqual(self.b.snapshot()["tasks"][0]["state"],"running")
        with self.assertRaises(ValueError):
            backup(self.source,self.path)
        restored_owner=restore(self.dest,self.path)
        self.assertTrue(restored_owner.is_file())
        with self.assertRaises(ValueError):
            restore(self.dest,self.path)
        board=Board(self.dest/"office.sqlite3")
        studio=Studio(board)
        self.assertEqual(studio.snapshot()["status"],"stopped")
        for token in (self.desktop,self.peer):
            with self.assertRaises(Denied):
                board.claim(token)
        with self.assertRaises(Denied):
            board.pair(one_time,{"intruder":"codex"})
        self.assertEqual(board.snapshot()["tasks"][0]["state"],"inspect")
        local=json.loads((self.dest/"desktop-node.json").read_text())
        self.assertNotEqual(local,self.desktop)
        studio.change("start",local,["codex","codex-2"],mode="living",continue_id=p["id"])
        ticket,current=studio.take()
        if current["next"]!=p["next"]:
            self.assertNotIn("learned",current["identity"])
            studio.finish(ticket,json.dumps(dict(message="pass")))
            with board.tx() as db:
                state=studio.read(db)
                state["due"]=0
                studio.save(db,state)
            _,current=studio.take()
        self.assertEqual(current["next"],p["next"])
        self.assertEqual(current["identity"]["learned"],"careful")
        new=board.pair(board.rejoin_code(self.member["device"],4),{"Peer":"antigravity"})
        with self.assertRaises(Conflict):
            board.finish(new,old["id"],old["lease"],"stale")
        self.assertIsNone(board.claim(new))
        self.b.finish(self.peer,old["id"],old["lease"],"original valid")

    def test_reconnect(self):
        did=self.member["device"]
        with self.assertRaises(Conflict):
            self.b.rejoin_code(did,4)
        self.b.revoke(did)
        old=self.b.rejoin_code(did,7)
        code=self.b.rejoin_code(did,1)
        with self.assertRaises(Denied):
            self.b.pair(old,{"Peer":"antigravity"})
        with self.assertRaises(Conflict):
            self.b.pair(code,{"Other":"antigravity"})
        new=self.b.pair(code,{"Peer":"antigravity"})
        self.assertEqual(self.b.public(new,0),[])
        with self.assertRaises(Denied):
            self.b.claim(new)
        with self.assertRaises(Denied):
            self.b.public(self.peer,0)
        with self.assertRaises(Denied):
            self.b.pair(code,{"Peer":"antigravity"})
        self.assertEqual(self.member,next(m for m in self.b.snapshot()["members"] if m["name"]=="Peer"))

    def test_expiration_and_old_code_not_carried(self):
        self.b.revoke(self.member["device"])
        code=self.b.rejoin_code(self.member["device"],4)
        backup(self.source,self.path)
        restore(self.dest,self.path)
        with self.assertRaises(Denied):
            Board(self.dest/"office.sqlite3").pair(code,{"Peer":"antigravity"})
        with patch("office_store.time.time",return_value=9999999999),self.assertRaises(Denied):
            self.b.pair(code,{"Peer":"antigravity"})

    def test_busy_snapshot_and_invalid_archive(self):
        with self.b.tx() as db:
            self.s.save(db,dict(status="active",operation={"write":True}))
        with self.assertRaises(ValueError):
            backup(self.source,self.path)
        self.assertFalse(self.path.exists())
        self.path.write_bytes(b"")
        with self.assertRaises(ValueError):
            restore(self.dest,self.path)
        self.assertFalse(self.dest.exists())
