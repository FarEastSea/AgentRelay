"""Durable publication and bounded project test feedback for Studio."""
import json
import time
import repository
import isolated_run
import engineering
import world_clock
import secrets
from office_store import Conflict


def init(db):
    world_clock.init(db)
    db.execute("CREATE TABLE IF NOT EXISTS builds(room TEXT PRIMARY KEY, tag TEXT, body BLOB)")
    db.execute("""CREATE TABLE IF NOT EXISTS patches(
        room TEXT,rev INTEGER,body TEXT,PRIMARY KEY(room,rev))""")


def attach(db,p,result):
    archive=result.pop("_artifact",None)
    if archive:
        tag=secrets.token_hex(12)
        db.execute("INSERT OR REPLACE INTO builds VALUES(?,?,?)",(p["id"],tag,archive))
        result["artifact"]=tag
    result["version"]=p["revision"]
    p["result"]=result
    world_clock.result(db,p,result)


def reserve(db,s,p,ticket):
    delta=p.pop("_delta",{})
    run=p.pop("_run",False)
    if delta:
        db.execute("INSERT INTO patches VALUES(?,?,?)",
                   (p["id"],p["revision"],json.dumps(delta,ensure_ascii=False)))
    if delta or run:
        s.update(ticket=ticket,operation=dict(write=bool(delta),run=run))


def patch(db,p):
    row=db.execute("SELECT body FROM patches WHERE room=? AND rev=?",(p["id"],p["revision"])).fetchone()
    if not row:
        raise Conflict("No change to restore")
    return json.loads(row[0])


def revert(db,p,partial=False):
    message=next((m for m in reversed(p["messages"]) if m.get("version")==p["revision"]
                  and m["action"]=="COMMIT"),None)
    if not message or message.get("reverted") or message.get("failed"):
        raise Conflict("No change to restore")
    changes=patch(db,p)
    inverse={}
    for name,(before,after) in changes.items():
        path=repository.resolve(p["repo"],name,True)
        current=repository.read(p["repo"],name) if path.exists() else None
        if partial and current==before:
            continue
        if current!=after:
            raise Conflict("Externally modified")
        inverse[name]=[after,before]
    repository.publish(p["repo"],inverse)
    message["reverted"]=True
    p["errors"]=[]
    p.pop("result",None)


def interrupted(db,s):
    op=s.get("operation",{})
    if op.get("write"):
        p=s["projects"][0]
        try:
            revert(db,p,True)
        except (ValueError,Conflict,OSError):
            p["errors"]=["发布中断且工作区已改变，请对照备份核查"]
    s.pop("operation",None)


def allowed(board,db,s,ticket):
    return (s.get("ticket")==ticket and s["status"]!="stopped" and time.time()<s["expires"]
            and board.available(db,s["ids"][s["clients"][0]]))


def complete(studio,ticket):
    board=studio.board
    with board.tx() as db:
        s=studio.read(db)
        if s.get("ticket")!=ticket or "operation" not in s:
            return
        p=s["projects"][0]
        op=s["operation"]
        if not allowed(board,db,s,ticket):
            if op["write"]:
                p["messages"][-1]["reverted"]=True
            s.pop("operation")
            s.update(ticket=None,status="stopped",reason="授权已结束")
            studio.save(db,s)
            return
        if op["write"]:
            try:
                repository.publish(p["repo"],patch(db,p))
            except (ValueError,OSError,Conflict):
                p["errors"]=["文件发生变化或无法写入，已中断发布，请核查"]
                p["messages"][-1]["failed"]=True
                s.update(status="inspect",reason=p["errors"][0])
                op["run"]=False
            else:
                p["errors"]=[]
            if p.get("community") and not op["run"]:
                import society
                society.verified(p,not p["errors"])
            op["write"]=False
        if not op["run"]:
            s.pop("operation")
            s["ticket"]=None
        studio.save(db,s)
        if not op["run"]:
            return
        repo=p["repo"]

    def abort():
        if studio.closed.is_set():
            return True
        with board.tx() as db:
            return not allowed(board,db,studio.read(db),ticket)

    try:
        result=engineering.execute(repo,abort)
    except Exception as exc:
        result=dict(entry=repo["entry"],code=125,output="执行环境不可用 "+type(exc).__name__)
    with board.tx() as db:
        s=studio.read(db)
        if s.get("ticket")!=ticket:
            return
        if allowed(board,db,s,ticket):
            p=s["projects"][0]
            attach(db,p,result)
            msg=p["messages"][-1]
            msg["exit"]=result["code"]
            if p.get("community"):
                import society
                society.verified(p,not result["code"])
            if result["code"]:
                for goal in p["goals"]:
                    if goal["title"]==p["messages"][-1]["role"] and goal["state"]=="done":
                        goal["state"]="blocked"
                if p.get("community"):
                    society.phase(p)
        s.pop("operation")
        s["ticket"]=None
        studio.save(db,s)
