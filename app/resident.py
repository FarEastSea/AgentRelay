"""Local desktop dispatcher. Only authenticated JSON crosses the Windows pipe."""
import hashlib
import json
from multiprocessing.connection import Listener, Client
from multiprocessing import AuthenticationError
import os
from pathlib import Path
import secrets
import threading
import settings


def address():
    token = hashlib.sha256(str(settings.home().resolve()).casefold().encode()).hexdigest()[:24]
    return r"\\.\pipe\AgentRelay-"+token


def request(operation,**args):
    key = (settings.home()/"resident.key").read_bytes()
    with Client(address(),family="AF_PIPE",authkey=key) as conn:
        conn.send_bytes(json.dumps(dict(op=operation,**args)).encode())
        if not conn.poll(220):
            raise TimeoutError("No response. Check dashboard before retrying.")
        return json.loads(conn.recv_bytes(16<<20))


def dispatch(msg):
    from task_index import summaries
    import invite_store
    project = Path(msg["project"])
    if not project.is_absolute() or project not in (settings.approved()+settings.trusted()):
        raise ValueError("Workspace not approved")
    if msg.get("automatic"):
        settings.require_trusted(project)
    args = msg["args"]
    if msg["op"]=="list":
        return summaries(invite_store.root(),project,**args)
    if msg["op"]=="team":
        import team
        return team.run(project,**args)
    if msg["op"]=="consult":
        return consult(project,**args)
    if msg["op"]!="invite":
        raise ValueError("Unknown action")
    result = invite_store.run(project,**args)
    if args["decision"]=="STATUS":
        return dict(task_id=result["task_id"],session=result["session"],
                    status=result["status"],rounds=len(result["history"]))
    return result


def consult(project,agent,task):
    import clients
    import subprocess
    from uuid import uuid4
    import invite_store
    if agent not in ("codex","workbuddy","antigravity") or not task.strip():
        raise ValueError("Choose codex, workbuddy or antigravity and supply a task")
    if agent=="antigravity":
        return invite_store.run(project,task,"DEVELOP")
    folder = invite_store.root()
    folder.mkdir(exist_ok=True,parents=True)
    key = str(uuid4())
    file = folder/(key+".json")
    record = dict(project=str(project),task_id=key,session=None,agent=agent,request=task,
                  status="pending",history=[])
    import relay
    with relay.claim(folder,dict(invite_id=key),agents=["invite"]):
        invite_store.save(file,record)
        try:
            if agent=="workbuddy":
                record["session"],reply = clients.workbuddy_request(project,task,timeout=190)
            else:
                cmd = [clients.codex_exe(),"exec","--ignore-user-config","--ephemeral",
                       "--sandbox","read-only","--skip-git-repo-check","-"]
                reply = subprocess.run(cmd,cwd=project,input=task,encoding="utf8",capture_output=True,
                                       creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),
                                       timeout=190,check=True).stdout.strip()
            if not reply:
                raise ValueError("Empty response")
            record.update(status="review",history=[dict(request=record.pop("request"),reply=reply)])
            return dict(task_id=key,agent=agent,report=reply)
        except Exception:
            record["status"]="uncertain"
            raise
        finally:
            invite_store.save(file,record)


class Resident:
    def __init__(self):
        self.guard = threading.Lock()
        self.active = 0
        self.stopping = False
        self.raise_window = threading.Event()
        self.keyfile = settings.home()/"resident.key"

    def start(self):
        self.keyfile.parent.mkdir(parents=True,exist_ok=True)
        key = secrets.token_bytes(32)
        self.listener = Listener(address(),family="AF_PIPE",authkey=key)
        self.keyfile.write_bytes(key)
        threading.Thread(target=self.loop,daemon=True).start()

    def loop(self):
        while not self.stopping:
            try:
                conn = self.listener.accept()
            except (OSError,AuthenticationError,EOFError):
                continue
            threading.Thread(target=self.handle,args=(conn,),daemon=True).start()

    def handle(self,conn):
        with conn:
            if not conn.poll(5):
                return
            msg = json.loads(conn.recv_bytes(4<<20))
            with self.guard:
                if self.stopping:
                    return
                self.active+=1
            try:
                if msg["op"]=="show":
                    self.raise_window.set()
                    answer = dict(running=True)
                elif msg["op"]=="ping":
                    answer = dict(running=True)
                else:
                    answer = dispatch(msg)
                conn.send_bytes(json.dumps(answer,ensure_ascii=False).encode())
            except Exception as exc:
                reason = str(exc) if type(exc)==ValueError else type(exc).__name__
                conn.send_bytes(json.dumps(dict(error=reason)).encode())
            finally:
                with self.guard:
                    self.active-=1

    def can_quit(self):
        with self.guard:
            if not self.active:
                self.stopping=True
                return True
            return False

    def close(self):
        self.stopping=True
        self.listener.close()
        self.keyfile.unlink(missing_ok=True)
