"""Desktop host. No listener, background agent or startup registration."""
import argparse
from pathlib import Path
import sys
from manager import Manager
from control_panel import ControlPanel

from dashboard import Dashboard
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer, QLockFile
import resident
import settings


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project",type=Path)
    parser.add_argument("--smoke",action="store_true")
    args = parser.parse_args()
    backend = Manager(args.project.resolve() if args.project else None)
    app = QApplication([])
    folder = settings.home()
    folder.mkdir(exist_ok=True,parents=True)
    lock = QLockFile(str(folder/"resident.lock"))
    if not lock.tryLock(100):
        resident.request("show")
        return 0
    service = resident.Resident()
    service.start()
    backend.can_quit = service.can_quit
    dashboard = Dashboard(backend.tasks,backend.status)
    backend.refresh = dashboard.refresh
    win = ControlPanel(dashboard,backend)
    def activate():
        if service.raise_window.is_set():
            service.raise_window.clear()
            win._show_panel()
    timer = QTimer(win)
    timer.timeout.connect(activate)
    timer.start(350)
    win.show()
    if args.smoke:
        import os
        QTimer.singleShot(int(os.getenv("RELAY_SMOKE_MS","600")),win.quit_app)
    try:
        return app.exec()
    finally:
        service.close()
        lock.unlock()


if __name__=="__main__":
    sys.exit(main())
