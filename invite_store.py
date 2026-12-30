"""Project-bound MCP tasks with optional file-scoped ACP edits."""
import json
import os
from pathlib import Path
from uuid import UUID, uuid4
import relay
from relay_mcp import Worker


def root():
    from settings import home
    return home()/"invites"


def save(path,data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),"utf8")
    os.replace(tmp,path)


def run(project,task,decision,task_id="",edit_file="",edit_files=None,create_files=None):
    project = project.resolve(strict=True)
    if decision not in ("DEVELOP","FIX","DONE","STATUS") or (decision=="DEVELOP") != (not task_id):
        raise ValueError("DEVELOP starts a new task. Other actions require task_id")
    key = str(UUID(task_id)) if task_id else str(uuid4())
    folder = root()
    path = folder/(key+".json")
    if task_id and not path.is_file():
        raise ValueError("Unknown task")
    with relay.claim(folder,dict(invite_id=key),agents=["invite"]):
        data = json.loads(path.read_text("utf8")) if task_id else dict(
            task_id=key,project=str(project),session=None,status="new",history=[])
        if data.get("kind")=="team":
            raise ValueError("Use team_task for this task")
        if Path(data["project"])!=project:
            raise ValueError("Wrong project")
        if decision=="STATUS":
            return data
        if data["status"] not in ("new","review") or not task.strip():
            raise ValueError("Blocked, accepted or empty request")
        if task_id and (edit_files or create_files or (edit_file and edit_file!=data.get("edit_file"))):
            raise ValueError("Cannot change edit scope")
        if edit_file and edit_files:
            raise ValueError("Choose edit_file or edit_files")
        revisions = data.get("revisions",{})
        if not revisions and data.get("edit_file"):
            revisions = {data["edit_file"]:data["revision"]}
        existing = list(revisions) if task_id else ([edit_file] if edit_file else edit_files or [])
        scope = None
        if existing or create_files:
            from edit_scope import FileSet
            from settings import limit
            scope = FileSet(project,existing,create_files or [],revisions,
                            limit=0 if decision=="DONE" else limit())
            if not task_id:
                data.update(edit_files=existing,create_files=create_files or [])
                if edit_file:
                    data["edit_file"] = edit_file
        if decision=="DONE":
            if scope and not any(c.get("edits") for h in data["history"]
                                 for c in (h.get("changes") or [h.get("change") or {}])):
                raise ValueError("No verified direct edit to accept")
            data.update(status="accepted",audit=task)
            save(path,data)
            return dict(task_id=key,status="accepted")
        if data.get("agent") in ("codex","workbuddy"):
            raise ValueError("For a new consultation use consult_agent")
        if len(task)>15000:
            raise ValueError("Task limit")
        def remember(sid):
            data["session"] = sid
            save(path,data)
        worker = Worker(project,on_session=remember)
        worker.edit = scope
        worker.sid = data["session"]
        worker.round = len(data["history"])
        data.update(status="pending",request=task)
        save(path,data)
        try:
            instruction = (scope.prepare(key) if scope else
                           "Return source for review. Do not run tools or modify files.")
            result = worker.delegate(task+"\n"+instruction,decision)
            if scope:
                changes = result["changes"] = scope.verify()
                data["revisions"] = {c["file"]:c["after"] for c in changes}
                if len(changes)==1:
                    result["change"] = changes[0]
                    data["revision"] = changes[0]["after"]
            if not data.get("session") or result["session"]!=data["session"]:
                raise ValueError("Unconfirmed Antigravity session")
        except Exception as e:
            if scope:
                scope.cleanup()
            data.update(status="uncertain",failure=type(e).__name__)
            save(path,data)
            raise ValueError(f"Inspect {key} before retrying ({type(e).__name__})") from e
        data["history"].append(dict(request=data.pop("request"),reply=result["report"],change=result.get("change"),changes=result.get("changes")))
        data.update(status="review")
        save(path,data)
        return dict(task_id=key,status="review",**result)
