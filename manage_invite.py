"""Inspect and explicitly retire individual MCP tasks without touching native sessions."""
import argparse
import json
from uuid import UUID
from pathlib import Path

import invite_store
import relay


def manage(action, task_id, project):
    folder = invite_store.root()
    key = str(UUID(task_id))
    path = folder/(key+".json")
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing or linked record")
    with relay.claim(folder,dict(invite_id=key),agents=["invite"]):
        item = json.loads(path.read_text("utf8"))
        if item["task_id"]!=key or Path(item["project"])!=project.resolve():
            raise ValueError("Wrong project or task")
        if action=="status":
            return {k:item.get(k) for k in ("task_id","status","project","session")}
        if action=="recover-canceled":
            from edit_scope import FileSet
            revisions = item.get("revisions",{})
            if not revisions and item.get("edit_file") and item.get("revision"):
                revisions = {item["edit_file"]:item["revision"]}
            if (item["status"]!="uncertain" or not item["history"] or not revisions
                    or not item.get("request")):
                raise ValueError("Expected interrupted direct revision")
            sid = str(UUID(item["session"]))
            log = Path.home()/".gemini/antigravity-cli/brain"/sid/".system_generated/logs/transcript_full.jsonl"
            with log.open(encoding="utf8") as stream:
                for line in stream:
                    step = json.loads(line)
                    if step.get("type")=="USER_INPUT":
                        request = step.get("content","")
            if step.get("status")!="CANCELED" or ("FIX: "+item["request"]+"\n") not in request:
                raise ValueError("Cancellation not confirmed")
            FileSet(project,list(revisions),[],revisions,limit=0)
            item.setdefault("canceled",[]).append(item.pop("request"))
            item["status"]="review"
            invite_store.save(path,item)
            return "review"
        if action=="retire":
            if item["status"] not in ("uncertain","pending","review"):
                raise ValueError("Already closed")
            if not item["history"]:
                from edit_scope import EditScope
                for name in item.get("create_files",[]):
                    try:
                        scope = EditScope(project,name)
                    except FileNotFoundError:
                        continue
                    if scope.read()==("AGENTRELAY_NEW_"+key).encode():
                        scope.path.unlink()
            item["status"]="retired"
            invite_store.save(path,item)
            return "retired"
        if action!="purge" or item["status"] not in ("accepted","retired"):
            raise ValueError("Retire unresolved tasks before removal")
        path.unlink()
    (folder/f"invite-{key}.lock").unlink(missing_ok=True)
    if not any(folder.iterdir()):
        folder.rmdir()
    return "purged"


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action",choices=["status","retire","purge","recover-canceled"])
    parser.add_argument("task_id")
    parser.add_argument("--project",type=Path,default=Path.cwd())
    args = parser.parse_args()
    print(manage(args.action,args.task_id,args.project))
