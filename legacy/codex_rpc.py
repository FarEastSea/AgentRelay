"""Codex stdio client. Observe one specific turn and never approve actions."""
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
from threading import Timer
import clients
from desktop import local_path


@contextmanager
def server(project, env=None, *, experimental=False, shared=False):
    cmd = [clients.codex_exe(), "app-server"]
    if shared:
        cmd.append("proxy")
    with subprocess.Popen(cmd, cwd=project, env=env,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          encoding=None if shared else "utf8") as proc:
        stream = proc.stdout
        if shared:
            from codex_ws import Proxy
            stream = Proxy(proc)

        def send(**data):
            if shared:
                return stream.send(json.dumps(data).encode())
            print(json.dumps(data), file=proc.stdin, flush=True)

        seq = 0
        def request(method, **params):
            nonlocal seq
            seq += 1
            send(id=seq, method=method, params=params)
            for line in stream:
                msg = json.loads(line)
                if "method" in msg:
                    if "id" in msg:
                        raise ValueError("Codex requires manual action")
                    if method == "turn/start" and msg["method"] == "turn/completed":
                        raise ValueError("Unexpected concurrent turn")
                    continue
                if msg.get("id") != seq or "error" in msg:
                    raise ValueError(f"Codex {method} failed or mismatched")
                return msg["result"]
            if shared:
                raise ValueError("Shared Codex app-server unavailable or disconnected")
            raise ValueError("Codex disconnected or timed out")

        timer = Timer(20, proc.kill)
        timer.start()
        try:
            if shared:
                stream.connect()
            request("initialize", capabilities=dict(experimentalApi=experimental), clientInfo=dict(name="agentrelay",version="1.0"))
            send(method="initialized", params={})
            request.send = send
            timer.cancel()
            timer = Timer(300, proc.kill)
            timer.start()
            yield request, stream
        finally:
            timer.cancel()
            try:
                proc.stdin.close()
            except BrokenPipeError:
                pass
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()


def completed(stream, sid, tid, tool=None, send=None):
    replies = []
    for line in stream:
        msg = json.loads(line)
        if "id" in msg and msg.get("method") == "item/tool/call" and tool:
            data = msg["params"]
            if data["threadId"] != sid or data["turnId"] != tid:
                raise ValueError("Unexpected tool context")
            text = tool(data["tool"],data["arguments"])
            send(id=msg["id"],result=dict(success=True,contentItems=[dict(type="inputText",text=text)]))
            continue
        if "id" in msg:
            raise ValueError("Codex requires manual action")
        data = msg.get("params", {})
        if data.get("threadId") != sid:
            continue
        method = msg.get("method")
        if method == "thread/status/changed" and data["status"].get("activeFlags"):
            raise ValueError("Codex waiting for user")
        if method in ("turn/started","turn/completed"):
            turn = data["turn"]
            if turn["id"] != tid:
                raise ValueError("Codex concurrent turn")
            if method == "turn/completed":
                if turn["status"] != "completed" or not replies:
                    raise ValueError("Codex incomplete turn")
                return replies[-1]
        if method == "item/completed" and data.get("turnId") == tid:
            item = data["item"]
            if item["type"] == "agentMessage" and item.get("phase") != "commentary":
                replies.append(item["text"])
    raise ValueError("Codex disconnected or timed out")


def check_thread(request, cfg, expected=None, reply=None):
    sid = cfg["codex_id"]
    thread = request("thread/read",threadId=sid,includeTurns=True)["thread"]
    if thread["id"] != sid or local_path(thread["cwd"]) != Path(cfg["project"]).resolve():
        raise ValueError("Codex thread or project mismatch")
    if thread["status"]["type"] not in ("idle","notLoaded") or not thread["turns"]:
        raise ValueError("Codex active or unavailable")
    last = thread["turns"][-1]
    if last["status"] != "completed" or last["id"] != (expected or cfg.get("codex_last_turn",last["id"])):
        raise ValueError("Codex takeover or incomplete turn")
    if expected:
        answers = [i["text"] for i in last["items"] if i["type"]=="agentMessage" and i.get("phase")!="commentary"]
        if not answers or answers[-1] != reply:
            raise ValueError("Codex stored reply mismatch")
    cfg["codex_last_turn"] = last["id"]


def invoke(cfg, prompt):
    sid = cfg["codex_id"]
    project = Path(cfg["project"]).resolve()
    with server(project, shared=cfg.get("codex_mode")=="shared") as (request, stream):
        thread = request("thread/resume", threadId=sid, sandbox="read-only",
                         approvalPolicy="never")["thread"]
        if thread["id"] != sid or local_path(thread["cwd"]) != project:
            raise ValueError("Codex thread or project mismatch")
        if thread["status"]["type"] != "idle" or not thread["turns"] or thread["turns"][-1]["status"] != "completed":
            raise ValueError("Codex not idle or last turn unconfirmed")
        if cfg.get("codex_last_turn",thread["turns"][-1]["id"]) != thread["turns"][-1]["id"]:
            raise ValueError("Codex user takeover or external turn detected")
        turn = request("turn/start", threadId=sid, input=[dict(type="text", text=prompt)],
                       sandboxPolicy=dict(type="readOnly"), approvalPolicy="never")["turn"]
        reply = completed(stream, sid, turn["id"])
        check_thread(request,cfg,turn["id"],reply)
        return reply
