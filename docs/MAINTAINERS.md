# GitHub 维护与交付

推送前检查 `git status -sb`、`git diff --cached --stat`、`git diff --cached --check` 和 `python -B tools/check_tree.py`。检查工具读取 Git 索引，检测常见凭据、个人目录、二进制产物、失效链接、工作流引用及两种 Compose 配置差异。仍需人工审阅。请勿强制推送。

建议保护 main，要求 windows、server 检查和独立复核通过。仓库需要允许托管运行器和引用的 Actions。不需要私人模型凭据或 NAS 管理权限。

| 触发 | 自动完成 | 不会执行 |
|---|---|---|
| PR | Windows 单元测试和三节点 TLS 演练、Linux 依赖锁校验、前端检查、AMD64 容器 HTTPS 与重建保卷 | 真实账号调用、写包、部署 |
| main 推送或手动 Verify AgentRelay | 上述检查，加 Windows 构建、打包服务验证、SHA-256 和 14 天预览附件 | 代码签名、正式 Release |
| 手动 Publish NAS image | 只在 main 重新验证，测试 AMD64 和 QEMU ARM64 镜像，再发布两个架构及联合索引，生成 30 天 Compose 附件 | 自动登录或升级 NAS |
| Dependabot | 每周检查 Actions 和前端依赖，提交建议 PR | 自动合并 |

Linux 使用 requirements-linux.lock 固定版本和哈希。更新时核对两种架构的轮子。Windows 构建依赖见 requirements-dev.txt。没有 PySide6 时跳过旧版 Qt 测试。托管环境不能替代真实登录、签名、手机和目标 NAS 实测。

## 手动发布

1. 检查 main 最新提交，在 Actions → Publish NAS image 选择 main 再运行。发布任务使用临时 GITHUB_TOKEN 的包写入权限，无需额外 PAT。
2. 从摘要获取 `OFFICE_IMAGE=ghcr.io/fareastsea/agentrelay@sha256:…`。联合索引摘要取自 [Buildx 构建元数据](https://docs.docker.com/reference/cli/docker/buildx/imagetools/create/)。有完整提交哈希的 sha- 标签，另有架构标签。使用联合摘要，不依赖 latest。
3. 检查包的可见性和读取授权。同名包若没有授予仓库写权限，先检查关联关系。参阅 [GitHub 容器仓库说明](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)。
4. 下载 AgentRelay-NAS-Compose，按 [部署说明](../deploy/nas/README.md) 运行。保留上版摘要和数据库快照。

测试失败时不进入发布阶段。注册表写入中断可能仅留下单架构标签，缺少已验证摘要时请勿部署。重新构建时基础镜像可能变化，以实际摘要为准。
