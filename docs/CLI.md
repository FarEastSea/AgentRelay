# 早期接力工具与 MCP 接入

以下内容适用于开发模式和旧版托盘程序。新版工作室见 [首页](../README.md)。旧版产物路径仅用于本地构建。

Windows 本地多客户端接力原型，Python 3.11+ 标准库。使用登录过的本机客户端，真实调用会消耗对应额度。此入口不启动 Office 服务。只使用可信项目和独立、空闲的测试会话。用户消息、角色和交接内容以明文保存在本地，并发给参与客户端。请勿放入凭据。

## 常驻桌面应用

[Windows 使用和卸载说明](WINDOWS.md)。当前入口为 artifacts/team/AgentRelay.exe。首次展开安装，关闭窗口后保留托盘。桌面进程统一调度，客户端使用 stdio 连接器，不再依赖聊天记录中的调用步骤。全局接入和通用连接器要求桌面端运行。下文的独立项目注册属于开发模式，仍可单独使用，已存在的同名项目注册可能覆盖全局配置。

快速接入页可分别启停 Codex、Antigravity 和 WorkBuddy。team_task 支持三方担任开发者或审计者，按任务 ID 跨客户端接力。应用内置授权目录、文件数量设置和通用 MCP JSON。咨询工具 consult_agent 允许发起方自定角色和协作顺序。任务列表、开发和返工接口继续保留，取消固定五轮截止。单次响应时限、项目边界、明确的文件授权和官方客户端自身策略仍生效。

构建使用 python -m PyInstaller --distpath artifacts/team AgentRelay.spec，再运行 python build_exe.py artifacts/team/AgentRelay。需要 Windows .NET Framework 4.x 编译器。请选用空的输出目录。隔离安装验证使用 python -m tests.smoke.smoke_distribution artifacts/team/AgentRelay。

## 桌面 Codex 项目接入

在受信任的项目中，AgentRelay 可注册为本地 stdio MCP。依赖已登录的 agy CLI 和 Python MCP SDK 2.2.0。注册使用当前 Python 与 relay_mcp.py 的绝对路径，移动程序前请先停用。仅为可信项目启用。不会覆盖其他同名注册，不写全局提示词，不设置常驻服务。

```powershell
Set-Location "<AgentRelay 仓库目录>"
python -B integration.py status
python -B integration.py enable
python -B review_app.py --project .
python -B integration.py disable
```

可以直接说「邀请 Antigravity 直接修改 dashboard.py，增加已关闭任务筛选。你审计并测试，有问题打回原会话，验收后汇报。」客户端加载了 invite_antigravity 时直接调用。已打开的会话不保证热加载。当前会话若可执行命令，Codex 也可以用 invite_call.py 启动相同的本地 MCP 工具。该入口使用当前工作目录，接收标准输入 JSON，不依赖持久注册。

```powershell
'{"decision":"DEVELOP","task":"Add a retired task filter","edit_file":"dashboard.py"}' | python -X utf8 -B invite_call.py
```

- DEVELOP 可同时传 edit_files 和 create_files，分别列出已有和需要新建的源码文件。默认总计 8 个项目相对路径，可配置为不限制数量，父目录必须存在。兼容旧的单文件 edit_file。省略文件时只生成方案。工具签名升级后，已加载旧版的 Codex 进程需重新加载 MCP 才能看到新参数，也可直接使用 invite_call.py。
- 新文件由协调器排他创建占位，Antigravity 通过 edit_file 写入源码。每个文件每轮支持多处精确替换，拒绝链接、歧义、重叠和外部变更。完成后逐文件校验摘要。多文件修改不具备事务性，异常时清除未写入的占位，已修改内容保留供复核。强制终止留下的原始占位可随 retire 清理。仅在可信项目中使用，校验不能隔离 CLI 自身权限或限制免审批读取。
- 例如在当前对话中说「邀请 Antigravity 修改 dashboard.py，同时新建 test_summary.py，你负责审计和返工」。首次委派固定文件范围，后续 FIX 和 DONE 不再传路径。
- FIX 使用原 task_id 和具体审计意见，沿用原文件、原 AGY 会话。STATUS 返回状态摘要。DONE 传验收证据，记录验收前再次核对文件摘要。直接编辑模式不接受零次编辑的任务。返工次数由发起方决定。
- 任务和交接内容以明文保存在 AGENTRELAY_HOME 下的 invites，默认在 ~/.agentrelay/invites。不要传递秘密。发生中断先核实原生会话和实际文件，不自动重发。仅对有成功历史、最近 FIX 明确取消且文件未变化的任务，可运行 `python -B manage_invite.py recover-canceled 任务UUID` 恢复待审状态，保留取消记录。已经写入的项目成果不会随停用删除。

### 查找并继续协作

在项目目录运行 `python -X utf8 -B invite_call.py --list` 可查询最近 20 个任务。新加载的 MCP 提供 list_relay_tasks，按项目列出任务编号、会话编号、状态、轮数和文件名，不返回请求正文。可选 status 和 offset 做筛选和分页。继续前用 STATUS 核实任务，只有 review 状态允许 FIX 或 DONE。

启动看板时加 `--project .` 只显示当前项目，省略时显示所有本地项目。搜索框可与状态筛选组合，支持项目路径、会话、任务编号、请求和文件名。关闭看板不影响 Codex 启动的 stdio MCP 进程。

### 退出和清理

- 统一控制台从托盘退出后停止刷新。任务页只读，项目与接入页可修改配置。
- 停用集成只移除本项目 .codex/config.toml 内受管理的段落。若段落已被修改，保留并提示冲突。已加载的进程可能需要等客户端断开才退出。卸载前逐项目执行 disable 和 status，确认 disabled 后再移除应用文件。
- `python -B manage_invite.py status 任务UUID` 查看状态。确认不再继续的未完成任务可用 retire 关闭。purge 永久删除指定已验收或已关闭的本地任务和锁，保留客户端历史和项目成果。不会自动清空其他任务。

## 临时 Codex CLI 通过 MCP 邀请 Antigravity

可选入口依赖 Python MCP SDK（已测 mcp 2.2.0），普通 relay.py 不需要这个包。使用本机已登录的 Codex 和 agy CLI。无需安装全局服务。下面两种用法都会实际消耗模型额度。

```powershell
# 自动验收，使用随机临时目录
python -X utf8 -B codex_invite.py --exercise

# 交互式启动新的 Codex CLI 会话，路径替换成可信项目
python -X utf8 -B codex_invite.py --project D:\workspace\MyProject --goal "邀请 Antigravity 检查价格计算，你复核并打回错误"
```

启动器用本次进程的 -c 参数注册本地 stdio MCP，退出即解除，无需 codex mcp add/remove。没有监听端口，不向已打开的桌面会话注册工具。交互模式会在进程参数中包含目标，请勿传入秘密。客户端自身可能保存历史记录。项目文件的改动不会随退出自动撤销。

Codex 调用 invite_antigravity，首次 DEVELOP 新建 AGY CLI 会话，后续 FIX 复用该 ID。每个 MCP 进程只处理一个任务，最多 5 次委派。发生超时或送达不明时停止，核实原会话和文件后再操作。重启 MCP 不恢复进度。普通模式保留 Codex 工具审批，审计使用只读沙箱，ACP 请求授权时停止。该模式尚不能自动批准任意项目编辑。

自动验收使用临时 Codex exec --ephemeral 进程，仅为样例指定邀请和读取两个工具的调用权限。AGY 的 edit_file 授权限定为当前样例文件、精确变更和单次许可。Codex 首次读盘审计，给出 FIX，再读盘复核。验收检查两轮会话 ID、四次文件状态、随机标记和 DONE。正常退出或 Python 异常时清理本次临时目录，强制终止可能留下 relay-mcp-lab-*，请先核对目录归属。原生 AGY 测试会话保留。

## 桌面开启时跟踪消息

```powershell
python -X utf8 -B relay.py --follow --project . --agy-id $agyId --codex-id $codexId --workbuddy-id $workbuddyId
```

任选一到三个 ID。终端先显示每个会话最后两条可识别的消息，随后每 0.5 秒读取追加的完整 JSON 行，Ctrl+C 结束。只读本机日志，不发送提示，不改变客户端窗口。仅跟踪落盘文本，显示顺序按轮询顺序，不能证明桌面已呈现或模型已完成。Codex 需要未压缩的本地历史。日志被截断或替换时请重新启动跟踪。终端内容可能涉及隐私。

- Codex 可选 `--codex-mode shared`，经本机 app-server proxy 连接已运行的共享服务。服务不可用时停止，不自动启动或回退。仅连接同一服务的客户端能共享内存状态。已用两个连接验证历史和改名事件，未验证桌面 GUI 收到消息。默认独立 app-server 和共享模式都会在检查时记录末轮 ID，并在发送后回读核对回复。
- Antigravity 的 `--inspect-desktop` 在客户端开启时可用。实测 ACP 恢复原上下文后，导出日志领先桌面索引 3 步。桌面历史写入仍要求客户端退出，检测到导出记录与索引的步数或最后用户输入位置不符时暂停。不要在过期页面继续发送。`--doctor --transport desktop` 会列举会话，也要求退出桌面端。
- WorkBuddy 5.13.2 实测 CLI 新回复已写入原会话，重复点击当前标题、F5、Ctrl+R 都未刷新，切走再切回可见。

## 验证环境

在项目目录运行。demo 和单测不调用模型。test_local_cli 在临时 CODEX_HOME 恢复合成历史。doctor 启动 ACP 查询元数据，可能刷新索引。桌面开启时只看索引可用 inspect-desktop。

~~~powershell
python -B -m unittest
python -B -m tests.smoke.test_local_cli
python relay.py --demo --order workbuddy agy codex
python relay.py --doctor --transport desktop
python relay.py --list-sessions --project .
python relay.py --inspect-desktop --project . --agy-id $agyId
~~~

- Antigravity 的 --transport acp 使用独立 CLI 配置，可与桌面端同时运行。--transport desktop 指向桌面历史，要求先退出桌面端。Windows 下检查 Antigravity.exe、唯一项目、会话 ID 和空闲状态。状态为空且没有忙碌或终止标记时，先尝试加载再检查。列举后恢复可能暂时清空状态，发送前最多等待 6 秒恢复明确空闲。忙碌、被中断、未知均停止。--transport cli 是旧版文本命令，无法同样验证项目。可设置 AGY_EXE。
- Codex 默认使用 app-server，按线程、项目、最后一轮及 turn ID 核对回复，只读沙箱，不授予审批。新连接只能观测自身加载的状态，无法保证与桌面进程互斥。记录上次成功交接的 turn ID，检测到新增轮次即暂停。--codex-mode exec 可选用旧版命令，权限由本机 CLI 配置控制。CODEX_EXE 可指定原生程序。按 CODEX_HOME/state_5.sqlite 查找普通和压缩历史，排除归档和子代理，发现文件不保证可以恢复。
- 参数 workbuddy 表示腾讯客户端。默认优先查找 PATH 上的 CodeBuddy CLI，使用 ~/.codebuddy/projects。未找到时查找 WorkBuddy 桌面内置版，使用 ~/.workbuddy/projects。指定 WORKBUDDY_INSTALL 可强制选择桌面安装目录，WORKBUDDY_EXE 的优先级最高。WORKBUDDY_HOME 指定数据目录，WORKBUDDY_NODE 指定 Node。两套历史和登录态分别验证。规划阶段使用 plan 模式，禁用内置工具和额外 MCP。

## 腾讯 CLI 登录

建议使用 npm 全局安装。已经安装时跳过安装命令。在交互界面按提示登录，必要时输入 /login。退出后在同一个 Node 环境中启动 Relay。旧的 WORKBUDDY_EXE 环境变量如指向临时 npm 缓存，需要先取消该覆盖。

~~~powershell
npm install -g @tencent-ai/codebuddy-code
codebuddy
python relay.py --doctor --transport desktop
~~~

CLI 的 JSON 可能包含整个会话事件数组。仅接受唯一且位于末尾的成功 result，并核验会话 ID。Relay 只转交最终回复，不保存中间推理。桌面导出日志和腾讯本地历史发生外部变化时会暂停，文件时间戳可能受延迟写入影响。

## WorkBuddy 桌面会话接力

在 Windows WorkBuddy 5.13.2 和 npm CodeBuddy CLI 2.192.0 的独立会话验证。可保持桌面客户端运行。先等目标任务完成，切到新建任务页或其他会话，将这条会话留给 Relay。接力期间不要在同一会话输入。完成后重新打开该会话。停留在同一聊天页时，实测不会自动显示外部新增消息，重新进入后可见，桌面模型也能回忆 CLI 回复。

~~~powershell
python relay.py --list-sessions --project . --workbuddy-profile desktop
python relay.py --inspect-workbuddy --project . --workbuddy-id $workbuddyId
python relay.py --check --project . --workbuddy-profile desktop --workbuddy-id $workbuddyId --codex-id $codexId
python relay.py --run --project . --workbuddy-profile desktop --workbuddy-id $workbuddyId --codex-id $codexId --first workbuddy --goal "只核对会话标记，不使用工具" --limit 1
~~~

--workbuddy-profile desktop 与 AGY 的 --transport 独立。该模式仍使用独立 CLI 的 --resume，只在子进程设置 CODEBUDDY_CONFIG_DIR 指向 ~/.workbuddy，可用 WORKBUDDY_DESKTOP_HOME 覆盖。CLI 也可能加载此目录的其他配置，限可信目录。--inspect-workbuddy 只读取本地会话，避免用会追加 session-meta 的 ACP load 充当只读探测。Relay 不直接写入客户端历史，不复制数据库，不建立目录链接。

发送前检查会话 ID、项目、尾部状态与历史摘要。CLI 完成后核对旧内容完整、只追加一对消息、父消息关系、输入和回复。下一阶段发送前再次检查外部变更。桌面应用没有参与 Relay 的文件锁，仍有检查和发送之间的竞争窗口，历史落盘也不能证明实时空闲。发现并发或异常先暂停。

若桌面发送存在 pending 且已经在原会话看到完整回复，可先执行下方补录。程序仅在旧历史摘要、原始请求、消息链及唯一完整回复匹配时记录，不会调用模型。补录成功后再继续接力。

~~~powershell
python relay.py --continue-run --name $runId --resolve desktop-reply
python relay.py --continue-run --name $runId --limit 1
~~~

## 真实接力

先将变量设为独立测试会话的 UUID。双端任选两个 ID，三端默认 WorkBuddy 规划、AGY 执行、Codex 审计。可用 --order 列出全部参与者，或用 --first 调整首位。--roles 按顺序指定职责，提示词不改变工具权限。常规 ACP 不批准权限请求，遇到需审批的编辑会暂停。

~~~powershell
python relay.py --check --project . --transport desktop --agy-id $agyId --codex-id $codexId
python relay.py --run --project . --transport desktop --agy-id $agyId --codex-id $codexId --goal "不使用工具，核对两端的测试标记" --limit 1
python relay.py --run --project . --transport acp --order workbuddy agy codex --workbuddy-id $workbuddyId --agy-id $cliAgyId --codex-id $codexId --goal "检查测试项目" --limit 3
~~~

NEXT 交给下游，FIX 退回执行，REPLAN 退回首位，只有末位 DONE 才通过。PAUSE、异常标记或同一角色重复回复会暂停。每次回退消耗一轮，默认 1，0 为无限制。各方收到目标和其他角色最近的完整回复。

状态文件默认在 ~/.agentrelay，AGENTRELAY_HOME 可覆盖。$runId 为状态文件名去掉 .json。多个进程须共用状态目录，锁只覆盖 AgentRelay。暂停和停止在下一次发送前生效，已开始的调用可能继续。停止后不再续跑。

~~~powershell
python relay.py --pause --name $runId
python relay.py --continue-run --name $runId --limit 2
python relay.py --stop --name $runId
~~~

每次发送前原子保存 pending。超时、中断或空回复后禁止自动重发。先检查客户端原会话和实际文件。确认从未送达才用 --continue-run --name $runId --resolve not-sent。已完成时将核实过的完整回复通过标准输入传给 --continue-run --name $runId --resolve record-reply，仅补录。部分执行或无法确认时保留暂停。跨客户端没有分布式事务。不要同时在桌面操作同一会话。

## 联调与证据

- python -m tests.smoke.live_check --agy-id $agyId 只做本地预检。加 --live 会在确认桌面关闭后创建 WorkBuddy 和 Codex 测试会话，再续聊三方，最多 5 条模型提示。遇到错误停止，live- 文件只供诊断。
- python relay.py --verify-turn --agy-id $agyId --desktop-marker $marker 会校验专用会话的 Relay- 标记并实际发送一次回忆请求，随后回读。
- python -B -m tests.smoke.file_check 是专用返工实验。先在独立 Codex 测试线程中生成带唯一交接码的 relay-lab/price.json 两步计划，首步仅改 units 为 3，保留 total 为 0，收到 FIX 后改为 21。用空闲 AGY CLI 测试会话执行下方命令，要求 relay-lab 尚不存在。只允许单次 edit_file 精确修改指定字段。另建独立 Codex 审计线程，通过实验性动态工具主动读取 price.json 和每轮重新生成的 audit.txt。验证两次随机值、四份快照、审计消息及 AGY 的 FIX 回放。--resume-after-edit 只用于人工确认首次编辑已完成且尚未通过初审的实验。

~~~powershell
python -X utf8 -m tests.smoke.file_check --live --agy-id $cliAgyId --codex-id $planId --code $handoff
~~~

也可用 --workbuddy-id 替换 --codex-id，从独立腾讯会话的最后一条已完成回复读取同样的方案。方案须包含交接码、relay-lab/price.json、FIX，末行 NEXT。此模式将目录映射为 relay-lab-加会话 UUID，保留原方案、快照和实际交接记录。

参考 [Codex app-server](https://developers.openai.com/codex/app-server/)、[Antigravity ACP](https://antigravity.google/docs/ide/extensions/acp/) 和 [CC Switch 的 Codex 历史发现](https://github.com/farion1231/cc-switch/blob/main/src-tauri/src/session_manager/providers/codex.rs)。未直接改写客户端数据库。当前保留按任务原子替换 JSON 的方式，等需要跨任务查询、多进程队列和审批事务时再考虑 SQLite。
