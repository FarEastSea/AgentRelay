import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import unittest

from task_index import records, summaries
from review_search import matches


class SearchTests(unittest.TestCase):
    def test_matches(self):
        task = dict(project=r"D:\Projects\Demo",task_id="abc-11",session="ABC123",
                    history=[dict(request="Add Filter",change={"file":"old.py"}),
                             dict(changes=[{"file":"pkg/src.py"}])],
                    edit_files=["pending.py"],create_files=["new.py"],edit_file="legacy.py")
        for query in ["","  ","d:/projects/demo"," ABC-11 ","abc123","add filter","OLD.py",
                      "pending.py","new.py","legacy.py",r"pkg\src.py"]:
            with self.subTest(query=query):
                self.assertTrue(matches(task,query))
        self.assertFalse(matches(dict(history=[dict(reply="secret")]),"secret"))

    def test_project_and_paging(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            for i in range(23):
                key = str(uuid4())
                data = dict(task_id=key,project=str(folder if i<22 else folder.parent),
                            history=[dict(request="private")],status="review" if i<21 else "accepted")
                (folder/(key+".json")).write_text(json.dumps(data),"utf8")
            (folder/(str(uuid4())+".json")).write_text("{","utf8")
            self.assertEqual(len(list(records(folder,folder))),22)
            first = summaries(folder,folder,"review")
            second = summaries(folder,folder,"review",20)
            self.assertTrue(first["more"])
            self.assertFalse(second["more"])
            self.assertEqual(len({r["task_id"] for r in first["tasks"]+second["tasks"]}),21)
            self.assertNotIn("private",json.dumps(first))
