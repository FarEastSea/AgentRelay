"""Named worlds own separate SQLite files, credentials and outboxes."""
import re
from pathlib import Path


def folder(base,name):
    if name=="default":
        return base
    if not re.fullmatch("[a-z][a-z0-9_-]{0,39}",name) or re.fullmatch("aux|prn|con|nul|com[0-9]|lpt[0-9]",name):
        raise ValueError("Invalid world name")
    parent=base.resolve()/"worlds"
    target=parent/name
    for path in (parent,target):
        if path.resolve()!=path or path.is_symlink() or getattr(path,"is_junction",lambda:False)():
            raise ValueError("World links not allowed")
    return target


def transfer(base,origin,destination,alias,portable=False):
    import individuals
    from office_store import Board,Conflict
    from initiative import Studio
    if origin==destination:
        raise Conflict("Choose a different world")
    src=folder(base,origin)/"office.sqlite3"
    dest=folder(base,destination)/"office.sqlite3"
    if not src.is_file() or not dest.is_file() or src.samefile(dest):
        raise Conflict("Start both worlds first")
    source=Board(src)
    target=Board(dest)
    Studio(source)
    studio=Studio(target)
    with source.tx() as db:
        identity=individuals.settings(db)["profiles"][alias]
    with target.tx() as db:
        current=individuals.settings(db)
        if studio.read(db).get("ticket") or alias in current["profiles"]:
            raise Conflict("Existing member or busy world")
        profile={**individuals.INITIAL,**current["default"],"name":identity["name"],
                 "persona":identity["persona"],"write":False,
                 "portable":identity["portable"] if portable else ""}
        individuals.update(db,alias,profile,current["version"])
