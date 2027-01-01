"""Validate staged files only. Never print a credential or scan local databases."""
import json
import posixpath
import re
import subprocess
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = {".git", ".codex", ".agentrelay", "artifacts", "node_modules", ".venv",
           "__pycache__", "tls", "dist", "build", "data"}
TOKEN = re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|"
                   rb"(?:gh[pousr]_|github_pat_|sk-(?:proj-)?)[A-Za-z0-9_-]{27,}|"
                   rb"https?://[^/\s:@]+:[^/\s@]+@|AKIA[A-Z0-9]{16}")


def main():
    entries = subprocess.check_output(["git","ls-files","--stage","-z"],cwd=ROOT)
    paths = {}
    errors = []
    for entry in filter(None,entries.decode().split("\0")):
        meta,name = entry.split("\t",1)
        mode,oid,stage = meta.split()
        p = PurePosixPath(name.lower())
        if (stage != "0" or mode not in {"100644","100755"} or PRIVATE.intersection(p.parts)
                or p.parts[0].startswith(("relay-lab","relay-mcp-lab"))
                or p.name in {"owner.json","device.json","credentials.json","office.env"}
                or (p.name.startswith(".env") and p.name != ".env.example")
                or p.suffix in ".pem .key .pfx .p12 .crt .db .exe .dll .log .zip .whl .gz .pyc".split()
                or ".sqlite" in p.name):
            errors.append(f"Excluded or unresolved path: {name}")
        else:
            paths[name] = oid
    if errors:
        raise SystemExit("\n".join(errors))
    batch = subprocess.run(["git","cat-file","--batch"],cwd=ROOT,check=True,
                          input="".join(oid+"\n" for oid in paths.values()).encode(),
                          stdout=subprocess.PIPE).stdout
    pos = 0
    content = {}
    for name in paths:
        i = batch.index(b"\n",pos)
        size = int(batch[pos:i].split()[-1])
        data = batch[i+1:i+1+size]
        pos = i+2+size
        if size > 2_000_000 or TOKEN.search(data):
            errors.append(f"Oversize file or possible credential: {name}")
        if name.endswith((".png", ".ico")):
            continue
        body = content[name] = data.decode("utf-8-sig")
        if name.endswith(".json"):
            json.loads(body)
        if name.endswith(".py"):
            compile(body,name,"exec")
        if name.endswith(".md"):
            for target in re.findall(r"\]\(([^)\s]+)\)",body):
                if target.startswith(("https://","http://","#")):
                    continue
                path = PurePosixPath(name).parent / target.split("#")[0]
                if posixpath.normpath(str(path)) not in paths:
                    errors.append(f"Broken repository link: {name} -> {target}")
        if name.startswith(".github/workflows/"):
            for action in re.findall(r"uses:\s*([^\s]+)",body):
                if not action.startswith("./") and not re.fullmatch(r"[\w./-]+@[0-9a-f]{40}",action):
                    errors.append(f"Pin action: {action}")
            if "pull_request_target:" in body or "--live" in body:
                errors.append(f"Unsafe trigger or real account usage: {name}")
    source = content["packaging/compose.office.yaml"].replace("\r\n","\n")
    expected = source.replace("    build:\n      context: ..\n      dockerfile: packaging/Dockerfile.office",
                              '    image: "${OFFICE_IMAGE:?Set OFFICE_IMAGE to the published GHCR image digest}"')
    if expected == source or expected != content["deploy/nas/compose.yaml"].replace("\r\n","\n"):
        errors.append("NAS and source Compose runtime settings differ")
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"Checked {len(paths)} indexed files")


if __name__ == "__main__":
    main()
