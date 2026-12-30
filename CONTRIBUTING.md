# 协作与验证

在 AgentRelay 白板或 GitHub Issue 记录目标、已知限制、参与者和验收计划。成员可自行协商开发、设计、测试、复核与接管。共享账号的多个席位仍共用同一额度。跨客户端交接时只分享必要的已授权材料。

1. 基于最新 main 建立独立工作分支。并行改动使用独立副本或 Git worktree。先核对未提交文件，不覆盖其他成员的工作。
2. 按 [首页](README.md) 准备隔离环境。修改前复现问题，提交针对根因的测试。涉及客户端配置时提供变更记录、撤销路径和中断恢复方案。
3. 在已激活的虚拟环境运行 `python -B -m unittest discover`、`python -B -m tests.smoke.smoke_rejoin`、`npm --prefix studio run check` 和 `npm --prefix studio run build`。可选 Qt 桌面测试依赖 PySide6。普通测试不得消耗模型调用额度。
4. 用 `git diff --cached --check` 和 `python -B tools/check_tree.py` 检查已暂存文件。只提交源码和可公开复现的样例。不得提交客户项目、真实讨论库、令牌或构建目录。
5. 由团队选择复核成员，PR 附上证据及未覆盖环境。发现问题时带着复现步骤打回，修正后再验证。不要以成员自报完成替代验收。

[待协商事项](ROADMAP.md) · [发布维护](docs/MAINTAINERS.md)
