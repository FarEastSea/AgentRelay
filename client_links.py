"""Reversible per-client MCP registration without keeping copies of user configs."""
from pathlib import Path
import json
import os
import tempfile
import settings
import integration

PATHS = {"Antigravity":".gemini/config/mcp_config.json","WorkBuddy":".workbuddy/mcp.json"}


def spec(executable=None):
    server = integration.parse(integration.section(None,executable))["mcp_servers"]["agentrelay"]
    return dict(command=server["command"],args=server["args"][:-1]+["--desktop"])


def unique(pairs):
    result = dict(pairs)
    if len(result)!=len(pairs):
        raise ValueError("Duplicate JSON fields")
    return result


def members(text,start):
    decoder = json.JSONDecoder()
    i = start+1
    def skip(i):
        while text[i].isspace():
            i+=1
        return i
    while text[skip(i)]!="}":
        pos = skip(i)
        key,i = decoder.raw_decode(text,pos)
        value = skip(skip(i)+1)
        _,end = decoder.raw_decode(text,value)
        yield key,pos,value,end
        i = skip(end)
        if text[i]==",":
            i+=1


def modify(text,field,entry,remove=False):
    start = len(text)-len(text.lstrip())
    root = list(members(text,start))
    parent = next((v for k,_,v,_ in root if k=="mcpServers"),None)
    if parent is None:
        return splice(text,start,root,"mcpServers",{field:entry},False)
    children = list(members(text,parent))
    if remove and len(children)==1 and entry["created_map"]:
        return splice(text,start,root,"mcpServers",None,True)
    return splice(text,parent,children,field,entry,remove)


def splice(text,start,items,key,value,remove):
    if remove:
        idx = next(i for i,r in enumerate(items) if r[0]==key)
        _,pos,_,end = items[idx]
        if idx:
            pos = items[idx-1][3]
        elif len(items)>1:
            end = items[1][1]
        return text[:pos]+text[end:]
    pos = items[-1][3] if items else start+1
    pair = json.dumps(key)+":"+json.dumps(value,ensure_ascii=False)
    return text[:pos]+("," if items else "")+pair+text[pos:]


def replace(path,raw,data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as out:
        tmp = Path(out.name)
    try:
        tmp.write_bytes(data)
        if (path.read_bytes() if path.exists() else None)!=raw:
            raise ValueError("Configuration changed concurrently")
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


def link(name,action,*,profile=None,home=None,executable=None):
    if name=="Codex":
        return integration.update(None,action,executable=executable)
    if action not in ("status","enable","disable"):
        raise ValueError("Invalid operation")
    path = (profile or Path.home())/PATHS[name]
    receipt = (home or settings.home())/("link-"+name+".json")
    if path.resolve()!=path or path.is_symlink() or receipt.is_symlink():
        raise ValueError("Linked configuration")
    if not path.parent.parent.exists() or (name=="WorkBuddy" and not path.parent.is_dir()):
        if action=="disable" and not path.parent.exists():
            receipt.unlink(missing_ok=True)
            return "disabled"
        if action=="status":
            return "unavailable"
        raise ValueError("Launch client once first")
    raw = path.read_bytes() if path.exists() else None
    bom = b"\xef\xbb\xbf" if raw and raw.startswith(b"\xef\xbb\xbf") else b""
    text = raw.decode("utf-8-sig") if raw is not None else "{}"
    root = json.loads(text,object_pairs_hook=unique)
    if not isinstance(root,dict) or not isinstance(root.get("mcpServers",{}),dict):
        raise ValueError("Unsupported MCP JSON")
    servers = root.get("mcpServers",{})
    entry = spec(executable)
    entry["args"] += ["--client",name]
    info = json.loads(receipt.read_text("utf8")) if receipt.exists() else None
    if info and (info["path"]!=str(path) or info["entry"]!=entry):
        raise ValueError("Different installation")
    if "agentrelay" in servers:
        if not info or servers["agentrelay"]!=entry:
            raise ValueError("External or modified AgentRelay entry")
        if action!="disable":
            return "enabled"
        new = modify(text,"agentrelay",info,True)
        if not info["created_file"] or json.loads(new):
            replace(path,raw,bom+new.encode())
        elif path.read_bytes()==raw:
            path.unlink()
        else:
            raise ValueError("Concurrent change")
    elif action=="enable":
        data = dict(entry=entry,path=str(path),created_map="mcpServers" not in root,
                    created_file=raw is None,created_dir=not path.parent.exists())
        new = modify(text,"agentrelay",entry)
        if json.loads(new)["mcpServers"]["agentrelay"]!=entry:
            raise ValueError("Invalid MCP entry")
        receipt.parent.mkdir(parents=True,exist_ok=True)
        replace(receipt,receipt.read_bytes() if info else None,json.dumps(data).encode())
        path.parent.mkdir(exist_ok=True)
        replace(path,raw,bom+new.encode())
        return "enabled"
    if action=="disable" and info:
        if info["created_dir"] and path.parent.exists() and not any(path.parent.iterdir()):
            path.parent.rmdir()
        receipt.unlink()
    return "disabled"
