"""Explicit live smoke test. Creates two new model sessions and reuses one AGY test ID."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import secrets
from uuid import UUID, uuid4
import time

import clients
import desktop
import relay
import sessions


def bootstrap(agent, project, marker):
    prompt = "Connectivity test. Do not use tools. Remember " + marker + ". Reply only OK."
    if agent == "workbuddy":
        sid,_ = clients.workbuddy_request(project,prompt,timeout=180)
        return str(UUID(sid))
    cmd = [clients.codex_exe(),"exec","--sandbox","read-only","--json","-"]
    result = subprocess.run(cmd,input=prompt,cwd=project,capture_output=True,
                            encoding="utf8",check=True,timeout=180)
    events = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    ids = [e["thread_id"] for e in events if e.get("type")=="thread.started"]
    if len(ids)!=1 or not any(e.get("type")=="turn.completed" for e in events):
        raise ValueError("Codex did not confirm creation")
    return str(UUID(ids[0]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agy-id", required=True, type=UUID)
    parser.add_argument("--project", type=Path, default=Path.cwd())
    parser.add_argument("--live", action="store_true",help="send up to five model prompts")
    a = parser.parse_args()
    project = a.project.resolve()
    sid = str(a.agy_id)
    cfg = dict(agents=["workbuddy","agy","codex"],first="workbuddy",agy_id=sid,
               transport="desktop",codex_mode="app-server",project=str(project))
    clients.workbuddy_cmd()
    subprocess.run([clients.codex_exe(),"exec","resume","--help"],check=True,capture_output=True,timeout=20)
    if not a.live:
        desktop.require_idle(sid, project)
        print("Local prerequisites found. No model call. Use --live only with an idle test chat.")
        return
    root = Path(os.getenv("AGENTRELAY_HOME") or Path.home()/".agentrelay")
    root.mkdir(parents=True,exist_ok=True)
    path = root / ("live-"+str(uuid4())+".json")
    print("Diagnostic state:",path,flush=True)
    markers = {name:secrets.token_hex(8) for name in ("codex","workbuddy")}
    token = secrets.token_hex(6)
    cfg.update(goal="No tools, files or external actions. Handoff test "+token,
               roles=["Return your remembered connectivity marker and the handoff test code. End NEXT.",
                      "Copy the planner's marker and test code, add AGY-OK. End NEXT.",
                      "Return your own remembered connectivity marker plus both received codes and AGY-OK. End DONE."])
    history = []
    def save(items):
        path.write_text(json.dumps([cfg,items],ensure_ascii=False),encoding="utf8")
    with relay.claim(root,cfg,agents=["agy"]):
        sessions.refresh_desktop(sid, project)
        sessions.acp_call(cfg)
    for agent in ("workbuddy","codex"):
        print("Creating test session:",agent,flush=True)
        cfg[agent+"_id"]=bootstrap(agent,project,markers[agent])
        save(history)
        scan = sessions.codex_sessions if agent=="codex" else clients.workbuddy_sessions
        for _ in range(10):
            if any(i==cfg[agent+"_id"] for i,_ in scan(project)):
                break
            time.sleep(1)
        else:
            raise ValueError(agent+" new ID missing from project history")
    def checked(agent,settings,prompt):
        answer = relay.invoke(agent,settings,prompt)
        expected = [token,markers["workbuddy"]]
        if agent!="workbuddy":
            expected.append("AGY-OK")
        if agent=="codex":
            expected.append(markers["codex"])
        if not all(value in answer for value in expected):
            raise ValueError(agent+" missing history or handoff evidence")
        return answer
    with relay.claim(root,cfg):
        sessions.check(cfg)
        result = relay.relay(cfg,history,save,checked,1)
        if result!="Completed" or len(history)!=3:
            raise ValueError(result)
    print("PASS: all three agents returned expected evidence")


if __name__=="__main__":
    try:
        main()
    except (ValueError,KeyError,TypeError,OSError,subprocess.SubprocessError) as exc:
        raise SystemExit(f"Stopped: {exc}. No automatic retry.")
