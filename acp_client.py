"""Minimal stdio ACP client. No permission grants or history replay."""
import json
import subprocess
from threading import Timer
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def connect(command, project, *, permission=None, prompt_timeout=1800):
    with subprocess.Popen(command, cwd=project, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          text=True, encoding="utf-8",creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as proc:
        seq = 0

        def send(data):
            proc.stdin.write(json.dumps(dict(jsonrpc="2.0", **data)) + "\n")
            proc.stdin.flush()

        def rpc(method, *, history_marker=None, **params):
            nonlocal seq
            seq += 1
            timer = Timer(prompt_timeout if method == "session/prompt" else 20, proc.kill)
            timer.start()
            chunks = []
            try:
                send(dict(id=seq, method=method, params=params))
                for line in proc.stdout:
                    msg = json.loads(line)
                    if "method" in msg:
                        if "id" in msg:
                            if (permission and method == "session/prompt"
                                    and msg["method"] == "session/request_permission"
                                    and msg["params"]["sessionId"] == params["sessionId"]):
                                option = permission(msg["params"]["toolCall"])
                                options = [o for o in msg["params"]["options"] if o["kind"] == "allow_once"]
                                if option and len(options) == 1:
                                    send(dict(id=msg["id"], result=dict(outcome=dict(
                                        outcome="selected", optionId=options[0]["optionId"]))))
                                    continue
                            send(dict(id=msg["id"], error=dict(code=-32601, message="Unsupported")))
                            raise ValueError("ACP requested client action. Review manually.")
                        if (method == "session/prompt" or history_marker) and msg["method"] == "session/update":
                            event = msg["params"]
                            if event["sessionId"] != params["sessionId"]:
                                raise ValueError("Unexpected ACP session")
                            update = event["update"]
                            expected = "user_message_chunk" if history_marker else "agent_message_chunk"
                            if update["sessionUpdate"] == expected:
                                content = update["content"]
                                if content["type"] == "text":
                                    chunks.append(content["text"])
                        continue
                    if msg.get("id") != seq:
                        raise ValueError("Unexpected ACP response")
                    if "error" in msg:
                        code = msg["error"].get("code")
                        if code in (-32000, -32002):
                            reason = "authentication required" if code == -32000 else "resource not found"
                            raise ValueError(f"{method}: {reason} (ACP {code})")
                        detail = msg["error"].get("message", "")
                        if "installation_id" in detail and "Access is denied" in detail:
                            raise ValueError("AGY cannot access installation_id. Run in the local user terminal.")
                        raise ValueError(f"{method} failed (ACP {code})")
                    result = msg["result"]
                    if history_marker:
                        if result.get("sessionId", params["sessionId"]) != params["sessionId"]:
                            raise ValueError("Unexpected ACP session")
                        return history_marker in "".join(chunks)
                    if method == "session/prompt":
                        if result.get("stopReason") != "end_turn":
                            raise ValueError("ACP turn incomplete")
                        return "".join(chunks)
                    return result
                raise ValueError(f"{method} timed out or ACP exited")
            finally:
                timer.cancel()

        try:
            info = rpc("initialize", protocolVersion=1, clientCapabilities={})
            yield rpc, info["agentCapabilities"].get("sessionCapabilities", {})
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()


def listing(rpc):
    cursor = None
    seen = set()
    while True:
        page = rpc("session/list", **({"cursor": cursor} if cursor else {}))
        yield from page["sessions"]
        cursor = page.get("nextCursor")
        if not cursor:
            return
        if cursor in seen:
            raise ValueError("Repeated ACP cursor")
        seen.add(cursor)


def resume(rpc, sid, project, prompt=None, *, probe=False, desktop_profile=False):
    cwd = Path(project).resolve()
    if probe and prompt is not None:
        raise ValueError("Probe cannot send messages")
    if not probe:
        match = next((s for s in listing(rpc) if s["sessionId"] == sid), None)
        from desktop import local_path, workspace
        actual = local_path(match.get("cwd")) if match else None
        if match and desktop_profile and match.get("cwd") in (None, "", "."):
            actual = workspace(sid)
        if actual != cwd:
            raise ValueError("ACP session missing or project mismatch")
    result = rpc("session/resume", sessionId=sid, cwd=str(cwd), mcpServers=[])
    if result.get("sessionId", sid) != sid:
        raise ValueError("ACP resumed a different session")
    if prompt is not None:
        if desktop_profile:
            from desktop import require_idle
            require_idle(sid, cwd, settling=True)
        return rpc("session/prompt", sessionId=sid, prompt=[dict(type="text", text=prompt)])
