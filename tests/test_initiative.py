import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

from initiative import Studio
from office_store import Board,Conflict

CLIENTS=["codex","workbuddy","antigravity"]


class StudioTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.board=Board(Path(tmp.name)/"board.db")
        self.token=self.board.pair(self.board.pair_code("local"),{n:n for n in CLIENTS})
        self.studio=Studio(self.board)
        self.clock=self.enterContext(patch("time.time",return_value=1000))

    def start_run(self,**kwargs):
        self.studio.change("start",self.token,CLIENTS,**kwargs)

    def respond(self,reply):
        self.clock.return_value+=10
        ticket,p=self.studio.take()
        self.studio.finish(ticket,reply)
        return p["next"]

    def test_from_empty_board_to_revision(self):
        self.start_run(budget=12)
        self.assertEqual(self.respond("PROPOSE workbuddy Guide\nLet's write"),"codex")
        self.assertEqual(self.respond("QUESTION\nFor who?"),"workbuddy")
        self.assertEqual(self.respond("ANSWER\nStudents"),"codex")
        self.assertEqual(self.respond("JOIN @antigravity editing\nHere's my part"),"workbuddy")
        self.assertEqual(self.respond("JOIN examples\nOne idea"),"antigravity")
        self.respond("DRAFT\nAn article")
        self.assertEqual(self.respond("REVISE\nNeed examples"),"antigravity")
        self.respond("DRAFT\nImproved article")
        self.respond("ACCEPT\nAll criteria met")
        s=self.studio.snapshot()
        self.assertEqual((s["status"],s["left"]),("ended",3))
        self.assertEqual(s["projects"][0]["team"],CLIENTS)
        self.assertEqual(self.board.snapshot()["tasks"],[])
        self.assertIsNone(self.studio.take())

    def test_fail_closed(self):
        self.start_run()
        self.respond("PROPOSE unknown surprise\nBad")
        self.assertEqual(self.studio.snapshot()["status"],"inspect")
        self.assertIsNone(self.studio.take())
        self.studio.change("resume")
        self.respond("PROPOSE workbuddy story\nCreate")
        self.respond("PASS\nNo")
        self.assertEqual(self.respond("PASS\nNo"),"antigravity")
        self.assertEqual(self.studio.snapshot()["projects"][0]["stage"],"declined")

    def test_no_replay(self):
        self.start_run()
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs=[j for j in pool.map(lambda _:self.studio.take(),range(4)) if j]
        self.assertEqual(len(jobs),1)
        recovered=Studio(self.board)
        recovered.recover()
        self.assertEqual(recovered.snapshot()["status"],"inspect")
        self.assertIsNone(recovered.take())
        with self.assertRaises(Conflict):
            self.studio.finish(jobs[0][0],"PASS\nlate")

    def test_budget(self):
        self.start_run(budget=4)
        for doc in ("PROPOSE workbuddy test\nDraft","JOIN review\nnotes","DRAFT\nhello","REVISE\nfix"):
            self.respond(doc)
        self.assertIsNone(self.studio.take())
        self.assertEqual(self.studio.snapshot()["status"],"exhausted")
        self.studio.change("resume",budget=5)
        self.respond("DRAFT\nhello again")
        self.respond("ACCEPT\nGood")
        self.assertEqual(self.studio.snapshot()["left"],3)

    def test_idle_interval_and_restart(self):
        self.start_run(rounds=2)
        self.respond("PASS\nNothing")
        self.clock.return_value+=30
        self.studio=Studio(self.board)
        self.assertIsNone(self.studio.take())
        self.clock.return_value+=3600
        self.assertEqual(self.respond("PASS\nNothing"),"workbuddy")
        self.assertEqual(self.studio.snapshot()["status"],"ended")

    def test_stop_in_flight(self):
        self.start_run()
        t,_=self.studio.take()
        self.studio.change("stop")
        self.studio.finish(t,"PROPOSE workbuddy test\nlate")
        self.assertEqual(self.studio.snapshot()["projects"][0]["messages"],[])

    def test_pause_in_flight(self):
        self.start_run()
        t,_=self.studio.take()
        self.studio.change("pause")
        self.studio.finish(t,"PROPOSE workbuddy test\nprogress")
        self.clock.return_value+=80
        self.assertIsNone(self.studio.take())
        self.studio.change("resume")
        self.assertEqual(self.studio.take()[1]["next"],"workbuddy")

    def test_revoke(self):
        self.start_run()
        t,_=self.studio.take()
        self.board.revoke(self.studio.snapshot()["device"])
        self.studio.finish(t,"PASS\nlate")
        self.assertEqual(self.studio.snapshot()["status"],"stopped")

    def test_expiry(self):
        self.start_run()
        self.clock.return_value+=86401
        self.assertIsNone(self.studio.take())
        self.assertEqual(self.studio.snapshot()["status"],"exhausted")

    def test_disagreement_independent_review(self):
        self.start_run(budget=10)
        self.respond("PROPOSE workbuddy test\nConsider this")
        self.respond("JOIN review\nMy contribution")
        for i in range(3):
            self.respond(f"DRAFT\nRevision {i}")
            self.respond("REVISE\nThe requirement is missing")
        self.assertEqual(self.respond("REVISE\nStill missing"),"antigravity")
        archive=self.studio.archive(0)["items"]
        self.assertEqual(archive[0]["stage"],"unresolved")
        self.start_run()
        self.assertEqual(self.studio.archive(0)["items"],archive)
        self.assertEqual(self.studio.take()[1]["recent"],[])

    def test_declining_peer_not_recalled_as_mediator(self):
        self.start_run(budget=12)
        self.respond("PROPOSE workbuddy test\nConsider this")
        self.respond("PASS\nNo")
        self.respond("JOIN review\nMy contribution")
        for i in range(3):
            self.respond(f"DRAFT\nRevision {i}")
            self.respond("REVISE\nNot ready")
        self.assertEqual(self.studio.snapshot()["status"],"ended")
        self.assertEqual(self.studio.archive(0)["items"][0]["stage"],"unresolved")

    def test_caps_do_not_renew(self):
        self.start_run(budget=4,rounds=6,interval=1440,days=7)
        for _ in range(4):
            self.respond("PASS\nNothing")
            self.clock.return_value+=86400
        self.assertIsNone(self.studio.take())
        self.assertEqual(self.studio.snapshot()["status"],"exhausted")

    def test_no_cross_channel_context(self):
        from initiative import brief
        self.board.submit("private","private text",[])
        self.start_run()
        self.assertNotIn("private text",brief(self.studio.take()[1]))
