"""Verified, resumable transfer. Every remote read is bound to a lease or an accepted task."""
import base64
from collections.abc import Mapping
from contextlib import contextmanager, closing
from hashlib import sha256
import sqlite3
import time
import httpx

from office_store import Conflict
from shared_project import BLOCK, LIMIT, verify_index, stamp


def request(client,method,url,**kwargs):
    for attempt in range(5):
        try:
            response=client.request(method,url,**kwargs)
            if response.status_code not in (408,429,500,502,503,504) or attempt==4:
                return response.raise_for_status().json()
        except httpx.TransportError:
            if attempt==4:
                raise
        time.sleep(.4*2**attempt)


def check(project):
    manifest=project["files"]
    verify_index(manifest,project["write"],project["entry"])
    if stamp(manifest)!=project["head"]:
        raise Conflict("Manifest checksum mismatch")


def clear(profile):
    file=profile.with_name(profile.name+".blocks.sqlite")
    if file.exists():
        with closing(sqlite3.connect(file,timeout=15)) as db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("DELETE FROM cache")
            db.commit()
            db.execute("VACUUM")


@contextmanager
def cache(profile,token,fetch):
    file=profile.with_name(profile.name+".blocks.sqlite")
    with closing(sqlite3.connect(file,timeout=15)) as db:
        db.execute("PRAGMA secure_delete=ON")
        db.execute("""CREATE TABLE IF NOT EXISTS cache(
            scope TEXT,h TEXT,value BLOB,seen REAL,PRIMARY KEY(scope,h))""")
        scope=sha256(token.encode()).hexdigest()
        db.execute("CREATE INDEX IF NOT EXISTS cache_expiry ON cache(seen)")
        with db:
            db.execute("DELETE FROM cache WHERE scope<>?",(scope,))
            db.execute("DELETE FROM cache WHERE seen<?",(time.time()-86400,))
            total=db.execute("SELECT coalesce(sum(length(value)),0) FROM cache").fetchone()[0]
            if total>LIMIT:
                for h,n in db.execute("SELECT h,length(value) FROM cache ORDER BY seen").fetchall():
                    db.execute("DELETE FROM cache WHERE h=?",(h,))
                    total-=n
                    if total<=LIMIT:
                        break
        yield Blocks(db,scope,fetch)


class Blocks:
    def __init__(self,db,scope,fetch):
        self.db,self.scope,self.fetch=db,scope,fetch

    def get(self,h):
        row=self.db.execute("SELECT value FROM cache WHERE scope=? AND h=?",(self.scope,h)).fetchone()
        if row and sha256(row[0]).hexdigest()==h:
            return row[0]
        return None

    def store(self,raw):
        h=sha256(raw).hexdigest()
        self.db.execute("INSERT OR REPLACE INTO cache VALUES(?,?,?,?)",(self.scope,h,raw,time.time()))

    def ensure(self,hashes):
        pending=list(dict.fromkeys(hashes))
        for start in range(0,len(pending),512):
            missing=[h for h in pending[start:start+512] if self.get(h) is None]
            while missing:
                reply=self.fetch(missing)
                if not isinstance(reply,dict) or not reply or not reply.keys()<=set(missing):
                    raise Conflict("Unexpected block response")
                with self.db:
                    for h,text in reply.items():
                        raw=base64.b64decode(text,validate=True)
                        if not 0<len(raw)<=4*BLOCK or sha256(raw).hexdigest()!=h:
                            raise Conflict("Block checksum mismatch")
                        self.store(raw)
                missing=[h for h in missing if h not in reply]

    def window(self,info,start,size):
        length,_,hashes=info
        end=min(length,start+size)
        if start>=end:
            return ""
        batch=hashes[start//BLOCK:(end+BLOCK-1)//BLOCK]
        self.ensure(batch)
        text="".join(self.get(h).decode() for h in batch)
        offset=start%BLOCK
        result=text[offset:offset+end-start]
        if len(result)!=end-start:
            raise Conflict("Truncated block")
        return result


class Tree(Mapping):
    def __init__(self,manifest,blocks):
        self.manifest,self.blocks=manifest,blocks

    def __iter__(self):
        return iter(self.manifest)

    def __contains__(self,name):
        return name in self.manifest

    def __len__(self):
        return len(self.manifest)

    def __getitem__(self,name):
        info=self.manifest[name]
        text=self.blocks.window(info,0,info[0])
        if len(text.encode())!=info[1]:
            raise Conflict("Unexpected file size")
        return text

    def warm(self,paths=None):
        names=self.manifest if paths is None else paths
        self.blocks.ensure(h for name in names if name in self.manifest for h in self.manifest[name][2])


def mount(project,blocks):
    check(project)
    before=project["before"]
    if not set(before)<=set(project["files"]):
        raise Conflict("Invalid comparison paths")
    verify_index({**project["files"],**before},project["write"],project["entry"])
    project["files"]=Tree(project["files"],blocks)
    project["before"]=Tree(before,blocks)
