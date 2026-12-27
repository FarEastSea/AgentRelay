# AgentRelay

Windows 本地协作原型，Python 3.11+，仅用标准库。通过两个官方 CLI 轮流交接，双方独立登录。无 Web 服务，无模型代理。尚未验证真实桌面会话互通。

## 快速体验

```powershell
python relay.py --demo
python relay.py --demo --first codex
```

演示不访问账号或项目。实际运行前请确认两个 CLI 能在目标仓库访问对应的空闲会话。建议先用临时仓库和专用会话。可用 AGY_EXE 和 CODEX_EXE 环境变量指定可信程序的完整路径。

```powershell
python relay.py --run --project "<项目目录>" --goal "核对指定问题及其回归证据" --agy-id "<UUID>" --codex-id "<UUID>" --first codex --roles "只读分析" "只读验收" --limit 1
python relay.py --continue-run --name "<上次打印的状态文件名去掉.json>" --limit 2
```

- 角色按先后顺序填写，只是提示词。实际权限由各客户端控制。请勿在有敏感信息或不受信任的工作区直接启用。
- 双方最终回复会完整发给另一方，并以明文保存在用户目录 .agentrelay 下。不要输入密钥。不要并发运行同一会话。
- 一轮包含双方各一次回复。默认每次启动最多一轮，0 表示不限轮次，会持续消耗额度。第二方返回 DONE 时结束，NEXT 继续。PAUSE、未知标记或同一方相邻两次完全相同的回复触发暂停。
- 继续时沿用原配置，重新计算本次轮次预算。中途 Ctrl+C、超时或异常后先核实客户端执行情况，未记录的步骤可能重复。单次等待上限 30 分钟。
- 暂不支持语义重复识别、Web 管理、并发锁或自动发现桌面会话。
