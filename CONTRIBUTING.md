# 协作约定

- `main` 保留可审阅、可复现的版本。组长马祥珲的修改经检查后可直接推送 `main`；若使用 Pull Request，Codex 可在检查通过后代为合并，无需再次请求批准。
- 其他组员以 `feat/`、`fix/`、`docs/` 开头创建工作分支，通过 Pull Request 提交，由 Codex 协助组长审查；发现问题时提出具体修改要求，不跳过审查直接合并。
- 每次提交只处理一个明确任务，写清改动与验证方式。
- 仿真、算法、前端的接口由三人确认，明确字段、单位、时间戳、错误和状态含义。
- 需求变化记录原因、受影响需求编号、负责人和验收影响，并同步文档、模型与界面。
- 实验保留环境/模型版本、配置、种子、数据划分、方法、结果及失败原因。
- 不提交密钥、个人访谈原始资料、数据集、模型权重、虚拟环境和批量运行输出。
- GPU 费用与人工时间从开发开始记录；估计值与实际账单分别保存。
- 界面演示、文档验收与机器人性能结果分别记录；只有实际执行的测试可记为通过。

## 开始协作

从最新的 `main` 建工作分支，先看[首页任务清单](README.md#assignment-3-任务清单)与[工位交接单](docs/assignment-3/station/README.md)。按[需求与验收对照](docs/assignment-3/README.md)选择要复测的场景。改动需求时对照[英文 SRS](docs/requirements/SRS_EN.docx)和[项目路线图](docs/roadmap.md)。

- 胡知鱼在 [prototypes/a3/](prototypes/a3/) 开发。从仓库根目录执行 `python -m a3.gateway --case D --port 8030`，打开终端输出的 HOUSEHOLD 链接。[前端自测](docs/assignment-3/station/frontend.md)可在本机完成。
- 张茗博从包含前端提交的 `main` 开分支。先按[整件联调](docs/assignment-3/station/workstation.md)在原场景复测，再试输送工位。工作站的命令和依赖见[复跑指引](docs/assignment-3/station/receipt.md)。
- 提交 PR 时附运行提交号、环境和对应检查项的结果。可在本地浏览器打开 [工位验收单](docs/assignment-3/station/handoff-1225.html)导出记录。交接时注明尚未验证的项目。
