"""Single-world SQLite snapshots. Restore creates a new, stopped world only."""
import json
import os
from pathlib import Path
import secrets
import sqlite3
import tempfile
import time
from contextlib import closing

from office_store import digest


def tables(db):
    return {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def validate(db):
    db.execute("PRAGMA trusted_schema=OFF")
    if not {"members","devices","work","events","requests"}<=tables(db):
        raise ValueError("Not an Office database")
    if db.execute("PRAGMA integrity_check").fetchone()!=("ok",):
        raise ValueError("Snapshot failed integrity check")


def copy_database(source,dest):
    if source.is_symlink() or not source.is_file() or dest.exists():
        raise ValueError("Expected a local database and a new destination")
    with closing(sqlite3.connect(source.resolve().as_uri()+"?mode=ro",uri=True)) as original:
        with closing(sqlite3.connect(dest)) as db:
            original.backup(db,pages=256)
            db.execute("PRAGMA journal_mode=DELETE")
            validate(db)


def backup(folder,archive):
    if archive.exists() or archive.is_symlink() or archive.suffix.lower()!=".relay":
        raise ValueError("Specify a new .relay file")
    with tempfile.TemporaryDirectory(dir=archive.parent) as tmp:
        target=Path(tmp)/"snapshot"
        copy_database(folder/"office.sqlite3",target)
        with closing(sqlite3.connect(target)) as db,db:
            validate(db)
            device=None
            profile=folder/"desktop-node.json"
            if profile.is_file() and not profile.is_symlink():
                old=json.loads(profile.read_text("utf8"))
                row=db.execute("SELECT id FROM devices WHERE token=? AND active=1",(digest(old),)).fetchone()
                device=row[0] if row else None
            db.execute("CREATE TABLE relay_snapshot_v1(created REAL, desktop TEXT)")
            db.execute("INSERT INTO relay_snapshot_v1 VALUES(?,?)",(time.time(),device))
            db.execute("UPDATE devices SET active=-1,token=NULL,expires=NULL")
            db.execute("UPDATE work SET state='inspect',version=version+1,lease=NULL,until=NULL WHERE state IN ('running','open')")
            if "uploads" in tables(db):
                db.execute("DELETE FROM uploads")
            if "rejoin" in tables(db):
                db.execute("DELETE FROM rejoin")
            if "attached_worlds" in tables(db):
                db.execute("DELETE FROM attached_worlds")
            if "studio" in tables(db):
                row=db.execute("SELECT data FROM studio WHERE id=1").fetchone()
                if row:
                    state=json.loads(row[0])
                    if state.get("operation"):
                        raise ValueError("Wait for project write or verification to finish")
                    state.update(ticket=None,left=0,status="stopped",reason="从快照恢复，请先核对项目并重新授权")
                    if state.get("mode")=="living" and state.get("projects"):
                        p=state["projects"][0]
                        db.execute("INSERT OR IGNORE INTO creations VALUES(?,?,?)",
                                   (p["id"],time.time(),json.dumps(p,ensure_ascii=False)))
                    db.execute("UPDATE studio SET data=? WHERE id=1",(json.dumps(state,ensure_ascii=False),))
            db.commit()
            db.execute("VACUUM")
            validate(db)
        if os.name=="nt":
            target.rename(archive)
        else:
            target.chmod(0o600)
            os.link(target,archive)


def restore(folder,archive):
    from office import write_private
    if folder.exists() or folder.is_symlink() or archive.suffix.lower()!=".relay":
        raise ValueError("Restore only to a new directory from a trusted .relay archive")
    folder.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        stage=Path(tmp)/"restore"
        stage.mkdir(mode=0o700)
        target=stage/"office.sqlite3"
        copy_database(archive,target)
        with closing(sqlite3.connect(target)) as db,db:
            validate(db)
            if "relay_snapshot_v1" not in tables(db):
                raise ValueError("Unrecognized snapshot format")
            [(device,)]=db.execute("SELECT desktop FROM relay_snapshot_v1").fetchall()
            db.execute("DROP TABLE relay_snapshot_v1")
            if db.execute("SELECT 1 FROM devices WHERE active<>-1 OR token IS NOT NULL").fetchone():
                raise ValueError("Snapshot has live devices")
            if device:
                token=secrets.token_urlsafe(32)
                if db.execute("UPDATE devices SET active=1,token=? WHERE id=?",(digest(token),device)).rowcount!=1:
                    raise ValueError("Missing local identity")
                write_private(stage/"desktop-node.json",token)
        write_private(stage/"owner.json",secrets.token_urlsafe(32))
        stage.rename(folder)
    return folder/"owner.json"
