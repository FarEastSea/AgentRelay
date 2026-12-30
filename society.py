"""Private social circle. All records are scoped to one authorized living room."""
import time
from office_store import Conflict, event
import world_clock
import individuals

PLACES={"desk":"工位","cafe":"咖啡区","meeting":"会议区"}


def start(p,db,public):
    p["community"]=dict(links=[],history=[],signals=[],public=public,cursor=db.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[0],phase="social",inbox=[],notes=[],quiet=0)
    p["goal"]="自由交流"


def signal(p,alias,kind,actor,text):
    c=p["community"]
    if alias in p.get("absent",[]):
        return
    c["signals"].append(dict(to=alias,kind=kind,actor=actor,text=text[:240]))
    c["signals"]=c["signals"][-40:]


def post(studio,room,key,text,to,limited=False):
    """Buffer owner input separately so it cannot replace an in-flight commit."""
    text=text.strip()
    with studio.board.tx() as db:
        s=studio.read(db)
        if not s.get("projects") or s["status"] not in ("active","paused","exhausted"):
            raise Conflict("No open circle")
        p=s["projects"][0]
        if p["id"]!=room or not p.get("community") or not text or len(text)>1200 or (to and to not in p["team"]):
            raise Conflict("Invalid circle or recipient")
        c=p["community"]
        if limited and (not to or c.get("public")):
            raise Conflict("Choose a recipient in a private circle")
        for item in c["notes"]+c["inbox"]:
            if item["key"]==key:
                if (item["text"],item["to"],item.get("limited",False))!=(text,to,limited):
                    raise Conflict("Different message for same request")
                return
        if len(c["inbox"])>=50:
            raise Conflict("Wait for the circle to read earlier messages")
        c["inbox"].append(dict(key=key,text=text,to=to,limited=limited,at=time.time()))
        s["due"]=time.time()
        studio.save(db,s)
        event(db,"circle_note","owner",dict(id=room,text="向交流圈留言"))
    studio.wake.set()


def incoming(db,p):
    c=p["community"]
    if not c.get("public"):
        return []
    return [dict(seq=r[0],author=r[1] or "owner",text=r[2][5:1205]) for r in db.execute(
        """SELECT e.seq,m.name,json_extract(e.body,'$.text') FROM events e
        LEFT JOIN members m ON e.actor=m.id WHERE e.kind='note' AND e.seq>?
        AND json_extract(e.body,'$.circle') IS NULL AND json_extract(e.body,'$.text') LIKE '@交流圈 %'
        ORDER BY e.seq LIMIT 10""",(c["cursor"],))]


def prepare(p,posts):
    c=p["community"]
    if posts or c["inbox"]:
        c["resting"]=[]
        c["quiet"]=0
        p["idle"]=0
    if posts:
        c["cursor"]=posts[-1]["seq"]
        c["board"]=(c.get("board",[])+posts)[-10:]
    for note in c["inbox"]:
        c["notes"].append(note)
        if note["to"]:
            target=note["to"]
            if target not in p.setdefault("pending",[]):
                p["pending"].append(target)
            signal(p,target,"主人提及","owner",note["text"])
    c["inbox"]=[]
    # Prefer addressed members without letting a pair starve the rest.
    eligible=individuals.eligible(p)
    if eligible:
        awake=[a for a in eligible if a not in c.get("resting",[])]
        if awake and len(awake)<len(eligible):
            p["next"]=min(awake,key=p["turns"].get)
            return
        minimum=min(p["turns"][a] for a in eligible)
        for item in c["signals"]:
            alias=item["to"]
            if alias in eligible and p["turns"][alias]<=minimum+1:
                p["next"]=alias
                break


def perceive(p,clock):
    c=p["community"]
    actor=p["next"]
    places=p.get("places",{})
    place=places.get(actor,"desk")
    peers=[a for a in p["team"] if a!=actor and places.get(a,"desk")==place and a not in p.get("absent",[])]
    links=[r for r in c["links"] if actor in r["pair"]]
    # Retrieve one actual exchange per peer, even outside the last ten messages.
    exchanges=[]
    for link in links:
        n=link.get("last_reply")
        if n:
            answer=p["messages"][n-1]
            question=p["messages"][answer["reply"]-1]
            exchanges.append([[m["actor"],m["number"],m["text"][:140]] for m in (question,answer)])
    notes=[m for m in c["notes"] if not m.get("limited") or m["to"]==actor]
    private=[m for m in c.get("side",[]) if actor==m["actor"] or actor in m["to"]]
    return dict(组内定向消息=private[-6:],正在休息=c.get("resting",[]),上次对话=exchanges,公开白板来信=c.get("board",[]),公开发言=c.get("public",False),阶段=c["phase"],所在=PLACES[place],附近成员=peers,
                当地物件=c.get("objects",{}).get(place),现场时间=clock["at"],
                来信=[i for i in c["signals"] if i["to"]==actor][-8:],
                主人留言=[{"to":m["to"],"text":m["text"],"定向":m.get("limited",False)} for m in notes[-8:]],
                共同经历=links,最近结项=c["history"][-4:])


def connect(c,a,b,kind):
    if a==b:
        return
    pair=sorted([a,b])
    rel=next((v for v in c["links"] if v["pair"]==pair),None)
    if not rel:
        rel=dict(pair=pair,replies=0,meetings=0,projects=0)
        c["links"].append(rel)
    now=time.time()
    day=int(now//86400)
    rel.setdefault("first_at",now)
    rel["last_at"]=now
    if day not in rel.setdefault("utc_days",[]):
        rel["utc_days"].append(day)
    rel[kind]+=1
    return rel


def validate(p,d):
    if not p.get("community"):
        if "reply" in d or "pin" in d or "side" in d:
            raise ValueError("Circle required")
        return
    if "side" in d:
        m=d["side"]
        if p["community"].get("public") or not isinstance(m,dict) or set(m)!={"to","text"}:
            raise ValueError("Private room required")
        recipients=m["to"]
        if (not isinstance(recipients,list) or not recipients or len(recipients)>=len(p["team"])
            or any(not isinstance(a,str) or a not in p["team"] or a==p["next"] for a in recipients)
            or len(set(recipients))!=len(recipients) or not isinstance(m["text"],str)
            or not 0<len(m["text"].strip())<=500 or d.get("idle")):
            raise ValueError("Invalid recipients")
    if "reply" in d:
        n=d["reply"]
        if type(n)!=int or not 1<=n<=len(p["messages"]):
            raise ValueError("Unknown message")
        prior=p["messages"][n-1]
        if prior["actor"]==p["next"] or prior["action"] in ("AWAY","REVISE"):
            raise ValueError("Expected a peer message")
    if "pin" in d and (not isinstance(d["pin"],str) or not 1<=len(d["pin"].strip())<=180):
        raise ValueError("Invalid note")


def update(db,p,d,msg,was_done):
    c=p["community"]
    actor=msg["actor"]
    c["signals"]=[m for m in c["signals"] if m["to"]!=actor]
    if msg["action"]=="REST":
        if actor not in c.setdefault("resting",[]):
            c["resting"].append(actor)
    else:
        c["resting"]=[]
    msg["number"]=len(p["messages"])
    msg["place"]=place=p.get("places",{}).get(actor,"desk")
    clock=world_clock.state(db)
    msg["world_time"]=clock["at"]
    if d.get("pin") and clock["rate"]:
        c.setdefault("objects",{})[place]=dict(actor=actor,text=d["pin"].strip(),at=clock["at"])
        msg["pin"]=d["pin"].strip()
    if d.get("reply"):
        msg["reply"]=d["reply"]
        other=p["messages"][msg["reply"]-1]["actor"]
        connect(c,actor,other,"replies")["last_reply"]=msg["number"]
        signal(p,other,"回复",actor,msg["text"])
    if "side" in d:
        m=d["side"]
        c.setdefault("side",[]).append(dict(actor=actor,number=msg["number"],**m))
        for peer in m["to"]:
            if peer not in p.setdefault("pending",[]):
                p["pending"].append(peer)
            signal(p,peer,"定向消息",actor,"查看定向消息")
    if msg["invite"]:
        signal(p,msg["invite"],"邀请",actor,msg["text"])
    meet=p.get("encounter")
    if meet and meet!=c.get("last_meet"):
        c["last_meet"]=meet
        arrivals=meet["members"]
        for peer in arrivals[1:]:
            connect(c,arrivals[0],peer,"meetings")
            signal(p,peer,"咖啡区偶遇",actor,msg["text"])
    for g in p["goals"]:
        if g["state"]=="done" and g["title"] not in was_done:
            if p.get("_delta") or p.get("errors") or (p.get("repo",{}).get("entry") and
                (p.get("_run") or not p.get("result") or p["result"]["code"])):
                g["state"]="blocked"
                msg["state"]="blocked"
                if p.get("_run") or p.get("_delta"):
                    msg["needs_check"]=True
            else:
                complete(p,g)
    phase(p)


def verified(p,ok):
    msg=p["messages"][-1]
    if msg.pop("needs_check",False) and ok:
        g=next(g for g in p["goals"] if g["title"]==msg["role"])
        g["state"]=msg["state"]="done"
        complete(p,g)
        phase(p)


def complete(p,g):
    c=p["community"]
    c["history"].append(dict(goal=g["title"],team=g["members"][:],summary=g["progress"],
                             revision=p["revision"],at=time.time()))
    for i,a in enumerate(g["members"]):
        for b in g["members"][i+1:]:
            connect(c,a,b,"projects")
        signal(p,a,"合作回顾","circle",g["title"]+" "+g["progress"])


def phase(p):
    opened=[g for g in p["goals"] if g["members"] and g["state"]!="done"]
    p["community"]["phase"]="work" if opened else "social"
    p["goal"]=opened[-1]["title"] if opened else "自由交流"


def delay(p,interval,rest):
    c=p["community"]
    c["burst"]=c.get("burst",0)+1
    rest=rest or c["burst"]>=max(1,len(individuals.eligible(p)))
    if rest:
        c["burst"]=0
    if c["inbox"]:
        return 4
    eligible=individuals.eligible(p)
    if eligible and set(eligible)<=set(c.get("resting",[])):
        c["resting"]=[]
        c["last_close"]=dict(at=time.time(),number=len(p["messages"]),members=eligible,
                             absent=list(p.get("absent",[])),
                             voluntary=not p.get("absent") and p["messages"][-1]["action"]=="REST")
        c["signals"]=[m for m in c["signals"] if m["kind"]!="回复"]
        c["extended"]=False
        c["quiet"]=min(4,c["quiet"]+1)
        p["idle"]=0
        return min(86400,interval*60*2**c["quiet"])
    if not p["idle"]:
        c["quiet"]=0
    if c.get("continuous") or (c.get("resting") and eligible):
        return 5
    if rest and c["signals"] and not c.get("extended"):
        c["extended"]=True
        return 5
    if rest:
        c["extended"]=False
        return 60*interval
    return 4
