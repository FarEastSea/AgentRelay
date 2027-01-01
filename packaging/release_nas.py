"""Produce one self-contained offline installation ZIP per NAS architecture."""
from hashlib import sha256
from pathlib import Path
import tarfile
import zipfile

import sys
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tests.smoke.smoke_nas import check


def release(root):
    check(root)
    kit=root/"AgentRelayNAS.tar.gz"
    with tarfile.open(kit) as archive:
        common={name:archive.extractfile("AgentRelayNAS/"+name).read() for name in
                ("nas.sh","compose.offline.yaml","image-tag.txt","NAS.md")}
    for arch in ("amd64","arm64"):
        image=root/f"AgentRelayDocker-{arch}.tar.gz"
        dest=root/f"AgentRelayNAS-{arch}.zip"
        data=image.read_bytes()
        text=common["NAS.md"].decode("utf-8-sig")
        start=text.index("1. 校验")
        end=text.index("2. 创建")
        text=text[:start]+"1. 解压本 ZIP，进入 AgentRelayNAS 目录。脚本、镜像和校验文件已放在一起。更新前先停服并备份数据，保持原目录名和 Compose 项目名。数据卷使用 NAS 本机存储。\n"+text[end:]
        text=text[:text.index("进入解压目录，将 SHA")]+"此包包含 "+arch+" 镜像及对应校验文件。需要 Docker Compose v2 支持 --wait。确保当前用户有权操作本机 Docker。\n\n"+text[text.index("\x60\x60\x60sh"):]
        text=text[:text.index("### Docker Compose 源码构建")]+text[text.index("## 首次接入与撤回"):].split("更新前停止旧实例")[0]
        assets={**common,"NAS.md":text.encode(),image.name:data,"SHA256SUMS.txt":f"{sha256(data).hexdigest()}  {image.name}\n".encode()}
        with zipfile.ZipFile(dest,"w") as z:
            for name,content in sorted(assets.items()):
                info=zipfile.ZipInfo("AgentRelayNAS/"+name)
                info.external_attr=(0o100755 if name.endswith(".sh") else 0o100644)<<16
                z.writestr(info,content)
        with zipfile.ZipFile(dest) as z:
            assert z.testzip() is None
            assert z.read("AgentRelayNAS/"+image.name)==data
        print(dest.name,"OK")
    paths=sorted(p for p in root.glob("AgentRelay*") if p.name.endswith((".exe",".tar.gz",".zip")))
    (root/"SHA256SUMS.txt").write_bytes("".join(f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in paths).encode())


if __name__=="__main__":
    release(Path("artifacts/lab"))
