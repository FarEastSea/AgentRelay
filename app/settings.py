"""Per-user preferences and explicit Codex trust boundary."""
from pathlib import Path
import os
import sys
import tempfile
import json
import integration


def home():
    if getattr(sys,"frozen",False):
        return Path(sys.executable).parent/"user-data"
    return Path(os.getenv("AGENTRELAY_HOME") or Path.home()/".agentrelay")


def limit():
    file = home()/"file-limit.json"
    if not file.exists():
        return 8
    value = json.loads(file.read_text("utf8"))
    if type(value)!=int or value<0:
        raise ValueError("Invalid AgentRelay file limit")
    return value


def set_limit(value):
    if type(value)!=int or value<0:
        raise ValueError("Expected nonnegative integer")
    folder = home()
    file = folder/"file-limit.json"
    if value==8:
        file.unlink(missing_ok=True)
        return
    folder.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder,delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_text(str(value),"utf8")
        os.replace(tmp,file)
    finally:
        tmp.unlink(missing_ok=True)


def trusted():
    path = integration.codex_home()/"config.toml"
    if not path.exists():
        return []
    try:
        entries = integration.parse(path.read_bytes()).get("projects",{})
    except (OSError,ValueError):
        return []
    if not isinstance(entries,dict):
        return []
    result = []
    for name,entry in entries.items():
        p = Path(name)
        if (isinstance(entry,dict) and entry.get("trust_level")=="trusted"
                and p.is_absolute() and not name.startswith(("//","\\\\")) and p.is_dir()
                and p.resolve()==p and p.parent!=p):
            result.append(p)
    return result


def require_trusted(project):
    if project not in trusted() or integration.update(None,"status")!="enabled":
        raise ValueError("Only an enabled, explicitly trusted local workspace may use automatic access")

def approved():
    file = home()/"workspaces.json"
    if not file.exists():
        return []
    values = json.loads(file.read_text("utf8"))
    if not isinstance(values,list) or not all(isinstance(v,str) for v in values):
        raise ValueError("Invalid workspace list")
    return [Path(v) for v in values]


def approve(name,enabled):
    name = str(name)
    path = Path(name)
    if not path.is_absolute() or path.parent==path or name.startswith(("//","\\")):
        raise ValueError("Select a local project folder")
    paths = set(approved())
    if enabled:
        if not path.is_dir() or path.resolve()!=path:
            raise ValueError("Invalid or linked project")
        paths.add(path)
    else:
        paths.discard(path)
    file = home()/"workspaces.json"
    if not paths:
        file.unlink(missing_ok=True)
        return
    home().mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile(dir=home(),delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_text(json.dumps(sorted(map(str,paths))),"utf8")
        os.replace(tmp,file)
    finally:
        tmp.unlink(missing_ok=True)
