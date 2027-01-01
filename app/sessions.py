"""Read local session metadata without reading messages or changing client data."""
from contextlib import closing
from pathlib import Path
from uuid import UUID
import os
import re
import sqlite3
import clients
from desktop import local_path
import subprocess


def agy_exe():
    return os.getenv("AGY_EXE") or str(Path.home()/".gemini/bin/agy.exe")


def codex_sessions(project=None, home=None):
    for sid,cwd,_ in codex_records(project,home):
        yield sid,cwd


def codex_records(project=None, home=None):
    root = home or Path(os.getenv("CODEX_HOME") or Path.home()/".codex")
    db = root/"state_5.sqlite"
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro", uri=True)) as conn:
        columns = {item[1] for item in conn.execute("PRAGMA table_info(threads)")}
        exclude = "AND coalesce(source,'') NOT LIKE '%subagent%' " if "source" in columns else ""
        rows = conn.execute("SELECT id,cwd,rollout_path FROM threads "
                            "WHERE archived=0 "+exclude+"ORDER BY updated_at DESC")
        for sid, cwd, path in rows:
            if not cwd or not path or not Path(path).is_absolute():
                continue
            if project and local_path(cwd) != project.resolve():
                continue
            if Path(path).is_file() or (path.endswith(".jsonl") and Path(path + ".zst").is_file()):
                yield sid, cwd, Path(path)


def desktop_sessions(root=None):
    root = root or Path.home()/".gemini"
    for client in ("antigravity", "antigravity-ide"):
        for file in (root/client/"conversations").glob("*"):
            if file.suffix not in (".db", ".pb"):
                continue
            try:
                sid = str(UUID(file.stem))
            except ValueError:
                continue
            yield sid, client + file.suffix


def agy_sessions():
    result = subprocess.run([agy_exe(), "conversations", "list", "--limit", "0",
                             "--sort", "age"], check=True, capture_output=True,
                            encoding="utf-8", timeout=30, stdin=subprocess.DEVNULL)
    return parse_ids(result.stdout + "\n" + result.stderr)


def parse_ids(output):
    ids = set()
    for line in output.splitlines():
        match = re.match(r"^\s*(?:\d+[.)]\s+)?([0-9a-fA-F-]{36})(?=\s|$)", line)
        if match:
            try:
                ids.add(str(UUID(match[1])))
            except ValueError:
                pass
    return ids


def order(cfg):
    agents = cfg.get("agents", ["agy","codex"])
    first = cfg.get("first", agents[0])
    if len(agents) not in (2,3) or len(set(agents)) != len(agents) or first not in agents or not set(agents) <= {"agy","codex","workbuddy"}:
        raise ValueError("Invalid agent order")
    return [first] + [a for a in agents if a != first]


def check(cfg):
    agents = order(cfg)
    if "workbuddy" in agents:
        clients.verify_workbuddy(cfg)
        help_text = subprocess.run([*clients.workbuddy_cmd(), "--help"], capture_output=True,
                                   encoding="utf8", errors="replace", timeout=40, check=True).stdout
        if not all(flag in help_text for flag in ("--resume","--print","--output-format")):
            raise ValueError("WorkBuddy CLI incompatible")
    if "codex" in agents:
        if not any(sid == cfg["codex_id"] for sid, _ in codex_sessions(Path(cfg["project"]))):
            raise ValueError("Codex session unavailable in this project")
    if "agy" in agents:
        if cfg.get("transport")=="desktop":
            refresh_desktop(cfg["agy_id"],cfg["project"])
        if cfg.get("transport") in ("desktop", "acp"):
            acp_call(cfg)
        elif cfg["agy_id"] not in agy_sessions():
            raise ValueError("AGY CLI session unconfirmed. Desktop files alone are insufficient.")
    if "codex" in agents:
        if cfg.get("codex_mode") in ("app-server","shared"):
            import codex_rpc
            with codex_rpc.server(cfg["project"],shared=cfg["codex_mode"]=="shared") as (request,_):
                codex_rpc.check_thread(request,cfg)
            return
        subprocess.run([clients.codex_exe(), "exec", "resume", "--help"],
                       check=True, capture_output=True, timeout=30)


def show(project,profile="default"):
    for sid, cwd in clients.workbuddy_sessions(project,clients.workbuddy_home(profile)/"projects"):
        print("workbuddy", sid, cwd)
    for sid, cwd in codex_sessions(project):
        print("codex", sid, cwd)
    for sid, source in desktop_sessions():
        print("desktop candidate", sid, source)
    ids = agy_sessions()
    for sid in sorted(ids):
        print("agy CLI", sid)
    if not ids:
        print("No full AGY CLI IDs recognized.")


def acp_command(desktop=False):
    command = [agy_exe(), "acp", "--disable-telemetry"]
    if desktop:
        command.extend(["--app-data-dir", "antigravity"])
    return command


def refresh_desktop(sid, project):
    """Load an unloaded conversation only after the desktop has exited."""
    import acp_client
    import desktop
    desktop.require_closed()
    if desktop.workspace(sid) != Path(project).resolve():
        raise ValueError("Desktop project mismatch")
    db = desktop.root()/"conversation_summaries.db"
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as conn:
        row = conn.execute("SELECT status,not_fully_idle,killed FROM conversation_summaries "
                           "WHERE conversation_id=?", (sid,)).fetchone()
    if row == ("",0,0):
        with acp_client.connect(acp_command(True),project) as (rpc,caps):
            if "load" not in caps or not any(s["sessionId"]==sid for s in acp_client.listing(rpc)):
                raise ValueError("Desktop conversation not available")
            desktop.require_closed()
            result = rpc("session/load",sessionId=sid,cwd=str(project),mcpServers=[])
            if result.get("sessionId",sid)!=sid:
                raise ValueError("Unexpected desktop conversation")
    desktop.require_idle(sid,project)


def acp_call(cfg, prompt=None, *, probe=False):
    import acp_client
    if cfg.get("transport") == "desktop":
        from desktop import require_idle
        require_idle(cfg["agy_id"], cfg["project"])
    with acp_client.connect(acp_command(cfg.get("transport") == "desktop"), cfg["project"]) as (rpc, caps):
        if "resume" not in caps:
            raise ValueError("ACP resume unavailable")
        return acp_client.resume(rpc, cfg["agy_id"], cfg["project"], prompt, probe=probe, desktop_profile=cfg.get("transport") == "desktop")


def diagnose(project, desktop_profile=False):
    import acp_client
    if desktop_profile:
        from desktop import require_closed
        require_closed()
    desktop = {sid for sid, _ in desktop_sessions()}
    print("AGY desktop IDs:", len(desktop))
    records = list(codex_sessions())
    print("Codex available records (all):", len(records))
    print("Codex project records:", sum(local_path(cwd) == project.resolve() for _, cwd in records))
    try:
        print("WorkBuddy CLI:", clients.workbuddy_cmd()[-1])
    except ValueError:
        print("WorkBuddy CLI unavailable")
    print("WorkBuddy local candidates:", len(workbuddy_candidates()))
    with acp_client.connect(acp_command(desktop_profile), project) as (rpc, caps):
        print("AGY ACP capabilities:", sorted(caps))
        report_matches(acp_client.listing(rpc), desktop, project)


def report_matches(items, desktop, project):
    ids, local, unknown = set(), set(), set()
    for item in items:
        sid = item["sessionId"]
        ids.add(sid)
        cwd = item.get("cwd")
        from desktop import local_path
        actual = local_path(cwd)
        if actual is None:
            unknown.add(sid)
        elif actual == project.resolve():
            local.add(sid)
    print("ACP IDs (all returned):", len(ids))
    print("ACP IDs in project:", len(local))
    print("Shared desktop/ACP IDs (all returned):", len(ids & desktop))
    print("Shared IDs without absolute cwd:", len(unknown & desktop))
    print("Shared desktop/ACP IDs in project:", len(local & desktop))
    for sid in sorted(local & desktop):
        print(sid)


def workbuddy_candidates():
    ids = set()
    for file in (clients.workbuddy_home()/"projects").rglob("*.jsonl"):
        try:
            ids.add(str(UUID(file.stem)))
        except ValueError:
            continue
    return ids


def test_desktop(project):
    import acp_client
    import secrets
    before = {sid for sid, _ in desktop_sessions()}
    if not before:
        raise ValueError("No desktop baseline available")
    marker = "Relay-" + secrets.token_hex(8)
    print("Create ONE new Antigravity desktop chat in", project)
    print("Send this line there and wait for the reply:")
    print(f"Reply only OK. Do not use tools. Test marker: {marker}")
    input("Press Enter after the reply, or Ctrl+C to cancel. ")
    after = {sid for sid, _ in desktop_sessions()}
    diff = after - before
    if len(diff) != 1 or not before <= after:
        raise ValueError(f"Found {len(diff)} new IDs or baseline changed. No session opened.")
    sid = diff.pop()
    print("New desktop ID:", sid)
    probe_history(project, sid, marker)


def probe_history(project, sid, marker, desktop=False):
    import acp_client
    command = acp_command(desktop)
    if desktop and (sid, "antigravity.db") not in desktop_sessions():
        raise ValueError("Desktop database not found")
    try:
        with acp_client.connect(command, project) as (rpc, caps):
            if "load" not in caps:
                raise ValueError("ACP history load unsupported")
            found = rpc("session/load", sessionId=sid, cwd=str(project), mcpServers=[],
                        history_marker=marker)
            print("Desktop marker replayed:", found)
    except ValueError as exc:
        print("History check inconclusive:", exc)
    with acp_client.connect(command, project) as (rpc, caps):
        acp_client.resume(rpc, sid, project, probe=True)
    print("Direct resume accepted. No prompt sent by relay.")


def verify_turn(project, sid, marker):
    """Send one fixed recall question only to a marker-confirmed test chat."""
    import acp_client
    import secrets
    if not re.fullmatch(r"Relay-[0-9a-f]{16}", marker):
        raise ValueError("Invalid test marker")
    if (sid, "antigravity.db") not in desktop_sessions():
        raise ValueError("Desktop database not found")
    command = acp_command(True)

    def replay(expected):
        with acp_client.connect(command, project) as (rpc, caps):
            return rpc("session/load", sessionId=sid, cwd=str(project),
                       mcpServers=[], history_marker=expected)

    from desktop import require_idle
    require_idle(sid, project)
    if not replay(marker):
        raise ValueError("Original marker missing. No prompt sent.")
    nonce = "Check-" + secrets.token_hex(8)
    prompt = ("Do not use tools. Reply only with the original Relay test marker "
              "from the first user message. Verification request " + nonce)
    with acp_client.connect(command, project) as (rpc, caps):
        acp_client.resume(rpc, sid, project, probe=True)
        require_idle(sid, project)
        print("Sending one test prompt. Do not retry automatically.", flush=True)
        answer = rpc("session/prompt", sessionId=sid, prompt=[dict(type="text", text=prompt)])
    print("Original marker recalled:", answer.strip() == marker)
    print("New user turn persisted:", replay(nonce))
    with acp_client.connect(command, project) as (rpc, caps):
        report_matches(acp_client.listing(rpc), {sid}, project)
