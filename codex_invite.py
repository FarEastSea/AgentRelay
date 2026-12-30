"""Launch Codex with a process-only MCP definition."""
import argparse
import json
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

import clients


def command(project, exercise=False):
    args = ["-B",str(Path(__file__).with_name("relay_mcp.py").resolve()),"--project",str(project)]
    if exercise:
        args.append("--exercise")
    settings = dict(command=sys.executable,args=args,startup_timeout_sec=30,tool_timeout_sec=240,required=True)
    if exercise:
        settings.update({"tools.invite_antigravity.approval_mode":"approve",
                         "tools.inspect_price.approval_mode":"approve",
                         "enabled_tools":["invite_antigravity","inspect_price"]})
    cmd = [clients.codex_exe()]
    if exercise:
        cmd.extend(["exec","--ephemeral","--skip-git-repo-check"])
    cmd.extend(["--sandbox","read-only"])
    for key,value in settings.items():
        cmd.extend(["-c",f"mcp_servers.agentrelay.{key}="+json.dumps(value,ensure_ascii=False)])
    return cmd+["-"] if exercise else cmd


def verify(folder, proof, answer):
    if not (folder/"events.jsonl").exists():
        raise ValueError("No completed development call")
    rows = [json.loads(line) for line in (folder/"events.jsonl").read_text("utf8").splitlines()]
    if [row[0] for row in rows]!=["DEVELOP","READ","FIX","READ"] or len({row[1] for row in rows})!=1:
        raise ValueError("Missing development, independent reads or same-session revision")
    for i,row in enumerate(rows):
        if row[2]!=dict(units=3,total=0 if i<2 else 21,proof=proof):
            raise ValueError("Unexpected file state")
    if "21" not in rows[2][3] or proof not in answer or not answer.strip().endswith("DONE"):
        raise ValueError("Missing review or verification evidence")
    print("Review feedback:",rows[2][3])
    print("Verified DEVELOP -> READ -> FIX -> READ -> DONE",rows[0][1],flush=True)


def exercise():
    base = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix="relay-mcp-lab-",dir=base) as tmp:
        folder = Path(tmp)
        proof = secrets.token_hex(8)
        (folder/".relay-exercise").touch()
        (folder/"price.json").write_text(json.dumps(dict(units=1,total=0,proof=proof)),"utf8")
        prompt = """Invite Antigravity via agentrelay MCP to implement a staged price.json change.
Use ONLY invite_antigravity and inspect_price. No shell. First DEVELOP changing units to 3 only.
Then call inspect_price once. Audit total = units * 7. If incorrect send FIX with actual and expected
numeric values to Antigravity. Then inspect_price again. Report both checks and exact proof string,
end with DONE only if correct. Stop on any tool error and report details."""
        result = subprocess.run(command(folder,True),cwd=folder,input=prompt,capture_output=True,
                                encoding="utf8",timeout=580)
        print(result.stdout[-1000:],flush=True)
        if result.returncode:
            print(result.stderr[-1200:])
            raise ValueError("Codex invocation failed")
        verify(folder,proof,result.stdout)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exercise",action="store_true")
    parser.add_argument("--project",type=Path)
    parser.add_argument("--goal")
    a = parser.parse_args()
    if a.exercise:
        exercise()
    elif a.project and a.goal:
        project = a.project.resolve(strict=True)
        prompt = ("Use agentrelay MCP invite_antigravity DEVELOP for this goal. Independently review files. "
                  "Send FIX with concrete feedback if necessary. Stop on a blocker. Report evidence.\n"+a.goal)
        sys.exit(subprocess.run(command(project)+[prompt],cwd=project).returncode)
    else:
        parser.error("Specify --exercise or --project and --goal")
