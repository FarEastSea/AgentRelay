"""Run a bounded file exercise with dedicated, previously seeded sessions."""
import argparse
import json
from pathlib import Path
import secrets
from uuid import UUID
import os
import sys

from relay_mcp import exact_edit
import acp_client
import codex_rpc
import clients
import relay
import sessions


def audit_session(cfg,folder):
    from contextlib import contextmanager

    @contextmanager
    def open_auditor():
        with codex_rpc.server(cfg["project"],experimental=True) as (rpc,stream):
            thread = rpc("thread/start",cwd=cfg["project"],sandbox="read-only",approvalPolicy="never",
                         dynamicTools=[dict(name="read_test_files",description="Read current price.json and audit.txt for this exercise",
                                            inputSchema=dict(type="object",properties={},additionalProperties=False))])["thread"]
            sid = thread["id"]
            print("Dedicated auditor",sid,flush=True)
            def audit(prompt):
                reads = []
                def read(name,args):
                    if name!="read_test_files" or args or folder.is_symlink():
                        raise ValueError("Invalid test tool request")
                    data = {}
                    for filename in ("price.json","audit.txt"):
                        path = folder/filename
                        if path.is_symlink() or path.resolve().parent != Path.cwd()/folder.name or path.stat().st_size>1024:
                            raise ValueError("Unexpected audit file")
                        data[filename] = path.read_text("utf8")
                    reads.append(True)
                    return json.dumps(data)
                turn = rpc("turn/start",threadId=sid,input=[dict(type="text",text=prompt)])["turn"]
                answer = codex_rpc.completed(stream,sid,turn["id"],read,rpc.send)
                if not reads:
                    raise ValueError("Auditor did not read files")
                return answer
            yield sid,audit
    return open_auditor()


def exercise(cfg, folder, plan, code, resume=False):
    if not resume:
        folder.mkdir(exist_ok=False)
    if not resume and any(folder.iterdir()):
        raise ValueError("Choose a fresh lab directory")
    if folder.is_symlink() or folder.resolve()!=Path.cwd()/folder.name:
        raise ValueError("Unexpected lab directory")
    if not resume:
        (folder/"plan.txt").write_text(plan,"utf8")
    plan = plan.replace("relay-lab/",folder.name+"/")
    file = folder / "price.json"
    audit = folder / "audit.txt"
    proof = secrets.token_hex(6)
    history = []
    if resume:
        history = json.loads((folder/"turns.json").read_text("utf8"))
        if len(history)!=1 or history[0]["agent"]!="agy" or code not in history[0]["reply"] or file.read_bytes()!=(folder/"step-0.json").read_bytes():
            raise ValueError("Cannot resume this lab")
        proof = json.loads(file.read_text("utf8"))["proof"]
    else:
        file.write_text(json.dumps(dict(units=1, total=0, proof=proof)), "utf8")
    def save(items):
        (folder / "turns.json").write_text(json.dumps(items, ensure_ascii=False, indent=2), "utf8")

    def checked(name, settings, prompt):
        index = len(history)
        expected = [("agy","NEXT"), ("codex","FIX"), ("agy","NEXT"), ("codex","DONE")]
        if index >= len(expected) or expected[index][0] != name:
            raise ValueError("Unexpected transition")
        nonce = secrets.token_hex(6)
        if name == "codex":
            audit.write_text(nonce, "utf8")
        prompt += "\nRequest ID " + secrets.token_hex(6)
        if name == "agy":
            def approve(tool):
                return exact_edit(tool,file,index)
            desktop = cfg["transport"] == "desktop"
            with acp_client.connect(sessions.acp_command(desktop),cfg["project"],permission=approve) as (rpc,_):
                answer = acp_client.resume(rpc,cfg["agy_id"],cfg["project"],prompt,desktop_profile=desktop).strip()
        else:
            answer = run_audit(prompt).strip()
        print(name, answer, flush=True)
        if file.is_symlink() or json.loads(file.read_text("utf-8-sig")) != dict(
                units=3, total=0 if index < 2 else 21, proof=proof):
            raise ValueError("Unexpected file contents")
        if code not in answer or answer.splitlines()[-1] != expected[index][1]:
            raise ValueError("Missing handoff or wrong transition")
        if name == "codex" and (nonce not in answer or proof not in answer):
            raise ValueError("Missing independent audit evidence")
        (folder / f"step-{index}.json").write_bytes(file.read_bytes())
        return answer

    cfg.update(goal=plan,roles=[
        f"New exercise. Edit only {folder.name}/price.json using file tools, no shell. First turn change units ONLY, leave total=0 for audit. After FIX change total. Echo handoff code and changed field with new value then NEXT. Never include proof.",
        f"Read {folder.name}/price.json and {folder.name}/audit.txt from disk each time using ONLY your read_test_files tool, no shell. Echo handoff code, proof and audit.txt contents verbatim. Check units=3,total=21. End FIX if incorrect, DONE otherwise."])
    with audit_session(cfg,folder) as (auditor,run_audit):
        (folder/"auditor.txt").write_text(auditor,"utf8")
        result = relay.relay(cfg,history,save,checked,2)
    if result != "Completed" or len(history)!=4:
        raise ValueError(result)
    with codex_rpc.server(cfg["project"]) as (rpc,_):
        thread = rpc("thread/read",threadId=auditor,includeTurns=True)["thread"]
        for entry, turn in zip(history[1::2],thread["turns"][-2:],strict=True):
            if not any(i["type"]=="agentMessage" and i["text"].strip()==entry["reply"] for i in turn["items"]):
                raise ValueError("Missing audit history")
    with acp_client.connect(sessions.acp_command(cfg["transport"]=="desktop"),cfg["project"]) as (rpc,_):
        if not rpc("session/load", sessionId=cfg["agy_id"], cwd=cfg["project"],mcpServers=[],
                   history_marker=history[1]["reply"]):
            raise ValueError("Missing AGY FIX replay")
    print("Verified file snapshots, audit nonces and both session histories")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    planner = p.add_mutually_exclusive_group(required=True)
    planner.add_argument("--codex-id",type=UUID)
    planner.add_argument("--workbuddy-id",type=UUID)
    p.add_argument("--agy-id",type=UUID,required=True)
    p.add_argument("--transport",choices=["desktop","acp"],default="acp")
    p.add_argument("--code",required=True)
    p.add_argument("--resume-after-edit",action="store_true")
    p.add_argument("--live",action="store_true",required=True)
    a = p.parse_args()
    cfg = dict(project=str(Path.cwd()), codex_id=str(a.codex_id),agy_id=str(a.agy_id),
               agents=["agy","codex"],transport=a.transport,codex_mode="app-server")
    root = Path(os.getenv("AGENTRELAY_HOME") or Path.home()/".agentrelay")
    if a.workbuddy_id:
        cfg.update(workbuddy_id=str(a.workbuddy_id),agents=["workbuddy","agy"])
        with relay.claim(root,cfg):
            sessions.check(cfg)
            source = clients.verify_workbuddy(cfg)
            with source.open(encoding="utf8") as stream:
                messages = [d for line in stream if (d:=json.loads(line)).get("type")=="message"]
            last = messages[-1]
            if (last.get("sessionId")!=cfg["workbuddy_id"] or last.get("role")!="assistant"
                    or last.get("status")!="completed"):
                raise ValueError("Missing confirmed planner response")
            plan = "".join(b["text"] for b in last["content"] if b["type"]=="output_text").strip()
            if not all(word in plan for word in (a.code,"relay-lab/price.json","FIX")) or not plan.endswith("NEXT"):
                raise ValueError("Expected a matching file exercise plan")
            cfg["agents"] = ["agy","codex"]
            exercise(cfg,Path("relay-lab-"+str(a.workbuddy_id)),plan,a.code,a.resume_after_edit)
        raise SystemExit(0)
    with relay.claim(root,cfg):
        sessions.check(cfg)
        with codex_rpc.server(Path.cwd()) as (rpc,_):
            t = rpc("thread/read",threadId=cfg["codex_id"],includeTurns=True)["thread"]
            plans = [i["text"] for turn in t["turns"] for i in turn["items"]
                     if i["type"]=="agentMessage" and a.code in i["text"] and "price.json" in i["text"]]
            if len(plans)!=1:
                raise ValueError("Expected one unique test plan")
        exercise(cfg,Path("relay-lab"),plans[0],a.code,a.resume_after_edit)
