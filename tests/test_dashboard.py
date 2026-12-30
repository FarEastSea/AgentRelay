import importlib.util
import os
import unittest
from unittest.mock import patch


@unittest.skipUnless(importlib.util.find_spec("PySide6"),"optional viewer")
class DashboardTests(unittest.TestCase):
    def test_edit_records(self):
        from PySide6.QtWidgets import QApplication,QLabel
        from dashboard import Dashboard,STATUS,FILTERS
        self.assertEqual([k for k,_ in FILTERS],["all",*STATUS])
        with patch.dict(os.environ,QT_QPA_PLATFORM="offscreen"):
            app = QApplication.instance() or QApplication([])
            rows = [dict(request="old",reply="ok"),dict(change=None),
                    dict(change=dict(file="one.py",edits=2),changes=[]),
                    dict(change=dict(file="two.py",edits=0)),
                    dict(changes=[dict(file="new.py",created=True,edits=1),
                                  dict(file="edit.py",created=False,edits=1)])]
            win = Dashboard(lambda:[dict(task_id="a",status="retired",history=rows)],lambda:"ok")
            self.addCleanup(win.close)
            win._set_filter("retired")
            self.assertEqual(win._list.count(),1)
            labels = [w.text() for w in win.findChildren(QLabel)]
            self.assertTrue(any("one.py" in s and "2" in s for s in labels))
            self.assertTrue(any("two.py" in s and "0" in s for s in labels))
            self.assertTrue(any("new.py" in s and "新建" in s for s in labels))
            self.assertTrue(any("edit.py" in s and "已修改" in s for s in labels))
            self.assertTrue(any("共变更 2 个文件" in s for s in labels))
            win.close()
            self.assertFalse(win._timer.isActive())

    def test_search_and_refresh(self):
        from PySide6.QtWidgets import QApplication,QLineEdit,QLabel
        from dashboard import Dashboard
        with patch.dict(os.environ,QT_QPA_PLATFORM="offscreen"):
            app = QApplication.instance() or QApplication([])
            tasks = [dict(task_id="A",status="review",request="First"),
                     dict(task_id="B",status="pending",request="Second")]
            win = Dashboard(lambda:list(tasks),lambda:"ok")
            self.addCleanup(win.close)
            query = win.findChild(QLineEdit,"TaskSearch")
            self.assertTrue(query.isClearButtonEnabled())
            query.setText("second")
            self.assertEqual(win._selected_id,"B")
            win._set_filter("review")
            self.assertEqual(win._list.count(),0)
            tasks.append(dict(task_id="C",status="review",request="SECOND"))
            win.refresh()
            self.assertEqual(win._selected_id,"C")
            query.clear()
            self.assertEqual(win._list.count(),2)
