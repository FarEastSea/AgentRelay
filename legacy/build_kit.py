"""Build a relocatable Windows installer kit from an AgentRelay.spec output."""
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
import sys


def build(payload):
    output = payload.parent/"AgentRelay-Windows-x64.zip"
    with ZipFile(output,"w",ZIP_DEFLATED,compresslevel=6) as archive:
        for file in payload.rglob("*"):
            if file.is_symlink() or "user-data" in file.parts or file.name=="agentrelay-install.json":
                raise ValueError("Expected a clean build")
            if file.is_file():
                archive.write(file,file.relative_to(payload.parent))
        for command,action in [("Install","install"),("Verify","verify"),("Uninstall","uninstall"),("UninstallKeepHistory","uninstall --keep")]:
            lines = ["@echo off","setlocal"]
            if command.startswith("Uninstall"):
                lines.extend(["echo Close AgentRelay and Codex before removal.",
                              "echo "+("Keep local history." if "--keep" in action else "Remove installed application AND its local history."),
                              "choice /M Continue","if errorlevel 2 exit /b 1"])
            lines.extend(['"%~dp0AgentRelay\\AgentRelayHost.exe" '+action,
                          "if errorlevel 1 (pause & exit /b 1)"])
            if command=="Install":
                lines.append('echo Installed. Run Open.cmd when ready.')
            lines.append("pause")
            archive.writestr(command+".cmd","\r\n".join(lines)+"\r\n")
        archive.writestr("Open.cmd",'@echo off\r\nstart "" "%LOCALAPPDATA%\\Programs\\AgentRelay\\AgentRelay.exe"\r\n')
        archive.write("WINDOWS.md","使用说明.md")
    print(output)


if __name__=="__main__":
    build(Path(sys.argv[1]))
