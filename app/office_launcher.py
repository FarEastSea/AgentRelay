"""Portable preview: open local browser only when launched explicitly."""
import json
import secrets
import socket
import threading
import webbrowser
from pathlib import Path
import uvicorn
from office import Board,create_app,write_private

def start(folder=None,port=8765,world="default"):
    folder=folder or Path.home()/".agentrelay-office"
    path=folder/"owner.json"
    if not path.exists():
        write_private(path,secrets.token_urlsafe(32))
    try:
        from app_maintenance import cleanup_stale_temp
        cleanup_stale_temp(86400)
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
        print("Local preview:",address,"   Ctrl+C to stop",flush=True)
        webbrowser.open(address)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",port))
        threading.Thread(target=open_panel,daemon=True).start()
        server.run(sockets=[sock])

if __name__=="__main__":
    import sys
    if sys.argv[1:]==["check-cmake"]:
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
