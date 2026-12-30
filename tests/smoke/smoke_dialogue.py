"""A bounded, unassigned official-client conversation, with no simulated replies."""
import json
from pathlib import Path
import sys
import tempfile
import time
from initiative import Studio
from office_store import Board


def trial(pair=False):
    with tempfile.TemporaryDirectory() as name:
        b=Board(Path(name)/"world.db")
        team=["codex","antigravity"] if pair else ["codex","workbuddy","antigravity"]
        limit=8 if pair else 10
        token=b.pair(b.pair_code("trial"),dict(zip(team,team)))
        s=Studio(b)
        s.change("start",token,team,budget=limit,mode="living",social=True,continuous=True)
        turns=[]
        while True:
            st=s.snapshot()
            p=st["projects"][0]
            c=p["community"]
            if c.get("last_close") or st["status"]!="active" or st["due"]>time.time()+12:
                break
            time.sleep(max(0,st["due"]-time.time())+.1)
            if not s.tick():
                break
            p=s.snapshot()["projects"][0]
            msg=p["messages"][-1]
            turns.append({k:msg.get(k) for k in ("actor","action","reply","place","state","at")})
            print(turns[-1],flush=True)
        restored=Studio(Board(b.path)).snapshot()
        assert restored["left"]+sum(restored["usage"].values())==limit
        assert len(turns)==len(restored["projects"][0]["messages"])
        report=dict(turns=turns,calls=st["usage"],status=st["status"],remaining=st["left"],
                    close=c.get("last_close"),goals=len(p["goals"]),completed=len(c["history"]),
                    team_completed=sum(len(h["team"])>1 for h in c["history"]),revision=p["revision"],
                    cooldown=round(st["due"]-time.time()))
        Path("artifacts/lab/dialogue-pair.json" if pair else "artifacts/lab/dialogue-continuous.json").write_text(json.dumps(report,indent=2),"utf8")
        print("Voluntary close",bool((report["close"] or {}).get("voluntary")),"Completed",report["completed"])


if __name__=="__main__" and sys.argv[1:] in (["--live"],["--live","--pair"]):
    trial("--pair" in sys.argv)
