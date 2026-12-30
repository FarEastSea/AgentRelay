from pathlib import Path
import subprocess
import tempfile
import office_install as setup

def run():
    exe=Path("artifacts/lab/AgentRelayOffice.exe").resolve()
    setup_exe=exe.with_name("AgentRelaySetup.exe")
    old=Path("artifacts/officebuild/baseline-office.exe").resolve()
    with tempfile.TemporaryDirectory() as tmp:
        target=Path(tmp).resolve()/"Office"
        def call(action):
            subprocess.run([setup_exe,action,"--target",target],check=True,timeout=90,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        call("install")
        assert setup.verify(target)[setup.APP]==setup.digest(exe)
        call("uninstall")
        assert not target.exists()
        setup.deploy("install",old,target)
        call("install")
        assert setup.verify(target)[setup.APP]==setup.digest(exe)
        subprocess.run([target/setup.APP,"check-native"],check=True,timeout=120,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        subprocess.run([target/setup.APP,"check-cmake"],check=True,timeout=260,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        print("Installed DLL and CMake smoke passed",flush=True)
        call("rollback")
        assert setup.verify(target)[setup.APP]==setup.digest(old)
        call("uninstall")
        assert not target.exists()
        print("Upgrade, installed native build, rollback and removal OK")

if __name__=="__main__":
    run()
