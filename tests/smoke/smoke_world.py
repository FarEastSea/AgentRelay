"""Exercise real isolated tests against paused virtual time. No model calls."""
from pathlib import Path
import tempfile
import json
from office_store import Board
from initiative import Studio
import world_clock

with tempfile.TemporaryDirectory() as folder:
    base=Path(folder)
    b=Board(base/"data.db")
    ids=["codex","codex-2"]
    token=b.pair(b.pair_code("local"),{"First":"codex"})
    root=base/"src"
    root.mkdir()
    (root/"check.py").write_text("print('TEST COMPLETED')")
    calls=[]
    def participant(p):
        calls.append(p["result"])
        return json.dumps({"message":"received","place":"meeting"})
    s=Studio(b,run=participant)
    s.change("start",token,ids,mode="living",repo=dict(root=str(root),read=["check.py"],write=[],entry="check.py"))
    with b.tx() as db:
        world_clock.change(db,0,0)
    assert s.tick()
    assert len(calls)==1 and calls[0]["code"]==0 and "TEST COMPLETED" in calls[0]["output"]
    assert s.snapshot()["world"]["pending"]==1
    assert "places" not in s.snapshot()["projects"][0]
    s=Studio(b,run=participant)
    s.recover()
    with b.tx() as db:
        world_clock.change(db,1,1440)
        world_clock.change(db,2,1)
        assert db.execute("SELECT count(*) FROM events WHERE kind='world_result'").fetchone()[0]==1
    assert not s.tick()
    assert len(calls)==1 and s.snapshot()["world"]["pending"]==0
    print("Real Python test finished during pause; one result, no duplicate dispatch")
    s.change("stop")
