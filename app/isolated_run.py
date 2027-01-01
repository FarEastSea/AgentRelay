"""Execute a fixed local entry point inside a fresh AppContainer, never on fallback."""
import os
import sys
import tempfile
import subprocess
import zipfile
import time
import threading
from pathlib import Path

ASSETS=Path(__file__).resolve().parent
if not getattr(sys,"frozen",False):
    ASSETS=Path(__file__).resolve().parents[1]/"artifacts"


# CPython on Windows builds a user-only ACL for mode 0700. It omits the
# disposable AppContainer SID. Inherit the container-private Temp ACL only
# for tempfile directories inside this child, never for arbitrary paths.
_TEMP_BOOTSTRAP = """
import tempfile,os
class _ContainerTemp:
    def __init__(self):
        self.fs=os
        self.root=os.path.normcase(os.path.realpath(os.environ['TEMP']))
    def __getattr__(self,key):
        return getattr(self.fs,key)
    def mkdir(self,path,mode):
        fs=self.fs
        parent=fs.path.normcase(fs.path.realpath(fs.path.dirname(fs.fsdecode(path))))
        if mode==0o700 and (parent==self.root or parent.startswith(self.root+fs.sep)):
            return fs.mkdir(path)
        return fs.mkdir(path,mode)
tempfile._os=_ContainerTemp()
"""


def command(entry,mode):
    if entry.endswith((".js",".cjs",".mjs")):
        if mode not in ("script","node-test"):
            raise ValueError("Unknown Node.js mode")
        flags=["--test","--test-isolation=none"] if mode=="node-test" else []
        # Staged trees have no links. Do not resolve inaccessible parent directories.
        return ["node.exe","--preserve-symlinks","--preserve-symlinks-main",*flags,"./"+entry]
    if not entry.endswith(".py") or mode not in ("script","pytest","unittest"):
        raise ValueError("Unknown Python mode")
    code=_TEMP_BOOTSTRAP+"import sys,runpy;sys.path[:0]=['.','../packages'];sys.argv=sys.argv[1:];"
    if mode=="script":
        code+="runpy.run_path(sys.argv[0],run_name='__main__')"
    elif mode=="unittest":
        code+="sys.argv.insert(0,'unittest');runpy.run_module('unittest',run_name='__main__')"
    else:
        code+="import pytest;sys.exit(pytest.main(['-q','-p','no:cacheprovider',sys.argv[0]]))"
    return ["python.exe","-B","-X","utf8","-c",code,entry]


def _redact_paths(text,*roots):
    for root in roots:
        text=text.replace(str(root),"<tmp>").replace(root.as_posix(),"<tmp>")
    return text


def execute(sources,entry,abort=lambda:False,*,mode="script",deps=(),products=None,_tools=None,_native=False,_cmake=None):
    start=time.monotonic()
    with tempfile.TemporaryDirectory(prefix="relay-run-") as tmp:
        # Windows TEMP may contain an 8.3 alias. Compare canonical paths on both sides.
        root=Path(tmp).resolve(strict=True)
        args=_tools or command(entry,mode)
        archive="runtime.zip" if args[0]=="python.exe" else "node-runtime.zip"
        if _tools is None:
            with zipfile.ZipFile(ASSETS/archive) as runtime:
                runtime.extractall(root/"runtime",members=[n for n in runtime.namelist()
                    if _native or not n.startswith("native/")])
                if _native:
                    for lib in (root/"runtime/native").iterdir():
                        lib.rename(root/"runtime/DLLs"/lib.name)
        else:
            (root/"runtime").mkdir()
        work=root/"work"
        work.mkdir()
        scratch=root/"scratch"
        scratch.mkdir()
        if products is not None:
            (work/"dist").mkdir()
            (root/"build.flag").touch()
        for name,data in deps:
            dest=(root/"packages" if args[0]=="python.exe" else work/"node_modules")/name
            if not dest.resolve().is_relative_to(root):
                raise ValueError("Invalid dependency")
            dest.parent.mkdir(exist_ok=True,parents=True)
            dest.write_bytes(data)
        for path,data in sources:
            f=work/path
            if not f.resolve().is_relative_to(work):
                raise ValueError("Invalid path")
            f.parent.mkdir(parents=True,exist_ok=True)
            f.write_bytes(data)
        if not (work/entry).is_file():
            raise ValueError("Missing entry")
        env={**{k:os.environ[k] for k in ("SystemRoot","USERPROFILE","LOCALAPPDATA","APPDATA","ProgramData","SystemDrive","WINDIR")},"TEMP":str(scratch),"TMP":str(scratch),"PYTEST_DISABLE_PLUGIN_AUTOLOAD":"1"}
        if _cmake:
            compiler_env,driver=_cmake
            (root/"runtime/driver.cmake").write_text(driver,"utf8")
            env.update(compiler_env,RELAY_BUILD=str(scratch/"build"))
        cmd=[str(ASSETS/"IsolatedRun.exe"),*args]
        output=bytearray()
        if abort():
            raise InterruptedError()
        with subprocess.Popen(cmd,cwd=root,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW) as proc:
            def drain():
                while block:=proc.stdout.read(8192):
                    output.extend(block)
                    del output[:-6000]
            reader=threading.Thread(target=drain,daemon=True)
            reader.start()
            try:
                while proc.poll() is None:
                    if abort() or time.monotonic()-start>(195 if _cmake else 45):
                        break
                    time.sleep(.2)
            finally:
                if proc.poll() is None:
                    (root/"cancel").touch()
                proc.wait()
                reader.join(timeout=3)
        if products is not None and proc.returncode==0:
            from engineering import collect
            products.update(collect(work/"dist"))
        encoding="mbcs" if _tools and not _cmake else "utf8"
        return dict(entry=entry,code=proc.returncode,output=_redact_paths(output.decode(encoding,"replace"),root,Path(tmp)),
                    seconds=round(time.monotonic()-start,1))



def self_check():
    data=b"""import os,unittest,json
from pathlib import Path
import tempfile
with tempfile.TemporaryDirectory() as folder:
    p=Path(folder).resolve()/'receipt'
    p.write_bytes(b'ok')
    assert p.read_bytes()==b'ok'
    with tempfile.TemporaryDirectory(dir=folder) as nested:
        (Path(nested)/'data').write_bytes(b'nested')
assert not p.exists()
assert not os.getenv('AGENTRELAY_SENTINEL')
assert Path('example.txt').read_text()=='data'
try:
    Path('example.txt').write_text('changed')
except PermissionError:
    print('Read-only tree OK')
else:
    raise AssertionError('Project tree writable')
print('PASS')
"""
    result=execute([("case.py",data),("example.txt",b"data")],"case.py")
    if result["code"] or "PASS" not in result["output"]:
        raise RuntimeError(result)
    print(result["output"])
    data=b"const test=require('node:test'); test('runner',()=>console.log('NODE_OK'));"
    result=execute([("check.cjs",data)],"check.cjs",mode="node-test")
    if result["code"] or "NODE_OK" not in result["output"]:
        raise RuntimeError(result)
    print("Node test runner OK")


if __name__=="__main__":
    self_check()
