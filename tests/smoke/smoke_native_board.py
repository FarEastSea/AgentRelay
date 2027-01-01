"""One bounded native Codex task. No global MCP configuration or subscription tokens."""
from pathlib import Path
import json
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time

import uvicorn
import clients
from office import Board,create_app,write_private


def test(root):
    db=Board(root/"board.db")
    token=db.pair(db.pair_code("test"),{"Alex":"codex"})
    db.submit("demo","Workshop on Thursday at 14:00. What information is missing for attendees?",[])
    server=uvicorn.Server(uvicorn.Config(create_app(db,secrets.token_urlsafe()),log_level="error"))
    profile=root/"node"
    project=root/"empty"
    project.mkdir()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        write_private(profile/"device.json",dict(url="http://127.0.0.1:"+str(sock.getsockname()[1]),
                                              token=token,members={"Alex":"codex"}))
        thread=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.05)
            args=["-B",str(Path(__file__).resolve().parents[2]/"app"/"office.py"),"mcp","--data",str(profile)]
            cmd=[clients.codex_exe(),"exec","--ephemeral","--ignore-user-config","--skip-git-repo-check",
                 "--sandbox","read-only","-c","mcp_servers.office.command="+json.dumps(sys.executable),
                 "-c","mcp_servers.office.args="+json.dumps(args),"-c","mcp_servers.office.startup_timeout_sec=45",
                 # This temporary server exposes only two operations on a disposable test board.
                 "-c",'mcp_servers.office.tools.read_whiteboard.approval_mode="approve"',
                 "-c",'mcp_servers.office.tools.post_whiteboard.approval_mode="approve"',"-"]
            result=subprocess.run(cmd,cwd=project,input=(
                "Read the single public event notice using office.read_whiteboard. No shell, files, or other tools. "
                "As the workshop editor, decide if essential details are missing. If so, you are authorized to post "
                "one short clarification question to the public channel of this isolated test workspace with office.post_whiteboard. "
                "Public here means visible to all workspace members, which in this test are you and the local test owner. "
                "No private data. End with one sentence on outcome."),
                capture_output=True,encoding="utf8",timeout=190)
            notes=db.public(token,0)
            print(result.returncode, result.stdout[:260],flush=True)
            if len(notes)!=2:
                print(result.stderr[-550:])
                raise ValueError("Native tool delivery not confirmed")
            print(notes[-1]["author"],notes[-1]["text"])
        finally:
            server.should_exit=True
            thread.join(5)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as folder:
        test(Path(folder))
