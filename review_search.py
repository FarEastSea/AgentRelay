def _iter_fields(task):
    if not isinstance(task, dict):
        return
    for key in ("project", "session", "task_id", "request"):
        val = task.get(key)
        if val is not None:
            yield val
    for key in ("edit_files", "create_files"):
        raw = task.get(key)
        if isinstance(raw, (list, tuple)):
            for item in raw:
                if isinstance(item, str) and item.strip():
                    yield item
    edit_file = task.get("edit_file")
    if isinstance(edit_file, str) and edit_file.strip():
        yield edit_file
    history = task.get("history")
    if not isinstance(history, list):
        return
    for entry in history:
        if not isinstance(entry, dict):
            continue
        req = entry.get("request")
        if req is not None:
            yield req
        raw_changes = entry.get("changes")
        for group in (raw_changes if isinstance(raw_changes, list) else (), (entry.get("change"),)):
            for change in group:
                if isinstance(change, dict):
                    fname = change.get("file")
                    if isinstance(fname, str) and fname.strip():
                        yield fname


def _norm(value):
    return str(value).casefold().replace("\\", "/")


def matches(task, query):
    needle = "" if query is None else _norm(str(query).strip())
    if not needle:
        return True
    return any(needle in _norm(value) for value in _iter_fields(task))
