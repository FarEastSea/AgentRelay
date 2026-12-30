import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from uuid import uuid4
from pathlib import Path
import sqlite3
import sessions


class Checks(unittest.TestCase):
    def test_index(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            file = root/"history"
            file.touch()
            db = sqlite3.connect(root/"state_5.sqlite")
            db.execute("create table threads(id,cwd,rollout_path,archived,updated_at)")
            for name, path, archived in [("ok",file,0),("old",file,1),("lost",root/"lost",0)]:
                db.execute("insert into threads values(?,?,?,?,0)",(name,d,str(path),archived))
            db.commit()
            db.close()
            self.assertEqual(list(sessions.codex_sessions(root,root)),[("ok",d)])
            self.assertEqual(list(sessions.codex_sessions(root.parent,root)),[])

    def test_ids(self):
        sid = str(uuid4())
        self.assertEqual(sessions.parse_ids("title "+sid),set())
        self.assertEqual(sessions.parse_ids(sid+"  1MB"),{sid})

    @patch("sessions.subprocess.run")
    @patch("sessions.agy_sessions",return_value=set())
    @patch("sessions.codex_sessions",return_value=[("c",".")])
    def test_missing(self, codex, agy, run):
        cfg = dict(project=".",codex_id="c",agy_id="a")
        with self.assertRaises(ValueError):
            sessions.check(cfg)
        run.assert_not_called()
        agy.return_value = {"a"}
        sessions.check(cfg)
        self.assertEqual(run.call_args.args[0][-3:],["exec","resume","--help"])


class ACPTests(unittest.TestCase):
    def test_direct_probe(self):
        from acp_client import resume
        from unittest.mock import Mock
        rpc = Mock(return_value={})
        resume(rpc, "test", ".", probe=True)
        self.assertEqual([c.args[0] for c in rpc.call_args_list], ["session/resume"])
        with self.assertRaises(ValueError):
            resume(rpc, "test", ".", "message", probe=True)
        self.assertEqual(rpc.call_count, 1)

    def test_project_and_id(self):
        from acp_client import resume
        from unittest.mock import Mock
        for sid, cwd in [("other", "."), ("test", "..")]:
            rpc = Mock(return_value={"sessions":[dict(sessionId=sid,cwd=cwd)]})
            with self.assertRaises(ValueError):
                resume(rpc, "test", ".", "message")
            self.assertEqual(rpc.call_count, 1)

    def test_transport(self):
        import sys
        import acp_client
        server = """
import sys,json
for line in sys.stdin:
    m=json.loads(line)
    result={"initialize":{"agentCapabilities":{"sessionCapabilities":{"resume":{}}}},
            "session/list":{"sessions":[{"sessionId":"test","cwd":__import__("os").getcwd()}]},
            "session/resume":{}, "session/prompt":{"stopReason":"end_turn"}}[m["method"]]
    if m["method"]=="session/prompt":
        for t in ["ok", " DONE"]:
            print(json.dumps(dict(method="session/update",params=dict(sessionId="test",
                update=dict(sessionUpdate="agent_message_chunk",content=dict(type="text",text=t))))))
    print(json.dumps(dict(id=m["id"],result=result)),flush=True)
"""
        with acp_client.connect([sys.executable,"-c",server], ".") as (rpc,caps):
            self.assertIn("resume",caps)
            self.assertEqual(acp_client.resume(rpc,"test",".","hi"),"ok DONE")

    def test_global_vs_project(self):
        from io import StringIO
        from contextlib import redirect_stdout
        out = StringIO()
        with redirect_stdout(out):
            sessions.report_matches([dict(sessionId="a",cwd=str(Path.cwd().parent)),
                                     dict(sessionId="b"),dict(sessionId="c",cwd=str(Path.cwd()))],
                                    {"a","b"},Path.cwd())
        self.assertIn("Shared desktop/ACP IDs (all returned): 2", out.getvalue())
        self.assertIn("Shared IDs without absolute cwd: 1", out.getvalue())
        self.assertIn("Shared desktop/ACP IDs in project: 0", out.getvalue())

    def test_marker_local_only(self):
        import sys
        import acp_client
        server = """
import json,sys
for line in sys.stdin:
    m=json.loads(line)
    assert 'Relay-secret' not in line
    if m['method']=='session/load':
        for t in ['Relay-', 'secret']:
            print(json.dumps(dict(method='session/update',params=dict(sessionId='new',update=dict(sessionUpdate='user_message_chunk',content=dict(type='text',text=t))))))
    print(json.dumps(dict(id=m['id'],result={'agentCapabilities':{}})),flush=True)
"""
        with acp_client.connect([sys.executable,"-c",server], ".") as (rpc,_):
            self.assertTrue(rpc("session/load",sessionId="new",history_marker="Relay-secret"))
            self.assertFalse(rpc("session/load",sessionId="new",history_marker="other"))

    @patch("builtins.input",return_value="")
    @patch("sessions.desktop_sessions",side_effect=[[("old","db")],[("old","db"),("a","db"),("b","db")]])
    @patch("acp_client.connect")
    def test_ambiguous(self,connect,desktop,answer):
        with patch("builtins.print"), self.assertRaises(ValueError):
            sessions.test_desktop(Path.cwd())
        connect.assert_not_called()

    @patch("sessions.desktop_sessions",return_value=[("test","antigravity.db")])
    @patch("acp_client.connect")
    def test_desktop_profile(self,connect,desktop):
        from unittest.mock import MagicMock
        rpc = MagicMock(side_effect=[True,{}])
        connect.return_value.__enter__.return_value = (rpc,{"load":{}})
        with patch("builtins.print"):
            sessions.probe_history(Path.cwd(),"test","marker",desktop=True)
        self.assertEqual([x.args[0] for x in rpc.call_args_list],["session/load","session/resume"])
        for call in connect.call_args_list:
            self.assertEqual(call.args[0][-2:],["--app-data-dir","antigravity"])

    @patch("sessions.desktop_sessions",return_value=[("test","antigravity.db")])
    @patch("acp_client.connect")
    @patch("desktop.require_idle")
    def test_verified_turn(self,idle,connect,desktop):
        from unittest.mock import MagicMock
        marker = "Relay-1234567890abcdef"
        rpc = MagicMock(side_effect=[True,{},marker,True,{"sessions":[]}])
        connect.return_value.__enter__.return_value = (rpc,{})
        with patch("builtins.print"):
            sessions.verify_turn(Path.cwd(),"test",marker)
        calls = rpc.call_args_list
        self.assertEqual([c.args[0] for c in calls],["session/load","session/resume","session/prompt","session/load","session/list"])
        self.assertNotIn(marker,str(calls[2]))
        self.assertIn(calls[3].kwargs["history_marker"],str(calls[2]))
        rpc.reset_mock()
        rpc.side_effect = [False]
        with self.assertRaises(ValueError):
            sessions.verify_turn(Path.cwd(),"test",marker)
        self.assertEqual(rpc.call_count,1)

    @patch("acp_client.connect")
    @patch("desktop.require_idle")
    def test_desktop_run(self,idle,connect):
        from unittest.mock import MagicMock
        rpc = MagicMock(side_effect=[{"sessions":[dict(sessionId="test",cwd=str(Path.cwd()))]},{},"DONE"])
        connect.return_value.__enter__.return_value = (rpc,{"resume":{}})
        cfg = dict(project=str(Path.cwd()),agy_id="test",transport="desktop")
        self.assertEqual(sessions.acp_call(cfg,"hello"),"DONE")
        self.assertEqual(idle.call_count, 2)
        self.assertEqual(connect.call_args.args[0][-2:],["--app-data-dir","antigravity"])

    def test_desktop_index(self):
        import desktop, json
        with TemporaryDirectory() as d:
            path = Path(d)
            conn = sqlite3.connect(path/"conversation_summaries.db")
            conn.execute("create table conversation_summaries(conversation_id,workspace_uris)")
            conn.execute("insert into conversation_summaries values (?,?)",("test",json.dumps([path.as_uri().replace(":/",":/",1).replace(":/Users","%3A/Users")])))
            conn.commit()
            conn.close()
            self.assertEqual(desktop.workspace("test",path),path.resolve())
            file = path/"log"
            file.write_bytes(b'{"step_index":1,"input_tokens":3}\n{"step_index":1,"input_tokens":5}\n{"step_index":2')
            self.assertEqual(desktop.usage(file),(1,5,0,0,0))

    @patch("desktop.workspace",return_value=Path.cwd())
    def test_no_cwd(self,index):
        from unittest.mock import MagicMock
        import acp_client
        rpc = MagicMock(side_effect=[{"sessions":[{"sessionId":"test"}]},{}])
        acp_client.resume(rpc,"test",".",desktop_profile=True)
        index.assert_called_once_with("test")
        rpc.side_effect=[{"sessions":[{"sessionId":"test","cwd":str(Path.cwd().parent)}]}]
        with self.assertRaises(ValueError):
            acp_client.resume(rpc,"test",".",desktop_profile=True)
        index.assert_called_once()

    def test_idle_guard(self):
        import desktop,json
        with TemporaryDirectory() as d:
            base = Path(d)
            db = sqlite3.connect(base/"conversation_summaries.db")
            db.execute("create table conversation_summaries(conversation_id,status,not_fully_idle,killed,workspace_uris)")
            for i, (state, busy, killed) in enumerate([("IDLE",0,0),("RUNNING",0,0),("IDLE",1,0),("IDLE",0,1)]):
                db.execute("insert into conversation_summaries values(?,?,?,?,?)",(i,"CASCADE_RUN_STATUS_"+state,busy,killed,json.dumps([base.as_uri()])))
            db.commit()
            db.close()
            desktop.require_idle(0,base,base)
            for i in range(1,5):
                with self.assertRaises(ValueError):
                    desktop.require_idle(i,base,base)
            with self.assertRaises(ValueError):
                desktop.require_idle(0,base.parent,base)

    @patch("desktop.require_idle",side_effect=[None,ValueError("busy")])
    @patch("acp_client.connect")
    def test_busy_before_send(self,connect,idle):
        from unittest.mock import MagicMock
        rpc = MagicMock(side_effect=[{"sessions":[dict(sessionId="test",cwd=str(Path.cwd()))]},{}])
        connect.return_value.__enter__.return_value = (rpc,{"resume":{}})
        with self.assertRaisesRegex(ValueError,"busy"):
            sessions.acp_call(dict(project=str(Path.cwd()),agy_id="test",transport="desktop"),"hello")
        self.assertEqual([c.args[0] for c in rpc.call_args_list],["session/list","session/resume"])
