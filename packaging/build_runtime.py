"""Build the offline CPython runtime from the build machine's standard installation."""
import sys
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED

def build():
    root=Path(__file__).resolve().parents[1]
    base=Path(sys.base_prefix)
    name=f"python{sys.version_info.major}{sys.version_info.minor}"
    (root/"artifacts").mkdir(parents=True,exist_ok=True)
    with ZipFile(root/"artifacts/runtime.zip","w",ZIP_DEFLATED) as out:
        for f in ("python.exe",name+".dll","vcruntime140.dll","LICENSE.txt"):
            out.write(base/f,f)
        for f in ("vcruntime140_1.dll","python3.dll"):
            if (base/f).exists():
                out.write(base/f,f)
        out.writestr(name+"._pth","Lib\nDLLs\n")
        for f in (base/"DLLs").iterdir():
            if f.name=="_ctypes.pyd" or f.name.startswith("libffi") and f.suffix==".dll":
                out.write(f,"native/"+f.name)
            elif f.suffix in (".dll",".pyd") and not f.name.startswith(("_test","tk","tcl","_tk","_ctypes","_ssl","libssl","libcrypto","_hashlib","libffi","sqlite","_sqlite")):
                out.write(f,"DLLs/"+f.name)
        for f in (base/"Lib").rglob("*.py"):
            path=f.relative_to(base/"Lib")
            if not set(path.parts)&{"site-packages","test","tests","idlelib","tkinter","ensurepip","turtledemo"}:
                out.write(f,"Lib/"+path.as_posix())
    if len(sys.argv)>1:
        node=Path(sys.argv[1]).resolve(strict=True)
        if node.name.lower()!="node.exe":
            raise ValueError("Expected the Node.js runtime")
        with ZipFile(root/"artifacts/node-runtime.zip","w",ZIP_DEFLATED) as out:
            out.write(node,"node.exe")
            out.write(node.parent/"LICENSE","NODE-LICENSE.txt")

if __name__=="__main__":
    build()
