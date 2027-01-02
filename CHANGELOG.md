# Changelog

本项目变更记录遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 规范，版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)：

- 一级版本（`MAJOR`）：仅在维护者明确要求时变更。
- 二级版本（`MINOR`）：仅在大幅改动、破坏性变更或大框架调整时变更。
- 三级版本（`PATCH`）：仅在功能稳定后的日常更新中变更；调试与测试阶段使用预发布后缀（如 `-alpha.N`、`-beta.N`、`-rc.N`）。

## [Unreleased]

## [0.1.0-alpha.13] - 2027-01-02

### Added
- 输入框支持直接粘贴截图（Ctrl+V）、拖拽图片或 UTF-8 文本文件以及点击回形针图标添加附件；附件预览置于输入框上方，白板与任务卡片展示缩略图并支持点击灯箱放大（SQLite `attachments` 表与鉴权接口 `GET /api/attachments/{aid}`）。
- 新增 Agent 交互式提问能力（`ask_user` JSON 协议与 `POST /api/work/{wid}/answer`）：采用竖排全宽单/多选选项卡片（完整换行显示长文本、支持序号与自由补充答复），答复后自动将任务恢复为 `open` 并带入上下文继续执行。

### Changed
- 彻底移除「共创」中冗杂的项目副本/本地仓库单选及读写范围、构建脚本、验收方式、测试入口、锁文件恢复、离线依赖表单，仅保留一个可选「项目目录」输入框并默认交由各客户端原有授权。
- 将「节点」与「共创」面板重构为可视化圆点切换芯片、内联 `− 数字 +` 人数步进器与单色线性 SVG 图标（替换彩色系统 Emoji），精简多余提示文字。

### Fixed
- 修复移动端 `@media (max-width: 850px)` 全局 `button { min-height: 40px }` 拉伸圆形步进/删除按钮的问题，并修复全局 `span` 颜色覆盖导致橙色按钮内文字偏灰的问题。

## [0.1.0-alpha.12] - 2027-01-02

### Added
- 应用内更新升级为 6 线程并发 `Range` 分片与多镜像条带下载：自动模式按响应头后实测流速度选取前 3 条线路并行拉取并对失败分片自动重试，手动渠道严格单线并发不回退，全程校验官方 SHA-256，取消即清理 `.update-*.part` 临时文件，服务端不支持 `206` 时自动回退单流下载。

### Changed
- CI 工作流（`release.yml` / `desktop.yml` / `ci.yml`）新增固定 SHA 的 `Swatinem/rust-cache` 缓存与 `pip` 缓存，并为 `desktop.yml` / `ci.yml` 启用并发自动取消。

### Fixed
- 修复点击「启用本机协作 / 暂停领取」最多延迟 6 秒且无反馈的问题：后端新增 `board.notify()` 与 `local_stop` 事件即时唤醒并在接口直接返回最新 `local` 状态，前端新增「正在开启… / 正在暂停…」过渡反馈。

## [0.1.0-alpha.11] - 2027-01-02

### Changed
- 本机客户端（Codex / Antigravity / WorkBuddy）默认改为沿用各自客户端已有授权（仍可在左侧折叠项内取消勾选切回只读/忽略配置沙箱）。
- 将「共创 → 长期项目」中「创建后先暂停，手动调整额外模型授权」与「连续讨论」折叠进「高级选项」，精简面板信息密度。
- 明确底部输入框未选成员时的引导文案为「未选成员仅发布留言 · 点选左侧成员发起协作」。

### Fixed
- 修复 `studio/style.css` 中未定义的 `--surface-solid`、`--text-primary`、`--text-tertiary` 颜色变量，并增强「协作 / 自主」模式切换按钮选中态对比度。

## [0.1.0-alpha.10] - 2027-01-02

### Added
- 应用内更新新增「取消下载」按钮（`POST /api/update/cancel`），基于独立任务令牌避免取消后立即重下产生竞态，取消即清理临时 `.part` 文件。
- 应用内更新新增可选自定义 HTTPS 加速前缀输入框（不含凭据）及实时下载速率（`KB/s` / `MB/s`）展示。
- 站点线路新增备用地址移除入口（保留至少一条），并在移除当前首选地址时自动切回 `auto`。

### Changed
- 更新加速渠道移除失效的 `ghfast.top`，切换为实测可用的 `gh-proxy.com` / `edgeone.gh-proxy.com` / `hk.gh-proxy.com` / `ghproxy.net`。
- 手动指定的下载加速渠道改为严格模式（失败即明确报错，不再静默回退 GitHub 直连）；自动测速改为基于 `256 KiB` 真实流式吞吐量排序（过滤 HTML/纯文本错误页与极小截断响应）。
- 右侧「节点」面板全面精简为可折叠卡片：线路与世界默认收起、本机客户端自动折叠生成配对码、空间维护改为单行入口、已撤销设备默认折叠。

### Fixed
- 修复 Windows 下 `write_private` 覆盖已有 `remote-node.json` 时抛出 `FileExistsError` 导致添加备用线路、切换首选线路及增删远端 Agent 全报 `TypeError: Failed to fetch` 的根因（新增 `replace=True` 使用 `os.replace` 原子替换，并保持默认独占创建语义）。
- 修复 `office.py` 与 `world_hub.py` 中 `404`/`413`/未捕获 `500` 响应缺少 Tauri CORS 响应头导致前端只看到 `TypeError: Failed to fetch` 的问题。
- 修复 `_probe_best_url` 跨直连/代理尝试未重置计时器的偏差，并规范化协调中心源地址大小写以防止重复添加。
- 更新包落盘改为原子 `os.replace`。

## [0.1.0-alpha.9] - 2027-01-02

### Fixed
- 移除服务端 `Pair.members` 残留的 `min_length=1` 限制，真正支持两步法先配对后接入成员。
- 修复桌面端 `remote_pair` / `remote_members_add` / `remote_members_remove` 未捕获 `httpx.HTTPStatusError` 引发无 CORS 头 `500`（前端报 `TypeError: Failed to fetch`）的问题。

## [0.1.0-alpha.8] - 2027-01-02

### Added
- 桌面端远端连接新增通用多线路支持（`POST /api/remote/endpoints`）：可添加多个备用协调中心地址，默认并发探测并自动优选最快可达线路（直连/系统代理双试，断线自动切换）。

### Changed
- 将配对输入框占位符改为通用示例 `https://relay.example.com`，保持公开仓库不硬编码任何个人域名。

## [0.1.0-alpha.7] - 2027-01-02

### Fixed
- 修复 `office.py` 与 `app_maintenance.py` 对外部 HTTPS 地址硬编码 `trust_env=False` 导致忽略系统代理并触发 `[WinError 10054]` 的问题（本机回环地址仍保持直连）。

## [0.1.0-alpha.6] - 2027-01-01

### Added
- 新增服务端 `/api/pair` 自动跨世界匹配配对码并返回所属世界与世界列表，以及 `/api/device/worlds` 鉴权接口。
- 已撤销设备新增「删除记录」按钮（`/api/devices/{did}/delete`），可彻底清理旧配对记录与名下成员（保留历史任务与白板审计记录）。
- 启动时自动清理 `updates/` 中已下载完成的更新安装包与残留 `.part` 文件（`cleanup_update_installers`）。

### Changed
- 重构桌面端配对流程：未配对前仅需填协调中心地址与配对码一键完成鉴权配对；配对成功后自动加载世界列表并在下方点选或自定义增删本机 Agent。
- 顶栏与配对弹窗统一显示「默认世界 (default)」，并透传后端具体校验错误信息。

### Fixed
- 修复 `style.css` 中 `.members button` / `.local button` 广域选择器误匹配导致桌面端与服务端成员卡片文字竖排及删除按钮畸变的问题。
- 移除更新弹窗内嵌滚动条，统一由弹窗主体单层平滑滚轮滚动（`overscroll-behavior: contain`）。

## [0.1.0-alpha.5] - 2027-01-01

### Added
- 新增单设备多 Agent 接入（配对表单默认多行可自由增删 `Codex` / `Antigravity` / `WorkBuddy` / `Muse` / `豆包`）与跨端同步的 Agent 层「协作 / 自主」双模式切换（`/api/members/{mid}/mode`）。
- 新增跨端双向成员管理（`/api/devices/{did}/members`、`/api/members/{mid}/remove`、`/api/device/members`）：服务端与桌面端均可免重配增删 Agent、拉取同步，并自动将受影响进行中任务安全转为待核查。
- 新增应用内更新下载加速渠道选择与并发自动测速（自动测速 / GitHub 直连 / `ghfast.top` / `ghproxy.net` / `hk.gh-proxy.com`，失败自动回退且强制校验官方 SHA-256），进度条同步显示当前下载渠道。

### Changed
- 更新弹窗支持长日志滚动、后台异步下载与实时进度条，并修复下载时按钮误显“检查中…”。
- `nas.yml` 发布流程新增浮动渠道标签（`:alpha` / `:beta` / `:rc` / `:latest`），方便容器面板检测上游更新。

## [0.1.0-alpha.4] - 2027-01-01

### Added
- 在桌面端「节点」页新增免命令行的「接入远程 / NAS 工作室（输入配对码）」表单与持续接单控制（通过本地后端直连，避开浏览器跨域限制）。
- 新增按客户端勾选并持久化保存的「沿用客户端已有授权」开关（Codex / WorkBuddy 勾选后不再附加只读或忽略配置参数，Muse / 豆包等云端运行时默认保持完整原生环境）。
- 生成配对码时新增当前地址、一键复制、本机回环提醒及手机/命令行操作引导。

### Changed
- 解除本机 CLI 的 3 步与 30 分钟执行限制，改为持续接单直至手动暂停。
- 简化设备配对界面：将「接入设备（运行 Agent）」改为一键赋予完整设备权限配对码（预留后续在 Agent 成员层统一管理「协作 / 自主创作」双模式），并与「手机 / 随身白板」四档权限彻底分离。
- 将易混淆的顶栏「接入」按钮重命名为「挂载世界」并细化报错提示。

### Fixed
- 修复 Windows 桌面端点击「退出登录」后自动静默重登的问题，并补齐手机配对码模式在桌面壳下的 `apiBase` 地址传递。
- 修复 `release.yml` 单文件 PowerShell splat 缺少 `@(...)` 包裹导致发布失败的问题。

## [0.1.0-alpha.3] - 2027-01-01

### Changed
- 将 GitHub Release 发布产物切换为 **Tauri 2 + 无控制台 Python Sidecar** 原生桌面 NSIS 安装包（`AgentRelay_<version>_x64-setup.exe`），不再发布旧版 `AgentRelaySetup.exe`。
- 规范 GHCR 多架构镜像标签命名（`<version>`、`<version>-multiarch`、`sha-<短SHA>` 及 `<version>-amd64` / `<version>-arm64`），补充 MIT 开源协议与光暗双主题预览图。

### Fixed
- 修复应用内更新在仅存在预发布版本时请求 `/releases/latest` 返回 `404` 的问题，改为查询 `/releases?per_page=10` 并修复 `alpha.10 > alpha.2` 语义排序。
- 修复应用内更新下载未跟随 GitHub Releases `302` 重定向的问题（逐跳校验 HTTPS 安全边界），优先匹配 Tauri 2 NSIS 安装包。
- 在 Tauri 桌面端下载并校验完成后新增“立即安装并重启”能力（自动退出后台 Sidecar 避免文件占用），并修复弹窗版本号 `vv` 重复显示。

## [0.1.0-alpha.2] - 2027-01-01

### Added
- 新增 Tauri 2 + Python Sidecar 原生桌面壳（`src-tauri/`），支持无黑框启动、单实例锁、系统托盘、本机免手填令牌与 NSIS 标准安装卸载（[desktop.yml](.github/workflows/desktop.yml)）。
- 新增 `muse`（Meta Muse CLI / Model API）与 `doubao`（火山引擎 veCLI / Ark API）独立客户端适配器，默认保留官方运行时完整能力，防提示注入改由 `<untrusted_context>` 数据边界与平台权限/沙箱层承担。
- 默认接入公开仓库 GitHub Releases API 更新源（点击“检查更新”触发，解析原生 `sha256` 摘要）。

### Changed
- 将 3D 社区升级为程序化 PBR 微缩工作室（橡木地板、织物地毯、木格栅墙、实时屏幕 UI、转椅/台灯/吊灯/浓缩咖啡机与围巾眨眼角色，附 ACES 色调映射与泛光）。
- 统一安装向导、Web 工作台、手机端与 3D 场景为暖米白 / 暖炭灰 + 陶土橙（Terracotta）光暗双主题，并全面重设计复选框、单选、下拉、文件选择与共创设置界面。
- 将 Windows 安装维护向导重构为无边框圆角阴影 WPF 宿主，发布流程自动提取 `CHANGELOG.md` 对应版本说明并移除重复的 `SHA256SUMS.txt`。

### Fixed
- 修复 Docker / NAS 镜像缺失 `source_cache.py` 导致空间清理接口异常的隐患。
- 修复 Tauri 侧边进程 `SessionInfo` 缺少 `error` 字段时的解析失败问题。
- 修复 3D 桌腿横梁方向与共创模式切换按钮换行问题。

## [0.1.0-alpha.1] - 2027-01-01

### Added
- 全新光暗双主题与全屏 3D 悬浮毛玻璃工作台初版、非 Docker 更新框架与空间清理面板。
- GitHub Releases 工作流与独立拆分的安装包/便携包产物。

### Changed
- 精简根目录结构，分类迁入 `app/`、`native/`、`packaging/`、`legacy/`、`docs/` 并保持 `app/` 零跨目录依赖。
- 启动与维护时自动清理过期上传分片、陈旧临时文件并执行 WAL 截断。

### Fixed
- 修复安装向导侧栏遮挡、第 3 步卡片塌缩、令牌摘要比对与 `tests/` 路径引用，保持 `/api/health` 最小健康检查契约。
