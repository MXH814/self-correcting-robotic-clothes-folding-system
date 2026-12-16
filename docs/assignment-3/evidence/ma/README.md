# 马祥珲 · Assignment 3 任务核心与实验交接

**家庭用户什么时候可以接管？** 当左袖疑似滑脱时，先撤销旧动作，核实设备是否静止，再用新观测判断能否继续。收到停止回执时，用户仍需等待。抓住左袖、完成折叠、质量通过和全程无协助分别记录。

**12/16 软件候选 [bbdeb47](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/tree/bbdeb4780e59739958c218f51440e5df82dbb9ab)**　浏览器、网关、任务核心和软件执行端已经联动。独立 Isaac 停稳实验和两批整件试次已按原始包复算。网页实时控制 Isaac 仍锁定。当前没有整件自主成功率，个人判读和同轮停稳证明仍缺。

| 要做什么 | 从这里开始 |
|---|---|
| 换演示机 | [排练包操作卡](classroom.txt) · [打包与核对](run.md#课堂排练包) · [打包脚本](package_demo.py) · [本机检查](classroom-check.json)。含九页幻灯、两段 Isaac 实录和一段软件录像 |
| 自己动手操作 | [运行说明](run.md) · [场景 C、D 软件备用录屏](Group3_A3_Software_CD.mp4) · [录像核验](software-cd.json) |
| 核对接口和工作站 | [正式接口](../../interfaces.md) · [三端联调检查表](../../integration-checklist.md) · [三条执行路径](integration.md) · [HTTP A–C](contract-rc.json) · [网页 A–D](joint-rc.json) |
| 准备讲解 | 下载[离线交互页](Group3_A3_Ma_Review.html)，用浏览器打开。切换四种授权场景、两种检测器、两种接触模型，查看 8 次停稳。全页只读 |
| 合并技术报告 | [英文 Word](Group3_A3_Ma_Integration_Draft.docx)覆盖第 1–4、6 项，共 10 页。第 9 页独立记录 P4，第 10 页记录三次 AI 辅助开发与复核。[英文源稿](report.md) · [图源](figures.py) · [Word 生成器](build_report.py) |
| 准备课堂与提交 | [个人讲稿和九项交付索引](defense.md) · [组内分工](../../README.md) · [个人待办](../../../../README.md#马祥珲) |

**独立判读提醒**　下方材料含试次分组、AI 预检及对照结果。需要独立判读的成员先使用[空白包流程](../hu/walkthrough.md#独立判读)，保存个人原判和已知信息后再看结果。

## 用三分钟检查这次交付

在[仓库根目录](../../../../)运行。只需 Python 3.9 或以上版本，脚本场景使用标准库。

```powershell
python -m a3.run
python -m a3.run --case B --out runs/check-B
python -m unittest discover -s tests/a3_core -v
python -m a3.core.stale_alert --out runs/check-alert.json
```

第二条创建 `runs/check-B` 并导出完整事件。每次换用新输出名，保留前一次原始结果。B 的示例见[跨接口记录](handoff-B.json)。所有动作用软件计数，未调用机器人 SDK。

| 老师关心的问题 | 现在能展示什么 | 需要继续验证什么 |
|---|---|---|
| 家庭用户何时需要介入 | B 的等待、C 的锁定、D 的归还失败可操作。[U01 初试与 U02 复测](../hu/walkthrough.md)促成提示和回放名称调整。两批提前释放试次各少了 3 次求助 | 改版后能否独立判断和接管，实际等待是否减少，完成的衣物是否合格 |
| 怎样证明可替换 | [同一批 RGB 输入](p2-replay.json)在[第 989 帧](p2-conflict.json)引发不同决定。授权规则保持一致，未登记配置被拒绝 | 独立衣物上的误报和漏报。执行端替换还需完整任务能力和停稳证据 |
| 从仿真到应用的差距 | [P3 与 P4](evaluation.md)区分可见线索、隐藏几何、脚本结束和质量。[跨进程测量](workstation.json)把回执与停稳分开 | 独立原判、同任务停稳、可观测接触证据，以及后续实物验证 |

## 本人分工到哪一步

| 包 | 已交付 | 完成边界 |
|---|---|---|
| M1 | [Engine](../../../../a3/core/engine.py)、[Runtime](../../../../a3/core/runtime.py)、[守卫条件](../../../../a3/core/guards.py) | 三条校验来源、任务／设备／控制权三种状态，可独立运行 |
| M2 | 优先级、撤销、计次、预算、异步评分、[候选检查](../../../../a3/core/candidates.py) | 固定重抓为诊断策略。概率筛选只有离线合同，缺经验证的候选预测模型 |
| M3 | [SQLite](../../../../a3/core/ledger.py)、中断对账、权限、只读回放、独立补评、[有限维护操作](../../../../a3/core/maintenance.py) | 强制结束、反复重启、存储只读与权限已测。调整后续配置和删除本人历史回放限本地软件核心，网页未开放 |
| M4 | [检测端口](../../../../a3/core/detectors.py)、[冻结模型和距离法回放](../../../../a3/core/replay.py) | 真实算法和历史输入已验证。未用 A/B 调阈值，未做独立准确率验收 |
| M5 | [统一入口](../../../../a3/run.py)、A–F、[合同检查](check_contract.py)、[网页检查](check_web.py) | HTTP A–C 与网页 A–D 已复跑。仿真入口拒绝证据不全的能力 |
| M6 | [P1–P4 和 T01–T18](evaluation.md)、[工作站核验](../../../../a3/core/workstation.py)、[分批汇总](../../../../a3/core/pilot_report.py)、[软件回归](regression-rc.json) | 两批各 12 条先导，逐试次核对预检。原始映射、个人评分和同轮停稳仍需补充。正式试次计入 0 条 |
| M7 | [英文技术合稿](report.md)、[九项索引与修订记录模板](defense.md) | 待三人排练、封版确认、课堂反馈与 Canvas 回执 |

## 复跑版本

[候选版测试](regression-rc.json)在空目录导出后跑通 389 项仓库测试和 1 项独立离线包检查。Python 3.9、3.12、3.13 各跑同一批 120 项核心测试。用 `python -S docs/assignment-3/evidence/ma/verify.py` 检查状态序列、预检统计、录像摘要、Word 与交互页。原始包另按[工作站复算命令](run.md)复核。

[逻辑结构](logical.svg) · [授权时序](sequence.svg) · [部署](deployment.svg) · [技术架构](technology.svg) · [可编辑图源](figures.py)

## 历史交接记录

[12 月 14 日联调与处理记录](integration.md) · [首轮网页复测](joint-results.json) · [早期接线样例](handoff.md) · [左袖局部对照](p4-diagnostic.json)

12 月 14 日复测使用[核心 1b67391](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/1b6739127fe4c533e063e6cf31fb0a11b10a34b9)。[三个 Python 版本的独立复跑](regression.json)各通过 100 项核心测试。主线在 Python 3.9 下通过 307 项完整回归，另通过 1 项课堂离线包校验。以下记录保留首次交接时的版本和测试数量。

- [f23533e](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/f23533e09b119ec3ee52304ecaebb2643dda3327) 固定本次交接的运行代码，含[进程退出测量](t18-rms.json)。[A2 与计划基线](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/264d5330b4ba20d67e2bfdafb6bf96e222e360d5)中的研究、仿真和界面代码保持原样。
- [自动验证记录](verification.json)给出环境与复算摘要。Python 3.9、3.12 各 70 项核心测试，完整回归在 Python 3.9 上共 277 项。实测按本次软件环境解释。
