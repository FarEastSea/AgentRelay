"""Real local runtimes on disposable inputs. No providers or dependency installation."""
from pathlib import Path
import importlib.util
import io
import shutil
import tempfile
import zipfile
import engineering
import repository


def fixture(root):
    for name in ("pytest","_pytest","iniconfig","packaging","pluggy","pygments","colorama"):
        src=Path(importlib.util.find_spec(name).origin).parent
        shutil.copytree(src,root/".venv/Lib/site-packages"/name,ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(importlib.util.find_spec("py").origin,root/".venv/Lib/site-packages/py.py")
    shutil.copytree("studio/node_modules/picomatch",root/"node_modules/picomatch")
    (root/"build.cjs").write_text("""
const match=require('picomatch')('*.py');
if(!match('test_app.py')) throw Error('package');
require('fs').writeFileSync('dist/main.json',JSON.stringify({value: 42}));
console.log('Built by Node',process.version)
""")
    (root/"test_app.py").write_text("""
import json
from pathlib import Path
from packaging.version import Version
def test_build():
    assert Version("1.1") > Version("1.0")
    assert json.loads(Path('dist/main.json').read_text())['value']==42
""")
    (root/"check.mjs").write_text("""
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
test('python output',()=>assert.equal(JSON.parse(readFileSync('dist/main.json')).value,42));
""")
    (root/"build.py").write_text("from pathlib import Path\nPath('dist/main.json').write_text('{\"value\":42}')")


def run(root):
    for build,entry,mode in [("build.cjs","test_app.py","pytest"),("build.py","check.mjs","node-test")]:
        repo=repository.configure(str(root),["."],[],entry,build,mode,mode=="pytest",build.endswith("cjs"))
        result=engineering.execute(repo,lambda:False)
        data=result.pop("_artifact",None)
        print(result,flush=True)
        assert result["code"]==0 and len(result["steps"])==2
        assert zipfile.ZipFile(io.BytesIO(data)).read("dist/main.json")==b'{"value":42}'
        assert not (root/"dist").exists()
    (root/"build.py").write_text("raise SystemExit(7)")
    result=engineering.execute(repo,lambda:False)
    assert result["code"]==7 and len(result["steps"])==1 and "_artifact" not in result
    print("Build failure stops tests, no artifacts")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as d:
        fixture(Path(d))
        run(Path(d))
