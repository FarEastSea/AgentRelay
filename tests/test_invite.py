from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock,patch
from uuid import uuid4

import codex_invite
from relay_mcp import Worker


class InviteTests(TestCase):
    def setUp(self):
        self.worker = Worker(Path.cwd())

    @patch("codex_invite.clients.codex_exe",return_value="codex")
    def test_scoped_registration(self,_):
        args = codex_invite.command(Path.cwd())
        self.assertNotIn("exec",args)
        self.assertFalse(any("approval_mode" in arg or "--exercise" in arg for arg in args))
        lab = codex_invite.command(Path.cwd(),True)
        self.assertIn("--ephemeral",lab)
        self.assertEqual(sum("approval_mode" in arg for arg in lab),2)
        self.assertNotIn("add",lab)

    @patch("relay_mcp.acp_client.connect")
    def test_same_worker(self,connect):
        sid = str(uuid4())
        rpc = Mock(side_effect=[dict(sessionId=sid),"ready"])
        connect.return_value.__enter__.return_value = rpc,{}
        worker = self.worker
        with self.assertRaises(ValueError):
            worker.delegate("fix","FIX")
        self.assertEqual(worker.delegate("develop","DEVELOP")["session"],sid)
        with self.assertRaises(ValueError):
            worker.delegate("again","DEVELOP")
        with patch("relay_mcp.acp_client.resume",return_value="fixed") as resume:
            self.assertEqual(worker.delegate("wrong total","FIX")["round"],2)
            self.assertEqual(resume.call_args.args[1],sid)
            self.assertIn("wrong total",resume.call_args.args[3])
        self.assertIsNone(connect.call_args.kwargs["permission"])

    @patch("relay_mcp.acp_client.connect")
    def test_delivery_unknown(self,connect):
        rpc = Mock(side_effect=[dict(sessionId=str(uuid4())),TimeoutError()])
        connect.return_value.__enter__.return_value = rpc,{}
        with self.assertRaises(TimeoutError):
            self.worker.delegate("make change","DEVELOP")
        with self.assertRaisesRegex(ValueError,"uncertain"):
            self.worker.delegate("try again","FIX")
        connect.assert_called_once()

    def test_limits(self):
        worker = self.worker
        worker.sid = str(uuid4())
        worker.round = 5
        with patch("relay_mcp.acp_client.connect") as conn,patch("relay_mcp.acp_client.resume",return_value="ok"):
            conn.return_value.__enter__.return_value = Mock(),{}
            self.assertEqual(worker.delegate("more","FIX")["round"],6)
        with worker.lock, self.assertRaisesRegex(ValueError,"progress"):
            worker.delegate("more","FIX")

    def test_review_before_fix(self):
        worker = self.worker
        worker.lab = Path.cwd()
        worker.sid = str(uuid4())
        worker.round = 1
        with self.assertRaisesRegex(ValueError,"Inspect"):
            worker.delegate("more","FIX")
