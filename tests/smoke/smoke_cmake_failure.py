"""Confirm CTest failure aborts before install and project-level approval."""
import tempfile
from pathlib import Path
import engineering
import repository
from tests.smoke.smoke_cmake import FILES


def main():
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder).resolve()
        for name,source in FILES.items():
            (root/name).parent.mkdir(parents=True,exist_ok=True)
            (root/name).write_text(source.replace("==42","==99"))
        repo=repository.configure(str(root),["."],["main.cpp"],"test.py","CMakeLists.txt")
        result=engineering.execute(repo,lambda:False)
        assert result["code"] and "_artifact" not in result and len(result["steps"])==1,result
        assert "0% tests passed, 1 tests failed" in result["output"],result
        assert not (root/"dist").exists()
        assert "Installing:" not in result["output"]
        print("Intentional CTest failure stopped installation and suppressed artifacts")


if __name__=="__main__":
    main()
