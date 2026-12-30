"""Offline Codex app-server smoke test with a synthetic rollout and no model turn."""
import json
from uuid import uuid4
import os
from pathlib import Path
import tempfile
from contextlib import contextmanager
import shutil
import subprocess
import clients
import time


@contextmanager
def isolated_home():
    tmp = tempfile.mkdtemp()
    try:
        yield tmp
    finally:
        # Windows may keep directory handles open after app-server exits.
        deadline = time.monotonic() + 45
        while True:
            try:
                shutil.rmtree(tmp)
                break
            except PermissionError as exc:
                if getattr(exc, "winerror", None) != 32 or time.monotonic() >= deadline:
                    raise
                time.sleep(0.2)



@contextmanager
def shared_server(env):
    exe = clients.codex_exe()
    with subprocess.Popen([exe,"app-server","--listen","unix://"], env=env,
                          stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) as proc:
        try:
            deadline = time.monotonic()+20
            while proc.poll() is None and time.monotonic()<deadline:
                probe = subprocess.run([exe,"app-server","daemon","version"],env=env,
                                       capture_output=True,timeout=5)
                if probe.returncode==0:
                    break
                time.sleep(.25)
            else:
                raise ValueError("isolated service unavailable")
            yield
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=8)


def smoke():
    with isolated_home() as tmp:
        (Path(tmp)/"config.toml").write_text("[features]\nplugins = false\n","utf8")
        sid = str(uuid4())
        stamp = "2026-12-27T01:02:03.000Z"
        folder = Path(tmp)/"sessions/2026/12/27"
        folder.mkdir(parents=True)
        rollout = folder/f"rollout-2026-12-27T01-02-03-{sid}.jsonl"
        marker = "relay-" + str(uuid4())
        rows = [
            ("session_meta",dict(id=sid,timestamp=stamp,cwd=os.getcwd(),originator="codex_cli_rs",
                                 cli_version="0.1.0",source="cli",model_provider="openai")),
            ("event_msg",dict(type="user_message",message=marker,images=[],local_images=[])),
            ("response_item",dict(type="message",role="user",content=[dict(type="input_text",text=marker)]))]
        rollout.write_text("".join(json.dumps(dict(timestamp=stamp,type=k,payload=v))+"\n" for k,v in rows),"utf8")
        from codex_rpc import server
        with server(Path.cwd(), dict(os.environ, CODEX_HOME=tmp)) as (request, _):
            thread = request("thread/resume", threadId=sid, sandbox="read-only")["thread"]
            assert thread["id"] == sid and marker in json.dumps(thread["turns"])
            print("Codex native resume: same thread and marker",flush=True)
        env = dict(os.environ,CODEX_HOME=tmp)
        with shared_server(env), server(Path.cwd(),env,shared=True) as (first,_), server(Path.cwd(),env,shared=True) as (second,events):
            first("thread/resume",threadId=sid,sandbox="read-only")
            assert sid in second("thread/loaded/list")["data"]
            t = second("thread/read",threadId=sid,includeTurns=True)["thread"]
            assert t["id"]==sid and marker in json.dumps(t["turns"])
            second("thread/resume",threadId=sid,sandbox="read-only")
            first("thread/name/set",threadId=sid,name=marker)
            for line in events:
                event = json.loads(line)
                if event.get("method")=="thread/name/updated":
                    assert event["params"]["threadId"]==sid and event["params"]["threadName"]==marker
                    break
            else:
                raise AssertionError("no update")
            print("Live thread name notification received")
            print("Two proxy connections: same loaded thread and marker",t["status"]["type"])


if __name__ == "__main__":
    smoke()
