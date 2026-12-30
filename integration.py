"""Project-local stdio registration. Never rewrites surrounding TOML."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import tomllib

HEADER = b"# AgentRelay managed v1 "
END = b"# End AgentRelay managed v1\n"


def section(project,executable=None):
    args = ["-B",str(Path(__file__).resolve().with_name("relay_mcp.py")),
            "--persistent","--project",str(project)]
    if project is None:
        args = args[:-2]+["--auto"]
    if executable or getattr(sys,"frozen",False):
        executable = str(executable or Path(sys.executable).with_name("AgentRelayHost.exe"))
        args = ["mcp"]+args[2:]
    env = ("env = { CODEX_HOME = "+json.dumps(str(codex_home()),ensure_ascii=False)+" }\n"
           if project is None else "")
    return ("[mcp_servers.agentrelay]\ncommand = "+json.dumps(executable or sys.executable,ensure_ascii=False)
            +"\nargs = "+json.dumps(args,ensure_ascii=False)
            +"\nstartup_timeout_sec = 30\ntool_timeout_sec = 240\n"+env).encode()


def parse(raw):
    return tomllib.loads(raw.decode("utf8"))


def codex_home():
    return Path(os.environ.get("CODEX_HOME") or Path.home()/".codex").absolute()


def update(project,action,*,executable=None):
    if action not in ("enable","disable","status"):
        raise ValueError("Unknown action")
    if project is not None:
        project = project.resolve(strict=True)
    folder = project/".codex" if project is not None else codex_home()
    path = folder/"config.toml"
    if folder.resolve()!=folder or path.is_symlink() or path.resolve()!=path:
        raise ValueError("Linked configuration refused")
    had_dir,had_file = folder.exists(),path.exists()
    raw = path.read_bytes() if had_file else b""
    entry = parse(raw).get("mcp_servers",{}).get("agentrelay")
    if HEADER in raw:
        if raw.count(HEADER)!=1 or raw.count(END)!=1:
            raise ValueError("Ambiguous ownership")
        prefix,rest = raw.split(HEADER)
        meta,rest = rest.split(b"\n",1)
        body,suffix = rest.split(END)
        flags,digest = meta.split()
        if (not prefix.endswith(b"\n") or flags not in (b"00",b"10",b"11")
                or hashlib.sha256(flags+body).hexdigest().encode()!=digest
                or parse(body)["mcp_servers"]["agentrelay"]!=entry):
            raise ValueError("Registration edited. Preserved for manual review")
        if body!=section(project,executable):
            raise ValueError("Registration belongs to another installation")
        if action!="disable":
            return "enabled"
        new = prefix[:-1]+suffix
        if suffix and prefix[:-1] and not prefix[:-1].endswith(b"\n"):
            new = prefix+suffix
        if "agentrelay" in parse(new).get("mcp_servers",{}):
            raise ValueError("Conflicting entry")
    else:
        if entry is not None:
            raise ValueError("Unmanaged registration. No changes made")
        if action!="enable":
            return "disabled"
        flags = f"{int(had_dir)}{int(had_file)}".encode()
        body = section(project,executable)
        new = raw+b"\n"+HEADER+flags+b" "+hashlib.sha256(flags+body).hexdigest().encode()+b"\n"+body+END
        if parse(new)["mcp_servers"]["agentrelay"]!=parse(body)["mcp_servers"]["agentrelay"]:
            raise ValueError("Registration mismatch")
    folder.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder,delete=False,prefix=".agentrelay-") as f:
        tmp = Path(f.name)
    try:
        tmp.write_bytes(new)
        if had_file!=path.exists() or (had_file and path.read_bytes()!=raw):
            raise ValueError("Configuration changed concurrently")
        if new or flags[1:]==b"1":
            os.replace(tmp,path)
        else:
            path.unlink()
    finally:
        tmp.unlink(missing_ok=True)
        if flags==b"00" and not any(folder.iterdir()):
            folder.rmdir()
    return "enabled" if action=="enable" else "disabled"


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action",choices=["status","enable","disable"])
    p.add_argument("--project",type=Path,default=Path.cwd())
    p.add_argument("--auto",action="store_true")
    args = p.parse_args()
    print(update(None if args.auto else args.project,args.action))
