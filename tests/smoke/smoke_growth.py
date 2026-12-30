"""Real wall-clock samples. Explicit runs only. No user project or account secrets in report."""
import json
import time
import sys
from datetime import datetime, timezone
from pathlib import Path
from office_store import Board
from initiative import Studio,assignment
import individuals as people


def prior_day_recalls(db,member,room,habits,now):
    """Count prior-day records actually selected for context, without exporting traits."""
    boundary=int(now//86400)*86400
    return sum(1 for habit in habits if db.execute(
        """SELECT 1 FROM experiences WHERE seq=? AND member=? AND room=?
           AND kind='trait' AND at<?""",(habit["seq"],member,room,boundary)).fetchone())


def samples(folder):
    return [json.loads(line) for line in (folder/"samples.jsonl").read_text("utf8").splitlines()]


def cross_day(folder):
    rows=samples(folder)
    now=time.time()
    day=int(now//86400)
    baseline=int(rows[0]["at"]//86400)
    if day-baseline not in (1,2) or any(int(row["at"]//86400)>=day for row in rows):
        print("Outside sampling window or already sampled")
        return
    path=folder/"growth.sqlite3"
    if not path.is_file():
        raise RuntimeError("Study database missing")
    board=Board(path)
    studio=Studio(board)
    with board.tx() as db:
        s=studio.read(db)
        profiles=people.settings(db)["profiles"]
        if (s["clients"]!=["antigravity","antigravity-2"] or s["mode"]!="living"
                or len(s["projects"])!=1 or "repo" in s["projects"][0]
                or any(s["projects"][0].get(key) for key in ("community","grants","selected"))
                or any(profiles[k]["write"] or profiles[k]["style"]!="review" for k in s["clients"])
                or s["ticket"] or s["status"] not in ("active","exhausted")
                or now<s["due"] or now>=s["expires"]):
            raise RuntimeError("Study paused, changed or not due")
    # Reserve the entire window before any external call, including uncertain outcomes.
    marker=folder/("sample-"+datetime.fromtimestamp(now,timezone.utc).date().isoformat()+".started")
    marker.touch(exist_ok=False)
    run(folder,day)


def run(folder,day=None):
    path=folder/"growth.sqlite3"
    fresh=not path.exists()
    board=Board(path)
    studio=Studio(board)
    keys=["antigravity","antigravity-2"]
    if fresh:
        token=board.pair(board.pair_code("sample"),{"sample":"antigravity"})
        with board.tx() as db:
            for alias,mode in zip(keys,["core","adaptive"]):
                value=dict(people.INITIAL,growth=mode,style="review",write=False,
                    persona="你关注团队讨论的质量。与同伴讨论怎样用小实验检验一个日常决策。回顾真实交流带来的习惯变化，确有变化可用 trait 记录。")
                people.update(db,alias,value,people.settings(db)["version"])
        studio.change("start",token,keys,mode="living",budget=12,days=7)
    if day is None and not fresh and studio.snapshot()["status"]=="inspect":
        studio.change("resume")
    report=folder/"samples.jsonl"
    for i in range(2 if not fresh else 4):
        if i:
            time.sleep(60)
        board=Board(path)
        studio=Studio(board)
        if day is not None:
            if int(time.time()//86400)!=day:
                break
            if studio.snapshot()["status"]=="exhausted":
                studio.change("resume",budget=4,days=2)
        with board.tx() as db:
            s=studio.read(db)
            if s["status"]!="active" or s["ticket"] or time.time()>=s["expires"]:
                break
            if day is not None:
                # A new sampling day observes each policy once. A prior-day
                # absence is not permission to sample the other policy twice.
                p=s["projects"][0]
                if any(p.get(key) for key in ("community","grants","selected")):
                    raise RuntimeError("Study access changed")
                actor=s["clients"][i]
                if actor in p.get("absent",[]):
                    last=next((m for m in reversed(p["messages"]) if m["actor"]==actor),None)
                    if not last or last["action"]!="AWAY" or int(last["at"]//86400)>=day:
                        raise RuntimeError("Unconfirmed or same-day absence")
                    p["absent"].remove(actor)
                p["next"]=actor
            s.update(due=time.time())
            studio.save(db,s)
        job=studio.take()
        if not job:
            break
        ticket,p=job
        actor=p["next"]
        start=time.time()
        reply=assignment(p)
        try:
            fields={k:[type(v).__name__,len(v) if isinstance(v,str) else None]
                    for k,v in json.loads(reply).items() if k in {"message","memory","trait","notebook","goal","progress","invite"}}
        except (ValueError,AttributeError):
            fields={}
        studio.finish(ticket,reply)
        with board.tx() as db:
            state=studio.read(db)
            mid=state["ids"][actor]
            traits=people.evolution(db,mid,p["id"])
            item=dict(fields=fields,at=start,seconds=round(time.time()-start,1),actor=actor,
                      mode=p["identity"]["growth"],recalled=len(p["identity"].get("evolution",[])),
                      prior_day_context=prior_day_recalls(db,mid,p["id"],p["identity"].get("evolution",[]),start),
                      observed=len(traits),days=max([r["days"] for r in traits] or [0]),
                      action=state["projects"][0]["messages"][-1]["action"])
        with report.open("a",encoding="utf8") as out:
            out.write(json.dumps(item)+"\n")
        print(item,flush=True)
        if item["action"]=="AWAY":
            break


if __name__=="__main__":
    root=Path("artifacts/growth-study")
    if sys.argv[1:]==["--live"]:
        root.mkdir(exist_ok=True)
        run(root)
    elif sys.argv[1:]==["--cross-day"]:
        cross_day(root)
    elif sys.argv[1:]!=["--report"]:
        raise SystemExit("Choose --live, --cross-day or --report")
    rows=[{k:v for k,v in r.items() if k!="fields"} for r in samples(root)]
    out=Path("artifacts/lab/growth.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(rows,indent=2)+"\n","utf8")
    print(len(rows),"samples across",len({int(r["at"]//86400) for r in rows}),"UTC dates")
