"""Dispatch by explicit world inside this process. No forwarding or network calls."""
import asyncio
import threading
from pathlib import Path
import sqlite3
import json
import secrets
from contextlib import AsyncExitStack

from fastapi import HTTPException
from starlette.responses import JSONResponse
from pydantic import BaseModel,ConfigDict,Field

from office_store import Board,digest,Conflict
from worlds import folder


class Selection(BaseModel):
    model_config=ConfigDict(extra="forbid")
    name:str=Field(pattern="^[a-z][a-z0-9_-]{0,39}$")
    action:str=Field(pattern="^(create|attach|select|detach)$")
    proof:str=Field(default="",max_length=128)


class Dispatch:
    def __init__(self,app,hub):
        self.app=app
        self.hub=hub

    async def __call__(self,scope,receive,send):
        if scope["type"]=="http":
            values=[v for k,v in scope["headers"] if k==b"x-agentrelay-world"]
            if values and values!=[b"default"]:
                target=self.hub.children.get(values[0]) if len(values)==1 else None
                if not target:
                    headers={}
                    if self.hub.local:
                        origins=[v.decode("latin1") for k,v in scope["headers"] if k==b"origin"]
                        if origins and origins[0] in ("tauri://localhost","http://tauri.localhost","https://tauri.localhost"):
                            headers={"Access-Control-Allow-Origin":origins[0],"Vary":"Origin"}
                    return await JSONResponse({"detail":"未找到对应世界"},404,headers=headers)(scope,receive,send)
                return await target[0](scope,receive,send)
        return await self.app(scope,receive,send)


class Workspaces:
    """Serialize workspace admission across all local worlds in this coordinator."""
    def __init__(self,base):
        self.base=Path(base).resolve()
        self.lock=threading.RLock()
        self.studios={}

    @staticmethod
    def active_repo(studio):
        state=studio.snapshot()
        if not state["busy"] and state["status"] in ("off","ended","stopped"):
            return None
        return next((p["repo"] for p in state["projects"] if p.get("repo")),None)

    def check(self,name,repo):
        if not repo:
            return
        path=Path(repo["root"]).resolve()
        def overlaps(other):
            return path.is_relative_to(other) or other.is_relative_to(path)
        if overlaps(self.base):
            raise Conflict("Office data cannot be a project")
        for key,studio in self.studios.items():
            if key!=name:
                prior=self.active_repo(studio)
                if prior and overlaps(Path(prior["root"]).resolve()):
                    raise Conflict("Project overlaps another world")


class Hub:
    def __init__(self,board,local,spaces):
        self.spaces=spaces
        self.board=board
        self.base=board.path.parent
        self.local=local
        self.children={}
        self.guard=asyncio.Lock()
        self.stack=AsyncExitStack()
        with board.tx() as db:
            db.execute("CREATE TABLE IF NOT EXISTS attached_worlds(name TEXT PRIMARY KEY, fingerprint TEXT NOT NULL)")

    def registered(self):
        with self.board.tx() as db:
            return dict(db.execute("SELECT name,fingerprint FROM attached_worlds"))

    async def __aenter__(self):
        for name,expected in self.registered().items():
            try:
                await self.activate(name,expected)
            except (ValueError,OSError,RuntimeError,HTTPException,Conflict,sqlite3.Error):
                # Missing data or another coordinator must never create a fresh world silently.
                continue
        return self

    async def __aexit__(self,*exc):
        await self.stack.aclose()
        self.children.clear()

    async def activate(self,name,expected):
        from office import create_app
        dest=folder(self.base,name)
        for leaf in ("owner.json","office.sqlite3","office.sqlite3-shm","office.sqlite3-wal"):
            p=dest/leaf
            if p.is_symlink() or p.exists() and (not p.is_file() or p.stat().st_nlink!=1):
                raise HTTPException(409)
        token=json.loads((dest/"owner.json").read_text("utf8"))
        if not isinstance(token,str) or len(token)<20 or digest(token)!=expected:
            raise HTTPException(403)
        if not (dest/"office.sqlite3").is_file():
            raise HTTPException(409)
        child=create_app(Board(dest/"office.sqlite3"),token,local=self.local,world=name,spaces=self.spaces)
        await self.stack.enter_async_context(child.router.lifespan_context(child))
        self.children[name.encode()]=(child,token)

    def listing(self):
        return {"worlds":["default",*sorted(k.decode() for k in self.children)],
                "offline":sorted(k for k in self.registered() if k.encode() not in self.children)}

    async def manage(self,data:Selection):
        from office import write_private
        async with self.guard:
            name=data.name
            try:
                if name=="default":
                    raise ValueError()
                dest=folder(self.base,name)
            except ValueError:
                raise HTTPException(422)
            key=name.encode()
            known=self.registered()
            if data.action=="detach":
                # Detach on restart, never interrupt a live turn or release a live lock.
                with self.board.tx() as db:
                    db.execute("DELETE FROM attached_worlds WHERE name=?",(name,))
                return dict(restart=True)
            if data.action=="select":
                if key not in self.children or name not in known:
                    raise HTTPException(409)
            else:
                if key in self.children:
                    raise HTTPException(409)
                if data.action=="create":
                    if dest.exists() or name in known:
                        raise HTTPException(409)
                    dest.mkdir(parents=True)
                    token=secrets.token_urlsafe(32)
                    write_private(dest/"owner.json",token)
                    Board(dest/"office.sqlite3")
                else:
                    token=data.proof
                try:
                    await self.activate(name,digest(token))
                except (OSError,ValueError,RuntimeError,sqlite3.Error):
                    raise HTTPException(409)
                with self.board.tx() as db:
                    db.execute("INSERT OR REPLACE INTO attached_worlds VALUES(?,?)",(name,digest(token)))
            return dict(name=name,token=self.children[key][1])
