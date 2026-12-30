"""Local member policy and scoped, auditable memories. Owner edits only."""
import json
import time
import re
from office_store import Conflict
import seats

BASE=dict(autoselect=False,style="active",growth="core",persona="")
INITIAL=dict(meeting=True,name="",follow=False,write=True,portable="",**BASE)


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS settings_log(
        seq INTEGER PRIMARY KEY, alias TEXT, at REAL, data TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS experiences(
        seq INTEGER PRIMARY KEY, member TEXT, room TEXT, at REAL, kind TEXT,
        detail TEXT, confidence REAL, source TEXT, goal TEXT, replaces INTEGER)""")
    db.execute("CREATE INDEX IF NOT EXISTS experience_revision ON experiences(replaces)")
    db.execute("CREATE INDEX IF NOT EXISTS trait_scope ON experiences(member,room,kind,seq)")
    db.execute("CREATE INDEX IF NOT EXISTS recall_scope ON experiences(member,room,seq)")


def settings(db):
    rows=db.execute("""SELECT * FROM settings_log WHERE seq IN
        (SELECT max(seq) FROM settings_log GROUP BY alias) ORDER BY seq""").fetchall()
    configs={r["alias"]:json.loads(r["data"]) for r in rows}
    default={**BASE,**configs.pop("*",{})}
    return dict(version=rows[-1]["seq"] if rows else 0,default=default,
                profiles={k:{**INITIAL,**v,**(default if v["follow"] else {})} for k,v in configs.items()})


def update(db,alias,value,version,restore=None):
    cfg=settings(db)
    if cfg["version"]!=version:
        raise Conflict("Stale settings")
    if alias!="*":
        seats.provider(alias)
    if restore is not None:
        row=db.execute("SELECT data FROM settings_log WHERE seq=? AND alias=?",(restore,alias)).fetchone()
        if not row:
            raise Conflict("Missing revision")
        value=json.loads(row[0])
    if alias!="*" and "meeting" not in value:
        value={**value,"meeting":cfg["profiles"].get(alias,INITIAL)["meeting"]}
    value={"autoselect":False,**value}
    required=BASE if alias=="*" else INITIAL
    if set(value)!=set(required) or any(type(value[k])!=type(v) for k,v in required.items()):
        raise Conflict("Invalid profile")
    if value["style"] not in ("active","invited","review") or value["growth"] not in ("core","adaptive"):
        raise Conflict("Invalid policy")
    for key,size in (("name",32),("persona",500),("portable",800)):
        if key in value:
            value[key]=value[key].strip()
            if len(value[key])>size or "\0" in value[key]:
                raise Conflict("Invalid profile field")
    if alias!="*":
        label=value["name"].casefold()
        if label and any(k!=alias and v["name"].casefold()==label for k,v in cfg["profiles"].items()):
            raise Conflict("Duplicate name")
    if not db.execute("SELECT 1 FROM settings_log WHERE alias=?",(alias,)).fetchone():
        original=BASE if alias=="*" else {**INITIAL,**cfg["default"]}
        if original!=value:
            db.execute("INSERT INTO settings_log(alias,at,data) VALUES(?,?,?)",(alias,time.time(),json.dumps(original)))
    db.execute("INSERT INTO settings_log(alias,at,data) VALUES(?,?,?)",(alias,time.time(),json.dumps(value)))
    return settings(db)


def register(db,aliases):
    cfg=settings(db)
    for key in aliases:
        if key not in cfg["profiles"]:
            update(db,key,{**INITIAL,**cfg["default"]},settings(db)["version"])


def history(db,alias):
    return [dict(seq=r["seq"],at=r["at"],value=json.loads(r["data"])) for r in db.execute(
        "SELECT * FROM settings_log WHERE alias=? ORDER BY seq DESC LIMIT 50",(alias,))]


def eligible(p):
    return [k for k in p["team"] if k not in p.get("absent",[]) and
            (p.get("styles",{}).get(k)!="invited" or k in p.get("pending",[]))]


def choose(db,p):
    profiles=settings(db)["profiles"]
    p["labels"]={k:profiles.get(k,INITIAL)["name"] or k for k in p["team"]}
    p["styles"]={k:profiles.get(k,INITIAL)["style"] for k in p["team"]}
    options=eligible(p)
    if not options:
        return None
    if p["next"] not in options:
        p["next"]=min(options,key=p["turns"].get)
    actor=p["next"]
    return profiles.get(actor,INITIAL)


def memories(db,member,room):
    return [dict(r) for r in db.execute("""SELECT seq,at,kind,detail,confidence,source,goal,replaces
      FROM experiences e WHERE member=? AND room=? AND NOT EXISTS
      (SELECT 1 FROM experiences n WHERE n.replaces=e.seq) ORDER BY seq DESC LIMIT 100""",(member,room))]


def evolution(db,member,room,now=None):
    """One vote per habit per real day. Owner corrections start a new baseline."""
    now=time.time() if now is None else now
    scores={}
    cutoff=db.execute("""SELECT coalesce(max(seq),0) FROM experiences
        WHERE member=? AND room=? AND kind='trait' AND source='owner'""",(member,room)).fetchone()[0]
    rows=db.execute("""SELECT seq,detail,confidence,at,source FROM experiences
        WHERE member=? AND room=? AND kind='trait' AND seq>=?
        ORDER BY seq DESC""",(member,room,cutoff))
    for r in rows:
        label=" ".join(r["detail"].split())
        if not label or r["confidence"]<=0:
            continue
        age=max(0,now-r["at"])/86400
        strength=1 if r["source"]=="owner" else r["confidence"]*2**(-age/90)
        if strength<0.05:
            continue
        key=label.casefold()
        item=scores.setdefault(key,dict(detail=label,seq=r["seq"],days={}))
        day=int(r["at"]//86400)
        item["days"][day]=max(strength,item["days"].get(day,0))
    ranked=[]
    for item in scores.values():
        votes=sorted(item.pop("days").values(),reverse=True)
        item.update(days=len(votes),weight=round(votes[0]+sum(votes[1:8])/4,4))
        ranked.append(item)
    return sorted(ranked,key=lambda x:(x["weight"],x["seq"]),reverse=True)[:4]


def recall(db,p,member,cfg):
    entries=memories(db,member,p["id"])
    query=(p["goal"]+" "+" ".join(p.get("paths",[]))).casefold()
    words=set(re.findall(r"\w{2,}",query))
    def score(r):
        tokens=set(re.findall(r"\w{2,}",(r["detail"]+" "+r["goal"]).casefold()))
        return (r["goal"]==p["goal"],len(tokens&words),r["confidence"],r["seq"])
    p["memories"]=sorted([r for r in entries if r["kind"]=="memory" and r["detail"]],key=score,reverse=True)[:5]
    p["identity"]=cfg.copy()
    habits=evolution(db,member,p["id"])
    if habits:
        p["identity"]["evolution"]=habits
        if cfg["growth"]=="adaptive":
            p["identity"]["persona"]=habits[0]["detail"]
        else:
            p["identity"]["learned"]=" / ".join(h["detail"] for h in habits)[:1000]


def remember(db,member,p,kind,detail,confidence,source="member",replaces=None):
    if kind not in ("memory","trait") or not isinstance(detail,str) or len(detail)>500:
        raise Conflict("Invalid memory")
    if type(confidence) not in (float,int) or not 0<=confidence<=1:
        raise Conflict("Invalid confidence")
    if replaces is not None:
        prev=db.execute("""SELECT * FROM experiences WHERE seq=? AND member=? AND room=? AND kind=?
          AND NOT EXISTS(SELECT 1 FROM experiences WHERE replaces=?)""",
          (replaces,member,p["id"],kind,replaces)).fetchone()
        if not prev or source!="owner":
            raise Conflict("Stale memory")
    db.execute("""INSERT INTO experiences(member,room,at,kind,detail,confidence,source,goal,replaces)
        VALUES(?,?,?,?,?,?,?,?,?)""",(member,p["id"],time.time(),kind,detail,confidence,source,p["goal"],replaces))
