"""One opt-in, paid, isolated workshop. No owner note, goal, task or global config."""
import argparse
import json
import tempfile
import time
from pathlib import Path
from office_store import Board
from initiative import Studio


def check(root, clients, report=None):
    board=Board(root/"work.db")
    token=board.pair(board.pair_code("Local"),{n:n for n in clients})
    scheduler=Studio(board)
    scheduler.change("start",token,clients,budget=8)
    scheduler.start()
    try:
        last=None
        for _ in range(1800):
            state=scheduler.snapshot()
            if state["projects"]:
                project=state["projects"][-1]
                marker=(project["stage"],state["left"],state["busy"])
                if marker!=last:
                    print(marker,project["next"],project["goal"],flush=True)
                    last=marker
            if state["status"]!="active":
                break
            time.sleep(1)
        print(state["status"],state["reason"],flush=True)
        if report:
            report.write_text(json.dumps(state,ensure_ascii=False,indent=2),"utf8")
        for msg in project["messages"]:
            print(msg["actor"],msg["action"],msg["text"][:165],flush=True)
        assert not board.snapshot()["tasks"]
        assert state["status"]=="ended" and project["stage"]=="accepted"
        assert len(set(project["team"]))>=2
    finally:
        scheduler.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--live",action="store_true",required=True)
    parser.add_argument("--report",type=Path)
    parser.add_argument("clients",nargs="+")
    options=parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp),options.clients,options.report)
