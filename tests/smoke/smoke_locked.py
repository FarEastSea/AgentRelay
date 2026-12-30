"""Opt-in test of public archive restore, two build steps and two independent gates."""
from pathlib import Path
import json,io,sys,tempfile,zipfile
import engineering, repository

def fixture(root):
    files={
        "package-lock.json":json.dumps({"lockfileVersion":3,"packages":{"node_modules/picomatch":{
            "resolved":"https://registry.npmjs.org/picomatch/-/picomatch-4.0.3.tgz",
            "integrity":"sha512-5gTmgEY/sqK6gFXLIsQNH19lWb4ebPDLA4SdLP7dsWkIXHWlG66oPuVvXSGFPppYZz8ZDZq0dYYrbHfBCVUb1Q=="}}}),
        "requirements.lock":"packaging==25.0 --hash=sha256:29572ef2b1f17581046b3a2227d5c611fb25ec70ca1ba8554b24b0e69331a484",
        "prepare.py":"from packaging.version import Version\nfrom pathlib import Path\nPath('dist/version.txt').write_text(str(Version('v2.1.0')))",
        "build.cjs":"""const fs=require('node:fs');
const match=require('picomatch')('*.txt');
const inputs=fs.readdirSync('dist').filter(match);
const version=fs.readFileSync('dist/'+inputs[0],'utf8');
fs.writeFileSync('dist/index.html','<h1>Release '+version+'</h1>');""",
        "test.py":"""import unittest
from pathlib import Path
class Release(unittest.TestCase):
    def test_page(self):
        self.assertEqual(Path('dist/index.html').read_text(),'<h1>Release 2.1.0</h1>')""",
        "audit.mjs":"""import fs from 'node:fs';
import assert from 'node:assert/strict';
assert.equal(fs.readdirSync('dist').length,2);
console.log('two files verified');"""
    }
    for name,body in files.items():
        (root/name).write_text(body,"utf8")
    return repository.configure(str(root),["."],["build.cjs"],"test.py","build.cjs","unittest",
                                prepare=["prepare.py"],checks=["audit.mjs"],restore=["python","node"])

def run(out):
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder).resolve()
        repo=fixture(root)
        result=engineering.execute(repo,lambda:False)
        body=result.pop("_artifact",None)
        print(result,flush=True)
        if result["code"] or len(result["steps"])!=4 or not body:
            raise RuntimeError("Incomplete build")
        assert zipfile.ZipFile(io.BytesIO(body)).read("dist/index.html")==b"<h1>Release 2.1.0</h1>"
        if out:
            out.mkdir(parents=True,exist_ok=True)
            (out/"dist.zip").write_bytes(body)
            (out/"steps.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),"utf8")
            with zipfile.ZipFile(out/"demo.zip","w",zipfile.ZIP_DEFLATED) as z:
                for f in root.iterdir():
                    z.write(f,f.name)

if __name__=="__main__" and "--online" in sys.argv:
    run(Path("artifacts/lab"))
