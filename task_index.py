"""Project-scoped task discovery shared by the reviewer and MCP."""
import json
from pathlib import Path
from uuid import UUID


def records(folder, project=None):
    selected = project.resolve(strict=True) if project else None
    paths = []
    for path in folder.glob("*.json"):
        try:
            if path.is_symlink() or str(UUID(path.stem)) != path.stem:
                continue
            paths.append((path.stat().st_mtime_ns,path))
        except (ValueError,OSError):
            continue
    for _,path in sorted(paths,reverse=True):
        try:
            item = json.loads(path.read_text("utf8"))
            if (item["task_id"]!=path.stem or not isinstance(item["history"],list)
                    or not isinstance(item["project"],str) or not isinstance(item["status"],str)):
                continue
            if selected is None or Path(item["project"])==selected:
                yield item
        except (ValueError,KeyError,TypeError,OSError):
            continue


def summaries(folder,project,status="",offset=0):
    if offset<0:
        raise ValueError("Expected a nonnegative offset")
    result = []
    for item in records(folder,project):
        if status and item["status"]!=status:
            continue
        if offset:
            offset-=1
            continue
        if len(result)==20:
            return dict(tasks=result,more=True)
        result.append(dict(task_id=item["task_id"],kind=item.get("kind","invite"),developer=item.get("developer"),verdict=item.get("verdict"),session=item.get("session"),
                           status=item["status"],rounds=len(item["history"]),
                           files=list(item.get("revisions") or {}) or
                           ([item["edit_file"]] if item.get("edit_file") else [])))
    return dict(tasks=result,more=False)
