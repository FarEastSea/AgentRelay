"""Real board transactions and fault-injected HTTP transport. No paid calls."""
import base64
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

import office
import shared_project as sp
import project_node as node
import source_cache as transfer
from office_store import Board, Conflict, Denied


class Transfer(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root=Path(root.name).resolve()
        self.profile=self.root/"device.json"
        self.b=Board(self.root/"board.sqlite")
        self.alias={"Dev":"codex"}
        self.a,self.r=[self.b.pair(self.b.pair_code(k),{k:"codex"}) for k in ("Dev","Reviewer")]
        self.people=[next(m["id"] for m in self.b.snapshot()["members"] if m["name"]==n) for n in ("Dev","Reviewer")]
        self.files={"change.py":"x=1","job.py":"assert True","large.txt":"".join(
            chr(97+i)*sp.BLOCK for i in range(20))}
        self.url="http://127.0.0.1"
        office.write_private(self.profile,dict(token=self.a,members=self.alias,url=self.url))

    def start(self,entry="",**extra):
        self.wid=self.b.submit("project","goal",self.people,
            project=dict(files=self.files,write=["change.py"],entry=entry,**extra))
        return self.b.claim(self.a,"worker-key",projects=True,stream=True)

    def fetch(self,j,hashes):
        return sp.fetch_blocks(self.b,self.a,self.wid,j["project"]["head"],hashes,j["lease"])

    def test_single_window_and_token_binding(self):
        j=self.start()
        p=j["project"]
        self.assertNotIn("a"*128,json.dumps(j))
        requested=[]
        def load(ids):
            requested.extend(ids)
            return self.fetch(j,ids)
        with transfer.cache(self.profile,self.a,load) as cache:
            transfer.mount(p,cache)
            self.assertEqual(node.view(p,None)["change.py"]["text"],"x=1")
            self.assertEqual(len(requested),1)
            out=node.view(p,[["large.txt",sp.BLOCK-1]])
            self.assertEqual(out["large.txt"]["text"][:2],"ab")
            self.assertEqual(len(requested),3)
            with self.assertRaises(Denied):
                sp.fetch_blocks(self.b,self.r,self.wid,p["head"],requested,j["lease"])
            with self.assertRaises(Denied):
                self.fetch(j,["0"*64])
            with self.assertRaises(Conflict):
                sp.fetch_blocks(self.b,self.a,self.wid,"wrong",requested,j["lease"])
            self.b.resolve(self.wid,"cancel",0)
            with self.assertRaises(Denied):
                self.fetch(j,requested)

    def test_cache_corruption_repair_and_clear(self):
        j=self.start()
        h=j["project"]["files"]["change.py"][2][0]
        with transfer.cache(self.profile,self.a,lambda ids:self.fetch(j,ids)) as cache:
            cache.ensure([h])
            with cache.db:
                cache.db.execute("UPDATE cache SET value=?",(b"bad",))
            cache.ensure([h])
            self.assertEqual(cache.get(h),b"x=1")
        transfer.clear(self.profile)
        with transfer.cache(self.profile,self.a,lambda ids:{h:base64.b64encode(b"wrong")}) as cache:
            self.assertIsNone(cache.get(h))
            with self.assertRaises(Conflict):
                cache.ensure([h])
            self.assertIsNone(cache.get(h))

    def test_restart_mid_transfer_without_replaying_cli(self):
        self.interrupt(False)

    def test_restart_after_confirmed_read_request(self):
        self.interrupt(True)

    def interrupt(self,after_read):
        self.files["large.txt"]="".join(chr(0x4e00+i)*sp.BLOCK for i in range(20))
        self.wid=self.b.submit("offline","goal",self.people,project=dict(files=self.files,write=["change.py"],entry="" if after_read else "job.py"))
        delivered=set()
        calls=[]
        fail=True
        client=httpx.Client
        def dispatch(req):
            nonlocal fail
            body=json.loads(req.content)
            path=req.url.path
            if path=="/api/claim":
                return httpx.Response(200,json=self.b.claim(self.a,req.headers["Idempotency-Key"],projects=True,stream=True))
            if path.endswith("/blocks"):
                calls.append(body["hashes"])
                if delivered and fail:
                    raise httpx.ReadTimeout("offline")
                self.assertFalse(delivered.intersection(body["hashes"]))
                reply=sp.fetch_blocks(self.b,self.a,self.wid,body["head"],body["hashes"],body["lease"])
                delivered.update(reply)
                return httpx.Response(200,json=reply)
            if path=="/api/renew":
                self.b.renew(self.a,body["id"],body["lease"])
            else:
                self.assertEqual(path,"/api/finish")
                self.b.finish(self.a,body["id"],body["lease"],body["result"],body["failed"],body.get("project"))
            return httpx.Response(200,json={"ok":True})
        def mock(**kw):
            return client(transport=httpx.MockTransport(dispatch),**kw)
        answer=json.dumps(dict(summary="done",edits=[dict(path="change.py",old="1",new="2")]))
        replies=[json.dumps(dict(read=[["large.txt",sp.BLOCK*15]])),answer] if after_read else [answer]
        with patch("httpx.Client",side_effect=mock),patch("team.ask",side_effect=replies) as ask,patch(
                "isolated_run.execute",return_value=dict(code=0,output="ok")),patch("source_cache.time.sleep"):
            with self.assertRaises(httpx.ReadTimeout):
                office.worker(self.url,self.profile,self.alias,1,30,projects=True)
            self.assertEqual(ask.call_count,int(after_read))
            self.assertTrue(Path(str(self.profile)+".claim").exists())
            fail=False
            self.b=Board(self.b.path)
            self.assertEqual(office.worker(self.url,self.profile,self.alias,1,30,projects=True),1)
            self.assertEqual(ask.call_count,len(replies))
            self.assertFalse(Path(str(self.profile)+".claim").exists())
            self.assertEqual(len(delivered),2 if after_read else 22)
            self.assertEqual(self.b.claim(self.r,projects=True)["project"]["files"]["change.py"],"x=2")

    def test_sync_one_new_block_only_and_offline_undo(self):
        self.files["change.py"]="a"*sp.BLOCK+"x=1"
        j=self.start()
        for token,job,decision in [(self.a,j,"submit"),(self.r,None,"approve")]:
            job=job or self.b.claim(token,projects=True,stream=True)
            report=dict(base=job["project"]["head"],changes={} if token==self.r else {
                "change.py":"a"*sp.BLOCK+"x=2"},test=None,decision=decision)
            self.b.finish(token,self.wid,job["lease"],"ok",project=report)
        self.b.resolve(self.wid,"accept",2)
        p=sp.accepted(self.b,self.a,self.wid,True)
        checkout=self.root/"project"
        checkout.mkdir()
        for k,v in self.files.items():
            (checkout/k).write_bytes(v.encode())
        sent=[]
        def fetch(ids):
            sent.extend(ids)
            return sp.fetch_blocks(self.b,self.a,self.wid,p["head"],ids)
        receipt=self.root/"receipt.json"
        with transfer.cache(self.profile,self.a,fetch) as cache:
            delta=node.incremental(checkout,p,["change.py"],cache)
        self.assertEqual(len(sent),1)
        self.assertNotIn("large.txt",delta["files"])
        node.synchronize(checkout,delta,["change.py"],receipt=receipt)
        self.assertLess(receipt.stat().st_size,200000)
        transfer.clear(self.profile)
        node.synchronize(checkout,json.loads(receipt.read_text())["project"],["change.py"],True,receipt)
        self.assertEqual((checkout/"change.py").read_text(),self.files["change.py"])

    def test_filtered_tests_and_transient_retry(self):
        j=self.start("job.py",test_files=[])
        used=[]
        def load(ids):
            used.extend(ids)
            return self.fetch(j,ids)
        def execute(files,entry):
            self.assertEqual(set(dict(files)),{"job.py","change.py"})
            return dict(code=0,output="ok")
        with patch("team.ask",return_value='{"summary":"done","edits":[]}'),patch("isolated_run.execute",side_effect=execute):
            self.assertFalse(office.stream_job(j,self.profile,self.a,load)[1])
        self.assertEqual(len(used),2)
        statuses=iter([503,429,200,403])
        with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(next(statuses),json={}))) as c,patch(
                "source_cache.time.sleep") as delay:
            self.assertEqual(transfer.request(c,"GET",self.url),{})
            self.assertEqual(delay.call_count,2)
            with self.assertRaises(httpx.HTTPStatusError):
                transfer.request(c,"GET",self.url)
            self.assertEqual(delay.call_count,2)

    def test_disjoint_insertions_and_overlap(self):
        self.assertEqual(sp.merge_changes("A\nB\nC\n",["X\nA\nB\nC\nY\n","A\nb\nC\n"]),"X\nA\nb\nC\nY\n")
        self.assertIsNone(sp.merge_changes("return 10",["return 11","return 20"]))

    def test_legacy_snapshot_still_usable(self):
        self.start()
        old=dict(files=self.files,entry="",write=["change.py"])
        with self.b.tx() as db:
            db.execute("UPDATE shared_projects SET original=?,head=? WHERE work=?",
                       (json.dumps(old),sp.stamp(self.files),self.wid))
        j=self.b.claim(self.a,"worker-key",projects=True,stream=True)
        self.assertNotIn("stream",j["project"])
        self.b.finish(self.a,self.wid,j["lease"],"ok",project=dict(base=j["project"]["head"],
            edits=[dict(path="change.py",old="x=1",new="x=3")],decision="submit",test=None))
        next_job=self.b.claim(self.r,projects=True,stream=True)
        self.assertEqual(next_job["project"]["files"]["change.py"],"x=3")

    def test_archive_stream_current_and_binary_equivalence(self):
        import io,zipfile
        self.files["large.txt"]="中文🙂\r\n"*55000
        self.start()
        with self.b.tx() as db:
            data=sp.snapshot(db,self.wid,True)
        archive=b"".join(sp.archive_chunks(self.b.path,self.wid,data))
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            self.assertEqual({name:z.read(name).decode() for name in z.namelist()},self.files)

    def test_read_retry_before_first_call_keeps_lease_marker(self):
        j=self.start()
        def begin():
            self.fail("Do not remove claim before loading initial windows")
        def offline(ids):
            raise httpx.ConnectTimeout("offline")
        with self.assertRaises(httpx.ConnectTimeout),patch("team.ask") as ask:
            office.stream_job(j,self.profile,self.a,offline,begin)
        ask.assert_not_called()
        again=self.b.claim(self.a,"worker-key",projects=True,stream=True)
        self.assertEqual(again["lease"],j["lease"])

    def test_invalid_dependencies_cannot_expand_scope(self):
        with self.assertRaises(Conflict):
            self.start("job.py",test_files=["not-authorized.py"])
        self.assertFalse(self.b.snapshot()["tasks"])

    def test_unconfirmed_cli_interruption_is_not_replayed(self):
        job=self.start()
        claim=Path(str(self.profile)+".claim")
        office.write_private(claim,dict(binding="test",key="worker-key"))
        def dispatch(req):
            body=json.loads(req.content)
            if req.url.path.endswith("/blocks"):
                return httpx.Response(200,json=self.fetch(job,body["hashes"]))
            self.assertEqual(req.url.path,"/api/renew")
            self.b.renew(self.a,body["id"],body["lease"])
            return httpx.Response(200,json={"ok":True})
        with httpx.Client(base_url=self.url,transport=httpx.MockTransport(dispatch)) as c,patch(
                "team.ask",side_effect=SystemExit(9)) as ask:
            with self.assertRaises(SystemExit):
                office.with_heartbeat(c,job,transfer=(self.profile,self.a,claim))
            ask.assert_called_once()
        self.assertFalse(claim.exists())
        self.assertIsNone(Board(self.b.path).claim(self.a,"fresh-key",projects=True,stream=True))
