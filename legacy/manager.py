"""Desktop backend. Select projects without changing the process working directory."""
import os
from pathlib import Path
import shutil
import integration
import settings
import client_links
import sessions
from task_index import records


class Manager:
    def __init__(self, project=None):
        self.project = project
        self.refresh = lambda: None

    def connection_text(self):
        import json
        server = integration.parse(integration.section(None))["mcp_servers"]["agentrelay"]
        return json.dumps({"mcpServers":{"agentrelay":dict(command=server["command"],
                          args=server["args"][:-1]+["--desktop"])}},ensure_ascii=False,indent=2)

    def approve(self,path,enabled):
        settings.approve(path,enabled)

    def connect_client(self,name,enabled):
        client_links.link(name,"enable" if enabled else "disable")
        self.refresh()

    def tasks(self):
        return list(records(settings.home()/"invites", self.project))

    def status(self):
        if self.project and integration.update(self.project,"status")=="enabled":
            return "当前项目已接入"
        if integration.update(None,"status")=="enabled":
            return "自动接入已开启" if not self.project or self.project in settings.trusted() else "项目未受信任"
        return "自动接入已关闭"

    def snapshot(self):
        paths = set(settings.trusted()) | set(settings.approved())
        if self.project:
            paths.add(self.project)
        for item in records(settings.home()/"invites"):
            p = Path(item["project"])
            if p.is_absolute() and not str(p).startswith(("//","\\\\")) and p.is_dir():
                paths.add(p)
        found = {"Codex":shutil.which("codex"),"Antigravity":Path(sessions.agy_exe()).is_file(),
                 "WorkBuddy":shutil.which("codebuddy")}
        links = {}
        for name in found:
            try:
                links[name] = client_links.link(name,"status")
            except (OSError,ValueError,KeyError,TypeError):
                links[name] = "conflict"
        return dict(enabled=links["Codex"]=="enabled",links=links,
                    projects=sorted(map(str,paths)),approved=list(map(str,settings.approved())),limit=settings.limit(),
                    clients={k:"已发现 CLI" if v else "未发现 CLI" for k,v in found.items()})

    def select(self,project):
        if project and project not in self.snapshot()["projects"]:
            raise ValueError("项目不可用")
        self.project = Path(project) if project else None
        self.refresh()

    def configure(self,enabled,limit):
        old = settings.limit()
        previous = integration.update(None,"status")=="enabled"
        if old!=limit:
            settings.set_limit(limit)
        try:
            if previous!=enabled:
                integration.update(None,"enable" if enabled else "disable")
        except Exception:
            if old!=limit:
                settings.set_limit(old)
            raise
        self.refresh()
