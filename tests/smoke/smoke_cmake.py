import json
import tempfile
from pathlib import Path

import engineering
import repository

FILES={
"CMakeLists.txt":"""cmake_minimum_required(VERSION 3.21)
project(Probe LANGUAGES C CXX)
enable_testing()
add_subdirectory(math)
add_executable(probe main.cpp)
target_compile_features(probe PRIVATE cxx_std_20)
target_link_libraries(probe PRIVATE ar_math)
add_test(NAME compute COMMAND probe)
install(TARGETS probe RUNTIME DESTINATION bin)
""",
"math/CMakeLists.txt":"add_library(ar_math STATIC sum.c)\ntarget_include_directories(ar_math PUBLIC .)\n",
"math/sum.h":'extern "C" int sum(int a,int b);',
"math/sum.c":"int sum(int a,int b){return a+b;}",
"main.cpp":'#include "sum.h"\n#include <vector>\nint main(){std::vector<int> nums{23,19};return sum(nums[0],nums[1])==42?0:1;}',
"test.py":"from pathlib import Path;assert Path('dist/bin/probe.exe').read_bytes()[:2]==b'MZ';print('CMAKE_OK')"}


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp).resolve()
        for name,text in FILES.items():
            (root/name).parent.mkdir(parents=True,exist_ok=True)
            (root/name).write_text(text)
        repo=repository.configure(str(root),["."],["main.cpp"],"test.py","CMakeLists.txt")
        result=engineering.execute(repo,lambda:False)
        result.pop("_artifact",None)
        print(json.dumps(result,ensure_ascii=False),flush=True)
        assert result["code"]==0 and "CMAKE_OK" in result["output"] and "100% tests passed" in result["output"]


if __name__=="__main__":
    main()
