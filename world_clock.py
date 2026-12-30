"""World time is a projection. It never drives leases, CLI dispatch or billing."""
import time
from office_store import Conflict,Denied,event


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS world_clock(
        id INTEGER PRIMARY KEY, real REAL, virtual REAL, rate REAL, revision INTEGER)""")
    now=time.time()
    db.execute("INSERT OR IGNORE INTO world_clock VALUES(1,?,?,1,0)",(now,now))
    db.execute("""CREATE TABLE IF NOT EXISTS world_results(
        id INTEGER PRIMARY KEY, room TEXT, version INTEGER, code INTEGER, delivered INTEGER)""")


def state(db):
    row=db.execute("SELECT * FROM world_clock WHERE id=1").fetchone()
    return dict(at=row["virtual"]+max(0,time.time()-row["real"])*row["rate"],rate=row["rate"],
                revision=row["revision"],pending=db.execute(
                    "SELECT count(*) FROM world_results WHERE delivered=0").fetchone()[0])


def change(db,revision,rate):
    current=state(db)
    if revision!=current["revision"] or not 0<=rate<=1440:
        raise Conflict("Stale clock")
    db.execute("UPDATE world_clock SET real=?,virtual=?,rate=?,revision=revision+1 WHERE id=1",
               (time.time(),current["at"],rate))
    if rate and not current["rate"]:
        for row in db.execute("SELECT * FROM world_results WHERE delivered=0 ORDER BY id").fetchall():
            announce(db,row["room"],row["version"],row["code"])
        db.execute("UPDATE world_results SET delivered=1 WHERE delivered=0")
    return state(db)


def announce(db,room,version,code):
    event(db,"world_result","owner",dict(id=room,text=f"项目 {room[:8]} · v{version} 验收退出码 {code}"))


def result(db,p,outcome):
    if state(db)["rate"]:
        announce(db,p["id"],p["revision"],outcome["code"])
    else:
        db.execute("INSERT INTO world_results(room,version,code,delivered) VALUES(?,?,?,0)",
                   (p["id"],p["revision"],outcome["code"]))


def move(db,p,actor,place):
    if actor not in p["team"]:
        raise Denied()
    if place not in ("desk","cafe","meeting"):
        raise ValueError("Unknown zone")
    clock=state(db)
    if not clock["rate"]:
        return
    locations=p.setdefault("places",{})
    if locations.get(actor,"desk")==place:
        return
    locations[actor]=place
    others=[key for key in p["team"] if locations.get(key)==place and key!=actor]
    if others and place=="cafe":
        p["encounter"]=dict(at=clock["at"],members=[actor,*others])
        event(db,"encounter","owner",dict(id=p["id"],text="咖啡区偶遇 · "+"、".join(
            p.get("labels",{}).get(k,k) for k in [actor,*others])))
