"""Measure a real large logical upload without model calls, credentials or external services."""
import base64
import time
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from office_store import Board
import shared_project as sp
import source_cache
import project_node


def run():
    start=time.monotonic()
    with tempfile.TemporaryDirectory() as tmp,patch.object(sp,"LIMIT",384*1024**2):
        folder=Path(tmp)
        board=Board(folder/"office.sqlite3")
        token=board.pair(board.pair_code("worker"),{"Writer":"codex","Audit":"antigravity"})
        members={m["name"]:m["id"] for m in board.snapshot()["members"]}
        manifest={}
        with board.tx() as db:
            for i in range(150):
                # Each 64K block has a distinct prefix. No identical fixture shortcuts.
                raw=b"".join((f"{i:03d}-{n:02d},".encode()+b"x"*(sp.BLOCK-8)+b"\n") for n in range(32))
                assert len(raw)==2**21
                h=sp.stage(db,"owner:big",base64.b64encode(raw))
                manifest[f"inputs/file{i}.csv"]=[h]
            manifest["main.py"]=[sp.stage(db,"owner:big",base64.b64encode(b"n = 1\n"))]
        print("Staging",round(time.monotonic()-start,2),flush=True)
        wid=board.submit("big","test",[members["Writer"],members["Audit"]],
                         project=dict(chunks=manifest,entry="",write=["main.py"]))
        print("Published",round(time.monotonic()-start,2),flush=True)
        job=board.claim(token,projects=True,stream=True)
        p=job["project"]
        meta=len(sp.encode(job))
        assert meta<512*1024
        seen=[]
        def fetch(ids):
            seen.extend(ids)
            return sp.fetch_blocks(board,token,wid,p["head"],ids,job["lease"])
        with source_cache.cache(folder/"node",token,fetch) as cache:
            source_cache.mount(p,cache)
            assert project_node.view(p,None)["main.py"]["text"]=="n = 1\n"
            assert len(seen)==1
            name="inputs/file149.csv"
            assert project_node.view(p,[[name,31*sp.BLOCK]])[name]["text"].startswith("149-31,")
            assert len(seen)==2
        board.finish(token,wid,job["lease"],"done",project=dict(base=p["head"],decision="submit",test=None,
                     edits=[dict(path="main.py",old="1",new="2")]))
        audit=board.claim(token,projects=True,stream=True)
        assert audit["project"]["files"][name]==p["files"].manifest[name]
        assert audit["project"]["before"].keys()=={"main.py"}
        print(json.dumps(dict(input_bytes=300*1024**2+6,claim_bytes=meta,requested_blocks=len(seen),
                              requested_bytes=sp.BLOCK+6,files=len(manifest))))


if __name__=="__main__":
    run()
