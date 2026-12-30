import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

import clients
import workbuddy_desktop as wb


class DesktopBridgeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.sid = str(uuid4())
        self.cfg = dict(project=tmp.name,workbuddy_id=self.sid,workbuddy_profile="desktop")
        self.file = self.base/"projects"/"test"/(self.sid+".jsonl")
        self.file.parent.mkdir(parents=True)
        self.user = self.message("user","u","<user_query>old</user_query>")
        self.assistant = self.message("assistant","a","OK","u")
        self.terminal = dict(type="acp-terminal-state",stopReason="end_turn",parentId="a")
        self.write(self.user,self.assistant,self.terminal)
        self.enterContext(patch.dict(os.environ,WORKBUDDY_DESKTOP_HOME=tmp.name,WORKBUDDY_EXE="npm-cli"))

    def message(self,role,key,text,parent=None):
        kind = "input_text" if role=="user" else "output_text"
        return dict(type="message",id=key,role=role,status="completed",parentId=parent,
                    cwd=str(self.base),sessionId=self.sid,content=[dict(type=kind,text=text)])

    def write(self,*rows,mode="w"):
        with self.file.open(mode,encoding="utf8") as stream:
            for row in rows:
                print(json.dumps(row),file=stream)

    def test_profile_isolated(self):
        before = os.getenv("CODEBUDDY_CONFIG_DIR")
        self.assertEqual(clients.workbuddy_env("desktop")["CODEBUDDY_CONFIG_DIR"],str(self.base.resolve()))
        self.assertEqual(os.getenv("CODEBUDDY_CONFIG_DIR"),before)
        self.assertEqual(clients.verify_workbuddy(self.cfg),self.file.resolve(strict=True))

    def test_stop_conditions(self):
        for tail in [[],[dict(self.terminal,stopReason="cancelled")],[self.user],
                     [dict(self.assistant,status="incomplete")],[dict(self.assistant,sessionId="other")],
                     [dict(self.terminal,cwd=str(self.base.parent))],[dict(type="permission")]]:
            self.write(self.user,self.assistant,*tail)
            with self.assertRaises(ValueError):
                wb.snapshot(self.file,self.cfg)
        self.file.write_bytes(b'{"type":')
        with self.assertRaises(ValueError):
            wb.snapshot(self.file,self.cfg)

    def test_verified_turn(self):
        def request(project,prompt,sid,*,profile):
            self.assertEqual((sid,profile),(self.sid,"desktop"))
            self.write(self.message("user","u2",prompt,"a"),dict(type="reasoning",id="r",parentId="u2"),
                       self.message("assistant","a2","done","r"),mode="a")
            return sid,"done"
        with patch("clients.workbuddy_request",side_effect=request):
            self.assertEqual(clients.workbuddy_turn(self.cfg,"test"),"done")
        clients.verify_workbuddy(self.cfg)

    def test_competing_writes(self):
        before = wb.check(self.file,self.cfg)
        for parent,text in [("a","another"),("fork","test")]:
            self.write(self.user,self.assistant,self.terminal,self.message("user","u2",text,parent),
                       self.message("assistant","a2","done","u2"))
            with self.assertRaises(ValueError):
                wb.verify_delivery(self.file,self.cfg,before,"test","done")
        with self.assertRaises(ValueError):
            wb.check(self.file,self.cfg)

    def test_recover_without_resending(self):
        clients.verify_workbuddy(self.cfg)
        self.write(self.message("user","u2","a\r\nb","a"),
                   self.message("assistant","a2","done","u2"),mode="a")
        with patch("clients.workbuddy_request") as send:
            with self.assertRaises(ValueError):
                wb.recover(self.file,self.cfg,"different")
            self.assertEqual(wb.recover(self.file,self.cfg,"a\nb\n"),"done")
            clients.verify_workbuddy(self.cfg)
            with self.assertRaises(ValueError):
                wb.recover(self.file,self.cfg,"a\nb")
            send.assert_not_called()

    def test_reject_broken_reply_lineage(self):
        before = wb.check(self.file,self.cfg)
        self.write(self.message("user","u2","request","a"),
                   self.message("assistant","a2","done","other"),mode="a")
        with self.assertRaises(ValueError):
            wb.verify_delivery(self.file,self.cfg,before,"request","done")

    def test_refuse_rewritten_prefix(self):
        clients.verify_workbuddy(self.cfg)
        self.write(self.user,dict(self.assistant,status="cancelled"),self.terminal,
                   self.message("user","u2","request","a"),self.message("assistant","a2","done","u2"))
        with self.assertRaises(ValueError):
            wb.recover(self.file,self.cfg,"request")

    def test_takeover_before_downstream(self):
        import relay
        clients.verify_workbuddy(self.cfg)
        self.write(self.message("user","u2","manual","a"),mode="a")
        with patch("relay.invoke") as send,self.assertRaises(ValueError):
            relay.guarded_call(self.cfg,[],lambda _:None,send,"codex","audit")
        send.assert_not_called()
        self.assertNotIn("pending",self.cfg)
