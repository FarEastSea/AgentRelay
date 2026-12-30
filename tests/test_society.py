import json
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from initiative import Studio
from office_store import Board, Conflict, event
import society, world_clock


class Circle(TestCase):
    team=["codex","antigravity"]

    def setUp(self):
        folder=self.enterContext(tempfile.TemporaryDirectory())
        self.board=Board(Path(folder)/"s.db")
        self.token=self.board.pair(self.board.pair_code("local"),{n:n for n in self.team})
        self.s=Studio(self.board)
        self.now=self.enterContext(patch("time.time",return_value=83000))

    def start(self,**kw):
        self.s.change("start",self.token,self.team,mode="living",social=True,budget=12,days=2,**kw)
        return self.room()["id"]

    def room(self):
        return self.s.snapshot()["projects"][0]

    def step(self,**kw):
        self.now.return_value+=4000
        t,p=self.s.take()
        self.s.finish(t,json.dumps(dict(message="一起讨论",**kw)))
        self.assertIn(self.room()["messages"][-1]["action"],("TALK","COMMIT","REST"))
        return p

    def test_cooperation(self):
        self.start()
        self.step(place="cafe",pin="看书",invite="antigravity")
        self.step(place="cafe",reply=1,goal="工具",invite="codex")
        self.assertEqual(self.room()["community"]["phase"],"work")
        self.now.return_value+=86400
        p=self.step(reply=2,goal="工具",files={"summary.md":"hello"})
        self.assertEqual(p["social_view"]["当地物件"]["text"],"看书")
        self.step(reply=3,goal="工具",state="done",progress="读过了")
        self.s=Studio(self.board)
        p=self.step()
        view=p["social_view"]
        self.assertEqual(view["阶段"],"social")
        self.assertEqual(view["最近结项"][0]["summary"],"读过了")
        self.assertEqual([m[1] for m in view["上次对话"][0]],[3,4])
        r=view["共同经历"][0]
        self.assertEqual((r["replies"],r["meetings"],r["projects"],len(r["utc_days"])),(3,1,1,2))

    def test_pause_inflight(self):
        key=self.start()
        t,p=self.s.take()
        for i in range(2):
            society.post(self.s,key,"abcdefgh","hi","antigravity")
        with self.assertRaises(Conflict):
            society.post(self.s,key,"abcdefgh","bye","antigravity")
        self.s.finish(t,'{"message":"ok"}')
        with self.board.tx() as db:
            world_clock.change(db,world_clock.state(db)["revision"],0)
        self.now.return_value+=10
        self.assertIsNone(self.s.take())
        self.assertEqual(self.s.snapshot()["left"],11)
        with self.board.tx() as db:
            world_clock.change(db,world_clock.state(db)["revision"],1)
        t,p=self.s.take()
        self.assertEqual(p["next"],"antigravity")
        self.assertEqual(len(p["social_view"]["主人留言"]),1)
        self.assertFalse(p["community"]["inbox"])

    def note(self,text):
        with self.board.tx() as db:
            event(db,"note","owner",dict(text=text))

    def test_public(self):
        self.note("@交流圈 before")
        self.start(broadcast=True)
        self.note("ignored")
        self.note("@交流圈 after")
        t,p=self.s.take()
        self.assertEqual([n["text"] for n in p["social_view"]["公开白板来信"]],["after"])
        self.s.finish(t,'{"message":"@交流圈 test"}')
        self.assertIsNone(self.s.take())
        self.note("@交流圈 next")
        t,p=self.s.take()
        self.assertEqual([n["text"] for n in p["social_view"]["公开白板来信"]],["after","next"])

    def test_private(self):
        with self.assertRaises(Conflict):
            self.start(broadcast=True,files={"file.md":"private"})
        self.start()
        self.note("@交流圈 ignored")
        self.assertFalse(self.step()["social_view"]["公开白板来信"])
        with self.board.tx() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events WHERE kind='note'").fetchone()[0],1)

    def test_mobile(self):
        self.start(broadcast=True)
        guest=self.board.mobile(self.board.pair_code("phone",3,mobile=True))["token"]
        self.board.public(guest,0,"@交流圈 hi","unique")
        p=self.step(notebook="private")
        self.assertEqual(p["social_view"]["公开白板来信"][0]["text"],"hi")
        self.assertEqual([m["text"] for m in self.board.public(guest,0)],["@交流圈 hi","一起讨论"])

    def test_failed_check(self):
        self.start()
        self.step(goal="test",state="done",files={"test.py":"def invalid("})
        self.assertFalse(self.room()["community"]["history"])
        self.assertEqual(self.room()["goals"][0]["state"],"blocked")
        self.step(goal="test",state="done",files={"test.py":"pass"})
        self.assertEqual(len(self.room()["community"]["history"]),1)

    def test_voluntary_close_and_wake(self):
        key=self.start(continuous=True)
        self.step()
        self.step(idle=True,reply=1)
        self.step(idle=True,reply=2)
        s=self.s.snapshot()
        c=self.room()["community"]
        self.assertEqual(c["last_close"]["number"],3)
        self.assertEqual(s["due"]-self.now.return_value,7200)
        self.assertIsNone(self.s.take())
        society.post(self.s,key,"message1","next","")
        _,p=self.s.take()
        self.assertEqual(p["community"]["quiet"],0)
        self.assertEqual(p["social_view"]["主人留言"][0]["text"],"next")

    def test_private_recipient(self):
        from initiative import brief
        room=self.start()
        self.step(side=dict(to=["antigravity"],text="private-note"))
        society.post(self.s,room,"msg-to-one","one-reader","antigravity",True)
        second=self.step()
        self.assertIn("private-note",brief(second))
        self.assertIn("one-reader",brief(second))
        self.assertNotIn("one-reader",brief(self.step()))
        p=self.room()
        p["next"]="workbuddy"
        p["team"].append("workbuddy")
        self.assertNotIn("private-note",json.dumps(society.perceive(p,{"at":1})))
        self.assertNotIn("private-note",json.dumps(p["messages"]))

    def test_dropout_does_not_count_as_consent(self):
        self.start(continuous=True)
        self.step(idle=True)
        self.now.return_value+=10
        ticket,p=self.s.take()
        self.s.finish(ticket,None)
        self.assertFalse(self.room()["community"]["last_close"]["voluntary"])

    def test_invalid(self):
        self.start()
        t,p=self.s.take()
        self.s.finish(t,'{"message":"x","place":"cafe","reply":1,"pin":"x"}')
        self.assertNotIn("objects",self.room()["community"])
        self.assertFalse(self.room().get("places"))
