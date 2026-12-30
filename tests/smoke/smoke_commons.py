"""Explicit opt-in: six official CLI turns on an empty private project."""
import json
import sys
import tempfile
import time
from pathlib import Path
from initiative import Studio
from office_store import Board
import commons


def run(root):
    board=Board(root/"test.db")
    clients=["codex","antigravity","workbuddy"]
    token=board.pair(board.pair_code("Local"),{n:n for n in clients})
    studio=Studio(board)
    studio.change("start",token,clients,budget=6,mode="living")
    out=Path("artifacts/commons")
    out.mkdir(exist_ok=True)
    for index in range(6):
        # Simulate waking up after a long break; re-open the database every time.
        studio=Studio(board)
        with board.tx() as db:
            s=studio.read(db)
            s["due"]=time.time()
            studio.save(db,s)
        assert studio.tick()
        s=studio.snapshot()
        p=s["projects"][0]
        print(index,s["status"],s["reason"],p["goal"],p["paths"],flush=True)
        (out/"room.json").write_text(json.dumps(p,ensure_ascii=False,indent=2),"utf8")
        with board.tx() as db:
            (out/"project.zip").write_bytes(commons.bundle(db,p["id"],p["revision"]))
        if s["status"]!="active":
            break
    assert s["status"]=="exhausted" and p["revision"] and p["goals"]
    assert not board.snapshot()["tasks"]


if __name__=="__main__" and "--live" in sys.argv:
    with tempfile.TemporaryDirectory() as root:
        run(Path(root))
