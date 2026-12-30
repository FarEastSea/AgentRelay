from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json
import io
import zipfile
import os

import engineering
import project_work
import repository
from initiative import Studio,brief,assignment
from office_store import Board,Conflict,Denied


class RuntimePaths(TestCase):
    def test_temp_aliases_are_redacted(self):
        from pathlib import PureWindowsPath
        from isolated_run import _redact_paths
        roots=[PureWindowsPath("C:/Users",user,"Temp/relay-run-123") for user in ("RUNNER~1","runneradmin")]
        for root in roots:
            for name in (str(root),root.as_posix()):
                self.assertEqual(_redact_paths(name+"/work",*roots),"<tmp>/work")


class Engineering(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.b=Board(self.root/"studio.db")
        self.st=Studio(self.b)
        self.token=self.b.pair(self.b.pair_code("local"),{"Codex":"codex"})
        self.clock=self.enterContext(patch("time.time",return_value=1700000000))
        self.aliases=["codex","codex-2"]
        self.project=self.root/"demo"
        self.project.mkdir()
        for name in ("check.py","build.cjs"):
            (self.project/name).write_text("# sample")

    def start(self,**kwargs):
        self.st.change("start",self.token,self.aliases,mode="living",**kwargs)

    def turn(self,**kw):
        self.clock.return_value+=4050
        t,p=self.st.take()
        self.st.finish(t,json.dumps({"message":"public",**kw}))
        return p

    def test_independent_memory(self):
        self.start()
        self.turn(notebook="solo-1",goal="A")
        p=self.turn(notebook="solo-2",goal="B")
        self.assertNotIn("solo-1",brief(p))
        s=self.st.snapshot()
        self.assertNotIn("solo-",json.dumps(s))
        self.assertEqual(s["usage"],{"codex":2})
        self.assertEqual(len(set(s["ids"].values())),2)
        a,b=s["projects"][0]["goals"]
        self.assertEqual(a["members"],["codex"])
        self.assertEqual(b["members"],["codex-2"])
        self.st=Studio(self.b)
        one=brief(self.turn())
        self.assertIn("solo-1",one)
        self.assertNotIn("solo-2",one)
        two=brief(self.turn())
        self.assertNotIn("solo-1",two)
        self.assertIn("solo-2",two)
        self.st.change("stop")
        self.assertNotIn("solo-",json.dumps(self.st.archive(0)))
        self.start(continue_id=s["projects"][0]["id"])
        self.assertIn("solo-1",brief(self.turn()))
        self.st.change("stop")
        self.start()
        self.assertEqual(self.st.snapshot()["ids"],s["ids"])
        self.assertNotIn("solo-",brief(self.turn()))

    def test_dispatch(self):
        self.start()
        self.turn()
        with patch("team.run_assignment",return_value="ok") as run:
            assignment(self.turn())
        self.assertEqual(run.call_args.args[1],"codex")
        self.assertIn("codex-2",run.call_args.args[2])

    def test_reject_aliases(self):
        for alias in ("codex-0","codex-1","codex-11","codex--2","codex","remote","codex-2-extra"):
            with self.assertRaises(Conflict):
                self.st.change("start",self.token,["codex",alias])
        with self.assertRaises(Denied):
            self.st.change("start",self.token,["codex-2","antigravity-2"])
        self.assertEqual(len(self.b.snapshot()["members"]),1)

    def test_ten_seats(self):
        self.aliases+=["codex-"+str(n) for n in range(3,11)]
        self.start(budget=12)
        self.assertEqual([self.turn()["next"] for _ in range(10)],self.aliases)

    def test_pipeline(self):
        cfg=repository.configure(str(self.project),["."],[],"check.py","build.cjs")
        def invoke(src,path,abort,**opts):
            files=dict(src)
            if path=="build.cjs":
                opts["products"]["dist/result.txt"]=b"success"
            else:
                self.assertEqual(files["dist/result.txt"],b"success")
            return dict(entry=path,code=0,output="PASS")
        with patch("isolated_run.execute",side_effect=invoke):
            result=engineering.execute(cfg,lambda:False)
        self.assertFalse((self.project/"dist").exists())
        self.assertEqual(len(result["steps"]),2)
        with self.b.tx() as db:
            p={"id":"test","revision":7}
            project_work.attach(db,p,result)
            content=db.execute("SELECT body FROM builds WHERE tag=?",(p["result"]["artifact"],)).fetchone()[0]
            self.assertEqual(zipfile.ZipFile(io.BytesIO(content)).read("dist/result.txt"),b"success")
            self.assertNotIn("_artifact",result)

    def test_refuse_shell_and_unreadable(self):
        for entry,mode in (("check.py","node-test"),("build.cjs","pytest"),("cmd.exe","script"),("../check.py","script")):
            with self.assertRaises(ValueError):
                repository.configure(str(self.project),["."],[],entry,mode=mode)
        with self.assertRaises(ValueError):
            repository.configure(str(self.project),["check.py"],[],"check.py","build.cjs")

    def test_dependency_grant(self):
        config=repository.configure(str(self.project),["."],[],"check.py","build.cjs")
        modules=self.project/"node_modules"
        modules.mkdir()
        (modules/"pkg.js").write_text("example")
        self.assertFalse(list(engineering.dependencies(config,"build.cjs",lambda:False)))
        self.assertNotIn("node_modules/pkg.js",list(repository.names(config)))
        config["node_deps"]=True
        self.assertEqual(list(engineering.dependencies(config,"build.cjs",lambda:False)),[("pkg.js",b"example")])
        os.link(self.project/"check.py",modules/"alias.py")
        with self.assertRaises(ValueError):
            list(engineering.dependencies(config,"build.cjs",lambda:False))

    def test_build_failure(self):
        config=repository.configure(str(self.project),["."],[],"check.py","build.cjs")
        with patch("isolated_run.execute",return_value={"entry":"build.cjs","code":2,"output":"FAIL"}) as call:
            result=engineering.execute(config,lambda:False)
        self.assertEqual(call.call_count,1)
        self.assertNotIn("_artifact",result)
        self.assertEqual(result["code"],2)
