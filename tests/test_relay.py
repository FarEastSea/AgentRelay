import json
from itertools import permutations
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4
import subprocess
import clients
import relay


class RelayTests(unittest.TestCase):
    def test_pairings(self):
        for first,second in permutations(["codex","workbuddy","agy"],2):
            cfg=dict(agents=[second,first],first=first,roles=["build","review"],goal="sample")
            history=[]
            def send(name,cfg,prompt):
                if name==first:
                    return "sample evidence\nNEXT"
                self.assertIn("sample evidence",prompt)
                return "DONE"
            with patch("builtins.print"):
                self.assertEqual(relay.relay(cfg,history,lambda _:None,send,1),"Completed")
            self.assertEqual([h["agent"] for h in history],[first,second])

    def test_lock(self):
        cfg=dict(agy_id=str(uuid4()),codex_id=str(uuid4()))
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with relay.claim(root,cfg):
                with self.assertRaises(ValueError),relay.claim(root,dict(cfg,agy_id=str(uuid4()))):
                    self.fail("shared Codex session not protected")
            with relay.claim(root,cfg):
                pass

    def test_workbuddy_history(self):
        sid=str(uuid4())
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            f=root/(sid+".jsonl")
            f.write_text(json.dumps(dict(sessionId=sid,cwd=d))+"\n","utf8")
            self.assertEqual(list(clients.workbuddy_sessions(root,root)),[(sid,str(root.resolve()))])
            self.assertFalse(list(clients.workbuddy_sessions(root.parent,root)))
            f.write_text(json.dumps(dict(sessionId="different",cwd=d)),"utf8")
            self.assertFalse(list(clients.workbuddy_sessions(root,root)))

    @patch("clients.verify_workbuddy")
    @patch("clients.workbuddy_cmd",return_value=["wb"])
    @patch("clients.codex_exe",return_value="codex")
    def test_cli_handoff(self,*args):
        cfg=dict(agents=["codex","workbuddy"],first="codex",project=".",
                 codex_id="c",workbuddy_id="w",roles=["build","review"],goal="test")
        def run(cmd,**kwargs):
            if cmd[0]=="codex":
                self.assertIn("c",cmd)
                Path(cmd[cmd.index("-o")+1]).write_text("evidence\nNEXT","utf8")
                return subprocess.CompletedProcess(cmd,0,'{"type":"thread.started","thread_id":"c"}')
            self.assertIn("evidence",kwargs["input"])
            self.assertIn("w",cmd)
            return subprocess.CompletedProcess(cmd,0,'{"session_id":"w","result":"DONE"}')
        with patch("subprocess.run",side_effect=run),patch("builtins.print"):
            self.assertEqual(relay.relay(cfg,[],lambda _:None,relay.invoke,1),"Completed")
        with patch("subprocess.run",return_value=subprocess.CompletedProcess([],0,'{"session_id":"wrong","result":"DONE"}')):
            for agent in cfg["agents"]:
                with self.assertRaises(ValueError):
                    relay.invoke(agent,cfg,"test")

    def test_three_way(self):
        cfg=dict(agents=["workbuddy","agy","codex"],first="workbuddy",
                 roles=["plan","build","review"],goal="test")
        for route,expected in [("FIX",["agy","codex"]),("REPLAN",["workbuddy","agy","codex"])]:
            history=[]
            responses=iter(["scope\nNEXT","changes\nNEXT","defect\n"+route])
            def call(name,cfg,prompt):
                if name=="codex":
                    self.assertIn("scope",prompt)
                    self.assertIn("changes",prompt)
                return next(responses)
            with patch("builtins.print"):
                self.assertIn("budget",relay.relay(cfg,history,lambda _:None,call,1))
                responses=iter((["new scope\nNEXT"] if route=="REPLAN" else [])+["new changes\nNEXT","DONE"])
                self.assertEqual(relay.relay(cfg,history,lambda _:None,call,1),"Completed")
            self.assertEqual([h["agent"] for h in history[3:]],expected)

    def test_pause_and_early_completion(self):
        order=["workbuddy","agy","codex"]
        for name,status,index in [("workbuddy","DONE",0),("agy","PAUSE",1),("codex","PAUSE",2),
                                  ("codex","DONE",None),("agy","REPLAN",0)]:
            self.assertEqual(relay.next_stage([dict(agent=name,reply=status)],order),index)

    def test_three_orders(self):
        for order in permutations(["workbuddy","agy","codex"]):
            cfg=dict(agents=list(order),first=order[0],roles=["a","b","c"],goal="g")
            history=[]
            with patch("builtins.print"):
                result=relay.relay(cfg,history,lambda _:None,lambda a,*_: "DONE" if a==order[-1] else "NEXT",1)
            self.assertEqual(result,"Completed")
            self.assertEqual([x["agent"] for x in history],list(order))
