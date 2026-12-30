"""Offline evidence checks. Passing this never certifies real hardware or external services."""
from hashlib import sha256
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]/"artifacts"/"lab"


def check(ok,detail):
    if not ok:
        raise ValueError(detail)


def read(name):
    return json.loads((ROOT/name).read_text("utf8"))


def verify():
    names={"AgentRelayOffice.exe","AgentRelaySetup.exe","AgentRelayNAS.tar.gz"}
    for arch in ("amd64","arm64"):
        names.update((f"AgentRelayDocker-{arch}.tar.gz",f"AgentRelayNAS-{arch}.zip"))
    sums=(ROOT/"SHA256SUMS.txt").read_text("utf8").splitlines()
    check(len(sums)==len(names),"Missing package")
    for line in sums:
        digest,name=line.split()
        check(name in names,"Unexpected package")
        names.remove(name)
        h=sha256()
        with (ROOT/name).open("rb") as files:
            for block in iter(lambda:files.read(1024*1024),b""):
                h.update(block)
        check(h.hexdigest()==digest,name)
    print("7 release files match")
    r=read("dialogue-continuous.json")
    check(set(r["calls"])=={"codex","antigravity","workbuddy"},"Missing client")
    check(len(r["turns"])==sum(r["calls"].values())==10 and not r["remaining"],"Incorrect budget")
    check(r["team_completed"]>=1 and r["revision"]>=2,"Missing collaboration")
    check(len({m["actor"] for m in r["turns"] if m["action"]=="COMMIT"})>=2,"Missing distinct authors")
    check(any(m.get("state")=="done" for m in r["turns"]),"No completion")
    for name in ("dialogue-continuous.json","dialogue-pair.json"):
        trial=read(name)
        close=trial.get("close") or {}
        last={}
        for m in trial["turns"]:
            last[m["actor"]]=m["action"]
        voluntary=bool(close.get("voluntary")) and set(last)==set(trial["calls"]) and set(last.values())=={"REST"}
        if name=="dialogue-pair.json":
            check(voluntary and trial["team_completed"]>=1,"Missing voluntary end")
            check(sum(trial["calls"].values())==len(trial["turns"])==8,"Pair budget")
            check(all(m["place"]=="cafe" for m in trial["turns"][-2:]),"Missing cafe visit")
        print(name,"unanimous rest:",voluntary)
    answers=read("doc-handoff.json")
    check(len(answers)==3 and all(t in answers[0] for t in ("导入","书签","导出","离线")),"Document")
    check(all("通过" in a for a in answers[1:]),"Document reviews")
    for size in (3,10):
        perf=read(f"browser-{size}.json")
        check(perf["count"]==size and perf["renderFps"]>0 and perf["reconnectedMs"]>=0,"Browser")
    study=read("growth.json")
    print("Observed UTC days:",len({int(s["at"]//86400) for s in study}))
    print("Local evidence checked. External and long-term gates remain separate.")


if __name__=="__main__":
    verify()
