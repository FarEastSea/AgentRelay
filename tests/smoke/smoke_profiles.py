"""Two official CLI turns per client, only disposable data. Owner assigns scope, no host tools."""
import json
import sys
import tempfile
import time
from pathlib import Path
from initiative import Studio,assignment,brief
from office_store import Board
import individuals

def run(folder,client):
    board=Board(folder/"demo.db")
    token=board.pair(board.pair_code("test"),{client:client})
    aliases=[client,client+"-2"]
    records=[]
    def invoke(project):
        actor=project["next"]
        idx=aliases.index(actor)
        assert project["identity"]["name"]==["澄","溪"][idx]
        assert project["identity"]["portable"]=="偏好编号 "+str(idx)
        assert "偏好编号 "+str(1-idx) not in brief(project)
        return assignment(project)
    s=Studio(board,run=invoke)
    with board.tx() as db:
        for i,key in enumerate(aliases):
            cfg=dict(individuals.INITIAL,name=["澄","溪"][i],style="review" if i else "active",
                persona=["喜欢动手做小型离线工具，重视实用性。请认真记录自己的经验。","谨慎，偏好检查边界条件，写下复核经验。"][i],
                portable="偏好编号 "+str(i),growth="adaptive" if i else "core")
            individuals.update(db,key,cfg,individuals.settings(db)["version"])
    s.change("start",token,aliases,mode="living",budget=4)
    for i in range(2):
        with board.tx() as db:
            state=s.read(db)
            state.update(due=time.time())
            s.save(db,state)
        s.tick()
        p=s.snapshot()["projects"][0]
        m=p["messages"][-1]
        print(client,m["actor"],m["action"],m["text"][:90],flush=True)
        records.append(m)
    with board.tx() as db:
        counts=[len(individuals.memories(db,mid,p["id"])) for mid in state["ids"].values()]
    s.change("stop")
    out=Path("artifacts/lab")/(client+".json")
    out.write_text(json.dumps(dict(records=records,counts=counts),ensure_ascii=False,indent=2),"utf8")
    assert [m["actor"] for m in records]==aliases and all(m["action"]!="AWAY" for m in records)

if __name__=="__main__" and "--live" in sys.argv:
    for client in sys.argv[2:]:
        with tempfile.TemporaryDirectory() as temp:
            run(Path(temp),client)
