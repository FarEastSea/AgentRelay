"""Persistent local member identities. A seat is never a second login or quota."""
from uuid import uuid4
from office_store import CLIENTS, Conflict, Denied


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS seats(
          device TEXT,alias TEXT,member TEXT UNIQUE,PRIMARY KEY(device,alias));
        CREATE TABLE IF NOT EXISTS notebooks(
          room TEXT,member TEXT,note TEXT,PRIMARY KEY(room,member));
    """)


def provider(alias):
    client,sep,n=alias.partition("-")
    if client not in CLIENTS or sep and n not in ("2","3","4","5","6","7","8","9","10"):
        raise Conflict("Invalid seat")
    return client


def resolve(db,device,aliases):
    base={r["client"]:r["id"] for r in db.execute(
        "SELECT * FROM members WHERE device=? AND id NOT IN (SELECT member FROM seats)",(device,))}
    existing={r["alias"]:r["member"] for r in db.execute("SELECT * FROM seats WHERE device=?",(device,))}
    ids={}
    for alias in aliases:
        client=provider(alias)
        if client not in base:
            raise Denied()
        if client==alias:
            ids[alias]=base[client]
        elif alias in existing:
            ids[alias]=existing[alias]
        else:
            mid=str(uuid4())
            name={"codex":"Codex","antigravity":"Antigravity","workbuddy":"WorkBuddy"}[client]+" "+alias.split("-")[1]
            if db.execute("SELECT 1 FROM members WHERE name=?",(name,)).fetchone():
                name+=" "+mid[:6]
            db.execute("INSERT INTO members VALUES(?,?,?,?)",(mid,name,client,device))
            db.execute("INSERT INTO seats VALUES(?,?,?)",(device,alias,mid))
            ids[alias]=mid
    return ids


def recall(db,project,member):
    row=db.execute("SELECT note FROM notebooks WHERE room=? AND member=?",(project["id"],member)).fetchone()
    if row:
        project["notebook"]=row[0]


def remember(db,project,member):
    note=project.pop("_note",None)
    if note is not None:
        db.execute("INSERT OR REPLACE INTO notebooks VALUES(?,?,?)",(project["id"],member,note))
