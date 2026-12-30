import json
import os
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

import client_links
import team


class TeamTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name).resolve()
        self.enterContext(patch.dict(os.environ,AGENTRELAY_HOME=str(self.p/"data")))
        self.f = self.p/"calc.py"
        self.f.write_bytes(b"rate=1\r\n")

    def link(self,name,action):
        return client_links.link(name,action,profile=self.p,home=self.p/"data")

    def test_round_trip(self):
        for name,rel in client_links.PATHS.items():
            path = self.p/rel
            path.parent.mkdir(parents=True)
            for raw in (None,b'{}', b' \r\n{"other":[1]}',b'\xef\xbb\xbf{"mcpServers": { "demo":{} \r\n }}'):
                if raw is not None:
                    path.write_bytes(raw)
                self.assertEqual(self.link(name,"enable"),"enabled")
                self.assertEqual(self.link(name,"enable"),"enabled")
                self.assertEqual(self.link(name,"disable"),"disabled")
                self.assertEqual(path.read_bytes() if path.exists() else None,raw)

    def test_conflict_and_later_user_changes(self):
        name = "WorkBuddy"
        path = self.p/client_links.PATHS[name]
        path.parent.mkdir()
        self.link(name,"enable")
        obj = json.loads(path.read_bytes())
        obj["mcpServers"]["user"] = {}
        path.write_text(json.dumps(obj))
        self.link(name,"disable")
        self.assertEqual(json.loads(path.read_bytes()),{"mcpServers":{"user":{}}})
        self.link(name,"enable")
        obj["mcpServers"]["agentrelay"]["command"]="custom"
        path.write_text(json.dumps(obj))
        with self.assertRaises(ValueError):
            self.link(name,"disable")
        self.assertEqual(json.loads(path.read_bytes()),obj)

    def proposal(self,a,b):
        return json.dumps({"edits":{"calc.py":[dict(Target=str(a),Replacement=str(b))]}})

    @patch("team.ask")
    def test_handoff(self,ask):
        ask.side_effect=[self.proposal(1,2),"wrong rate\nFIX",self.proposal(2,7),"ok\nPASS"]
        key=team.run(self.p,"DEVELOP","codex","stage",edit_files=["calc.py"])["task_id"]
        def step(action,agent=""):
            return team.run(self.p,action,agent,"final",key)
        with self.assertRaises(ValueError):
            step("REVIEW","codex")
        step("REVIEW","workbuddy")
        with self.assertRaises(ValueError):
            step("DONE")
        step("FIX")
        self.assertEqual(ask.call_args.args[1],"codex")
        self.assertIn("wrong rate",ask.call_args.args[2])
        self.assertEqual(self.f.read_bytes(),b"rate=7\r\n")
        step("REVIEW","antigravity")
        self.f.write_bytes(b"rate=8")
        with self.assertRaises(ValueError):
            step("DONE")
        self.f.write_bytes(b"rate=7\r\n")
        self.assertEqual(step("DONE")["status"],"accepted")

    @patch("team.ask")
    def test_invalid_proposal(self,ask):
        obj=json.loads(self.proposal(1,2))
        obj["edits"]["other.py"]=[]
        ask.return_value=json.dumps(obj)
        with self.assertRaises(ValueError):
            team.run(self.p,"DEVELOP","antigravity","update",edit_files=["calc.py"])
        self.assertEqual(self.f.read_bytes(),b"rate=1\r\n")
