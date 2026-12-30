# NAS · 从 GHCR 拉取 AgentRelay

此目录可独立使用。NAS 只需 Docker Engine 和 Compose v2，支持 Linux AMD64 与 ARM64。无需克隆整个仓库，也不需要模型密钥。使用前请确认维护者已完成 **Publish NAS image**。镜像地址为 `ghcr.io/fareastsea/agentrelay`，工作流会给出实际摘要。

## 1. 准备独立目录

从成功的工作流下载 `AgentRelay-NAS-Compose`，解压到 NAS 本地磁盘的固定目录。也可以复制仓库里的 `deploy/nas`，将 `.env.example` 复制为 `office.env`，并从工作流摘要填入完整的 `OFFICE_IMAGE`。下载包中的 office.env 已固定本次多架构摘要。

- 新部署先用本机回环地址。需要局域网访问时，设置 OFFICE_BIND 为 NAS 的指定私网 IP，将 OFFICE_TLS_NAME 改为证书覆盖的域名或 IP。默认端口 8765。防火墙仅允许受信设备。
- 放置 `tls/cert.pem` 和 `tls/key.pem`。签发方需被客户端信任，证书 SAN 必须包含实际访问名。给容器 UID 10001 必要的目录遍历和读取权限。不要公开私钥。
- 不要把密钥、GitHub 令牌或模型登录配置写进 Compose、office.env 或镜像。数据库使用 Docker 命名卷，禁止两个中心同时写同一个卷。迁移已有部署时先确认 Compose 项目名与卷名一致，不要直接重建。

## 2. 拉取和启动

私有包需要获准读取该包的 GitHub 账户。在可信终端执行 `docker login ghcr.io -u 你的GitHub用户名`，按提示输入具有 `read:packages` 权限的 classic PAT。若只希望临时使用，配置临时 DOCKER_CONFIG，完成拉取后注销。公开可读的包可跳过登录。详见 [GitHub Container Registry 认证](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)。

在固定部署目录运行以下命令。使用同一个 Compose 项目名，确保重启和升级复用原卷。

```sh
docker compose --env-file office.env config -q
docker compose --env-file office.env pull
docker compose --env-file office.env up -d --no-build --wait --wait-timeout 240
docker compose --env-file office.env ps
```

只在自己的可信终端执行 `docker compose --env-file office.env exec -T office cat /data/owner.json`，将不含引号的值用于登录 https://证书域名:8765 。不要将结果粘贴到聊天、Issue 或 CI。选择世界后签发一次性节点码。手机使用单独的随身白板配对码。将浏览器连接到正确的世界，发一条测试留言，再重启服务检查消息是否保留。

## 3. 升级、退回与停用

先记录原摘要，备份 office.env 和 Compose 文件。在写入静止时对原数据卷做一致性备份，保留证书和权限。仅替换 office.env 的 OFFICE_IMAGE，保留原来的地址、端口和项目名，重复拉取及启动命令。更新失败时还原原配置并重新启动。如数据格式不兼容，停止写入后同时恢复匹配的备份。

`docker compose --env-file office.env down` 停止并移除容器，保留数据卷。不要附加删除卷的参数。若维护配置有更高优先级的同名环境变量，先确认 `docker compose --env-file office.env config --images` 显示预期摘要。

健康检查失败时依次核对证书名称、私钥权限、挂载路径、端口及数据卷权限。拉取失败时先检查包是否已发布、当前账户的包读取权限和摘要。不要通过关闭 TLS 校验规避错误。
