"""Local CLI discovery and project-bound WorkBuddy history."""
import json
import os
from pathlib import Path
import shutil
import re
import subprocess
from uuid import UUID
from functools import lru_cache
from desktop import local_path


@lru_cache
def codex_exe():
    if os.getenv("CODEX_EXE"):
        return os.environ["CODEX_EXE"]
    exe = shutil.which("codex.exe") if os.name == "nt" else shutil.which("codex")
    if not exe:
        return "codex"
    shim = Path(exe)
    if shim.parent.name != ".nodejs":
        return exe
    # Own the native PID: killing the NVM launcher leaves Node and app-server behind.
    try:
        active = Path(node_exe()).parent
    except (OSError,ValueError,subprocess.SubprocessError):
        active = None
    native = list((shim.parent.parent/"installs").glob(
        "*/node_modules/@openai/codex/node_modules/@openai/codex-win32-*/vendor/*/bin/codex.exe"))
    matches = [path for path in native if active and path.is_relative_to(active)]
    if len(matches)==1:
        return str(matches[0])
    if not active and len(native)==1:
        return str(native[0])
    raise ValueError("Set CODEX_EXE to the intended native Codex executable")


def newest(paths):
    def version(path):
        return tuple(map(int,re.findall(r"\d+",str(path))))
    return max(paths,key=version)


def standalone_cli():
    explicit = os.getenv("WORKBUDDY_EXE")
    if explicit or os.getenv("WORKBUDDY_INSTALL"):
        return explicit
    return shutil.which("codebuddy.exe" if os.name == "nt" else "codebuddy")


def workbuddy_home(profile="default"):
    if profile=="desktop":
        return Path(os.getenv("WORKBUDDY_DESKTOP_HOME") or Path.home()/".workbuddy").resolve()
    if os.getenv("WORKBUDDY_HOME"):
        return Path(os.environ["WORKBUDDY_HOME"]).resolve()
    if standalone_cli():
        return Path(os.getenv("CODEBUDDY_CONFIG_DIR") or Path.home()/".codebuddy")
    return Path.home()/".workbuddy"


def workbuddy_env(profile='default'):
    env = os.environ.copy()
    home = str(workbuddy_home(profile))
    if profile=="desktop":
        if not standalone_cli():
            raise ValueError("Desktop bridge requires the standalone CodeBuddy CLI")
        env["CODEBUDDY_CONFIG_DIR"] = home
        return env
    if standalone_cli():
        if env.get("WORKBUDDY_HOME"):
            env["CODEBUDDY_CONFIG_DIR"] = home
    else:
        env.update(CODEBUDDY_CONFIG_DIR=home, WORKBUDDY_CONFIG_DIR=home, CODEBUDDY_HOST="workbuddy-desktop")
    return env


@lru_cache
def node_exe():
    node = os.getenv("WORKBUDDY_NODE") or shutil.which("node") or "node"
    if Path(node).parent.name == ".nodejs":
        # A terminated NVM shim can leave the actual stdio server running.
        path = subprocess.check_output([node,"-p","process.execPath"],timeout=10,encoding="utf8").strip()
        if not Path(path).is_absolute() or not Path(path).is_file():
            raise ValueError("Set WORKBUDDY_NODE to the native node executable")
        return path
    return node


def workbuddy_cmd():
    standalone = standalone_cli()
    if standalone:
        exe = Path(standalone)
        if exe.parent.name == ".nodejs" and not os.getenv("WORKBUDDY_EXE"):
            node = node_exe()
            script = Path(node).parent/"node_modules/@tencent-ai/codebuddy-code/bin/codebuddy"
            if script.is_file():
                return [node,str(script)]
        if exe.suffix in (".js",".mjs",".cjs") or (exe.name=="codebuddy" and exe.parent.name=="bin" and os.name=="nt"):
            return [node_exe(),str(exe)]
        return [str(exe)]
    base = Path(os.getenv("WORKBUDDY_HOME") or Path.home()/".workbuddy")
    nodes = sorted((base/"binaries/node/versions").glob("*/node.exe"))
    roots = [Path(os.environ["WORKBUDDY_INSTALL"])] if os.getenv("WORKBUDDY_INSTALL") else [
        Path.home()/"AppData/Local/Programs/WorkBuddy", Path("D:/LenovoSoftstore/Install/WorkBuddy")]
    scripts = [f for root in roots for f in root.glob(
        "versions/*/resources/app.asar.unpacked/cli/dist/codebuddy-lite-wb.mjs")]
    if nodes and scripts and len({f.parents[6] for f in scripts}) == 1:
        return [str(newest(nodes)), str(newest(scripts))]
    raise ValueError("Set WORKBUDDY_EXE to a compatible WorkBuddy CLI")


def workbuddy_records(project=None, root=None):
    base = root or workbuddy_home()/"projects"
    for file in base.rglob("*.jsonl"):
        try:
            sid = str(UUID(file.stem))
            with file.open("rb") as stream:
                for line in stream:
                    row = json.loads(line)
                    if not isinstance(row,dict):
                        break
                    if not row.get("sessionId"):
                        continue
                    if row["sessionId"] != sid:
                        break
                    cwd = local_path(row.get("cwd"))
                    if cwd:
                        if not project or cwd == Path(project).resolve():
                            yield sid, str(cwd), file
                        break
        except (ValueError, OSError):
            continue


def workbuddy_sessions(project=None, root=None):
    for sid,cwd,_ in workbuddy_records(project,root):
        yield sid,cwd


def verify_workbuddy(cfg,*,recover=False):
    sid = cfg["workbuddy_id"]
    profile = cfg.get("workbuddy_profile","default")
    root = workbuddy_home(profile)/"projects"
    files = [file for i,_,file in workbuddy_records(cfg["project"],root) if i==sid]
    if len(files)!=1:
        raise ValueError("WorkBuddy session absent, ambiguous or outside project")
    if profile=="desktop":
        import workbuddy_desktop
        workbuddy_env(profile)
        if files[0].is_symlink() or not files[0].resolve().is_relative_to(root.resolve()):
            raise ValueError("Unexpected desktop history path")
        if recover:
            return files[0]
        workbuddy_desktop.check(files[0],cfg)
    info = files[0].stat()
    revision = [info.st_size,info.st_mtime_ns]
    if cfg.setdefault("workbuddy_revision",revision)!=revision:
        raise ValueError("WorkBuddy history changed externally")
    return files[0]


def workbuddy_result(result, expected=None):
    """A successful process exit alone doesn't confirm a successful model turn."""
    output = result.stdout or ""
    if "Authentication required" in (result.stderr or ""):
        raise ValueError("Tencent CLI authentication required in this process")
    if result.returncode or not output.strip():
        raise ValueError(f"Tencent CLI returned no confirmed result (exit {result.returncode})")
    data = json.loads(output)
    if isinstance(data,list):
        if not data or any(not isinstance(event,dict) for event in data):
            raise ValueError("Malformed Tencent CLI event list")
        final = data[-1]
        if final.get("type") != "result" or any(e.get("type")=="result" for e in data[:-1]):
            raise ValueError("Missing or ambiguous Tencent CLI final result")
        sid = final.get("session_id") or final.get("sessionId")
        if any((e.get("sessionId") or e.get("session_id") or sid) != sid for e in data):
            raise ValueError("Mixed Tencent CLI session IDs")
        data = final
    if not isinstance(data,dict):
        raise ValueError("Unexpected Tencent CLI response")
    if data.get("is_error") or data.get("subtype","success") != "success":
        if "401" in output or "Authentication required" in output:
            raise ValueError("Tencent CLI authentication failed. Check interactive and non-interactive access")
        raise ValueError("Tencent CLI turn failed. Check the original session")
    sid = data.get("session_id") or data.get("sessionId")
    answer = data.get("result")
    if not sid or (expected and sid!=expected) or not isinstance(answer,str) or not answer.strip():
        raise ValueError("Unconfirmed Tencent CLI reply or session ID")
    return sid,answer.strip()


def workbuddy_request(project,prompt,sid=None,timeout=1800,*,profile='default',inherit_auth=False):
    cmd = [*workbuddy_cmd(),"--print","--output-format","json"]
    if not inherit_auth:
        cmd.extend(["--permission-mode","plan","--tools","","--strict-mcp-config"])
    if sid:
        cmd.extend(["--resume",sid])
    result = subprocess.run(cmd, cwd=project,env=workbuddy_env(profile),input=prompt,
                            capture_output=True,encoding="utf8",timeout=timeout,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    return workbuddy_result(result,sid)


def workbuddy_turn(cfg, prompt):
    file = verify_workbuddy(cfg)
    profile = cfg.get("workbuddy_profile","default")
    if profile=="desktop":
        import workbuddy_desktop
        before = workbuddy_desktop.check(file,cfg)
    _,answer = workbuddy_request(cfg["project"],prompt,cfg["workbuddy_id"],profile=profile)
    if profile=="desktop":
        workbuddy_desktop.verify_delivery(file,cfg,before,prompt,answer)
    info = file.stat()
    cfg["workbuddy_revision"] = [info.st_size,info.st_mtime_ns]
    return answer
