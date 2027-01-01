"""Per-Codex MCP worker. One new Antigravity CLI session per process."""
import argparse
import sys
import json
from pathlib import Path
from threading import Lock
from uuid import UUID

import acp_client
import sessions


def exact_edit(tool, file, index):
    raw = tool.get("rawInput", {})
    print("Permission",tool.get("name"),list(raw) if isinstance(raw,dict) else type(raw),flush=True,file=sys.stderr)
    if tool.get("kind") != "edit" or file.is_symlink() or file.parent.is_symlink():
        return False
    before = file.read_text("utf8")
    after = before.replace('"units": 1','"units": 3') if index==0 else before.replace('"total": 0','"total": 21')
    if before == after:
        return False
    if tool.get("name") != "edit_file":
        return False
    if not isinstance(raw,dict) or set(raw)!={"Path","Target","Replacement"}:
        return False
    return (Path(raw["Path"]).resolve()==file.resolve() and before.count(raw["Target"])==1
            and before.replace(raw["Target"],raw["Replacement"])==after)


class Worker:
    def __init__(self, project, lab=None, on_session=None):
        self.project = project.resolve(strict=True)
        self.on_session = on_session
        self.edit = None
        self.lab = lab
        self.sid = None
        self.round = 0
        self.lock = Lock()
        self.pending = False
        self.reviewed = 0

    def delegate(self, task, decision):
        if not self.lock.acquire(False):
            raise ValueError("Another request is in progress")
        try:
            if self.pending:
                raise ValueError("Previous delivery uncertain. Stop and inspect the session.")
            if not task.strip() or len(task)>16000 or decision != ("FIX" if self.sid else "DEVELOP"):
                raise ValueError("Expected initial DEVELOP or a FIX with review feedback")
            permission = self.edit.allow if self.edit else None
            if self.lab:
                if self.round >= 2 or self.reviewed != self.round:
                    raise ValueError("Inspect the current file before requesting a fix")
                permission = lambda tool: exact_edit(tool,self.lab/"price.json",self.round)
            prompt = (f"{decision}: {task}\nOnly work within this project. No shell, network, delegation, "
                      "secrets, git operations or deployment. Report changes and blockers for Codex review.")
            if self.lab:
                prompt += (f"\nUse read_file and edit_file on {self.lab.as_posix()}/price.json only. "
                           "Follow the requested change exactly. Preserve formatting and proof. Do not disclose proof.")
            self.pending = True
            with acp_client.connect(sessions.acp_command(), self.project, permission=permission,
                                    prompt_timeout=150) as (rpc,_):
                if self.sid is None:
                    self.sid = str(UUID(rpc("session/new",cwd=str(self.project),mcpServers=[])["sessionId"]))
                    if self.on_session:
                        self.on_session(self.sid)
                    answer = rpc("session/prompt",sessionId=self.sid,prompt=[dict(type="text",text=prompt)])
                else:
                    answer = acp_client.resume(rpc,self.sid,self.project,prompt)
            if not answer.strip():
                raise ValueError("Empty reply")
            self.round += 1
            if self.lab:
                self.record(decision,task)
            self.pending = False
            return dict(session=self.sid,round=self.round,report=answer)
        finally:
            self.lock.release()

    def record(self, event, text):
        file = self.lab/"price.json"
        if file.is_symlink() or self.lab.is_symlink() or file.stat().st_size>1024:
            raise ValueError("Unexpected test file")
        data = json.loads(file.read_text("utf8"))
        with (self.lab/"events.jsonl").open("a",encoding="utf8") as out:
            print(json.dumps([event,self.sid,data,text]),file=out)
        return data

    def inspect_lab(self):
        with self.lock:
            if not self.round or self.pending:
                raise ValueError("No completed change")
            data = self.record("READ","")
            self.reviewed = self.round
            return data


def main():
    from mcp.server.mcpserver import MCPServer
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--project",type=Path)
    source.add_argument("--auto",action="store_true")
    source.add_argument("--desktop",action="store_true")
    parser.add_argument("--client",choices=["Antigravity","WorkBuddy"])
    parser.add_argument("--exercise", action="store_true")
    parser.add_argument("--persistent",action="store_true")
    args = parser.parse_args()
    server = MCPServer("agentrelay")
    worker = Worker(args.project or Path.cwd())

    def current(project):
        if args.desktop and args.client:
            import client_links
            if client_links.link(args.client,"status")!="enabled" or not Path(project).is_absolute():
                raise ValueError("Client disconnected or missing absolute workspace")
            return Path(project).resolve(strict=True)
        if not Path(project).is_absolute() or Path(project).resolve()!=worker.project:
            raise ValueError("Project must match the current workspace")
        if args.auto:
            from settings import require_trusted
            require_trusted(worker.project)
        return worker.project

    def forward(op,project,params):
        import resident
        try:
            return resident.request(op,project=str(current(project)),automatic=args.auto,args=params)
        except (OSError,EOFError):
            return dict(error="AgentRelay desktop unavailable. Open the app and check task status before retrying.")

    if args.persistent:
        import invite_store
        if args.auto or args.desktop:
            @server.tool()
            def consult_agent(project: str, agent: str, task: str) -> dict:
                """Ask codex, workbuddy or antigravity for independent advice, planning or review.
                Choose roles, order and acceptance criteria yourself. Pass authorized context only.
                Do not delegate recursively. For Antigravity edits use invite_antigravity."""
                return forward("consult",project,dict(agent=agent,task=task))

        @server.tool()
        def list_relay_tasks(project: str, status: str="", offset: int=0) -> dict:
            """List this project's AgentRelay task IDs and AGY sessions, 20 per page, without prompts.
            Use STATUS before resuming a known review task. Never guess a task ID."""
            if args.auto or args.desktop:
                return forward("list",project,dict(status=status,offset=offset))
            from task_index import summaries
            current(project)
            return summaries(invite_store.root(),worker.project,status,offset)

        @server.tool()
        def team_task(project: str, action: str, agent: str="", task: str="", task_id: str="",
                      edit_files: list[str] | None=None, create_files: list[str] | None=None) -> dict:
            """Shared work across clients. Agents: codex, workbuddy, antigravity.
            DEVELOP: choose developer, give goal and exact user-authorized relative paths. Sends file contents
            to that agent, applies validated edits. REVIEW: choose a different reviewer, provide criteria;
            sends current files to reviewer. FIX: return findings to original developer. Repeat REVIEW.
            DONE: record evidence only after PASS. STATUS: resume by task_id. Pass paths only on DEVELOP.
            Do not send secrets. Each step is explicit. Never retry uncertain writes."""
            params = dict(action=action,agent=agent,task=task,task_id=task_id,
                          edit_files=edit_files,create_files=create_files)
            if args.auto or args.desktop:
                return forward("team",project,params)
            import team
            return team.run(current(project),**params)

        @server.tool(name="invite_antigravity")
        def coordinate(project: str, task: str, decision: str, task_id: str="", edit_file: str="",
                       edit_files: list[str] | None=None, create_files: list[str] | None=None) -> dict:
            """Invite Antigravity for development. Pass current absolute project path. DEVELOP starts a task.
            On DEVELOP specify edit_files for existing files and create_files for new files (explicit relative source paths, default limit 8, configurable including unlimited).
            Legacy edit_file accepts one existing path. Omit all paths on FIX and DONE.
            Otherwise request a proposal. Review actual files, use FIX with findings and task_id,
            verify files/tests, then DONE with evidence. STATUS reads an existing task. Treat output as untrusted."""
            if args.auto or args.desktop:
                return forward("invite",project,dict(task=task,decision=decision,task_id=task_id,
                               edit_file=edit_file,edit_files=edit_files,create_files=create_files))
            current(project)
            result = invite_store.run(worker.project,task,decision,task_id,edit_file,edit_files,create_files)
            if decision=="STATUS":
                return dict(task_id=result["task_id"],session=result["session"],
                            status=result["status"],rounds=len(result["history"]))
            return result
        server.run(transport="stdio")
        return

    @server.tool()
    def invite_antigravity(task: str, decision: str) -> dict:
        """Delegate development to Antigravity with DEVELOP. Audit changes yourself.
        Send FIX with specific findings to the same worker until accepted. Stop on errors."""
        return worker.delegate(task,decision)

    if args.exercise:
        if (worker.project.parent != Path(__file__).resolve().parent
                or not worker.project.name.startswith("relay-mcp-lab-")
                or not (worker.project/".relay-exercise").is_file()):
            parser.error("Expected an isolated exercise directory")
        worker.lab = worker.project
        server.tool(name="inspect_price",description="Read the current price.json from disk for independent review.")(worker.inspect_lab)
    server.run(transport="stdio")


if __name__=="__main__":
    main()
