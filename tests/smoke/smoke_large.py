"""No model or host execution. Windowed edits and restore on 128 MiB of generated data."""
from pathlib import Path
import tempfile
import time
import json
from office_store import Board
from initiative import Studio, brief

with tempfile.TemporaryDirectory() as tmp:
    base=Path(tmp)
    root=base/"repo"
    root.mkdir()
    for i in range(2048):
        (root/f"part{i:04}.txt").write_bytes(b"x"*65532+b"END\n")
    b=Board(base/"studio.db")
    team=["codex","workbuddy"]
    token=b.pair(b.pair_code("load"),{c:c for c in team})
    s=Studio(b)
    last="part2047.txt"
    s.change("start",token,team,mode="living",repo=dict(root=str(root),read=["."],write=[last],entry=""))
    start=time.monotonic()
    t,p=s.take()
    assert p["total"]==2048 and len(brief(p))<30000 and last not in p["files"]
    s.finish(t,json.dumps(dict(message="read",focus=dict(read=[last],start=65530))))
    with b.tx() as db:
        state=s.read(db)
        state.update(due=0)
        s.save(db,state)
    t,p=s.take()
    assert p["files"][last]=="xxEND\n"
    s.finish(t,json.dumps(dict(message="edit",edits=[[last,"END","NEW"]])))
    assert (root/last).read_bytes().endswith(b"NEW\n")
    s.change("pause")
    s.change("undo",room=p["id"],revision=1)
    assert (root/last).read_bytes().endswith(b"END\n")
    print("PASS 128 MiB / 2048 files, window chars",len(brief(p)),"db bytes",b.path.stat().st_size,
          "seconds",round(time.monotonic()-start,2))
