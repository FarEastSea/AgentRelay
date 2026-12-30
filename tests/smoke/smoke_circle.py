"""Optional official-client trial with no assignment, no repository and no observer."""
import sys
import json
from pathlib import Path
import tempfile
import time

from initiative import Studio
from office_store import Board


def trial():
    with tempfile.TemporaryDirectory() as folder:
        board=Board(Path(folder)/"synthetic.sqlite")
        clients=["antigravity","codex","workbuddy"]
        token=board.pair(board.pair_code("circle"),{n:n for n in clients})
        studio=Studio(board)
        studio.change("start",token,clients,mode="living",social=True,budget=6)
        while True:
            s=studio.snapshot()
            if s["status"]!="active" or s["due"]>time.time()+10:
                break
            time.sleep(max(0,s["due"]-time.time())+.05)
            if not studio.tick():
                break
            p=studio.snapshot()["projects"][0]
            msg=p["messages"][-1]
            print({k:msg.get(k) for k in ["actor","action","invite","number","reply","place"]},flush=True)
        restored=Studio(Board(board.path)).snapshot()
        p=restored["projects"][0]
        c=p["community"]
        report=dict(turns=len(p["messages"]),calls=restored["usage"],status=restored["status"],
            contributions=sum(m["action"] in ("TALK","COMMIT") for m in p["messages"]),
            replies=sum(r["replies"] for r in c["links"]),meetings=sum(r["meetings"] for r in c["links"]),
            goals=len(p["goals"]),completed=len(c["history"]),pins=len(c.get("objects",{})))
        print(report)
        assert restored["left"]+sum(report["calls"].values())==6
        assert report["contributions"]>=2 and len(report["calls"])==3
        return report


if __name__=="__main__":
    if sys.argv[1:]!=["--live"]:
        raise SystemExit("Use --live to spend official client quota")
    Path("artifacts/lab/circle.json").write_text(json.dumps(trial(),indent=2),"utf8")
