# AgentRelay Linux / NAS 协调中心

适用于 Linux x86_64 和 ARM64 的 glibc 环境。压缩包自带 Web 前端和 Python 3.12 依赖包。协调中心负责世界、配对、白板和分派。各执行设备保留自己的官方 CLI 和登录态。服务端不转发模型请求，不需要登录模型账号。

## 部署

1. 校验 SHA256SUMS.txt 中的摘要，将 AgentRelayNAS.tar.gz 解压到独立目录，进入 AgentRelayNAS。不要将数据库放到 SMB/NFS 共享路径。保留同一数据目录的单个写入实例。
2. 创建 tls 目录并放入证书链 cert.pem 和私钥 key.pem。证书应匹配访问域名或 IP，访问设备需信任签发方。容器内 UID 10001 需要目录遍历及两个文件的读取权限，请为该用户单独授权。不要公开私钥或将证书导入系统全局信任库来通过测试。
3. 默认仅本机监听。Docker Compose 可在此目录的 .env 设置 OFFICE_TLS_NAME 为证书域名（默认 localhost），OFFICE_BIND 为 NAS 的指定局域网或私网 IP，OFFICE_PORT 默认为 8765。仅对授权设备放行端口。容器外直接运行需在当前 shell 设置这些环境变量。
4. 选择一种方式启动。

### 离线 Docker 镜像（推荐）

进入解压目录，将 SHA256SUMS.txt 和匹配架构的镜像放在 nas.sh 旁。Intel / AMD 64 位使用 AgentRelayDocker-amd64.tar.gz，ARM64 使用 AgentRelayDocker-arm64.tar.gz。只从可信来源获取镜像与校验文件。需要 Docker Compose v2，支持 --wait。部署目录名决定 Compose 项目名，升级时保持原名并使用同一数据卷。

```sh
sh nas.sh verify
sh nas.sh start
sh nas.sh status
docker compose -f compose.offline.yaml exec office cat /data/owner.json
```

verify 只检查文件、摘要和 Compose 配置。start 导入镜像并检查容器用户的证书、私钥和卷权限，等待服务健康。失败时执行 docker compose -f compose.offline.yaml logs office 排查。停止用 sh nas.sh stop，数据卷保留。回退时先停服，恢复对应数据和旧部署包，再从原目录启动。删除镜像前先确认没有其他实例使用 image-tag.txt 中的标签。彻底清除时只有在明确放弃数据后才执行 docker compose -f compose.offline.yaml down -v。启动脚本不会改写系统 Docker 配置、证书或防火墙。

### Docker Compose 源码构建

```sh
docker compose config
docker compose up -d --build
docker compose ps
docker compose exec office cat /data/owner.json
```

需要 python:3.12-slim 基础镜像，首次拉取可能需要联网。构建时 Python 依赖来自本地 wheels，校验哈希。健康检查通过回环地址连接并校验证书名。仓库源码构建另需 Node 镜像和联网安装依赖，使用 docker compose -f compose.office.yaml。

### 直接运行

使用普通用户，需 python3.12 及 venv、ensurepip。执行 sh run.sh，在单独终端执行 .venv/bin/python nas_probe.py --ca tls/cert.pem --name 证书域名 --port 8765。数据位于 data，环境位于 .venv。可用 Ctrl+C 停止。

## 首次接入与撤回

跨设备工程使用所有者工作台的「共享工程文件」。首位成员开发，其余成员审计。节点启动 worker 时加 --projects 才会领取源码。可逐文件选择只读、可修改，单独声明新增路径。仅共享允许同步和交给官方客户端处理的 UTF-8 文件。工程快照在当前世界的数据库及备份中明文保存。选择只读 Python 或 Node.js 入口时请使用含隔离运行时的 Windows 执行节点。验收后可下载 ZIP。参与节点也可用 sync --data 节点目录 --task 完整任务ID --root 本地副本 --allow 相对路径，同步多个文件需重复提供 --allow，增加 --undo-sync 可从本机记录撤回。



在受信终端私下查看 owner.json 中的字符串，使用不含引号的值登录 https://证书域名:8765 。不要将所有者令牌发给节点。选好世界后在节点页签发一次性配对码。手机选择随身白板，填写世界标识及专用码，有效配对时间 5 分钟，访问最长 8 小时。手机任务只读档可看当前世界最近 100 项任务和每项最近 30 条交付、失败与返工意见。派单档还可按顺序指定成员、验收、返工、重试和取消，可能消耗执行节点额度。以上均需所有者明确授权。手机可退出，所有者可随时撤销或降为只读。执行节点须使用普通节点码和相同世界标识。

更新前停止旧实例，完整备份数据及原配置，升级失败时恢复原版本与对应数据。Docker 使用 docker compose down 停止并移除容器和网络，默认保留数据卷。仅在确认删除数据且已备份后使用 docker compose down -v。独立运行停止后可移除专用 .venv。卸载前撤销配对、还原自行设置的防火墙和权限，按需保留数据，移走自有证书，再清理部署目录。
