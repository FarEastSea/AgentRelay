"""Explicit project source files, with optimistic concurrency checks."""
import hashlib
from pathlib import Path
import stat

SOURCE = {".py",".js",".jsx",".ts",".tsx",".java",".go",".rs",".css",".html",".cpp",".c",".h",".cs",".vue"}


class EditScope:
    def __init__(self,project,relative,previous=None,*,create=False):
        name = Path(relative)
        if (name.anchor or ":" in relative or name.suffix.lower() not in SOURCE
                or any(x.startswith(".") or x.rstrip(" .")!=x for x in name.parts)):
            raise ValueError("Choose one project-relative source file")
        self.project = project.resolve(strict=True)
        self.path = self.project/name
        self.count = 0
        self.created = create
        if create:
            self.check_path(self.path.parent)
            if self.path.parent.resolve()!=self.path.parent:
                raise ValueError("Untrusted parent")
            if self.path.exists() or self.path.is_symlink() or name.is_reserved():
                raise ValueError("New file already exists or is reserved")
            self.initial = None
        else:
            self.initial = self.read()
        self.expected = self.initial
        self.before = None if create else hashlib.sha256(self.initial).hexdigest()
        if previous and self.before!=previous:
            raise ValueError("External edit since last review. Stop and reconcile.")

    def check_path(self,path):
        while path!=self.project:
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info,"st_file_attributes",0)&0x400:
                raise ValueError("Linked path")
            path = path.parent
    def read(self):
        self.check_path(self.path)
        info = self.path.stat()
        if (self.path.resolve()!=self.path or not stat.S_ISREG(info.st_mode)
                or info.st_nlink!=1 or info.st_size>512000):
            raise ValueError("Unexpected file")
        return self.path.read_bytes()

    def allow(self,tool):
        raw = tool.get("rawInput")
        if (tool.get("kind")!="edit" or tool.get("name")!="edit_file"
                or not isinstance(raw,dict) or not isinstance(raw.get("Path"),str)
                or Path(raw["Path"])!=self.path or ".." in Path(raw["Path"]).parts):
            return False
        if set(raw)=={"Path","Target","Replacement"}:
            edits = [dict(Target=raw["Target"],Replacement=raw["Replacement"])]
        elif set(raw)=={"Path","Edits"}:
            edits = raw["Edits"]
        else:
            return False
        if not isinstance(edits,list) or not edits:
            return False
        current = self.read().decode("utf8").replace("\r\n","\n")
        if current!=self.expected.decode("utf8").replace("\r\n","\n"):
            return False
        spans = []
        for edit in edits:
            if (not isinstance(edit,dict) or set(edit)!={"Target","Replacement"}
                    or not all(isinstance(x,str) for x in edit.values())):
                return False
            old,new = (edit[k].replace("\r\n","\n") for k in ("Target","Replacement"))
            if not old or current.count(old)!=1 or old==new or len(new)>32000 or "\0" in new:
                return False
            start = current.index(old)
            spans.append((start,start+len(old),new))
        boundary = len(current)
        for start,end,new in sorted(spans,reverse=True):
            if end>boundary:
                return False
            current = current[:start]+new+current[end:]
            boundary = start
        self.expected = current.encode()
        self.count += len(edits)
        return True

    def verify(self):
        raw = self.read()
        if (not self.count and raw!=self.initial) or raw.replace(b"\r\n",b"\n")!=self.expected.replace(b"\r\n",b"\n"):
            raise ValueError("Unexpected file after edit")
        if self.created and (not self.count or not raw.strip() or self.initial.strip() in raw):
            raise ValueError("Creation incomplete")
        return dict(created=self.created,file=self.path.relative_to(self.project).as_posix(),before=self.before,
                    after=hashlib.sha256(raw).hexdigest(),edits=self.count)

class FileSet:
    """Reserve new names exclusively, then use the same edit validation for every file."""
    def __init__(self,project,existing,new,revisions=None,limit=8):
        if not all(isinstance(xs,list) for xs in (existing,new)) or not (existing or new):
            raise ValueError("Expected file paths")
        if type(limit)!=int or limit<0 or (limit and len(existing)+len(new)>limit):
            raise ValueError(f"File authorization exceeds configured limit ({limit})")
        self.files = {}
        for name in existing+new:
            if not isinstance(name,str):
                raise ValueError("Expected relative paths")
            scope = EditScope(project,name,(revisions or {}).get(name),create=name in new)
            if scope.path in self.files:
                raise ValueError("Duplicate path")
            self.files[scope.path] = scope
        self.reserved = []

    def prepare(self,key):
        targets = []
        for path,scope in self.files.items():
            targets.append(path.as_posix())
            if scope.created:
                scope.check_path(path.parent)
                marker = ("AGENTRELAY_NEW_"+key).encode()
                with path.open("xb") as out:
                    out.write(marker)
                scope.initial = scope.expected = marker
                self.reserved.append(scope)
        return ("Only use read_file and edit_file on these files: "+repr(targets)+
                ". Replace each AGENTRELAY_NEW_ placeholder completely via edit_file with the new source. "
                "Use unique exact Target and Replacement. No shell or write_file. Briefly report changes.")

    def cleanup(self):
        for scope in self.reserved:
            try:
                if scope.read()==scope.initial:
                    scope.path.unlink()
            except (OSError,ValueError):
                continue

    def allow(self,tool):
        raw = tool.get("rawInput")
        if not isinstance(raw,dict) or not isinstance(raw.get("Path"),str):
            return False
        scope = self.files.get(Path(raw["Path"]))
        return bool(scope and scope.allow(tool))

    def verify(self):
        return [scope.verify() for scope in self.files.values()]
