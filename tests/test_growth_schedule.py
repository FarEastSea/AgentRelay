"""Date guard tests with synthetic times only. Never touches the actual study."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tests.smoke.smoke_growth import Board, Studio, people, cross_day, run


class SamplingTests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.report=self.folder/"samples.jsonl"
        self.report.write_text(json.dumps({"at":86400.0}),"utf8")
        self.exchange=self.enterContext(patch("tests.smoke.smoke_growth.run"))
        self.clock=self.enterContext(patch("tests.smoke.smoke_growth.time.time",return_value=2*86400+3600))
        board=Board(self.folder/"growth.sqlite3")
        studio=self.studio=Studio(board)
        token=board.pair(board.pair_code("sample"),{"sample":"antigravity"})
        aliases=["antigravity","antigravity-2"]
        with board.tx() as db:
            for key in aliases:
                people.update(db,key,dict(people.INITIAL,style="review",write=False),people.settings(db)["version"])
        studio.change("start",token,aliases,mode="living",budget=12,days=7)

    def test_one_turn_per_policy_after_absence(self):
        with self.studio.board.tx() as db:
            state=self.studio.read(db)
            p=state["projects"][0]
            p["absent"]=["antigravity-2"]
            p["messages"]=[dict(actor="antigravity-2",at=86401,action="AWAY")]
            self.studio.save(db,state)
        self.report.write_text(self.report.read_text()+"\n")
        seen=[]
        def reply(p):
            seen.append(p["next"])
            return json.dumps(dict(message="test",idle=True))
        with patch("tests.smoke.smoke_growth.assignment",side_effect=reply),patch("tests.smoke.smoke_growth.time.sleep"):
            self.exchange.side_effect=run
            cross_day(self.folder)
            cross_day(self.folder)
        self.assertEqual(seen,["antigravity","antigravity-2"])
        self.assertEqual(self.studio.snapshot()["left"],10)

    def test_closed_window(self):
        for day in (0,1,4,5):
            self.clock.return_value=day*86400+60
            cross_day(self.folder)
        self.exchange.assert_not_called()

    def test_uncertain_sample_not_retried(self):
        self.exchange.side_effect=TimeoutError
        with self.assertRaises(TimeoutError):
            cross_day(self.folder)
        with self.assertRaises(FileExistsError):
            cross_day(self.folder)
        self.exchange.assert_called_once_with(self.folder,2)

    def test_prior_context_only_counts_earlier_scoped_records(self):
        import sqlite3
        from tests.smoke.smoke_growth import prior_day_recalls
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE experiences(seq,member,room,kind,at)")
            db.executemany("INSERT INTO experiences VALUES(?,?,?,?,?)",[
                (1,"a","one","trait",86399),(2,"a","one","trait",86400),
                (3,"b","one","trait",70000),(4,"a","two","trait",70000),
                (5,"a","one","memory",70000)])
            self.assertEqual(prior_day_recalls(db,"a","one",[{"seq":n} for n in range(1,6)],90000),1)
        db.close()

    def test_explicit_pause(self):
        self.studio.change("pause")
        with self.assertRaises(RuntimeError):
            cross_day(self.folder)
        self.exchange.assert_not_called()
