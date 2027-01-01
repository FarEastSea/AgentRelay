"""WorkBuddy desktop JSONL verification. All writes go through the npm CLI."""
import hashlib
import json
from pathlib import Path
from desktop import local_path


def snapshot(file, cfg):
    return parse(file.read_bytes(),cfg)


def parse(raw,cfg):
    if not raw.endswith(b"\n"):
        raise ValueError("WorkBuddy empty or partial transcript")
    rows = [json.loads(line) for line in raw.splitlines()]
    sid = cfg["workbuddy_id"]
    project = Path(cfg["project"]).resolve()
    for row in rows:
        if not isinstance(row,dict) or row.get("sessionId",sid)!=sid:
            raise ValueError("Mixed WorkBuddy sessions")
        if row.get("cwd") and local_path(row["cwd"])!=project:
            raise ValueError("WorkBuddy project changed")
    messages = [r for r in rows if r.get("type")=="message"]
    if not messages or any(r.get("sessionId")!=sid or not r.get("id") for r in messages):
        raise ValueError("Unidentified WorkBuddy message")
    last = messages[-1]
    if last.get("role")!="assistant" or last.get("status")!="completed":
        raise ValueError("WorkBuddy last turn incomplete or waiting for input")
    tail = rows[next(i for i in range(len(rows)-1,-1,-1) if rows[i] is last)+1:]
    if any(r.get("type") not in ("session-meta","context-usage","acp-terminal-state","ai-title") for r in tail):
        raise ValueError("Unconfirmed WorkBuddy activity")
    terminal = [r for r in tail if r["type"]=="acp-terminal-state"]
    if terminal:
        if len(terminal)!=1 or terminal[0].get("stopReason")!="end_turn" or terminal[0].get("parentId")!=last["id"]:
            raise ValueError("WorkBuddy stopped or awaiting approval")
    else:
        # CLI completions lack ACP terminal records. A desktop user_query needs one.
        user = next((r for r in reversed(messages) if r.get("role")=="user"),None)
        if not user or any("<user_query>" in b.get("text","") for b in user.get("content",[])):
            raise ValueError("WorkBuddy desktop completion not confirmed")
    return raw,messages


def revision(raw):
    return hashlib.sha256(raw).hexdigest()


def check(file,cfg):
    raw,messages = snapshot(file,cfg)
    digest = revision(raw)
    if cfg.setdefault("workbuddy_digest",digest)!=digest:
        raise ValueError("WorkBuddy history changed externally")
    return raw,messages


def verify_delivery(file,cfg,before,prompt,answer):
    raw,old = before
    data,messages = snapshot(file,cfg)
    if not data.startswith(raw) or len(messages)!=len(old)+2:
        raise ValueError("WorkBuddy history diverged or concurrent activity detected")
    user,assistant = messages[-2:]
    def normalized(value):
        return value.replace("\r\n","\n").strip()
    def text(row,kind):
        return normalized("".join(b.get("text","") for b in row.get("content",[]) if b.get("type")==kind))
    parent = user["id"]
    for line in data[len(raw):].splitlines():
        row = json.loads(line)
        if row.get("type")=="reasoning":
            if not row.get("id") or row.get("parentId")!=parent:
                raise ValueError("Unexpected WorkBuddy turn lineage")
            parent = row["id"]
    if (user.get("role")!="user" or user.get("parentId")!=old[-1]["id"]
            or assistant.get("parentId")!=parent
            or text(user,"input_text")!=normalized(prompt) or text(assistant,"output_text")!=normalized(answer)):
        raise ValueError("WorkBuddy persisted turn mismatch")
    cfg["workbuddy_digest"] = revision(data)

def recover(file,cfg,prompt):
    """Restore only one provable append from the saved, pre-send transcript."""
    size = cfg["workbuddy_revision"][0]
    current,messages = snapshot(file,cfg)
    prefix = current[:size]
    if revision(prefix)!=cfg["workbuddy_digest"]:
        raise ValueError("WorkBuddy pre-send history no longer matches")
    answer = "".join(b.get("text","") for b in messages[-1].get("content",[])
                     if b.get("type")=="output_text").strip()
    if not answer:
        raise ValueError("No persisted answer")
    verify_delivery(file,cfg,parse(prefix,cfg),prompt,answer)
    info = file.stat()
    cfg["workbuddy_revision"] = [info.st_size,info.st_mtime_ns]
    return answer
