"""Offline execution unless --live is given. Only temporary copies are writable."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import zipfile
import time
from office_store import Board
from initiative import Studio
import isolated_run

ENTRY="""import ledger_tool as ledger
ledger.cmd_selftest()
# Filtering a backup by calendar month is needed before exporting a monthly CSV.
items=[dict(date='2026-01-12',kind='in',cents=1,note='a'),dict(date='2025-01-01',kind='out',cents=20,note='b')]
assert ledger.for_month(items,'2026-01')==items[:1]
assert ledger.for_month(items,'2026-02')==[]
for bad in ('2026-13','2026-00','2026-1','0000-01'):
    try: ledger.for_month(items,bad)
    except ValueError: continue
    raise AssertionError('reject invalid month '+bad)
print('Month filters and regression tests OK')
"""


def check(folder,live):
    root=folder/"project"
    root.mkdir()
    for name in ["ledger_tool.py","index.html","README.md","verify.py"]:
        shutil.copyfile(Path("artifacts/commons/check")/name,root/name)
    (root/"check.py").write_text(ENTRY,"utf8")
    (root/"reference.txt").write_text("reference\n"*125000,"utf8")
    b=Board(folder/"demo.db")
    team=["codex","antigravity"]
    t=b.pair(b.pair_code("demo"),{c:c for c in team})
    st=Studio(b)
    config=dict(root=str(root),read=["."],write=["ledger_tool.py"],entry="check.py")
    st.change("start",t,team,mode="living",repo=config,budget=4)
    if not live:
        def fake(p):
            assert p["result"]["code"]==1 and "for_month" in p["result"]["output"],p["result"]
            return json.dumps(dict(message="Test change",edits=[["ledger_tool.py","def valid_date(value):",
              "def for_month(items,m):\n    if not valid_date(m+'-01'): raise ValueError()\n    return [i for i in items if i['date'][:7]==m]\n\ndef valid_date(value):"]]))
        st.run=fake
    for _ in range(2 if live else 1):
        with b.tx() as db:
            s=st.read(db)
            s["due"]=time.time()
            st.save(db,s)
        assert st.tick()
        p=st.snapshot()["projects"][0]
        print(p["messages"][-1]["action"],p["revision"],p.get("result"),flush=True)
        if live:
            out=Path("artifacts/repo")
            out.mkdir(exist_ok=True)
            p.pop("repo")
            (out/"feedback.json").write_text(json.dumps(p,ensure_ascii=False,indent=2),"utf8")
            with zipfile.ZipFile(out/"ledger.zip","w",zipfile.ZIP_DEFLATED) as z:
                for file in root.iterdir():
                    if file.name!="reference.txt":
                        z.write(file,file.name)
    assert p["revision"] and p["result"]["code"]==0
    assert (root/"check.py").read_text("utf8")==ENTRY


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp),"--live" in sys.argv)
