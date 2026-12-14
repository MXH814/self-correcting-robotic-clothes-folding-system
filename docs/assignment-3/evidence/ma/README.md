# 马祥珲 · Assignment 3 任务核心与实验交接

**家庭用户什么时候可以接管？** 当左袖疑似滑脱时，先撤销旧动作，核实设备是否静止，再用新观测判断能否继续。收到停止回执时，用户仍需等待。抓住左袖、完成折叠、质量通过和全程无协助分别记录。

合并后的[接口约定](../../interfaces.md) · [工作站联调检查表](../../integration-checklist.md) · [A/B/C 软件复测](contract-v1.json) · [检查程序](check_contract.py)

截至 2026-12-14，马的核心已在普通电脑上独立运行。场景限定为固定桌面、双臂、单类上衣的研究原型。**已在合入主线的版本走通浏览器、网关、核心和软件执行端，并复算独立的左袖诊断。尚无网页到 Isaac 的在线控制、首次用户结果或正式盲测成绩。**

[12 月 14 日联调记录](integration.md) · [三方软件复测](joint-results.json) · [左袖 12 次局部对照](p4-diagnostic.json) · [合并前的复审记录](integration.md#两份-pr-还要改什么)

[三人分工](../../README.md) · [从零运行](run.md) · [两条接口](handoff.md) · [四项实验与 18 项验收](evaluation.md) · [英文报告初稿](report.md) · [展示与交付清单](defense.md)

**给组员直接阅读**　下载[交互讲解页](Group3_A3_Ma_Review.html)后用浏览器本地打开。四项情形均只读，不会发出指令。[英文 Word 合稿素材](Group3_A3_Ma_Integration_Draft.docx)共 9 页，覆盖第 1、2、3、4、6 项。表格和正文可编辑。插图原件见下方 SVG 与图源。两份材料均为组内草稿，后续按同一联调版本更新。

## 用三分钟检查这次交付

在[仓库根目录](../../../../)运行。只需 Python 3.9 或以上版本，脚本场景使用标准库。

```powershell
python -m a3.run
python -m a3.run --case B --out runs/check-B
python -m unittest discover -s tests/a3_core -v
python -m a3.core.stale_alert --out runs/check-alert.json
```

第二条创建 `runs/check-B` 并导出完整事件。每次换用新输出名，保留前一次原始结果。B 的示例见[跨接口记录](handoff-B.json)。所有动作用软件计数，未调用机器人 SDK。

| 老师关心的问题 | 这次可以现场验证的变化 | 仍要拿到的证据 |
|---|---|---|
| 柔性物体操作的应用定位 | 用同一用户问题串起 B 的等待、C 的锁定与 D 的归还失败。按任务展示恢复、介入、结果和质量 | 胡的首次使用者能否独立判断、等待时长，以及 P4 的求助差值 |
| 怎样证明系统结构可扩展 | [两种检测器](p2-replay.json)接同一段 RGB，[第 989 帧](p2-conflict.json)产生不同决定。授权规则保持一致，未登记配置被拒绝 | 张的执行端切换，胡确认两个结果在同一界面正确展示 |
| 从仿真走向应用还缺什么 | 历史几何与 RGB 分歧触发保守处理。真实停稳需要采样、屏障和队列证据。只收到 ACK 会锁定 | 同窗口关掉内部几何的 P3、独立盲判、设备端停止测试 |

## 本人分工到哪一步

| 包 | 已交付 | 完成边界 |
|---|---|---|
| M1 | [Engine](../../../../a3/core/engine.py)、[Runtime](../../../../a3/core/runtime.py)、[守卫条件](../../../../a3/core/guards.py) | 三条校验来源、任务／设备／控制权三种状态，可独立运行 |
| M2 | 优先级、撤销、计次、预算、异步评分、[候选检查](../../../../a3/core/candidates.py) | 固定重抓为诊断策略。概率筛选只有离线合同，缺经验证的候选预测模型 |
| M3 | [SQLite](../../../../a3/core/ledger.py)、中断对账、权限、只读回放、独立补评 | 真子进程强制结束、重复重启和数据库只读故障已测。已测本地网页会话和只读回放。真实设备资源授权仍待接入 |
| M4 | [检测端口](../../../../a3/core/detectors.py)、[冻结模型和距离法回放](../../../../a3/core/replay.py) | 真实算法和历史输入已验证。未用 A/B 调阈值，未做独立准确率验收 |
| M5 | [统一入口](../../../../a3/run.py)、A–F、[一条 17 消息追踪](handoff-B.json) | 已在 #38、#39 的隔离组合上通过网页 A–D。Isaac 在线执行仍锁定 |
| M6 | [P1](p1.json)、[P2](p2-replay.json)、[T18](t18.json)、[P4 汇总器](../../../../a3/core/study.py)、架构图和变更记录 | 复算左袖局部结果，P3 独立盲判、严格配对 P4 与 GPU 账单待补 |
| M7 | [英文总结、设计、实现、评价与开发反思](report.md)、[九项索引](defense.md) | 待整合其他两人的实测、课堂反馈、视频、封版检查和 Canvas 回执 |

## 代码与复跑基线

本次追加验证使用[核心 1b67391](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/1b6739127fe4c533e063e6cf31fb0a11b10a34b9)。[三个 Python 版本的独立复跑](regression.json)各通过 100 项核心测试。主线在 Python 3.9 下通过 307 项完整回归，另通过 1 项课堂离线包校验。以下记录保留首次交接时的版本和测试数量。

- [f23533e](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/f23533e09b119ec3ee52304ecaebb2643dda3327) 固定本次交接的运行代码，含[进程退出测量](t18-rms.json)。[A2 与计划基线](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/264d5330b4ba20d67e2bfdafb6bf96e222e360d5)中的研究、仿真和界面代码保持原样。
- [自动验证记录](verification.json)给出环境与复算摘要。Python 3.9、3.12 各 70 项核心测试，完整回归在 Python 3.9 上共 277 项。实测按本次软件环境解释。
- [逻辑结构](logical.svg) · [恢复授权时序](sequence.svg) · [部署与技术边界](deployment.svg) · [可编辑图源](figures.py)。图中网关与软件执行端已按隔离副本实测更新，在线 Isaac 路径仍为虚线。三份黑白 SVG 可独立插入报告。
- 课内正式提交前，按[整组计划](../../presentation.md)吸收两位组员的结果和课堂反馈。这里的通过数只覆盖实际运行过的测试，无人代签验收。
