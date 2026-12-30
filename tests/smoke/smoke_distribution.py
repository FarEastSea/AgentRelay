"""Smoke-test an extracted Windows distribution inside a disposable user profile."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import integration
import client_links
import asyncio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def call(cmd,project,env):
    params = StdioServerParameters(command=cmd["command"],args=cmd["args"],cwd=project,env=env)
    async with asyncio.timeout(45):
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            assert "team_task" in {t.name for t in (await client.list_tools()).tools}
            result = await client.call_tool("list_relay_tasks",{"project":str(project)})
            if result.is_error:
                return True
            payload = json.loads(result.content[0].text)
            print("MCP response",str(payload)[:130],flush=True)
            return "error" in payload


def check(source):
    source = source.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        target = root/"Programs/AgentRelay"
        config = root/"codex/config.toml"
        config.parent.mkdir()
        env = dict(os.environ,LOCALAPPDATA=str(root),CODEX_HOME=str(config.parent),QT_QPA_PLATFORM="offscreen")
        env.update(USERPROFILE=str(root),HOME=str(root))
        projects = [root/name for name in ("alpha","beta","blocked")]
        for project in projects:
            project.mkdir()
        original = b"[features]\nplugins=false\n"+"".join('[projects.'+json.dumps(str(p))+']\ntrust_level="trusted"\n' for p in projects[:2]).encode()
        config.write_bytes(original)
        def setup(action):
            subprocess.run([source/"AgentRelayHost.exe",action],env=env,timeout=60,check=True)
        setup("install")
        setup("verify")
        host = target/"AgentRelayHost.exe"
        os.environ["CODEX_HOME"] = str(config.parent)
        integration.update(None,"enable",executable=host)
        cmd = integration.parse(config.read_bytes())["mcp_servers"]["agentrelay"]
        import time
        links = {}
        sample = b'{"mcpServers":{"existing":{"command":"other"}}}\r\n'
        for name,rel in client_links.PATHS.items():
            path = root/rel
            path.parent.mkdir(parents=True)
            path.write_bytes(sample)
            client_links.link(name,"enable",profile=root,home=target/"user-data",executable=host)
            links[name] = json.loads(path.read_bytes())["mcpServers"]["agentrelay"]
        env["RELAY_SMOKE_MS"]="60000"
        gui = subprocess.Popen([target/"AgentRelay.exe","--smoke"],env=env)
        for _ in range(100):
            if (target/"user-data/resident.key").exists():
                break
            time.sleep(.1)
        assert gui.poll() is None
        from codex_rpc import server
        with server(projects[0],env,experimental=True) as (rpc,_):
            thread = rpc("thread/start",cwd=str(projects[0]),ephemeral=True,sandbox="read-only")["thread"]["id"]
            reply = rpc("mcpServer/tool/call",threadId=thread,server="agentrelay",tool="list_relay_tasks",
                        arguments=dict(project=str(projects[0])))
            print("Codex real call",str(reply)[:300],flush=True)
            assert not reply["isError"] and "tasks" in reply["content"][0]["text"]
        for project in projects:
            assert asyncio.run(call(cmd,project,env))==(project==projects[-1])
            assert not list(project.iterdir())
            print(project.name,"OK",flush=True)
        for name,entry in links.items():
            assert not asyncio.run(call(entry,projects[0],env))
            assert asyncio.run(call(entry,projects[-1],env))
            print(name,"connector OK",flush=True)
        assert gui.wait(timeout=65)==0
        assert not (target/"user-data/resident.key").exists()
        assert asyncio.run(call(cmd,projects[0],env))
        setup("uninstall")
        assert all((root/rel).read_bytes()==sample for rel in client_links.PATHS.values())
        assert not target.exists() and config.read_bytes()==original
        print("Installation round trip verified")


if __name__=="__main__":
    check(Path(sys.argv[1]))
