"""Single-owner whiteboard. All state changes and notifications share one transaction."""
import asyncio
import threading
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

CLIENTS = ("codex", "antigravity", "workbuddy", "muse", "doubao")
LEASE = 300
ALLOWED_IMAGE_MIMES = ("image/png", "image/jpeg", "image/webp", "image/gif")
MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_FILE_BYTES = 128 * 1024


def parse_ask_user(text):
    """Parse structured interactive question JSON returned by an agent, if present."""
    import re
    raw = str(text or "").strip()
    if "ask_user" not in raw:
        return None
    m = re.fullmatch(r"```(?:json)?\s*([\s\S]*?)\s*```", raw, re.I)
    if m:
        raw = m.group(1).strip()
    try:
        parsed = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(parsed, dict) or not isinstance(parsed.get("ask_user"), dict):
        return None
    q = parsed["ask_user"]
    question = str(q.get("question") or "").strip()
    if not question or len(question) > 500:
        return None
    raw_opts = q.get("options") if isinstance(q.get("options"), list) else []
    options = []
    for item in raw_opts[:6]:
        opt = str(item or "").strip()
        if opt and len(opt) <= 80 and opt not in options:
            options.append(opt)
    return {"question": question, "options": options, "multi": bool(q.get("multi", False))}


def digest(secret):
    return sha256(secret.encode()).hexdigest()


class Conflict(Exception):
    pass


class Denied(Exception):
    pass


def event(db, kind, actor, details):
    db.execute("INSERT INTO events(kind,actor,body,created) VALUES(?,?,?,?)",
               (kind, actor, json.dumps(details, ensure_ascii=False), time.time()))


class Board:
    def __init__(self, path):
        self._guard=threading.Lock()
        self._version=uuid4().hex
        self._waiting=set()
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.tx() as db:
            db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS devices(
              id TEXT PRIMARY KEY, name TEXT, token TEXT UNIQUE, expires REAL,
              active INTEGER DEFAULT 0, seen REAL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS companions(device TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS rejoin(
                device TEXT PRIMARY KEY, code TEXT UNIQUE, expires REAL, rights INTEGER);
            CREATE TABLE IF NOT EXISTS access_log(
              revision INTEGER PRIMARY KEY, device TEXT, rights INTEGER, at REAL);
            CREATE INDEX IF NOT EXISTS access_device ON access_log(device,revision);
            CREATE TABLE IF NOT EXISTS members(
              id TEXT PRIMARY KEY, name TEXT UNIQUE, client TEXT, device TEXT);
            CREATE TABLE IF NOT EXISTS agent_modes(
              member TEXT PRIMARY KEY, mode TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS events(
              seq INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT,actor TEXT,body TEXT,created REAL);
            CREATE INDEX IF NOT EXISTS public_notes ON events(seq) WHERE kind='note';
            CREATE TABLE IF NOT EXISTS work(
              id TEXT PRIMARY KEY, goal TEXT, participants TEXT, step INTEGER, state TEXT,
              assigned TEXT, lease TEXT, until REAL, version INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS requests(
              id TEXT PRIMARY KEY, fingerprint TEXT, result TEXT);
            CREATE TABLE IF NOT EXISTS attachments(
              id TEXT PRIMARY KEY, owner_ref TEXT, kind TEXT, name TEXT,
              mime TEXT, size INTEGER, data BLOB, created REAL);
            CREATE INDEX IF NOT EXISTS attach_owner ON attachments(owner_ref);
            CREATE TABLE IF NOT EXISTS questions(
              work TEXT PRIMARY KEY, question TEXT, options TEXT,
              multi INTEGER DEFAULT 0, answer TEXT, created REAL);
            """)

            import shared_project
            shared_project.init(db)
            db.execute("DELETE FROM uploads WHERE expires<=?",(time.time(),))
        from contextlib import closing
        try:
            with closing(sqlite3.connect(self.path, timeout=5)) as mdb:
                mdb.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass

    @contextmanager
    def tx(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
            if db.total_changes:
                with self._guard:
                    self._version=uuid4().hex
                    listeners=self._waiting
                    self._waiting=set()
                for loop,signal in listeners:
                    try:
                        loop.call_soon_threadsafe(signal.set)
                    except RuntimeError:
                        pass  # The observing tab's event loop already closed.
        finally:
            db.close()

    @property
    def version(self):
        with self._guard:
            return self._version

    def notify(self):
        with self._guard:
            self._version = uuid4().hex
            listeners = self._waiting
            self._waiting = set()
        for loop, signal in listeners:
            try:
                loop.call_soon_threadsafe(signal.set)
            except RuntimeError:
                pass

    async def wait_for_change(self,version,timeout):
        signal=asyncio.Event()
        listener=(asyncio.get_running_loop(),signal)
        with self._guard:
            if self._version!=version:
                return
            self._waiting.add(listener)
        try:
            await asyncio.wait_for(signal.wait(),timeout)
        except asyncio.TimeoutError:
            pass
        finally:
            with self._guard:
                self._waiting.discard(listener)

    @staticmethod
    def access(db,did):
        row=db.execute("SELECT revision,rights FROM access_log WHERE device=? ORDER BY revision DESC LIMIT 1",(did,)).fetchone()
        return tuple(row) if row else (0,7)

    @staticmethod
    def set_access(db,did,rights,revision):
        # READ 1, POST 2, WORK 4, VIEW TASKS 8, DISPATCH 16
        phone=db.execute("SELECT 1 FROM companions WHERE device=?",(did,)).fetchone()
        allowed=(0,1,3,9,27) if phone else (0,1,3,4,5,7)
        if type(rights)!=int or rights not in allowed or Board.access(db,did)[0]!=revision:
            raise Conflict("Invalid or stale permissions")
        db.execute("INSERT INTO access_log(device,rights,at) VALUES(?,?,?)",(did,rights,time.time()))
        if not rights&4:
            db.execute("""UPDATE work SET state='inspect',lease=NULL,version=version+1
                WHERE state IN ('open','running') AND assigned IN
                (SELECT id FROM members WHERE device=?)""",(did,))

    def permissions(self,did,rights,revision):
        with self.tx() as db:
            if not db.execute("SELECT 1 FROM devices WHERE id=? AND active=1",(did,)).fetchone():
                raise Conflict("Inactive device")
            old=self.access(db,did)[1]
            self.set_access(db,did,rights,revision)
            event(db,"access","owner",dict(id=did,text=f"节点权限 {old} → {rights}"))

    def pair_code(self, name,rights=7,mobile=False):
        code = secrets.token_urlsafe(24)
        with self.tx() as db:
            did=str(uuid4())
            if mobile:
                if rights not in (1,3,9,27):
                    raise Conflict("Choose read or read/write for mobile")
                db.execute("INSERT INTO companions VALUES(?)",(did,))
            self.set_access(db,did,rights,0)
            db.execute("INSERT INTO devices(id,name,token,expires) VALUES(?,?,?,?)",
                       (did, name, digest(code), time.time()+300))
        return code

    def rejoin_code(self,did,rights):
        code=secrets.token_urlsafe(24)
        with self.tx() as db:
            if type(rights)!=int or rights not in (0,1,3,4,5,7):
                raise Conflict("Invalid grant")
            row=db.execute("""SELECT name FROM devices d WHERE id=? AND active=-1 AND
                EXISTS(SELECT 1 FROM members m WHERE m.device=d.id)""",(did,)).fetchone()
            if not row or row[0]=="本机 CLI" or db.execute("SELECT 1 FROM companions WHERE device=?",(did,)).fetchone():
                raise Conflict("Only revoked remote nodes can reconnect")
            db.execute("INSERT OR REPLACE INTO rejoin VALUES(?,?,?,?)",(did,digest(code),time.time()+300,rights))
            event(db,"rejoin_issued","owner",dict(id=did))
        return code

    def mobile(self,code):
        token=secrets.token_urlsafe(32)
        with self.tx() as db:
            row=db.execute("""SELECT id,name FROM devices d JOIN companions c ON c.device=d.id
              WHERE active=0 AND expires>? AND token=?""",(time.time(),digest(code))).fetchone()
            if not row:
                raise Denied()
            did,name=row
            expires=time.time()+8*3600
            db.execute("UPDATE devices SET active=1,token=?,expires=?,seen=? WHERE id=?",
                       (digest(token),expires,time.time(),did))
            alias=name+" · "+did[:6]
            db.execute("INSERT INTO members VALUES(?,?,?,?)",(str(uuid4()),alias,"mobile",did))
            event(db,"paired",did,{"name":name})
            return dict(token=token,expires=expires,rights=self.access(db,did)[1],name=alias)

    def leave(self,token):
        with self.tx() as db:
            did=self.device(db,token,0)
            if not db.execute("SELECT 1 FROM companions WHERE device=?",(did,)).fetchone():
                raise Denied()
            db.execute("UPDATE devices SET active=-1,token=NULL WHERE id=?",(did,))
            event(db,"revoked",did,{})

    def pair(self, code, members):
        token = secrets.token_urlsafe(32)
        with self.tx() as db:
            device = db.execute("SELECT id,name FROM devices WHERE active=0 AND expires>? AND token=?",
                                (time.time(),digest(code))).fetchone()
            if not device:
                replacement=db.execute("""SELECT r.* FROM rejoin r JOIN devices d ON d.id=r.device
                    WHERE r.code=? AND r.expires>? AND d.active=-1""",(digest(code),time.time())).fetchone()
                if not replacement:
                    raise Denied()
                did=replacement["device"]
                expected=dict(db.execute("SELECT name,client FROM members WHERE device=?",(did,)))
                if not expected or members!=expected:
                    raise Conflict("Original member identities required")
                db.execute("DELETE FROM rejoin WHERE device=?",(did,))
                self.set_access(db,did,replacement["rights"],self.access(db,did)[0])
                db.execute("UPDATE devices SET token=?,active=1,seen=0,expires=NULL WHERE id=?",
                           (digest(token),did))
                event(db,"rejoined",did,dict(id=did))
                return token
            did = device["id"]
            if db.execute("SELECT 1 FROM companions WHERE device=?",(did,)).fetchone():
                raise Denied()
            db.execute("UPDATE devices SET token=?,active=1,expires=NULL WHERE id=?",
                       (digest(token),did))
            for name, client in members.items():
                if client not in CLIENTS or not name.strip():
                    raise Conflict("Invalid member")
                db.execute("INSERT INTO members VALUES(?,?,?,?)",
                           (str(uuid4()), name, client, did))
            event(db,"paired",did,{"name":device["name"],"members":members})
        return token

    def sync_device_members(self, token, members):
        if not members:
            raise Conflict("At least one member required")
        with self.tx() as db:
            did = self.device(db, token, 4)
            existing = {row["name"]: row for row in db.execute("SELECT id,name,client,device FROM members")}
            added = {}
            for name, client in members.items():
                clean = str(name or "").strip()
                if client not in CLIENTS or not clean or len(clean) > 48:
                    raise Conflict("Invalid member")
                hit = existing.get(clean)
                if hit:
                    if hit["device"] != did:
                        raise Conflict(f"成员名已被其他设备占用：{clean}")
                    if hit["client"] != client:
                        raise Conflict(f"成员 {clean} 的客户端类型已绑定为 {hit['client']}")
                    continue
                db.execute("INSERT INTO members VALUES(?,?,?,?)",
                           (str(uuid4()), clean, client, did))
                added[clean] = client
            if added:
                event(db, "members_added", did, {"members": added})
            return dict(db.execute("SELECT name,client FROM members WHERE device=?", (did,)))

    def set_member_mode(self, mid, mode):
        if mode not in ("collab", "autonomous"):
            raise Conflict("Invalid mode")
        with self.tx() as db:
            row = db.execute("SELECT name FROM members WHERE id=?", (mid,)).fetchone()
            if not row:
                raise Denied()
            db.execute(
                "INSERT INTO agent_modes(member,mode) VALUES(?,?) "
                "ON CONFLICT(member) DO UPDATE SET mode=excluded.mode",
                (mid, mode),
            )
            label = "自主创作" if mode == "autonomous" else "协作模式"
            event(db, "agent_mode", "owner", {"id": mid, "name": row["name"], "text": f"切换为{label}"})
        return {"ok": True, "id": mid, "mode": mode}

    def list_device_members(self, token):
        with self.tx() as db:
            did = self.device(db, token, 4)
            return dict(db.execute("SELECT name,client FROM members WHERE device=?", (did,)))

    def add_device_member(self, did, name, client):
        clean = str(name or "").strip()
        if client not in CLIENTS or not clean or len(clean) > 48:
            raise Conflict("Invalid member")
        with self.tx() as db:
            if not db.execute("SELECT 1 FROM devices WHERE id=? AND active=1", (did,)).fetchone():
                raise Denied()
            if db.execute("SELECT 1 FROM companions WHERE device=?", (did,)).fetchone():
                raise Conflict("Mobile device cannot host agents")
            hit = db.execute("SELECT id,device,client FROM members WHERE name=?", (clean,)).fetchone()
            if hit:
                raise Conflict(f"成员名已被占用：{clean}")
            mid = str(uuid4())
            db.execute("INSERT INTO members VALUES(?,?,?,?)", (mid, clean, client, did))
            event(db, "members_added", "owner", {"members": {clean: client}})
            return {"id": mid, "name": clean, "client": client, "device": did, "mode": "collab"}

    def remove_member(self, mid=None, *, name=None, device_token=None):
        with self.tx() as db:
            did = self.device(db, device_token, 4) if device_token else None
            if mid:
                row = db.execute("SELECT id,name,client,device FROM members WHERE id=?", (mid,)).fetchone()
            elif name:
                row = db.execute("SELECT id,name,client,device FROM members WHERE name=?", (str(name).strip(),)).fetchone()
            else:
                raise Conflict("Missing member")
            if not row:
                raise Denied()
            if did and row["device"] != did:
                raise Denied()
            db.execute(
                "UPDATE work SET state='inspect',lease=NULL,until=NULL,version=version+1 "
                "WHERE state IN ('open','running') AND assigned=?",
                (row["id"],),
            )
            db.execute("DELETE FROM agent_modes WHERE member=?", (row["id"],))
            db.execute("DELETE FROM members WHERE id=?", (row["id"],))
            event(db, "member_removed", did or "owner", {"id": row["id"], "name": row["name"]})
            return dict(db.execute("SELECT name,client FROM members WHERE device=?", (row["device"],)))

    @staticmethod
    def device(db, token,required=4):
        row = db.execute("SELECT id FROM devices WHERE active=1 AND token=? AND (expires IS NULL OR expires>?)",
                         (digest(token),time.time())).fetchone()
        if not row or Board.access(db,row[0])[1]&required!=required:
            raise Denied()
        return row[0]

    def revoke(self, did):
        with self.tx() as db:
            if not db.execute("UPDATE devices SET active=-1,token=NULL WHERE id=? AND active>=0",
                              (did,)).rowcount:
                raise Conflict("Unknown device")
            db.execute("""UPDATE work SET state='inspect',lease=NULL,version=version+1
                        WHERE state IN ('open','running') AND assigned IN
                        (SELECT id FROM members WHERE device=?)""",(did,))
            event(db,"revoked",did,{})

    def delete_device(self, did):
        with self.tx() as db:
            row = db.execute("SELECT name,active FROM devices WHERE id=?", (did,)).fetchone()
            if not row:
                raise Denied()
            if row["active"] != -1:
                raise Conflict("请先撤销该设备后再删除记录")
            mids = [r[0] for r in db.execute("SELECT id FROM members WHERE device=?", (did,)).fetchall()]
            if mids:
                marks = ",".join("?" for _ in mids)
                db.execute(
                    f"UPDATE work SET state='inspect',lease=NULL,until=NULL,version=version+1 "
                    f"WHERE state IN ('open','running') AND assigned IN ({marks})",
                    tuple(mids),
                )
                db.execute(f"DELETE FROM agent_modes WHERE member IN ({marks})", tuple(mids))
            db.execute("DELETE FROM members WHERE device=?", (did,))
            db.execute("DELETE FROM rejoin WHERE device=?", (did,))
            db.execute("DELETE FROM access_log WHERE device=?", (did,))
            db.execute("DELETE FROM companions WHERE device=?", (did,))
            db.execute("DELETE FROM devices WHERE id=?", (did,))
            event(db, "device_deleted", "owner", {"id": did, "name": row["name"]})
        return {"ok": True}

    def mobile_rights(self,token):
        with self.tx() as db:
            did=self.device(db,token,1)
            if not db.execute("SELECT 1 FROM companions WHERE device=?",(did,)).fetchone():
                raise Denied()
            return self.access(db,did)[1]

    def public(self, token, after, text=None, key=None, *, recent=False):
        """Expose only explicit public notes. Never include work orders or private outputs."""
        with self.tx() as db:
            did=self.device(db,token,1 if text is None else 3)
            members=db.execute("SELECT id FROM members WHERE device=?",(did,)).fetchall()
            if len(members)!=1:
                raise Denied()
            mid=members[0][0]
            if text is not None:
                rid="board:"+mid+":"+key
                prior=db.execute("SELECT fingerprint FROM requests WHERE id=?",(rid,)).fetchone()
                if prior and prior[0]!=digest(text):
                    raise Conflict("Request ID reused")
                if not prior:
                    db.execute("INSERT INTO requests VALUES(?,?,?)",(rid,digest(text),mid))
                    event(db,"note",mid,{"text":text})
            # Initial mobile view is bounded even on boards with years of history.
            latest=recent and after==0 and text is None
            order="DESC LIMIT 200" if latest else "ASC LIMIT 20"
            result=[dict(seq=row["seq"],author=row["name"] or "owner",
                         text=json.loads(row["body"])["text"],own=row["actor"]==mid)
                    for row in db.execute("""SELECT e.seq,e.actor,e.body,m.name FROM events e
                       LEFT JOIN members m ON m.id=e.actor WHERE e.kind='note'
                       AND e.seq>? ORDER BY e.seq """+order,(after,))]
            return result[::-1] if latest else result

    def mobile_tasks(self, token, wid=None):
        with self.tx() as db:
            self.device(db,token,8)
            self.expire(db)
            if wid is not None:
                if not db.execute("SELECT 1 FROM work WHERE id=?",(wid,)).fetchone():
                    raise Conflict("Unknown task")
                return [dict(author=r["name"] or '任务管理者',kind=r["kind"],text=json.loads(r["body"])["text"])
                        for r in db.execute("""SELECT e.kind,e.body,m.name FROM events e
                         LEFT JOIN members m ON m.id=e.actor WHERE (e.kind IN ('deliver','failure') OR (e.kind='revise' AND json_extract(e.body,'$.text') IS NOT NULL))
                         AND json_extract(e.body,'$.id')=? ORDER BY e.seq DESC LIMIT 30""",(wid,))]
            members=[dict(r) for r in db.execute("""SELECT m.id,m.name,m.client FROM members m
                       JOIN devices d ON d.id=m.device WHERE d.active=1""") if self.available(db,r["id"])]
            tasks=[dict(r) for r in db.execute("""SELECT w.id,w.goal,w.state,w.version,w.step,(SELECT parent FROM lanes WHERE child=w.id) parent,(SELECT blocked FROM shared_projects WHERE work=w.id) blocked,
                      m.name FROM work w LEFT JOIN members m ON w.assigned=m.id ORDER BY w.rowid DESC LIMIT 100""")]
            return dict(members=members,tasks=tasks)

    @staticmethod
    def _store_attachments(db, owner_ref, items):
        import base64
        meta = []
        if not items:
            return meta
        if len(items) > 6:
            raise Conflict("最多上传 6 个附件")
        images = 0
        for item in items:
            kind = str(item.get("kind") or "")
            name = str(item.get("name") or "attachment").strip()[:80]
            mime = str(item.get("mime") or "").strip().lower()
            raw = str(item.get("data") or "")
            if kind == "image":
                images += 1
                if images > 4:
                    raise Conflict("最多附带 4 张图片")
                if mime not in ALLOWED_IMAGE_MIMES:
                    raise Conflict("仅支持 PNG/JPEG/WebP/GIF 图片")
                b64 = raw.split(",", 1)[1] if raw.startswith("data:") and "," in raw else raw
                try:
                    blob = base64.b64decode(b64, validate=True)
                except ValueError:
                    raise Conflict("图片编码无效")
                if not blob or len(blob) > MAX_IMAGE_BYTES:
                    raise Conflict("单张图片大小须在 2 MiB 以内")
            elif kind == "file":
                blob = raw.encode("utf-8")
                if len(blob) > MAX_FILE_BYTES:
                    raise Conflict("单个文本附件须在 128 KiB 以内")
                mime = mime or "text/plain"
            else:
                raise Conflict("不支持的附件类型")
            aid = str(uuid4())
            db.execute(
                "INSERT INTO attachments VALUES(?,?,?,?,?,?,?,?)",
                (aid, owner_ref, kind, name, mime, len(blob), blob, time.time()),
            )
            meta.append({"id": aid, "kind": kind, "name": name, "mime": mime, "size": len(blob)})
        return meta

    def get_attachment(self, aid):
        with self.tx() as db:
            row = db.execute("SELECT mime,name,data FROM attachments WHERE id=?", (aid,)).fetchone()
            if not row:
                return None
            return row["mime"], row["name"], bytes(row["data"])

    def submit(self, key, text, people, *, mobile_token=None, project=None, retries=0, attachments=None):
        import shared_project
        if project is not None and (mobile_token is not None or len(people)<2):
            raise Conflict("Project requires owner, developer and reviewer")
        att_sig = [(a.get("kind"), a.get("name"), len(str(a.get("data") or ""))) for a in (attachments or [])]
        fingerprint = digest(json.dumps([text,people,att_sig])) if project is None else shared_project.stamp([text,people,project,retries])
        with self.tx() as db:
            actor="owner"
            if mobile_token is not None:
                actor=self.device(db,mobile_token,16)
                if not people:
                    raise Conflict("Select participants")
            key = actor+":"+key
            old = db.execute("SELECT * FROM requests WHERE id=?",(key,)).fetchone()
            if old:
                if old["fingerprint"] != fingerprint:
                    raise Conflict("Request ID reused")
                if project is not None:
                    db.execute("DELETE FROM uploads WHERE batch=?",(key,))
                return old["result"]
            wid = str(uuid4())
            att_meta = self._store_attachments(db, wid, attachments)
            if people:
                if len(set(people))!=len(people):
                    raise Conflict("Choose distinct members")
                for mid in people:
                    if not self.available(db,mid):
                        raise Conflict("Unavailable member")
                db.execute("""INSERT INTO work(id,goal,participants,step,state,assigned)
                              VALUES(?,?,?,0,'open',?)""",(wid,text,json.dumps(people),people[0]))
            if project is not None:
                shared_project.attach(db,wid,shared_project.materialize(db,key,project,wid),retries)
            body = dict(id=wid,text=text,people=people)
            if att_meta:
                body["attachments"] = att_meta
            event(db,"task" if people else "note",actor,body)
            db.execute("INSERT INTO requests VALUES(?,?,?)",(key,fingerprint,wid))
            return wid

    @staticmethod
    def expire(db):
        db.execute("DELETE FROM uploads WHERE expires<=?",(time.time(),))
        db.execute("UPDATE devices SET active=-1,token=NULL WHERE active=1 AND expires<=?",(time.time(),))
        for row in db.execute("SELECT id FROM work WHERE state='running' AND until<=?", (time.time(),)).fetchall():
            db.execute("UPDATE work SET state='inspect',lease=NULL WHERE id=?", (row[0],))
            event(db,"expired","system",{"id":row[0]})

    def claim(self,token,request_id=None,heartbeat=True,projects=False,stream=False):
        with self.tx() as db:
            did=self.device(db,token)
            if heartbeat:
                now=time.time()
                db.execute("UPDATE devices SET seen=? WHERE id=? AND (seen IS NULL OR seen=0 OR seen<=? OR seen>?)",
                           (now,did,now-4,now))
            self.expire(db)
            select="""SELECT w.*,m.name,m.client FROM work w JOIN members m ON m.id=w.assigned
                      WHERE m.device=? AND """
            if not projects:
                select+="NOT EXISTS(SELECT 1 FROM shared_projects sp WHERE sp.work=w.id) AND NOT EXISTS(SELECT 1 FROM lanes WHERE child=w.id) AND "
            key="claim:"+did+":"+digest(request_id) if request_id else None
            lease=digest(json.dumps([token,request_id])) if key else secrets.token_urlsafe(24)
            prior=db.execute("SELECT result FROM requests WHERE id=?",(key,)).fetchone() if key else None
            if prior:
                row=db.execute(select+"w.id=? AND state='running' AND lease=?",
                               (did,prior[0],digest(lease))).fetchone()
                if not row:
                    raise Conflict("Claim is no longer valid")
                wid=row["id"]
                db.execute("UPDATE work SET until=? WHERE id=?",(time.time()+LEASE,wid))
            else:
                row=db.execute(select+"state='open' ORDER BY w.rowid LIMIT 1",(did,)).fetchone()
                if not row:
                    return None
                wid=row["id"]
                db.execute("UPDATE work SET state='running',lease=?,until=? WHERE id=?",
                           (digest(lease),time.time()+LEASE,wid))
                if key:
                    db.execute("INSERT INTO requests VALUES(?,?,?)",(key,"claim",wid))
                event(db,"claimed",row["assigned"],{"id":wid})
            history = []
            for kind, body_raw in db.execute(
                "SELECT kind,body FROM events WHERE kind IN ('deliver','user_answer') AND json_extract(body,'$.id')=? ORDER BY seq",
                (wid,),
            ):
                b = json.loads(body_raw)
                history.append(("用户答复：" + b["text"]) if kind == "user_answer" else b["text"])
            att_rows = db.execute(
                "SELECT id,kind,name,mime,size,data FROM attachments WHERE owner_ref=? ORDER BY created",
                (wid,),
            ).fetchall()
            att_payload = []
            import base64
            for ar in att_rows:
                item = {"id": ar["id"], "kind": ar["kind"], "name": ar["name"], "mime": ar["mime"], "size": ar["size"]}
                if ar["kind"] == "file":
                    item["text"] = bytes(ar["data"]).decode("utf-8", "replace")
                elif ar["kind"] == "image":
                    item["b64"] = base64.b64encode(bytes(ar["data"])).decode("ascii")
                att_payload.append(item)
            branch=db.execute("SELECT parent FROM lanes WHERE child=?",(wid,)).fetchone()
            review=db.execute("""SELECT json_extract(body,'$.text') FROM events
                WHERE kind='revise' AND json_extract(body,'$.id')=? ORDER BY seq DESC LIMIT 1""",(branch[0] if branch else wid,)).fetchone()
            import shared_project
            return dict(id=wid,lease=lease,project=shared_project.assignment(db,wid,stream),feedback=(review[0] or "") if review else "",member=row["name"],client=row["client"],goal=row["goal"],
                        step=row["step"],total=len(json.loads(row["participants"])),history=history,attachments=att_payload)

    def renew(self,token,wid,lease):
        with self.tx() as db:
            device=self.device(db,token)
            now=time.time()
            updated=db.execute("""UPDATE work SET until=? WHERE id=? AND state='running'
                AND lease=? AND until>? AND assigned IN (SELECT id FROM members WHERE device=?)""",
                (now+LEASE,wid,digest(lease),now,device))
            if not updated.rowcount:
                raise Conflict("Expired or invalid lease")
            db.execute("UPDATE devices SET seen=? WHERE id=?",(now,device))

    def finish(self, token, wid, lease, result, failed=False, project=None):
        with self.tx() as db:
            did = self.device(db,token)
            key="finish:"+did+":"+digest(lease)
            fingerprint=digest(json.dumps([wid,result,failed],ensure_ascii=False))
            if project is not None:
                import shared_project
                fingerprint=shared_project.stamp([fingerprint,project])
            old=db.execute("SELECT fingerprint FROM requests WHERE id=?",(key,)).fetchone()
            if old:
                if old[0]!=fingerprint:
                    raise Conflict("Mismatched repeat delivery")
                return
            row = db.execute("""SELECT w.* FROM work w JOIN members m ON w.assigned=m.id
                               WHERE w.id=? AND m.device=? AND state='running' AND w.lease=? AND until>?""",
                             (wid,did,digest(lease),time.time())).fetchone()
            if not row:
                raise Conflict("Invalid or expired lease")
            people = json.loads(row["participants"])
            if failed and project is not None:
                raise Conflict("Failed result cannot publish changes")
            if not failed:
                import shared_project
                shared_project.record(db,row,project)
            asked = parse_ask_user(result) if (not failed and project is None) else None
            if asked is not None:
                db.execute(
                    "INSERT INTO questions VALUES(?,?,?,?,NULL,?) "
                    "ON CONFLICT(work) DO UPDATE SET question=excluded.question,options=excluded.options,multi=excluded.multi,answer=NULL,created=excluded.created",
                    (wid, asked["question"], json.dumps(asked["options"], ensure_ascii=False), 1 if asked["multi"] else 0, time.time()),
                )
                event(db, "ask_user", row["assigned"], dict(id=wid, text=asked["question"], options=asked["options"], multi=asked["multi"]))
                db.execute(
                    "UPDATE work SET state='awaiting_input',lease=NULL,until=NULL,version=version+1 WHERE id=?",
                    (wid,),
                )
                db.execute("INSERT INTO requests VALUES(?,?,?)", (key, fingerprint, wid))
                return
            step = row["step"] + int(not failed)
            state = "inspect" if failed else "delivered" if step==len(people) else "open"
            event(db,"failure" if failed else "deliver",row["assigned"],dict(id=wid,text=result,step=row["step"]))
            lane=db.execute("SELECT parent FROM lanes WHERE child=?",(wid,)).fetchone()
            team=db.execute("SELECT * FROM teams WHERE work=?",(wid,)).fetchone()
            if lane and not failed:
                state="joined"
                event(db,"deliver",row["assigned"],dict(id=lane[0],text=result,step=0))
            if team and not failed and row["step"]==0:
                if team["phase"]=="parallel":
                    state,step="parallel",0
                else:
                    state,step="open",team["developers"]
            if state=="delivered" and project is not None:
                retry=db.execute("""UPDATE shared_projects SET retries=retries-1
                    WHERE work=? AND blocked=1 AND retries>0""",(wid,))
                if retry.rowcount:
                    shared_project.reset_team(db,wid)
                    state,step="open",0
                    feedback=db.execute("""SELECT body FROM events WHERE kind='deliver'
                      AND json_extract(body,'$.id')=? ORDER BY seq DESC LIMIT ?""",
                      (wid,len(people))).fetchall()
                    notes=[json.loads(item[0])["text"] for item in reversed(feedback)]
                    event(db,"revise","system",dict(id=wid,text="自动返工，请核对测试与审核意见。\n"+"\n".join(notes)[-6000:]))
            if state=="open" and not self.available(db,people[step]):
                state="inspect"
            db.execute("""UPDATE work SET state=?,step=?,assigned=?,lease=NULL,until=NULL,
                        version=version+1 WHERE id=?""",
                       (state,step,people[min(step,len(people)-1)],wid))
            db.execute("INSERT INTO requests VALUES(?,?,?)",(key,fingerprint,wid))

    @staticmethod
    def available(db,mid):
        device=db.execute("""SELECT d.id FROM members m JOIN devices d ON d.id=m.device
                             WHERE m.id=? AND d.active=1""",(mid,)).fetchone()
        return bool(device and Board.access(db,device[0])[1]&4)

    def answer_question(self, wid, version, answer, *, mobile_token=None):
        clean = str(answer or "").strip()
        if not clean or len(clean) > 2000:
            raise Conflict("答复内容无效")
        with self.tx() as db:
            actor = "owner" if mobile_token is None else self.device(db, mobile_token, 16)
            row = db.execute("SELECT * FROM work WHERE id=? AND version=?", (wid, version)).fetchone()
            if not row or row["state"] != "awaiting_input":
                raise Conflict("当前任务不在等待答复状态，请刷新")
            people = json.loads(row["participants"])
            step = row["step"]
            if not self.available(db, people[min(step, len(people) - 1)]):
                raise Conflict("Member revoked")
            db.execute("UPDATE questions SET answer=? WHERE work=?", (clean, wid))
            event(db, "user_answer", actor, {"id": wid, "text": clean})
            db.execute(
                "UPDATE work SET state='open',lease=NULL,until=NULL,version=version+1 WHERE id=?",
                (wid,),
            )

    def resolve(self, wid, action, version, *, mobile_token=None, feedback=""):
        if feedback and action!="revise":
            raise Conflict("Feedback requires a revision")
        with self.tx() as db:
            actor="owner" if mobile_token is None else self.device(db,mobile_token,16)
            row = db.execute("SELECT * FROM work WHERE id=? AND version=?", (wid,version)).fetchone()
            if not row:
                raise Conflict("Refresh before acting")
            people = json.loads(row["participants"])
            import shared_project
            if db.execute("SELECT 1 FROM lanes WHERE child=?",(wid,)).fetchone() and action!="retry":
                raise Conflict("Manage the parent task")
            if action=="accept" and row["state"]=="delivered":
                if db.execute("SELECT 1 FROM shared_projects WHERE work=? AND blocked=1",(wid,)).fetchone():
                    raise Conflict("Revision or passing tests required")
                state,step = "accepted",row["step"]
            elif action=="revise" and row["state"]=="delivered":
                shared_project.reset_team(db,wid)
                state,step = "open",0
            elif action=="cancel" and row["state"] not in ("cancelled","accepted"):
                db.execute("""UPDATE work SET state='cancelled',lease=NULL,version=version+1
                           WHERE id IN (SELECT child FROM lanes WHERE parent=?) AND state IN ('running','open','inspect')""",(wid,))
                state,step = "cancelled",row["step"]
            elif action=="retry" and row["state"]=="inspect":
                state,step = "open",row["step"]
            else:
                raise Conflict("Invalid transition")
            if state=="open" and not self.available(db,people[step]):
                raise Conflict("Member revoked")
            db.execute("""UPDATE work SET state=?,step=?,assigned=?,version=version+1,lease=NULL,until=NULL
                         WHERE id=?""",(state,step,people[min(step,len(people)-1)],wid))
            event(db,action,actor,{"id":wid,**({"text":feedback} if feedback else {})})

    def snapshot(self, after=0):
        with self.tx() as db:
            self.expire(db)
            def rows(sql,*args):
                return [dict(x) for x in db.execute(sql,args)]
            entries = rows("SELECT * FROM events WHERE seq>? ORDER BY seq LIMIT 200",after)
            for entry in entries:
                entry["body"] = json.loads(entry["body"])
            devices=rows("SELECT id,name,seen,active FROM devices WHERE active<>0")
            for device in devices:
                device["mobile"]=bool(db.execute("SELECT 1 FROM companions WHERE device=?",(device["id"],)).fetchone())
                device["revision"],device["rights"]=self.access(db,device["id"])
            qmap = {
                r["work"]: {
                    "question": r["question"],
                    "options": json.loads(r["options"] or "[]"),
                    "multi": bool(r["multi"]),
                }
                for r in db.execute("SELECT work,question,options,multi FROM questions WHERE answer IS NULL")
            }
            tasks = rows("SELECT w.id,w.goal,w.state,w.assigned,w.step,w.version,p.head,p.blocked,p.retries,(SELECT parent FROM lanes WHERE child=w.id) parent FROM work w LEFT JOIN shared_projects p ON p.work=w.id ORDER BY w.rowid DESC")
            for t in tasks:
                if t["state"] == "awaiting_input" and t["id"] in qmap:
                    t["question"] = qmap[t["id"]]
            return dict(events=entries,devices=devices,
                        members=[{**m,"mode":dict(db.execute("SELECT member,mode FROM agent_modes")).get(m["id"],"collab")} for m in rows("SELECT * FROM members")],
                        tasks=tasks)
