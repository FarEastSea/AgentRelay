"""Call the local MCP worker from an already running Codex session."""
import asyncio
import json
from pathlib import Path
import sys
import os
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def call(args,tool="invite_antigravity"):
    project = str(Path.cwd())
    env = {k:os.environ[k] for k in ("AGY_EXE","AGENTRELAY_HOME") if k in os.environ}
    params = StdioServerParameters(command=sys.executable,env=env,args=[
        "-B",str(Path(__file__).resolve().with_name("relay_mcp.py")),"--persistent","--project",project])
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        result = await client.call_tool(tool,dict(project=project,**args))
        for block in result.content:
            print(block.text)
        if result.is_error:
            raise ValueError("MCP call failed")


if __name__=="__main__":
    if sys.argv[1:]==["--list"]:
        asyncio.run(call({},"list_relay_tasks"))
    else:
        asyncio.run(call(json.load(sys.stdin)))
