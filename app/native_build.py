"""Owner-pinned MSVC compilation. Each compiler and linker runs in its own job."""
import json
import hashlib
from pathlib import Path
import repository
import isolated_run


def pin(repo,file):
    data=repository.resolve(repo,file).read_bytes()
    if file=="CMakeLists.txt":
        return dict(file=file,digest=hashlib.sha256(data).hexdigest(),generator="NMake")
    plan=json.loads(data)
    if not isinstance(plan,dict) or set(plan)!={"sources"} or not isinstance(plan["sources"],list):
        raise ValueError("Expected native sources")
    units=plan["sources"]
    if not 1<=len(units)<=64:
        raise ValueError("Invalid unit count")
    for unit in units:
        if (not repository.safe(unit) or not unit.endswith((".c",".cc",".cpp"))
                or not repository.resolve(repo,unit).is_file()):
            raise ValueError("Invalid translation unit")
    return dict(file=file,digest=hashlib.sha256(data).hexdigest(),units=units)


def toolchain():
    base=Path("C:/Program Files (x86)")
    sdk=base/"Windows Kits/10"
    def version(p):
        return tuple(int(s) for s in p.name.split(".") if s.isdecimal())
    kits=[p for p in (sdk/"Lib").glob("10.*") if (p/"um/x64/kernel32.lib").is_file()
          and (p/"ucrt/x64/libucrt.lib").is_file()]
    roots=[p for b in (base,Path("C:/Program Files"))
           for p in b.glob("Microsoft Visual Studio/*/*/VC/Tools/MSVC/*")
           if (p/"bin/Hostx64/x64/cl.exe").is_file() and (p/"lib/x64/libcmt.lib").is_file()]
    if not kits or not roots:
        raise ValueError("MSVC x64 and Windows SDK required")
    vc=max(roots,key=version)
    kit=max(kits,key=version)
    inc=sdk/"Include"/kit.name
    return (vc/"bin/Hostx64/x64",[vc/"include",inc/"ucrt",inc/"shared",inc/"um"],
            [vc/"lib/x64",kit/"ucrt/x64",kit/"um/x64"])


def build(root,paths,products,plan,abort):
    file=plan["file"]
    if file not in paths or hashlib.sha256((root/file).read_bytes()).hexdigest()!=plan["digest"]:
        raise ValueError("Native plan changed, renew authorization")
    tools,includes,libs=toolchain()
    if plan.get("generator")=="NMake":
        return cmake_build(root,paths,products,tools,includes,libs,abort)
    objects={}
    logs=[]
    total=0
    def run(inputs,entry,cmd):
        nonlocal total
        out={}
        result=isolated_run.execute(inputs,entry,abort,products=out,_tools=list(map(str,cmd)))
        total+=result["seconds"]
        logs.append(result["output"])
        result.update(entry=file,seconds=round(total,1),output="\n".join(logs)[-6000:])
        return result,out
    for i,source in enumerate(plan["units"]):
        obj=f"dist/unit{i}.obj"
        inputs=((name,(root/name).read_bytes()) for name in paths)
        from itertools import chain
        result,out=run(chain(inputs,products.items()),source,
            [tools/"cl.exe","/nologo","/c","/MT","/utf-8","/EHsc","/std:c++17",
             *["/I"+str(p) for p in includes],"/Fo"+obj,".\\"+source])
        if result["code"]:
            return result,{}
        objects[obj]=out[obj]
        if sum(map(len,objects.values()))>32*1024**2:
            raise ValueError("Object budget exceeded")
    result,out=run(objects.items(),next(iter(objects)),
        [tools/"link.exe","/NOLOGO","/DLL","/INCREMENTAL:NO","/OUT:dist/native.dll",
         *["/LIBPATH:"+str(p) for p in libs],*objects])
    if result["code"]:
        return result,{}
    return result,{**products,"dist/native.dll":out["dist/native.dll"]}


# User project scripts run only in the bounded compiler job. The host never evaluates them.
DRIVER="""
cmake_minimum_required(VERSION 3.21)
set(out "$ENV{RELAY_BUILD}")
file(TO_CMAKE_PATH "${out}" out)
execute_process(COMMAND "${CMAKE_COMMAND}" -S . -B "${out}" -G "NMake Makefiles"
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_TRY_COMPILE_CONFIGURATION=Release
  -DCMAKE_MSVC_DEBUG_INFORMATION_FORMAT=Embedded -DCMAKE_INSTALL_PREFIX=dist
  -DCMAKE_FIND_USE_PACKAGE_REGISTRY=OFF -DFETCHCONTENT_FULLY_DISCONNECTED=ON
  COMMAND_ERROR_IS_FATAL ANY)
execute_process(COMMAND "${CMAKE_COMMAND}" --build "${out}" COMMAND_ERROR_IS_FATAL ANY)
execute_process(COMMAND "${CMAKE_CTEST_COMMAND}" --test-dir "${out}" --timeout 30 --output-on-failure
  COMMAND_ERROR_IS_FATAL ANY)
execute_process(COMMAND "${CMAKE_COMMAND}" --install "${out}" --prefix dist COMMAND_ERROR_IS_FATAL ANY)
"""


def cmake_build(root,paths,products,tools,includes,libs,abort):
    from itertools import chain
    suite=tools.parents[6]/"Common7/IDE/CommonExtensions/Microsoft/CMake"
    bin_dir=suite/"CMake/bin"
    kit=includes[-1].parents[2]/"bin"/includes[-1].parent.name/"x64"
    if not all(p.is_file() for p in [bin_dir/"cmake.exe",bin_dir/"ctest.exe",tools/"nmake.exe",kit/"rc.exe"]):
        raise ValueError("Visual Studio CMake, NMake and Windows SDK required")
    env=dict(PATH=";".join(map(str,[tools,bin_dir,kit,Path("C:/Windows/System32")])),
             INCLUDE=";".join(map(str,includes)),LIB=";".join(map(str,libs)),
             VSLANG="1033",COMSPEC="C:/Windows/System32/cmd.exe",CC="cl.exe",CXX="cl.exe")
    inputs=((name,(root/name).read_bytes()) for name in paths)
    outputs={}
    result=isolated_run.execute(chain(inputs,products.items()),"CMakeLists.txt",abort,products=outputs,
        _tools=[str(bin_dir/"cmake.exe"),"-P","../runtime/driver.cmake"],_cmake=(env,DRIVER))
    return result,outputs
