"""Build a single Windows executable with a bundled desktop and MCP runtime."""
from pathlib import Path
import os
import sys
import tempfile
from zipfile import ZipFile,ZIP_DEFLATED
import subprocess
from deployment import inventory

def build(payload):
    payload = payload.resolve()
    output = payload.parent/"AgentRelay.exe"
    files = inventory(payload)
    if any(f.startswith("user-data/") for f in files):
        raise ValueError("Expected clean build")
    compiler = Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    with tempfile.TemporaryDirectory(dir=payload.parent) as tmp:
        archive = Path(tmp)/"app.zip"
        stamp = Path(tmp)/"Build.cs"
        stamp.write_text('static class Build { public const string Gui="' +files["AgentRelay.exe"]+
                         '", Host="'+files["AgentRelayHost.exe"]+'"; }',"ascii")
        with ZipFile(archive,"w",ZIP_DEFLATED) as z:
            for name in files:
                z.write(payload/name,name)
        subprocess.run([compiler,"/nologo","/target:winexe","/platform:x64","/optimize+",
                        "/reference:System.IO.Compression.dll","/reference:System.IO.Compression.FileSystem.dll",
                        "/reference:System.Windows.Forms.dll","/resource:"+str(archive)+",payload",
                        "/out:"+str(output),"Launcher.cs",stamp],check=True)
    print(output, output.stat().st_size)

if __name__=="__main__":
    build(Path(sys.argv[1]))
