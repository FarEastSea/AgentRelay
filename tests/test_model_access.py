import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import model_access as access
import individuals
import repository
from initiative import Studio,brief
from office_store import Board,Conflict


class Access(unittest.TestCase):
    def setUp(self):
        root=self.enterContext(tempfile.TemporaryDirectory())
        self.b=Board(Path(root)/"office.db")
        self.s=Studio(self.b)
        self.team=["codex","antigravity"]
        self.token=self.b.pair(self.b.pair_code("test"),dict(zip(self.team,self.team)))
        self.s.change("start",self.token,self.team,mode="living",social=True,hold=True,
                      files={"file.py":"secret=123"},budget=8)
        self.room=self.s.snapshot()["projects"][0]["id"]

    def grant(self,scope="brief",select=True,version=0,model="offline"):
        access.configure(self.s,self.room,"codex","ollama",model,scope,"check requirements",select,version)

    def test_isolated(self):
        self.grant()
        with self.assertRaises(Conflict):
            self.grant("full")
        self.s.change("resume")
        with patch("repository.context",side_effect=AssertionError):
            ticket,p=self.s.take()
        with self.assertRaises(Conflict):
            self.grant(version=1)
        self.assertNotIn("secret",json.dumps(p))
        self.assertNotIn("file.py",brief(p))
        self.assertIn("check requirements",brief(p))
        self.s.finish(ticket,json.dumps(dict(message="try",files={"a.py":"pass"})))
        s=self.s.snapshot()
        self.assertEqual(s["usage"],{"ollama":1})
        self.assertEqual(s["projects"][0]["revision"],0)
        self.assertEqual(s["projects"][0]["messages"][-1]["action"],"AWAY")

    def test_no_switch(self):
        self.grant("full",False)
        self.s.change("resume")
        ticket,p=self.s.take()
        self.assertNotIn("可选 switch",brief(p))
        self.s.finish(ticket,json.dumps(dict(message="try",switch="ollama")))
        s=self.s.snapshot()
        self.assertFalse(s["projects"][0]["selected"])
        self.assertEqual(s["projects"][0]["messages"][-1]["action"],"AWAY")

    def test_auto_and_revoke(self):
        self.grant("full",False)
        with self.b.tx() as db:
            cfg=individuals.settings(db)
            individuals.update(db,"codex",dict(cfg["profiles"]["codex"],autoselect=True),cfg["version"])
        self.s.change("resume")
        ticket,p=self.s.take()
        self.assertIn("可选 switch",brief(p))
        self.s.finish(ticket,json.dumps(dict(message="ok",switch="ollama")))
        self.s.change("pause")
        s=self.s.snapshot()
        self.assertEqual(s["projects"][0]["selected"]["codex"],"ollama")
        self.grant("off",version=1)
        self.assertFalse(self.s.snapshot()["projects"][0]["selected"])

    def test_follow(self):
        with self.b.tx() as db:
            cfg=individuals.settings(db)
            cfg=individuals.update(db,"codex",dict(cfg["profiles"]["codex"],follow=True),cfg["version"])
            cfg=individuals.update(db,"*",dict(cfg["default"],autoselect=True),cfg["version"])
            self.assertTrue(cfg["profiles"]["codex"]["autoselect"])
            self.assertFalse(cfg["profiles"]["antigravity"]["autoselect"])

    def test_contracts(self):
        for provider,(host,path,key) in access.ENDPOINTS.items():
            with self.subTest(provider=provider),patch.dict(os.environ,{key or "TEST":"synthetic"}),patch(
                "http.client.HTTPSConnection" if key else "http.client.HTTPConnection") as factory:
                client=factory.return_value
                response=client.getresponse.return_value
                response.status=200
                response.read.return_value=b'{"choices":[{"message":{"content":"ok"}}]}'
                self.assertEqual(access.call(provider,"model","hi"),"ok")
                self.assertEqual(factory.call_args.args[0],host if key else "127.0.0.1")
                method,url,body,headers=client.request.call_args.args
                self.assertEqual((method,url),("POST",path))
                self.assertEqual(json.loads(body)["messages"][0]["content"],"hi")
                self.assertEqual("Authorization" in headers,bool(key))
                response.status=302
                with self.assertRaises(RuntimeError):
                    access.call(provider,"model","hi")
                self.assertEqual(client.request.call_count,2)

    def test_reopen(self):
        self.grant()
        self.s.change("stop")
        self.s.change("start",self.token,self.team,mode="living",continue_id=self.room,hold=True)
        p=self.s.snapshot()["projects"][0]
        self.assertNotIn("grants",p)
        self.assertNotIn("selected",p)

    def test_heartbeat_does_not_interrupt_idle_watchers(self):
        with patch("time.time",return_value=2000) as t:
            self.b.claim(self.token)
            v=self.b.version
            for _ in range(15):
                t.return_value+=0.25
                self.b.claim(self.token)
            self.assertEqual(v,self.b.version)
            t.return_value+=.25
            self.b.claim(self.token)
            self.assertNotEqual(v,self.b.version)

    def test_writer(self):
        source="""import repository
from office_store import Conflict
try:
    with repository.writer():
        print("acquired")
except Conflict:
    print("busy")
"""
        def probe():
            env={**os.environ,"PYTHONPATH":str(Path(__file__).resolve().parents[1]/"app")}
            return subprocess.check_output([sys.executable,"-B","-c",source],env=env,text=True,timeout=15).strip()
        with repository.writer():
            self.assertEqual(probe(),"busy")
        self.assertEqual(probe(),"acquired")
