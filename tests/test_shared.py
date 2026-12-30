from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json

from office_store import Board, Conflict, Denied
from project_node import synchronize
import shared_project as shared


class Sharing(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.b=b=Board(self.root/"state.db")
        self.a,self.r,self.other=[b.pair(b.pair_code(k),{k:"codex"}) for k in ("author","reviewer","unrelated")]
        members={m["name"]:m["id"] for m in b.snapshot()["members"]}
        self.team=[members["author"],members["reviewer"]]
        self.src=dict(files={"a.py":"x=1","test.py":"assert True"},write=["a.py","b.py"],entry="test.py")
        self.wid=b.submit("alpha","test",self.team,project=self.src,retries=1)

    def claim(self,token):
        return self.b.claim(token,projects=True)

    def report(self,job,changes,decision="submit",code=0):
        return dict(base=job["project"]["head"],changes=changes,decision=decision,test=dict(code=code,output="evidence"))

    def done(self,token,job,report):
        self.b.finish(token,self.wid,job["lease"],"feedback",project=report)

    def task(self):
        return self.b.snapshot()["tasks"][0]

    def approve(self):
        a=self.claim(self.a)
        self.done(self.a,a,self.report(a,{"a.py":"x=2","b.py":"y=3"}))
        r=self.claim(self.r)
        self.done(self.r,r,self.report(r,{},"approve"))
        self.b.resolve(self.wid,"accept",self.task()["version"])
        return shared.accepted(self.b,self.a,self.wid)

    def test_opt_in_replay_scope_and_stale(self):
        self.assertIsNone(self.b.claim(self.a))
        j=self.b.claim(self.a,"claim-key",projects=True)
        self.assertEqual(self.b.claim(self.a,"claim-key",projects=True),j)
        for changes in ({"test.py":"x=1"},{"../a.py":""},{"B.py":"y=1"}):
            with self.assertRaises(Conflict):
                self.done(self.a,j,self.report(j,changes))
        report=self.report(j,{"a.py":"x=2"})
        with self.assertRaises(Conflict):
            self.done(self.a,j,dict(report,base="stale"))
        self.done(self.a,j,report)
        self.done(self.a,j,report)
        with self.assertRaises(Conflict):
            self.done(self.a,j,dict(report,changes={}))
        r=self.claim(self.r)
        self.assertEqual(r["project"]["files"]["a.py"],"x=2")
        with self.assertRaises(Conflict):
            self.done(self.r,r,self.report(r,{"a.py":"x=3"},"approve"))
        with self.assertRaises(Denied):
            shared.accepted(self.b,self.r,self.wid)
        self.assertEqual(len(r["project"]["rounds"]),1)

    def test_automatic_rework_budget_and_test_gate(self):
        for i in range(2):
            a=self.claim(self.a)
            if i:
                self.assertIn("feedback",a["feedback"])
                self.assertEqual(a["project"]["files"]["a.py"],"x=2")
            self.done(self.a,a,self.report(a,{"a.py":"x="+str(i+2)},code=i))
            r=self.claim(self.r)
            self.done(self.r,r,self.report(r,{},"approve" if i else "revise"))
        self.assertEqual(self.task()["state"],"delivered")
        self.assertEqual(self.task()["retries"],0)
        with self.assertRaises(Conflict):
            self.b.resolve(self.wid,"accept",self.task()["version"])
        self.b.resolve(self.wid,"revise",self.task()["version"],feedback="check")
        self.approve()

    def test_sync_conflict_undo_and_idempotent_retry(self):
        release=self.approve()
        dest=self.root/"project"
        dest.mkdir()
        receipt=self.root/"receipt.json"
        for name,text in release["original"].items():
            (dest/name).write_text(text)
        def apply(undo=False):
            return synchronize(dest,release,self.src["write"],undo,receipt)
        with self.assertRaises(Conflict):apply(True)
        with self.assertRaises(Conflict):synchronize(dest,release,["a.py"])
        (dest/"b.py").write_text("local")
        with self.assertRaises(Conflict):apply()
        self.assertEqual((dest/"a.py").read_text(),"x=1")
        (dest/"b.py").unlink()
        self.assertEqual(set(apply()),{"a.py","b.py"})
        self.assertEqual(apply(),[])
        (dest/"a.py").write_text("new")
        with self.assertRaises(Conflict):apply(True)
        self.assertTrue((dest/"b.py").exists())
        (dest/"a.py").write_text("x=2")
        apply(True)
        self.assertFalse((dest/"b.py").exists())
        self.assertFalse(receipt.exists())
        self.assertEqual((dest/"a.py").read_text(),"x=1")

    def test_revocation_and_unrelated_device(self):
        self.approve()
        with self.assertRaises(Denied):shared.accepted(self.b,self.other,self.wid)
        with self.b.tx() as db:
            did=self.b.device(db,self.a)
        self.b.revoke(did)
        with self.assertRaises(Denied):shared.accepted(self.b,self.a,self.wid)
        self.assertEqual(shared.accepted(self.b,self.r,self.wid)["files"]["a.py"],"x=2")

    def test_failed_second_replace_rolls_back_and_replays(self):
        import repository
        release=self.approve()
        dest=self.root/"copy"
        dest.mkdir()
        for name,text in release["original"].items():
            (dest/name).write_text(text)
        receipt=self.root/"checkpoint.json"
        original=repository.write_file
        def replace(repo,name,old,new):
            if name=="b.py":raise OSError("temporary write failure")
            return original(repo,name,old,new)
        with patch.object(repository,"write_file",side_effect=replace),self.assertRaises(OSError):
            synchronize(dest,release,self.src["write"],receipt=receipt)
        self.assertEqual((dest/"a.py").read_text(),"x=1")
        self.assertFalse((dest/"b.py").exists())
        self.assertTrue(receipt.exists())
        self.assertEqual(synchronize(dest,release,self.src["write"],receipt=receipt),["a.py","b.py"])

    def test_receipt_does_not_undo_preexisting_identical_content(self):
        release=self.approve()
        dest=self.root/"already"
        dest.mkdir()
        for name,text in release["files"].items():
            (dest/name).write_text(text)
        receipt=self.root/"checkpoint.json"
        for undo in [False,True]:
            self.assertEqual(synchronize(dest,release,self.src["write"],undo,receipt),[])
        self.assertEqual((dest/"b.py").read_text(),"y=3")

    def test_node_revoked_mid_delivery(self):
        job=self.claim(self.a)
        with self.b.tx() as db:did=self.b.device(db,self.a)
        self.b.revoke(did)
        with self.assertRaises(Denied):
            self.done(self.a,job,self.report(job,{"a.py":"x=2"}))
        with self.b.tx() as db:
            self.assertEqual(shared.snapshot(db,self.wid)["files"],self.src["files"])
        self.assertIsNone(self.claim(self.r))

    def test_bad_scopes(self):
        for name in (".env","../x.py","test.py","device.json","B.py","a.py/z.py","con.txt","secret.yml","D:/a.py"):
            with self.assertRaises(Conflict):
                shared.validate(dict(self.src,write=self.src["write"]+[name]))
        with self.assertRaises(Conflict):
            self.b.submit("alpha","test",self.team,project=self.src,retries=0)

    def test_isolated_failure_no_publication(self):
        a=self.claim(self.a)
        with patch("team.ask",return_value=json.dumps(dict(summary="bad",edits=[dict(path="test.py",old="True",new="False")]))):
            import office
            result,failed=office.execute(a)
        self.assertTrue(failed)
        self.b.finish(self.a,self.wid,a["lease"],result,failed)
        self.assertEqual(self.task()["state"],"inspect")
        self.assertIsNone(self.claim(self.r))
        with self.b.tx() as db:
            self.assertEqual(shared.snapshot(db,self.wid)["files"],self.src["files"])


    def parallel(self):
        self.b.resolve(self.wid,"cancel",0)
        extra=next(m["id"] for m in self.b.snapshot()["members"] if m["name"]=="unrelated")
        self.wid=self.b.submit("parallel","pair",[self.team[0],extra,self.team[1]],
                               project=dict(self.src,developers=2))
        self.plan()

    def plan(self):
        lead=self.claim(self.a)
        self.assertEqual(lead["project"]["phase"],"plan")
        self.done(self.a,lead,dict(base=lead["project"]["head"],tasks=["change x","change y"]))

    def branch(self,token,job,changes):
        self.b.finish(token,job["id"],job["lease"],"summary",project=self.report(job,changes))

    def parent(self):
        return next(t for t in self.b.snapshot()["tasks"] if t["id"]==self.wid)

    def test_parallel_same_line_conflict_resolve_and_replan(self):
        self.parallel()
        self.assertIsNone(self.b.claim(self.other))
        a=self.claim(self.a)
        b=self.claim(self.other)
        self.assertEqual(a["project"]["head"],b["project"]["head"])
        self.branch(self.other,b,{"a.py":"x=3","b.py":"ok"})
        self.assertIsNone(self.claim(self.r))
        self.branch(self.a,a,{"a.py":"x=2"})
        self.branch(self.a,a,{"a.py":"x=2"})
        merge=self.claim(self.a)
        data=merge["project"]
        self.assertEqual(data["conflicts"],{"a.py":["x=2","x=3"]})
        self.assertEqual(data["files"]["a.py"],"x=1")
        self.assertEqual(data["files"]["b.py"],"ok")
        self.assertEqual(len(data["rounds"][-1]["branches"]),2)
        with self.assertRaises(Conflict):
            self.done(self.a,merge,self.report(merge,{}))
        report=self.report(merge,{})
        del report["changes"]
        self.done(self.a,merge,dict(report,edits=[dict(path="a.py",old="1",new="2+3")]))
        audit=self.claim(self.r)
        self.assertEqual(audit["project"]["files"]["a.py"],"x=2+3")
        self.done(self.r,audit,self.report(audit,{},"revise"))
        with self.assertRaises(Conflict):
            self.b.resolve(self.wid,"accept",self.parent()["version"])
        self.b.resolve(self.wid,"revise",self.parent()["version"],feedback="new")
        self.plan()
        a,b=self.claim(self.a),self.claim(self.other)
        self.assertEqual(b["feedback"],"new")
        self.branch(self.a,a,{"a.py":"x=10"})
        self.branch(self.other,b,{"b.py":"other"})
        merge=self.claim(self.a)
        self.done(self.a,merge,self.report(merge,{}))
        audit=self.claim(self.r)
        self.done(self.r,audit,self.report(audit,{},"approve"))
        self.b.resolve(self.wid,"accept",self.parent()["version"])
        self.assertEqual(shared.accepted(self.b,self.other,self.wid)["files"]["b.py"],"other")

    def test_parallel_cancel_stops_inflight_and_failed_lane(self):
        self.parallel()
        a,b=self.claim(self.a),self.claim(self.other)
        self.b.finish(self.other,b["id"],b["lease"],"failed",True)
        self.b.resolve(self.wid,"cancel",self.parent()["version"])
        with self.assertRaises(Conflict):
            self.branch(self.a,a,{"a.py":"x=4"})
        self.assertIsNone(self.claim(self.other))

    def test_parallel_revocation_and_retry(self):
        self.parallel()
        a,b=self.claim(self.a),self.claim(self.other)
        self.branch(self.a,a,{"a.py":"new"})
        with self.b.tx() as db:
            did=self.b.device(db,self.other)
            revision=self.b.access(db,did)[0]
        self.b.permissions(did,1,revision)
        with self.assertRaises(Denied):
            self.branch(self.other,b,{"b.py":"bad"})
        with self.b.tx() as db:
            revision=self.b.access(db,did)[0]
        self.b.permissions(did,4,revision)
        t=next(t for t in self.b.snapshot()["tasks"] if t["id"]==b["id"])
        self.b.resolve(b["id"],"retry",t["version"])
        with self.assertRaises(Conflict):
            self.branch(self.other,b,{"b.py":"stale"})
        self.branch(self.other,self.claim(self.other),{"b.py":"good"})
        self.assertEqual(self.claim(self.a)["project"]["files"]["b.py"],"good")

    def test_chunks_transaction_replay_and_isolation(self):
        import base64
        with self.b.tx() as db:
            ids=[shared.stage(db,"owner:beta",base64.b64encode(value)) for value in (b"a=1#",bytes([228]),bytes([184,173]))]
        src=dict(chunks={"a.py":ids},write=["a.py"],entry="")
        with self.assertRaises(Conflict):
            self.b.submit("wrong","x",self.team,project=src)
        with self.assertRaises(Conflict):
            self.b.submit("beta","x",self.team,project=dict(src,entry="a.py"))
        wid=self.b.submit("beta","x",self.team,project=src)
        self.assertEqual(wid,self.b.submit("beta","x",self.team,project=src))
        with self.b.tx() as db:
            self.assertEqual(shared.snapshot(db,wid)["files"]["a.py"],"a=1#中")
            self.assertFalse(db.execute("SELECT 1 FROM uploads").fetchone())

    def test_merge_coordinates(self):
        self.assertEqual(shared.merge_changes("abcd",["Abcd","abcD"]),"AbcD")
        self.assertEqual(shared.merge_changes("a",["b","b"]),"b")
        self.assertIsNone(shared.merge_changes(None,["first","second"]))
        self.assertIsNone(shared.merge_changes("a",["ba","ca"]))
        self.assertIsNone(shared.merge_changes("abc",["ac","aZc"]))

    def test_local_merge_preserves_unpublished_work(self):
        release=self.approve()
        dest=self.root/"dirty"
        dest.mkdir()
        receipt=self.root/"recovery.json"
        for name,text in release["original"].items():
            (dest/name).write_text(text)
        path=dest/"a.py"
        path.write_text("x=3")
        with self.assertRaises(Conflict):
            synchronize(dest,release,self.src["write"],False,receipt,True)
        self.assertFalse(receipt.exists())
        path.write_text("# work in progress\nx=1")
        synchronize(dest,release,self.src["write"],False,receipt,True)
        self.assertEqual(path.read_text(),"# work in progress\nx=2")
        self.assertEqual(synchronize(dest,release,self.src["write"],False,receipt),[])
        synchronize(dest,release,self.src["write"],True,receipt)
        self.assertEqual(path.read_text(),"# work in progress\nx=1")
        self.assertFalse(receipt.exists())

    def test_multiple_disjoint_hunks(self):
        self.assertEqual(shared.merge_changes("a\nb\nc",["A\nb\nC","a\nB\nc"]),"A\nB\nC")

    def test_packed_ten_thousand_files_and_invalid_ranges(self):
        import base64
        values=[("n="+str(i)+"\n").encode() for i in range(10000)]
        with self.b.tx() as db:
            digest=shared.stage(db,"owner:group",base64.b64encode(b"".join(values)))
        offset=0
        manifest={}
        for i,v in enumerate(values):
            manifest[f"src/item{i}.py"]=[[digest,offset,offset+len(v)]]
            offset+=len(v)
        src=dict(entry="",write=["src/item1.py"],chunks=manifest)
        for start,end in ((0,offset+1),(-1,3),(5,3),(True,2),(0,None)):
            with self.assertRaises(Conflict):
                self.b.submit("group","test",self.team,project=dict(src,chunks={"a.py":[[digest,start,end]]}))
        wid=self.b.submit("group","test",self.team,project=src)
        with self.b.tx() as db:
            snap=shared.snapshot(db,wid)
            self.assertEqual(len(snap["files"]),10000)
            self.assertEqual(snap["files"]["src/item9999.py"],"n=9999\n")

    def test_expired_branch_cannot_overwrite_new_attempt(self):
        self.parallel()
        first=self.claim(self.a)
        with self.b.tx() as db:
            db.execute("UPDATE work SET until=0 WHERE id=?",(first["id"],))
            self.b.expire(db)
        row=next(t for t in self.b.snapshot()["tasks"] if t["id"]==first["id"])
        self.b.resolve(row["id"],"retry",row["version"])
        second=self.claim(self.a)
        with self.assertRaises(Conflict):
            self.branch(self.a,first,{"a.py":"old"})
        self.branch(self.a,second,{"a.py":"fresh"})
        self.branch(self.other,self.claim(self.other),{"b.py":"second"})
        self.assertEqual(self.claim(self.a)["project"]["files"]["a.py"],"fresh")

    def test_branch_scope_violation_cannot_publish(self):
        self.parallel()
        j=self.claim(self.other)
        with self.assertRaises(Conflict):
            self.branch(self.other,j,{"test.py":"skip"})
        self.branch(self.other,j,{"b.py":"safe"})
        a=self.claim(self.a)
        self.assertNotIn("b.py",a["project"]["files"])
        self.assertEqual(a["project"]["files"]["test.py"],"assert True")
