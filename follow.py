"""Read-only desktop transcript follower. No model calls or session locks."""
import json
import time
from collections import deque
from contextlib import ExitStack
import clients
import desktop
import sessions


def message(agent, sid, row, project):
    kind = row["type"]
    if agent == "agy":
        if row.get("status") != "DONE":
            return
        text = row.get("content","")
        if kind == "USER_INPUT" and "<USER_REQUEST>" in text:
            return "user", text.split("<USER_REQUEST>",1)[1].split("</USER_REQUEST>",1)[0].strip()
        if kind == "PLANNER_RESPONSE":
            return "assistant", text
    elif agent == "codex":
        data = row.get("payload",{})
        if kind == "session_meta" and (data.get("id") != sid or desktop.local_path(data.get("cwd")) != project):
            raise ValueError("Codex session or project changed")
        if kind == "event_msg" and data.get("type") in ("user_message","agent_message"):
            return ("user" if data["type"]=="user_message" else "assistant"), data["message"]
        if kind == "event_msg" and data.get("type") == "item_completed":
            if data.get("thread_id") != sid:
                raise ValueError("Mixed Codex threads")
            item = data["item"]
            role = {"UserMessage":"user","AgentMessage":"assistant"}.get(item["type"])
            if role:
                return role, "".join(b["text"] for b in item["content"] if b["type"] in ("Text","text"))
    elif kind == "message":
        if row.get("sessionId") != sid or (row.get("cwd") and desktop.local_path(row["cwd"]) != project):
            raise ValueError("WorkBuddy session or project changed")
        role = row["role"]
        block = {"user":"input_text","assistant":"output_text"}.get(role)
        if block:
            return role, "".join(b["text"] for b in row["content"] if b.get("type")==block)


def sources(args, project):
    if args.agy_id:
        sid = str(args.agy_id)
        if desktop.workspace(sid) != project:
            raise ValueError("Antigravity workspace mismatch")
        yield "agy", sid, desktop.root()/"brain"/sid/".system_generated/logs/transcript_full.jsonl"
    if args.codex_id:
        sid = str(args.codex_id)
        paths = [path for i,_,path in sessions.codex_records(project) if i==sid]
        if len(paths)!=1 or not paths[0].is_file():
            raise ValueError("Need one uncompressed local Codex rollout in project")
        yield "codex", sid, paths[0]
    if args.workbuddy_id:
        sid = str(args.workbuddy_id)
        cfg = dict(project=str(project),workbuddy_id=sid,workbuddy_profile="desktop")
        yield "workbuddy", sid, clients.verify_workbuddy(cfg,recover=True)


def updates(stream, agent, sid, project):
    while True:
        offset = stream.tell()
        line = stream.readline()
        if not line.endswith(b"\n"):
            stream.seek(offset)
            return
        row = json.loads(line)
        if agent=="codex" and offset==0 and row.get("type")!="session_meta":
            raise ValueError("Missing Codex session identity")
        event = message(agent,sid,row,project)
        if event and event[1]:
            yield event


def follow(args, once=False):
    project = args.project.resolve()
    with ExitStack() as stack:
        readers = []
        for agent,sid,path in sources(args,project):
            stream = stack.enter_context(path.open("rb"))
            readers.append((agent,sid,path,stream,path.stat().st_ino))
        if not readers:
            raise ValueError("Specify a session ID")
        initial = True
        while True:
            for agent,sid,path,stream,inode in readers:
                info = path.stat()
                if info.st_ino != inode or info.st_size < stream.tell():
                    raise ValueError(f"{agent} transcript replaced or truncated")
                events = updates(stream,agent,sid,project)
                for role,text in (deque(events,2) if initial else events):
                    print(json.dumps(dict(agent=agent,role=role,text=text),ensure_ascii=False),flush=True)
            if once:
                return
            initial = False
            time.sleep(.5)
