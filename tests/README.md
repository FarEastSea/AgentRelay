# 测试与验收

从仓库根目录使用 Python 3.12 的模块入口。先按首页准备开发依赖。

| 入口 | 用途 |
|---|---|
| `python -B -m unittest discover` | 自动发现 tests 下的离线回归。可选 Qt 测试需要 PySide6 |
| `python -B -m unittest tests.test_society` | 单独验证交流圈 |
| `python -B -m tests.smoke.smoke_rejoin` | 使用临时库和模拟回复验证 TLS、重启和回执去重 |
| `python -B -m tests.smoke.smoke_office_ui --circle` | 已构建前端和 Edge 的桌面及窄屏演练 |
| `python -B -m tests.verify_preview` | 仅在有本地交付物和实测记录时核对证据 |

smoke 目录中包含打包自检、平台联调和真实客户端实验。部分脚本即使没有 --live 也会调用已登录的客户端或构建工具，请先审阅对应说明，避免批量执行。test_local_cli 仅在直接运行时启动合成会话。生产包的原生构建诊断及离线 NAS 打包仍引用此目录内的模块，勿直接删除。
