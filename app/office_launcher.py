"""Portable preview: launch standalone desktop app window on Windows, or browser fallback."""
import json
import os
import secrets
import shutil
import socket
import subprocess
import threading
import webbrowser
from pathlib import Path
import uvicorn
from office import Board,create_app,write_private


def _open_desktop_window(address, folder, server):
    """Prefer a frameless standalone app window (Edge/Chrome --app) over a browser tab."""
    if os.name == "nt" and os.getenv("AGENTRELAY_OPEN_BROWSER") != "1":
        candidates = [
            Path(os.getenv("ProgramFiles(x86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
            Path(os.getenv("ProgramFiles", "C:/Program Files")) / "Microsoft/Edge/Application/msedge.exe",
            shutil.which("msedge.exe"),
            shutil.which("chrome.exe"),
        ]
        exe = next((str(p) for p in candidates if p and Path(p).is_file()), None)
        if exe:
            profile = folder / "window-profile"
            profile.mkdir(parents=True, exist_ok=True)
            cmd = [
                exe,
                f"--app={address}",
                "--window-size=1360,860",
                f"--user-data-dir={profile}",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-features=TranslateUI",
            ]
            try:
                proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                proc.wait()
                # Shut down the local server cleanly when the standalone window closes.
                server.should_exit = True
                return
            except OSError:
                pass
    webbrowser.open(address)


def start_sidecar(folder=None, world="default"):
    """Headless backend mode for Tauri 2 desktop shell.

    Binds a free loopback port, prints a single JSON readiness line for the
    parent process, and shuts down cleanly when stdin closes.
    """
    import sys
    folder = Path(folder) if folder else Path.home() / ".agentrelay-office"
    path = folder / "owner.json"
    if not path.exists():
        write_private(path, secrets.token_urlsafe(32))
    try:
        from app_maintenance import cleanup_stale_temp, cleanup_update_installers
        cleanup_stale_temp(86400)
        cleanup_update_installers(folder / "updates")
    except Exception:
        pass
    secret = json.loads(path.read_text("utf8"))
    app = create_app(Board(folder / "office.sqlite3"), secret, local=True, world=world)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        address = f"http://127.0.0.1:{port}"
        server = uvicorn.Server(
            uvicorn.Config(app, access_log=False, proxy_headers=False, loop="asyncio", http="h11", ws="none")
        )

        def announce_and_watch():
            while not server.started:
                if server.should_exit:
                    return
                threading.Event().wait(0.05)
            sys.stdout.write(json.dumps({"ready": True, "url": address, "token": secret}) + "\n")
            sys.stdout.flush()
            try:
                while sys.stdin.read(1):
                    pass
            except (OSError, ValueError):
                pass
            server.should_exit = True

        threading.Thread(target=announce_and_watch, daemon=True).start()
        server.run(sockets=[sock])


def start(folder=None,port=8765,world="default"):
    folder=folder or Path.home()/".agentrelay-office"
    path=folder/"owner.json"
    if not path.exists():
        write_private(path,secrets.token_urlsafe(32))
    try:
        from app_maintenance import cleanup_stale_temp, cleanup_update_installers
        cleanup_stale_temp(86400)
        cleanup_update_installers(folder / "updates")
    except Exception:
        pass
    secret=json.loads(path.read_text("utf8"))
    app=create_app(Board(folder/"office.sqlite3"),secret,local=True,world=world)
    address=f"http://127.0.0.1:{port}"
    server=uvicorn.Server(uvicorn.Config(app,access_log=False,proxy_headers=False,loop="asyncio",http="h11",ws="none"))
    def open_panel():
        while not server.started:
            if server.should_exit:
                return
            threading.Event().wait(.2)
        print("Owner token (keep private):",secret,flush=True)
        print("Local preview:",address,"   Close app window or press Ctrl+C to stop",flush=True)
        _open_desktop_window(address,folder,server)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",port))
        threading.Thread(target=open_panel,daemon=True).start()
        server.run(sockets=[sock])

if __name__=="__main__":
    import sys
    if sys.argv[1:2]==["sidecar"]:
        import argparse
        parser=argparse.ArgumentParser()
        parser.add_argument("--data",type=Path,default=Path.home()/".agentrelay-office")
        parser.add_argument("--world",default="default")
        parsed=parser.parse_args(sys.argv[2:])
        start_sidecar(parsed.data,parsed.world)
    elif sys.argv[1:]==["check-cmake"]:
        from tests.smoke.smoke_cmake import main
        main()
    elif sys.argv[1:]==["check-native"]:
        from tests.smoke.smoke_msvc import main
        main()
    elif sys.argv[1:]==["check-runtime"]:
        from isolated_run import self_check
        self_check()
    elif sys.argv[1:2] in (["install"],["uninstall"],["rollback"],["cleanup"],["status"]):
        from office_install import main
        main()
    elif len(sys.argv)>1:
        from office import main
        main()
    else:
        start()
