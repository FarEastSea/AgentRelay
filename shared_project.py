"""World-local, task-bound source snapshots and auditable edit rounds."""
import hashlib
import io
import json
from pathlib import Path
import zipfile

from office_store import Conflict, Denied
from repository import safe, SOURCE
import os
from uuid import uuid4
from office_store import event

LIMIT=int(os.environ.get("AGENTRELAY_PROJECT_MIB","256"))*1024*1024


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS visible_blocks(
          work TEXT, digest TEXT, PRIMARY KEY(work,digest));
        CREATE TABLE IF NOT EXISTS source_blocks(
          work TEXT, digest TEXT, value BLOB, PRIMARY KEY(work,digest));
        CREATE TABLE IF NOT EXISTS uploads(
          batch TEXT, hash TEXT, value BLOB, expires REAL, PRIMARY KEY(batch,hash));
        CREATE INDEX IF NOT EXISTS upload_expiry ON uploads(expires);
        CREATE TABLE IF NOT EXISTS teams(
          work TEXT PRIMARY KEY, developers INTEGER, phase TEXT, conflicts TEXT DEFAULT '{}');
        CREATE TABLE IF NOT EXISTS lanes(
          child TEXT PRIMARY KEY, parent TEXT, position INTEGER, report TEXT, active INTEGER DEFAULT 1);
        CREATE INDEX IF NOT EXISTS team_lanes ON lanes(parent);
        CREATE TABLE IF NOT EXISTS shared_projects(
          work TEXT PRIMARY KEY, original TEXT NOT NULL, head TEXT NOT NULL,
          entry TEXT NOT NULL, blocked INTEGER NOT NULL DEFAULT 0, retries INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS shared_rounds(
          work TEXT, version INTEGER, actor TEXT, payload TEXT NOT NULL,
          PRIMARY KEY(work,version));
    """)
    if "retries" not in {r[1] for r in db.execute("PRAGMA table_info(shared_projects)")}:
        db.execute("ALTER TABLE shared_projects ADD COLUMN retries INTEGER NOT NULL DEFAULT 0")


def encode(value):
    try:
        return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()
    except (TypeError,UnicodeError):
        raise Conflict("Invalid project encoding")


def stamp(files):
    h=hashlib.sha256()
    encoder=json.JSONEncoder(ensure_ascii=False,sort_keys=True,separators=(",",":"))
    try:
        for piece in encoder.iterencode(files):
            h.update(piece.encode())
    except (TypeError,UnicodeError):
        raise Conflict("Invalid encoding")
    return h.hexdigest()


def validate(project):
    if not isinstance(project,dict) or set(project)!={"files","write","entry"}:
        raise Conflict("Invalid project")
    files,write,entry=project["files"],project["write"],project["entry"]
    if not isinstance(files,dict) or not files or not isinstance(write,list) or not write or not isinstance(entry,str):
        raise Conflict("Select source files and write scope")
    paths={}
    for name in [*files,*write]:
        if not safe(name) or Path(name).suffix.lower() not in SOURCE or Path(name).name.lower() in {"device.json","desktop-node.json"}:
            raise Conflict("Unsupported path")
        for part in [Path(name),*Path(name).parents]:
            key=part.as_posix()
            if paths.setdefault(key.casefold(),key)!=key:
                raise Conflict("Case collision")
    all_names=set(files)|set(write)
    if len(write)!=len(set(write)) or any(p.as_posix() in all_names for n in all_names for p in Path(n).parents):
        raise Conflict("Overlapping path")
    if entry and (entry not in files or entry in write or not entry.endswith((".py",".js",".mjs",".cjs"))):
        raise Conflict("Test entry must be immutable")
    size=0
    for text in files.values():
        if not isinstance(text,str) or "\0" in text:
            raise Conflict("Unsupported text source")
        size+=len(encode(text))
    if size+len(encode([list(files),write,entry]))>LIMIT:
        raise Conflict("Project exceeds transfer budget")


BLOCK=65536  # Unicode characters, allowing direct access by model offsets.


class Indexed(dict):
    """Created only by the server while decoding the staged upload."""


def store_parts(parts,db=None,wid=None):
    length=size=0
    hashes=[]
    tail=""
    def store(text):
        nonlocal size
        raw=text.encode()
        size+=len(raw)
        h=hashlib.sha256(raw).hexdigest()
        hashes.append(h)
        if db is not None:
            db.execute("INSERT OR IGNORE INTO source_blocks VALUES(?,?,?)",(wid,h,raw))
    for part in parts:
        if not isinstance(part,str) or "\0" in part:
            raise Conflict("Unsupported text source")
        length+=len(part)
        text=tail+part
        stop=len(text)//BLOCK*BLOCK
        for offset in range(0,stop,BLOCK):
            store(text[offset:offset+BLOCK])
        tail=text[stop:]
    if tail:
        store(tail)
    return [length,size,hashes]


def describe(text,db=None,wid=None):
    return store_parts((text,),db,wid)


def verify_index(files,write,entry):
    if not isinstance(files,dict):
        raise Conflict("Invalid manifest")
    validate(dict(files=dict.fromkeys(files,""),write=write,entry=entry))
    size=len(encode([list(files),write,entry]))
    for length,count,hashes in files.values():
        if (type(length)!=int or type(count)!=int or not 0<=length<=count<=4*length
                or not isinstance(hashes,list) or len(hashes)!=(length+BLOCK-1)//BLOCK
                or any(not isinstance(h,str) or len(h)!=64 for h in hashes)):
            raise Conflict("Bad file descriptor")
        size+=count
    if size>LIMIT:
        raise Conflict("Project exceeds configured budget")


def publish_index(db,wid,original,current):
    visible={h for tree in (original,current) for info in tree.values() for h in info[2]}
    db.execute("DELETE FROM visible_blocks WHERE work=?",(wid,))
    db.executemany("INSERT INTO visible_blocks VALUES(?,?)",((wid,h) for h in visible))


def fetch_blocks(board,token,wid,head,hashes,lease=None):
    import base64,time
    from office_store import digest
    if not 1<=len(hashes)<=512:
        raise Conflict("Invalid batch")
    with board.tx() as db:
        device=board.device(db,token)
        if lease is None:
            check_participant(db,wid,device)
        else:
            row=db.execute("""SELECT COALESCE(l.parent,w.id) FROM work w
                JOIN members m ON m.id=w.assigned LEFT JOIN lanes l ON l.child=w.id
                WHERE w.id=? AND m.device=? AND w.lease=? AND w.state='running' AND w.until>?""",
                (wid,device,digest(lease),time.time())).fetchone()
            if not row:
                raise Denied()
            wid=row[0]
        if not db.execute("SELECT 1 FROM shared_projects WHERE work=? AND head=?",(wid,head)).fetchone():
            raise Conflict("Stale version")
        result={}
        size=0
        for h in hashes:
            row=db.execute("""SELECT value FROM source_blocks JOIN visible_blocks USING(work,digest)
                           WHERE work=? AND digest=?""",(wid,h)).fetchone()
            if not row:
                raise Denied()
            raw=row[0]
            if hashlib.sha256(raw).hexdigest()!=h:
                raise Conflict("Damaged block")
            result[h]=base64.b64encode(raw).decode()
            size+=len(raw)
            if size>=1024*1024:
                break
        return result


def read_text(db,wid,info):
    parts=[]
    for h in info[2]:
        row=db.execute("SELECT value FROM source_blocks WHERE work=? AND digest=?",(wid,h)).fetchone()
        if not row or hashlib.sha256(row[0]).hexdigest()!=h:
            raise Conflict("Source block missing or damaged")
        parts.append(row[0].decode())
    return "".join(parts)


def head_for(project):
    files=project["files"]
    return stamp({k:describe(v) for k,v in files.items()} if project.get("indexed") else files)


def attach(db,wid,project,retries=0):
    if not isinstance(project,dict):
        raise Conflict("Invalid project")
    project=project.copy()
    tests=project.pop("test_files",None)
    count=project.pop("developers",1)
    if type(count)!=int or count<1:
        raise Conflict("Invalid developers")
    if count>1:
        people=json.loads(db.execute("SELECT participants FROM work WHERE id=?",(wid,)).fetchone()[0])
        if count>=len(people):
            raise Conflict("Reserve an independent reviewer")
        db.execute("INSERT INTO teams(work,developers,phase) VALUES(?,?,'plan')",(wid,count))
    if set(project)!={"files","write","entry"}:
        raise Conflict("Invalid project")
    if not isinstance(project["files"],Indexed):
        validate(project)
        project["files"]={k:describe(v,db,wid) for k,v in project["files"].items()}
    verify_index(project["files"],project["write"],project["entry"])
    if tests is not None:
        if (not isinstance(tests,list) or not project["entry"] or not all(
                isinstance(k,str) and k in project["files"] for k in tests)):
            raise Conflict("Invalid isolated test scope")
        project["test_files"]=sorted(set(tests)|{project["entry"]}|set(project["write"]))
    publish_index(db,wid,{},project["files"])
    project["indexed"]=True
    if type(retries)!=int or not 0<=retries<=5:
        raise Conflict("Invalid project retry budget")
    db.execute("INSERT INTO shared_projects(work,original,head,entry,retries) VALUES(?,?,?,?,?)",
               (wid,encode(project).decode(),stamp(project["files"]),project["entry"],retries))


def snapshot(db,wid,metadata=False):
    row=db.execute("SELECT * FROM shared_projects WHERE work=?",(wid,)).fetchone()
    if not row:
        return None
    data=json.loads(row["original"])
    original=data["files"].copy()
    reviews=[]
    for step in db.execute("SELECT payload FROM shared_rounds WHERE work=? ORDER BY version",(wid,)):
        report=json.loads(step[0])
        if data.get("indexed"):
            changes=report.pop("blocks")
        else:
            changes=apply_edits(data,report.pop("edits")) if "edits" in report else report.pop("changes")
        data["files"].update(changes)
        reviews.append(dict(report,paths=sorted(changes)))
    if stamp(data["files"])!=row["head"]:
        raise Conflict("Snapshot integrity mismatch")
    if data.get("indexed") and not metadata:
        now=data["files"]
        data["files"]={k:read_text(db,wid,v) for k,v in now.items()}
        original={k:data["files"][k] if now[k]==v else read_text(db,wid,v) for k,v in original.items()}
    return dict(data,head=row["head"],retries=row["retries"],original=original,rounds=reviews)


def difference(old,new):
    left=0
    for a,b in zip(old,new):
        if a!=b:
            break
        left+=1
    start=max(0,left-500)
    return dict(offset=start,base=old[start:start+1800],proposal=new[start:start+1800],length=len(new))


def assignment(db,wid,stream=False):
    lane=db.execute("SELECT * FROM lanes WHERE child=?",(wid,)).fetchone()
    data=snapshot(db,lane["parent"] if lane else wid,stream)
    if data and lane:
        data["phase"]="branch"
    elif data:
        info=db.execute("SELECT * FROM teams WHERE work=?",(wid,)).fetchone()
        if info:
            data.update(phase=info["phase"],developers=info["developers"],conflicts=json.loads(info["conflicts"]))
    if data:
        if stream and data.get("indexed"):
            data["stream"]=True
            if data.get("conflicts"):
                for name,variants in data["conflicts"].items():
                    old=read_text(db,wid,data["files"][name]) if name in data["files"] else ""
                    data["conflicts"][name]=[difference(old,v) for v in variants]
        data["rounds"]=data["rounds"][-4:]
        data["before"]={k:v for k,v in data.pop("original").items() if data["files"][k]!=v}
    return data


def record(db,row,report):
    wid=row["id"]
    lane=db.execute("SELECT * FROM lanes WHERE child=?",(wid,)).fetchone()
    owner=lane["parent"] if lane else wid
    project=snapshot(db,owner,True)
    team=db.execute("SELECT * FROM teams WHERE work=?",(wid,)).fetchone()
    if team and team["phase"]=="plan":
        return distribute(db,row,team,project,report)
    if not project and report is None:
        return
    submitted=report
    if project and isinstance(report,dict) and "edits" in report:
        report=report.copy()
        if "changes" in report:
            raise Conflict("Ambiguous report")
        edits=report.pop("edits")
        if project.get("indexed") and isinstance(edits,list):
            paths={e["path"] for e in edits if isinstance(e,dict) and isinstance(e.get("path"),str)}
            if not paths<=set(project["write"]) or row["step"] and paths:
                raise Conflict("Outside write scope")
            inputs={k:read_text(db,owner,project["files"][k]) for k in paths if k in project["files"]}
            report["changes"]=apply_edits(dict(project,files=inputs),edits)
        else:
            report["changes"]=apply_edits(project,edits)
    if not project or not isinstance(report,dict) or set(report)!={"base","changes","decision","test"}:
        raise Conflict("Missing project result")
    changes,decision,test=report["changes"],report["decision"],report["test"]
    if report["base"]!=project["head"] or not isinstance(changes,dict):
        raise Conflict("Stale project version")
    if row["step"]==0:
        if decision!="submit" or not set(changes)<=set(project["write"]):
            raise Conflict("Outside write scope")
    elif changes or decision not in ("approve","revise"):
        raise Conflict("Review is read only")
    if project["entry"]:
        if (not isinstance(test,dict) or set(test)!={"code","output"} or type(test["code"])!=int
                or not isinstance(test["output"],str) or len(test["output"])>6000):
            raise Conflict("Test evidence required")
    elif test is not None:
        raise Conflict("Unexpected test")
    if project.get("indexed"):
        refs={k:describe(v,None if lane else db,owner) for k,v in changes.items()}
        files={**project["files"],**refs}
        verify_index(files,project["write"],project["entry"])
        submitted=dict(report,blocks=refs)
        del submitted["changes"]
    else:
        files={**project["files"],**changes}
        validate(dict(files=files,entry=project["entry"],write=project["write"]))
    if lane:
        db.execute("UPDATE lanes SET report=? WHERE child=?",(encode(report).decode(),wid))
        return converge(db,lane["parent"])
    if project.get("indexed") and changes:
        publish_index(db,wid,project["original"],files)
    if team and team["phase"]=="integrate":
        if not set(json.loads(team["conflicts"]))<=set(changes):
            raise Conflict("Explicit resolution required")
        db.execute("UPDATE teams SET phase='audit',conflicts='{}' WHERE work=?",(wid,))
    blocked=decision=="revise" or bool(test and test["code"]!=0)
    if row["step"]==0 and files==project["original"]:
        blocked=True
    db.execute("INSERT INTO shared_rounds VALUES(?,?,?,?)",
        (wid,row["version"],row["assigned"],encode(submitted).decode()))
    db.execute("""UPDATE shared_projects SET head=?,blocked=CASE WHEN ?=0 THEN ?
                  ELSE max(blocked,?) END WHERE work=?""",
               (stamp(files),row["step"],int(blocked),int(blocked),wid))


def check_participant(db,wid,device):
    row=db.execute("SELECT participants FROM work WHERE id=? AND state='accepted'",(wid,)).fetchone()
    if not row or not any(m[0] in json.loads(row[0]) for m in db.execute(
            "SELECT id FROM members WHERE device=?",(device,))):
        raise Denied()


def accepted(board,token,wid,stream=False):
    with board.tx() as db:
        check_participant(db,wid,board.device(db,token))
        result=snapshot(db,wid,stream)
        if not result:
            raise Denied()
        if stream and result.get("indexed"):
            result["stream"]=True
        result.pop("rounds")
        return result


def archive_chunks(path,wid,data):
    """An accepted tree is immutable. Do not hold a writer lock during a ZIP download."""
    import sqlite3
    from contextlib import closing
    class Sink:
        def __init__(self):
            self.buffer=bytearray()
        def write(self,raw):
            self.buffer.extend(raw)
            return len(raw)
        def flush(self):
            pass
        def take(self):
            value=bytes(self.buffer)
            self.buffer.clear()
            return value
    sink=Sink()
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        with zipfile.ZipFile(sink,"w",zipfile.ZIP_DEFLATED) as z:
            for name,info in sorted(data["files"].items()):
                with z.open(name,"w",force_zip64=True) as out:
                    if data.get("indexed"):
                        for h in info[2]:
                            row=db.execute("SELECT value FROM source_blocks WHERE work=? AND digest=?",(wid,h)).fetchone()
                            if not row or hashlib.sha256(row[0]).hexdigest()!=h:
                                raise Conflict("Damaged archive source")
                            out.write(row[0])
                            if len(sink.buffer)>=262144:
                                yield sink.take()
                    else:
                        out.write(info.encode())
                if len(sink.buffer)>=262144:
                    yield sink.take()
        yield sink.take()


def archive(data):
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,"w",zipfile.ZIP_DEFLATED) as z:
        for name,text in sorted(data["files"].items()):
            z.writestr(name,text.encode())
    return stream.getvalue()



def distribute(db,row,team,project,report):
    if not isinstance(report,dict) or set(report)!={"base","tasks"} or report["base"]!=project["head"]:
        raise Conflict("Invalid work plan")
    tasks=report["tasks"]
    if (not isinstance(tasks,list) or len(tasks)!=team["developers"] or
            any(not isinstance(t,str) or not t.strip() or len(t)>2000 for t in tasks)):
        raise Conflict("One assignment per developer required")
    people=json.loads(row["participants"])
    from office_store import Board
    for i,task in enumerate(tasks):
        mid=people[i]
        child=str(uuid4())
        state="open" if Board.available(db,mid) else "inspect"
        goal=row["goal"]+"\nYour assignment: "+task+"\nTeam plan: "+json.dumps(tasks,ensure_ascii=False)
        db.execute("INSERT INTO work(id,goal,participants,step,state,assigned) VALUES(?,?,?,0,?,?)",
                   (child,goal,json.dumps([mid]),state,mid))
        db.execute("INSERT INTO lanes VALUES(?,?,?,NULL,1)",(child,row["id"],i))
        event(db,"division",mid,dict(id=row["id"],child=child,text=task))
    db.execute("UPDATE teams SET phase='parallel' WHERE work=?",(row["id"],))


def merge_changes(base,variants):
    """Only combine edits with disjoint base coordinates. Ambiguous overlaps require integration."""
    versions=list(dict.fromkeys(v for v in variants if v!=base))
    if len(versions)<2:
        return versions[0] if versions else base
    if base is None:
        return None
    # Apply independent same-length line sets, even when one developer touched many regions.
    if len(base)<2**20:
        lines=base.splitlines(keepends=True)
        changed={}
        for v in versions:
            parts=v.splitlines(keepends=True)
            if len(parts)!=len(lines):
                break
            for i,line in enumerate(parts):
                if line!=lines[i] and changed.setdefault(i,line)!=line:
                    break
            else:
                continue
            break
        else:
            return "".join(changed.get(i,line) for i,line in enumerate(lines))
    # Preserve independent insert/delete hunks when the anchor lines are unique.
    # Ambiguous repeated lines fall back to a single conservative span per branch.
    if len(base)<2**20 and 1<len(lines)<=12000 and len(set(lines))==len(lines):
        from difflib import SequenceMatcher
        hunks=set()
        for v in versions:
            parts=v.splitlines(keepends=True)
            if len(parts)>12000 or len(set(parts))!=len(parts):
                break
            for tag,a,b,c,d in SequenceMatcher(None,lines,parts,autojunk=False).get_opcodes():
                if tag!="equal":
                    hunks.add((a,b,tuple(parts[c:d])))
        else:
            out=[]
            last=0
            insert=None
            for a,b,text in sorted(hunks):
                if a<last or a==insert:
                    return None
                out.extend(lines[last:a])
                out.extend(text)
                last=b
                insert=a if a==b else None
            return "".join(out+lines[last:])
    edits=[]
    for v in versions:
        start=0
        stop=min(len(base),len(v))
        while start<stop and base[start]==v[start]:
            start+=1
        tail=0
        while tail<stop-start and base[-1-tail]==v[-1-tail]:
            tail+=1
        edits.append((start,len(base)-tail,v[start:len(v)-tail]))
    edits.sort()
    for (a,b,_),(c,d,_) in zip(edits,edits[1:]):
        if b>c or a==c or (b==c and c==d) or (b==c and b<len(base) and base[b-1:b+1].isalnum()):
            return None
    for a,b,value in reversed(edits):
        base=base[:a]+value+base[b:]
    return base


def converge(db,wid):
    parent=db.execute("SELECT * FROM work WHERE id=? AND state='parallel'",(wid,)).fetchone()
    if not parent:
        raise Conflict("Inactive project")
    rows=db.execute("SELECT * FROM lanes WHERE parent=? AND active=1 ORDER BY position",(wid,)).fetchall()
    if any(not r["report"] for r in rows):
        return
    project=snapshot(db,wid,True)
    proposals={}
    evidence=[]
    for row in rows:
        report=json.loads(row["report"])
        if report["base"]!=project["head"]:
            raise Conflict("Stale branch")
        evidence.append(dict(member=row["position"]+1,test=report["test"],paths=sorted(report["changes"])))
        for name,value in report["changes"].items():
            proposals.setdefault(name,[]).append(value)
    merged,conflicts={},{}
    for name,variants in proposals.items():
        base=project["files"].get(name)
        if base is not None and project.get("indexed"):
            base=read_text(db,wid,base)
        value=merge_changes(base,variants)
        if value is None:
            conflicts[name]=variants
        else:
            merged[name]=value
    result=dict(base=project["head"],decision="merge",test=None,conflicts=list(conflicts),branches=evidence)
    if project.get("indexed"):
        result["blocks"]={k:describe(v,db,wid) for k,v in merged.items()}
        files={**project["files"],**result["blocks"]}
        publish_index(db,wid,project["original"],files)
        verify_index(files,project["write"],project["entry"])
    else:
        result["changes"]=merged
        files={**project["files"],**merged}
        validate(dict(files=files,entry=project["entry"],write=project["write"]))
    db.execute("INSERT INTO shared_rounds VALUES(?,?,?,?)",(wid,parent["version"],"system",encode(result).decode()))
    db.execute("UPDATE shared_projects SET head=?,blocked=1 WHERE work=?",(stamp(files),wid))
    for row in rows:
        branch=json.loads(row["report"])
        branch["changes"]={k:v for k,v in branch["changes"].items() if k in conflicts}
        db.execute("UPDATE lanes SET report=? WHERE child=?",(encode(branch).decode(),row["child"]))
    db.execute("UPDATE teams SET phase='integrate',conflicts=? WHERE work=?",(encode(conflicts).decode(),wid))
    from office_store import Board
    state="open" if Board.available(db,parent["assigned"]) else "inspect"
    db.execute("UPDATE work SET state=?,version=version+1 WHERE id=?",(state,wid))
    event(db,"merge","system",dict(id=wid,text="需解决冲突 "+str(len(conflicts))))


def reset_team(db,wid):
    db.execute("UPDATE teams SET phase='plan',conflicts='{}' WHERE work=?",(wid,))
    db.execute("UPDATE lanes SET active=0 WHERE parent=?",(wid,))


def apply_edits(project,edits):
    if not isinstance(edits,list):
        raise Conflict("Expected edits")
    changes={}
    for edit in edits:
        if not isinstance(edit,dict) or set(edit)!={"path","old","new"}:
            raise Conflict("Invalid edit")
        name,old,new=edit["path"],edit["old"],edit["new"]
        if name not in project["write"] or not isinstance(old,str) or not isinstance(new,str):
            raise Conflict("Unapproved path")
        current=changes[name] if name in changes else project["files"].get(name,"")
        if (not old and current) or current.count(old)!=1:
            raise Conflict("Edit target missing or ambiguous")
        changes[name]=current.replace(old,new,1)
    return changes


def stage(db,key,chunk):
    import time,base64
    try:
        value=base64.b64decode(chunk,validate=True)
    except ValueError:
        raise Conflict("Bad chunk encoding")
    if not 0<len(value)<=2*1024*1024:
        raise Conflict("Invalid chunk size")
    digest=hashlib.sha256(value).hexdigest()
    now=time.time()
    db.execute("DELETE FROM uploads WHERE expires<=?",(now,))
    db.execute("INSERT OR REPLACE INTO uploads VALUES(?,?,?,?)",(key,digest,value,now+3600))
    if db.execute("SELECT sum(length(value)) FROM uploads").fetchone()[0]>LIMIT*2:
        raise Conflict("Upload staging full")
    return digest


def materialize(db,key,project,wid):
    import time
    if not isinstance(project,dict):
        raise Conflict("Invalid project")
    if "chunks" not in project:
        return project
    project=project.copy()
    manifest=project.pop("chunks")
    if not isinstance(manifest,dict) or "files" in project:
        raise Conflict("Invalid manifest")
    size=0
    files=Indexed()
    cached=block=None
    def parts(hashes):
        nonlocal cached,block,size
        import codecs
        decoder=codecs.getincrementaldecoder("utf-8")()
        for item in hashes:
            if isinstance(item,list) and len(item)==3:
                digest,start,end=item
            elif isinstance(item,str):
                digest,start,end=item,0,None
            else:
                raise Conflict("Bad range")
            if not isinstance(digest,str):
                raise Conflict("Bad chunk reference")
            if cached!=digest:
                row=db.execute("SELECT value FROM uploads WHERE batch=? AND hash=? AND expires>?",(key,digest,time.time())).fetchone()
                if not row or hashlib.sha256(row[0]).hexdigest()!=digest:
                    raise Conflict("Missing or damaged chunk")
                cached,block=digest,row[0]
            if end is None and isinstance(item,str):
                end=len(block)
            if type(start)!=int or type(end)!=int or not 0<=start<end<=len(block):
                raise Conflict("Invalid chunk boundaries")
            size+=end-start
            if size>LIMIT:
                raise Conflict("Project exceeds budget")
            yield decoder.decode(memoryview(block)[start:end])
        yield decoder.decode(b"",final=True)
    for name,hashes in manifest.items():
        if not safe(name) or not isinstance(hashes,list):
            raise Conflict("Invalid manifest")
        try:
            files[name]=store_parts(parts(hashes),db,wid)
        except UnicodeError:
            raise Conflict("Invalid source encoding")
    db.execute("DELETE FROM uploads WHERE batch=?",(key,))
    return dict(project,files=files)
