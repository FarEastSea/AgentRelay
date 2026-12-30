import importlib.util
from unittest import TestCase,skipUnless
from unittest.mock import Mock,patch
import os


@skipUnless(importlib.util.find_spec("PySide6"),"optional desktop")
class ControlTests(TestCase):
    def test_connections(self):
        from PySide6.QtWidgets import QApplication
        from dashboard import Dashboard
        from control_panel import ControlPanel
        with patch.dict(os.environ,QT_QPA_PLATFORM="offscreen"):
            app = QApplication.instance() or QApplication([])
            backend = Mock()
            backend.connection_text.return_value="{}"
            backend.snapshot.return_value=dict(enabled=False,projects=[],clients={},limit=8,
                links={"WorkBuddy":"enabled","Antigravity":"disabled","Codex":"conflict"})
            win = ControlPanel(Dashboard(lambda:[],lambda:"ok"),backend)
            self.addCleanup(win.close)
            win.show()
            view = win.connections_view
            for width in (1440,800,640):
                win.resize(width,720)
                app.processEvents()
                self.assertLessEqual(view.width(),win.width())
            self.assertEqual(view._cols,1)
            for name,target in (("WorkBuddy",False),("Antigravity",True)):
                view._cards[name]["btn"].click()
                backend.connect_client.assert_called_with(name,target)
            self.assertFalse(view._cards["Codex"]["btn"].isEnabled())

    def test_apply_and_errors(self):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtGui import QPalette,QColor
        from dashboard import Dashboard
        from control_panel import ControlPanel
        with patch.dict(os.environ,QT_QPA_PLATFORM="offscreen"):
            app = QApplication.instance() or QApplication([])
            backend = Mock()
            backend.snapshot.return_value = dict(enabled=False,limit=8,projects=["demo"],clients={"Codex":"OK"})
            dashboard = Dashboard(lambda:[],lambda:"ok")
            win = ControlPanel(dashboard,backend)
            self.addCleanup(win.close)
            win.tabs.setCurrentWidget(win._settings_tab)
            win.show()
            for width in (1440,800,640):
                win.resize(width,720)
                app.processEvents()
                self.assertEqual(win._settings_tab.horizontalScrollBar().maximum(),0)
            palette = win.palette()
            palette.setColor(QPalette.ColorRole.Window,QColor("#252525"))
            win.setPalette(palette)
            app.processEvents()
            backend.configure.assert_not_called()
            win.limit_spin.setValue(0)
            win.enabled_cb.setChecked(True)
            win.apply_btn.click()
            backend.configure.assert_called_once_with(True,0)
            win.projects_list.setCurrentRow(1)
            win.open_btn.click()
            backend.select.assert_called_once_with("demo")
            self.assertEqual(win.tabs.currentWidget(),win._tasks_tab)
            backend.snapshot.side_effect=ValueError("conflict")
            win.refresh()
            self.assertFalse(win.apply_btn.isEnabled())
            win.close()
            self.assertFalse(dashboard._timer.isActive())

    def test_tray_and_workspace_selection(self):
        from PySide6.QtWidgets import QApplication
        from dashboard import Dashboard
        from control_panel import ControlPanel
        with patch.dict(os.environ,QT_QPA_PLATFORM="offscreen"):
            app = QApplication.instance() or QApplication([])
            backend = Mock()
            backend.connection_text.return_value='{"mcpServers":{}}'
            backend.snapshot.return_value=dict(enabled=False,projects=[],clients={},limit=8,approved=["demo"])
            backend.can_quit.return_value=False
            dashboard = Dashboard(lambda:[],lambda:"ok")
            win = ControlPanel(dashboard,backend)
            win.show()
            with patch.object(win,"_has_tray",return_value=True):
                win.close()
                self.assertFalse(win.isVisible())
                self.assertTrue(dashboard._timer.isActive())
            self.assertFalse(win.quit_app())
            self.assertTrue(win.isVisible())
            self.assertTrue(win.copy_conn_btn.isEnabled())
            win.approved_list.setCurrentRow(0)
            win.remove_workspace_btn.click()
            backend.approve.assert_called_once_with("demo",False)
            backend.can_quit.return_value=True
            self.assertTrue(win.quit_app())
            self.assertFalse(dashboard._timer.isActive())
