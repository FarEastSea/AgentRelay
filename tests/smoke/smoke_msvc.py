import tempfile
import json
from pathlib import Path
import repository,engineering

def main():
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder).resolve()
        for name,text in {
            "math.native.json":json.dumps(dict(sources=["add.c","lib.cpp"])),
            "add.c":"int add(int x,int y){return x+y;}",
            "lib.cpp":'\n'.join(['#include <vector>', 'extern "C" int add(int,int);',
               'extern "C" __declspec(dllexport) int sum(){std::vector<int> v{11,31};return add(v[0],v[1]);}']),
            "test.py":"import ctypes,os;assert ctypes.CDLL(os.path.abspath('dist/native.dll')).sum()==42;print('DLL_OK')"
        }.items():
            (path/name).write_text(text)
        repo=repository.configure(str(path),["."],[],"test.py","math.native.json")
        result=engineering.execute(repo,lambda:False)
        result.pop("_artifact",None)
        print(json.dumps(result,ensure_ascii=True))
        assert result["code"]==0 and "DLL_OK" in result["output"]

if __name__=="__main__":
    main()
