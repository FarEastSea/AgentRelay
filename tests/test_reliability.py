import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock,patch

import clients
import codex_rpc
import desktop
from relay_mcp import exact_edit
import relay
import sessions


class ReliabilityTests(unittest.TestCase):
    def test_uncertain_delivery(self):
        cfg = dict(roles=["a","b"],goal="test")
        disk = []
        def save(history):
            disk.append(json.dumps([cfg,history]))
        call = Mock(side_effect=TimeoutError())
        with patch("builtins.print"), self.assertRaises(TimeoutError):
            relay.relay(cfg,[],save,call,1)
        cfg,history = json.loads(disk[-1])
        self.assertEqual(cfg["pending"],{"agent":"agy","turn":1})
        with patch("builtins.print"), self.assertRaises(ValueError):
            relay.relay(cfg,history,save,call,1)
        call.assert_called_once()

    def test_pause_before_next_delivery(self):
        cfg = dict(roles=["a","b"],goal="test")
        history = []
        with patch("builtins.print"):
            self.assertEqual(relay.relay(cfg,history,lambda _:None,lambda *_:"NEXT",1,
                                         lambda:"Paused" if history else None),"Paused")
        self.assertEqual(len(history),1)
        self.assertNotIn("pending",cfg)
        self.assertEqual(relay.next_stage([dict(agent="codex",reply="FIX")],["agy","codex"]),0)

    def test_filtered_rollouts(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            db = sqlite3.connect(folder/"state_5.sqlite")
            db.execute("create table threads(id,cwd,rollout_path,source,archived,updated_at)")
            for i,source in enumerate(["vscode",'{"subagent":{}}',"cli"]):
                path = folder/f"{i}.jsonl"
                Path(str(path)+".zst").touch()
                db.execute("insert into threads values(?,?,?,?,?,0)",(str(i),tmp,str(path),source,int(i==2)))
            db.commit()
            db.close()
            self.assertEqual(list(sessions.codex_sessions(folder,folder)),[("0",tmp)])

    @unittest.skipUnless(os.name=="nt","Windows paths")
    def test_windows_paths(self):
        path = Path.cwd()
        for value in ["\\\\?\\"+str(path),"/"+path.as_posix(),"/"+path.as_posix().replace(":","%3A")]:
            self.assertEqual(desktop.local_path(value),path)
        self.assertIsNone(desktop.local_path("//server/share"))

    def test_codex_status_and_matching_turn(self):
        def events(status):
            yield json.dumps(dict(method="item/completed",params=dict(threadId="a",turnId="b",
                             item=dict(type="agentMessage",text="DONE"))))
            yield json.dumps(dict(method="turn/completed",params=dict(threadId="a",turn=dict(id="b",status=status))))
        self.assertEqual(codex_rpc.completed(events("completed"),"a","b"),"DONE")
        for status,tid in [("failed","b"),("interrupted","b"),("completed","c")]:
            with self.assertRaises(ValueError):
                codex_rpc.completed(events(status),"a",tid)

    def test_edit_scope(self):
        with tempfile.TemporaryDirectory() as tmp,patch("builtins.print"):
            path = Path(tmp)/"price.json"
            path.write_text('{"units": 1, "total": 0}',"utf8")
            args = dict(Path=str(path),Target='"units": 1',Replacement='"units": 3')
            tool = dict(name="edit_file",kind="edit",rawInput=args)
            self.assertTrue(exact_edit(tool,path,0))
            self.assertFalse(exact_edit(tool,path,2))
            self.assertFalse(exact_edit(dict(tool,name="shell"),path,0))
            args["Path"] = str(path.parent/"other")
            self.assertFalse(exact_edit(tool,path,0))

    def test_desktop_settling_only_when_unloaded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = sqlite3.connect(root/"conversation_summaries.db")
            try:
                db.execute("create table conversation_summaries(conversation_id,status,not_fully_idle,killed,workspace_uris)")
                db.execute("insert into conversation_summaries values(1,'',0,0,?)",(json.dumps([root.as_uri()]),))
                db.commit()
                def finish(_):
                    db.execute("update conversation_summaries set status='CASCADE_RUN_STATUS_IDLE'")
                    db.commit()
                with patch("desktop.time.sleep",side_effect=finish) as wait:
                    desktop.require_idle(1,root,root,settling=True)
                wait.assert_called_once()
                db.execute("update conversation_summaries set status='RUNNING'")
                db.commit()
                with patch("desktop.time.sleep") as wait,self.assertRaises(ValueError):
                    desktop.require_idle(1,root,root,settling=True)
                wait.assert_not_called()
            finally:
                db.close()

    def test_no_approval_for_unrelated_request(self):
        msg = json.dumps(dict(id=1,method="item/commandExecution/requestApproval",params={}))
        with self.assertRaises(ValueError):
            codex_rpc.completed([msg],"a","b")

    @patch("codex_rpc.server")
    def test_manual_takeover(self,server):
        request = Mock(return_value=dict(thread=dict(id="a",cwd=str(Path.cwd()),
                       status=dict(type="idle"),turns=[dict(id="changed",status="completed")])))
        server.return_value.__enter__.return_value = request,[]
        with self.assertRaisesRegex(ValueError,"takeover"):
            codex_rpc.invoke(dict(codex_id="a",codex_last_turn="previous",project="."),"test")
        request.assert_called_once()

    def test_workbuddy_external_change(self):
        from uuid import uuid4
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,WORKBUDDY_HOME=tmp):
            root = Path(tmp)/"projects"
            root.mkdir()
            sid = str(uuid4())
            f = root/(sid+".jsonl")
            f.write_text('{}\n'+json.dumps(dict(sessionId=sid,cwd=tmp))+'\n',"utf8")
            cfg = dict(workbuddy_id=sid,project=tmp)
            self.assertEqual(clients.verify_workbuddy(cfg),f.resolve(strict=True))
            with f.open("a") as stream:
                stream.write("{}\n")
            with self.assertRaisesRegex(ValueError,"externally"):
                clients.verify_workbuddy(cfg)

    def test_version_selection(self):
        self.assertEqual(clients.newest(["5.9.3","5.13.2","5.9.11"]),"5.13.2")

    def test_workbuddy_false_success(self):
        from subprocess import CompletedProcess
        for stdout,stderr in [("", "Authentication required"),(json.dumps(dict(
                is_error=True,errors=["401 Unauthorized"],session_id="abc")),"")]:
            with self.assertRaisesRegex(ValueError,"authentication"):
                clients.workbuddy_result(CompletedProcess([],0,stdout,stderr))
        with self.assertRaises(ValueError):
            clients.workbuddy_result(CompletedProcess([],0,'{"sessionId":"a","result":"  "}'))

    @patch("desktop.history_revision",side_effect=[[100,1],[100,1],[110,2]])
    def test_desktop_takeover(self,revision):
        cfg = dict(agy_id="test")
        desktop.check_revision(cfg)
        desktop.check_revision(cfg)
        with self.assertRaisesRegex(ValueError,"takeover"):
            desktop.check_revision(cfg)

    def test_codebuddy_history_array(self):
        from subprocess import CompletedProcess
        def parse(events):
            return clients.workbuddy_result(CompletedProcess([],0,json.dumps(events)),"test")
        old = dict(type="message",sessionId="test",role="assistant",content="stale")
        final = dict(type="result",session_id="test",subtype="success",result="fresh")
        self.assertEqual(parse([old,dict(type="file-history-snapshot"),final]),("test","fresh"))
        for events in [[],[old],[final,old],[final,final],[dict(old,sessionId="other"),final],
                       [old,dict(final,is_error=True)],[old,dict(final,session_id="wrong")]]:
            with self.assertRaises(ValueError):
                parse(events)

    @patch("clients.shutil.which",return_value="global-codebuddy")
    def test_cli_and_history_selected_together(self,which):
        with patch.dict(os.environ,{"USERPROFILE":str(Path.home()),"HOME":str(Path.home())},clear=True):
            self.assertEqual(clients.workbuddy_cmd(),["global-codebuddy"])
            self.assertEqual(clients.workbuddy_home(),Path.home()/".codebuddy")
            self.assertNotIn("CODEBUDDY_HOST",clients.workbuddy_env())
            os.environ["WORKBUDDY_INSTALL"]="desktop"
            self.assertIsNone(clients.standalone_cli())
            self.assertEqual(clients.workbuddy_home(),Path.home()/".workbuddy")
            os.environ["WORKBUDDY_EXE"]="explicit"
            self.assertEqual(clients.workbuddy_cmd(),["explicit"])
