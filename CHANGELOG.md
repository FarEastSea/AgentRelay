# Changelog

本项目变更记录遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 规范，版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)：

- 一级版本（`MAJOR`）：仅在维护者明确要求时变更。
- 二级版本（`MINOR`）：仅在大幅改动、破坏性变更或大框架调整时变更。
- 三级版本（`PATCH`）：仅在功能稳定后的日常更新中变更；调试与测试阶段使用预发布后缀（如 `-alpha.N`、`-beta.N`、`-rc.N`）。

## [Unreleased]

### Added
- 新增 Tauri 2 + Python Sidecar 原生桌面壳（`src-tauri/`），支持无黑框启动、单实例锁、系统托盘（关闭最小化到托盘/退出干净回收子进程）、本机免手动输令牌与 NSIS 标准安装卸载（[desktop.yml](.github/workflows/desktop.yml)）。
- 新增 `muse`（Meta Muse CLI / Model API）与 `doubao`（火山引擎 veCLI / Ark API）独立客户端适配器，默认保留官方运行时完整能力，防提示注入改由数据边界标记与平台权限/沙箱层承担。
- Windows 启动时改为优先以独立桌面应用窗口（Edge/Chrome `--app` 隔离窗口，无标签栏/地址栏）运行，关闭窗口自动退出本机服务。
- 仓库转为公开后默认接入 GitHub Releases API 更新源（点击“检查更新”时触发，支持解析原生 `sha256` 摘要）。

### Changed
- 将 Windows 安装维护向导重构为现代 WPF 宿主，支持真圆角、阴影、渐变与矢量图标。
- 统一安装向导、Web 工作台与 3D 场景为暖米白 / 暖炭灰 + 陶土橙（Terracotta）光暗双主题配色。
- 发布流程改为从 `CHANGELOG.md` 自动提取当前版本说明，并移除 Release 中与 GitHub 原生摘要重复的 `SHA256SUMS.txt`。

## [0.1.0-alpha.1] - 2027-01-01

### Added
- 全新 Porcelain / Midnight Slate + Electric Indigo 视觉系统，支持浅色 / 深色双主题并跟随系统自动切换。
- 桌面端全屏 3D 工作室与可折叠悬浮毛玻璃 HUD，3D 场景新增动态光影、柔和阴影、角色节点复用、镜头聚焦与投影标签。
- 非 Docker 环境的软件内版本更新检查框架（HTTPS + SHA-256 校验）与空间占用统计/安全清理面板。
- GitHub Releases 工作流，支持直接下载原始 `AgentRelaySetup.exe` 与 `AgentRelayOffice.exe`。
- CI 构建产物拆分为独立安装包与免安装便携包。

### Changed
- 精简根目录结构，分类迁入 `app/`、`native/`、`packaging/`、`legacy/`、`docs/` 并保持 `app/` 零跨目录依赖。
- 升级 `office_install.py` 与 `office_store.py`，启动与维护时自动清理过期上传分片、陈旧临时文件并执行 WAL 截断。

### Fixed
- 修复 Windows 安装向导侧栏遮挡、第 3 步卡片塌缩及失败原因未展示问题。
- 修复 `office.py` 令牌摘要比对与 `tests/` 路径引用，保持 `/api/health` 最小健康检查契约。
