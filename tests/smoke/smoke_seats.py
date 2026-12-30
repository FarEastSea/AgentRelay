"""Optional live same-client cooperation; never send a user project."""
import json
import sys
import tempfile
import time
from pathlib import Path
from office_store import Board
from initiative import Studio,assignment,brief

BUILD="""const fs = require('node:fs')
const normalize = require('./durations.cjs')
fs.writeFileSync('dist/times.json',JSON.stringify([0,61,3661,360000].map(normalize)))
"""
TEST="""import { readFileSync } from 'node:fs'
import test from 'node:test'
import assert from 'node:assert/strict'
test('elapsed seconds to HH:MM:SS, unbounded hours',()=>{
  assert.deepEqual(JSON.parse(readFileSync('dist/times.json')),['00:00:00','00:01:01','01:01:01','100:00:00'])
})
"""


def run(root):
    src=root/"src"
    src.mkdir()
    for name,data in {"build.cjs":BUILD,"test.mjs":TEST,"durations.cjs":"module.exports = seconds => String(seconds)"}.items():
        (src/name).write_text(data,"utf8")
    b=Board(root/"demo.db")
    ids=["codex","codex-2"]
    token=b.pair(b.pair_code("local"),{"Codex":"codex"})
    def invoke(p):
        assert p["notebook"]=="本项目个人标记 "+p["next"]+"。只使用自己的成员代号。"
        if p["next"]=="codex":
            assert p["result"]["code"]!=0 and "assert" in p["result"]["output"].lower()
        print("Context",p["next"],"baseline",p["result"]["code"],flush=True)
        return assignment(p)
    st=Studio(b,run=invoke)
    st.change("start",token,ids,budget=4,mode="living",repo=dict(
        root=str(src),read=["."],write=["durations.cjs"],entry="test.mjs",mode="node-test",build="build.cjs"))
    state=st.snapshot()
    assert len(set(state["ids"].values()))==2
    with b.tx() as db:
        for key in ids:
            db.execute("INSERT INTO notebooks VALUES(?,?,?)",(state["projects"][0]["id"],state["ids"][key],
                "本项目个人标记 "+key+"。只使用自己的成员代号。"))
    out=Path("artifacts/engineering")
    out.mkdir(exist_ok=True)
    for _ in range(2):
        with b.tx() as db:
            s=st.read(db)
            s.update(due=time.time())
            st.save(db,s)
        assert st.tick()
        state=st.snapshot()
        p=state["projects"][0]
        print(p["messages"][-1]["action"],p["revision"],p["result"]["code"],flush=True)
        p.pop("repo")
        (out/"team.json").write_text(json.dumps(p,ensure_ascii=False,indent=2),"utf8")
    assert state["usage"]=={"codex":2}
    assert p["revision"] and not p["result"]["code"]
    with b.tx() as db:
        package=db.execute("SELECT body FROM builds WHERE room=? AND tag=?",(p["id"],p["result"]["artifact"])).fetchone()[0]
    (out/"dist.zip").write_bytes(package)
    (out/"durations.cjs").write_bytes((src/"durations.cjs").read_bytes())


if __name__=="__main__" and "--live" in sys.argv:
    with tempfile.TemporaryDirectory() as d:
        run(Path(d))
