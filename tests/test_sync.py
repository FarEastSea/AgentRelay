import io
import json
from pathlib import Path
import unittest
from unittest.mock import Mock
import desktop
import follow
import codex_rpc
import codex_ws


class SyncTests(unittest.TestCase):
    def test_partial_append(self):
        row = dict(type="message",role="assistant",sessionId="x",content=[dict(type="output_text",text="ok")])
        stream = io.BytesIO(json.dumps(row).encode())
        def read():
            return list(follow.updates(stream,"workbuddy","x",Path.cwd()))
        self.assertEqual(read(),[])
        stream.seek(0,2)
        stream.write(b"\n")
        stream.seek(0)
        self.assertEqual(read(),[("assistant","ok")])
        self.assertEqual(read(),[])

    def test_codex_completed(self):
        data = dict(type="item_completed",thread_id="x",item=dict(type="AgentMessage",content=[dict(type="Text",text="ok")]))
        row = dict(type="event_msg",payload=data)
        self.assertEqual(follow.message("codex","x",row,Path.cwd()),("assistant","ok"))
        with self.assertRaises(ValueError):
            follow.message("codex","y",row,Path.cwd())

    def test_stale_index(self):
        db,file = Mock(),Mock()
        file.open.return_value = io.BytesIO(b'{"type":"USER_INPUT","step_index":14}\n{"step_index":16}\n')
        db.execute.return_value.fetchone.return_value = (14,11)
        with self.assertRaisesRegex(ValueError,"history mismatch"):
            desktop.check_export(db,"x",file)

    def test_live_busy(self):
        rpc = Mock(return_value=dict(thread=dict(id="x",cwd=str(Path.cwd()),status=dict(type="active"),turns=[])))
        with self.assertRaisesRegex(ValueError,"active"):
            codex_rpc.check_thread(rpc,dict(project=".",codex_id="x"))

    def test_ping_between_fragments(self):
        proc = Mock(stdout=io.BytesIO(b"\x01\x01a\x89\x01p\x80\x01b\x88\x00"),stdin=io.BytesIO())
        self.assertEqual(list(codex_ws.Proxy(proc)),["ab"])
        self.assertEqual(proc.stdin.getvalue()[:2],b"\x8a\x81")

    def test_proxy_masked_server(self):
        proc = Mock(stdout=io.BytesIO(b"\x81\x80"))
        with self.assertRaises(ValueError):
            list(codex_ws.Proxy(proc))
