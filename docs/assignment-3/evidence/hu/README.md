# Assignment 3 · 胡知鱼的家庭控制台与用户验证

2026-12-17。以 [任务书](../../hu.md) 和 [马侧接线说明](../ma/handoff.md) 为准。原始验证的核心基线为 `adbf907`，时延、截图与统一入口证据固定在 [80a2f95](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/80a2f95783429f306e00870d4732d68c8d967ea2)。当时的独立入口和浏览器回归固定在 [370120a](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/370120a002252b98a594280e09d0a5ca54f1b61a)。原型限本机，未接实体设备。

**在仓库根目录运行 `python -m a3.gateway --case D`，打开终端打印的 HOUSEHOLD 完整链接。** 勾选准备确认后启动，运行时选暂停、请求协助、接管、调整、归还。第一次归还会被拒绝。重新接管并调整，第二次归还后等待折叠完成，再打开回放。若错过暂停时机，可新开任务。D 的拒绝开关在进程内只触发一次，换人测试前重启服务。

[判读与真人试用入口](walkthrough.md) · [启动与复验](run.md) · [研究记录和验收](evaluation.md) · [英文合稿素材与贡献核对](report.md) · [整组 PPT 工作稿](Group3_A3_Demo.pptx) · [讲稿与排练](presentation.md) · [可编辑 SVG](flow.svg)

![用户操作与接管状态](flow.png)

| 工作 | 本轮可复查的产物 | 还需什么 |
|---|---|---|
| H1–H4 | [网关](../../../../a3/gateway/)、[独立页面](../../../../prototypes/a3/)、[测试](../../../../tests/a3_ui/)。支持准备、运行、协助、只读回放及独立维护身份 | 配置写入与删除无核心接口，保持禁用 |
| H5 | [网页联调复核](verification-1217.md)覆盖四个软件任务和八场工作站自动记录 | 张独立操作 web-joint，胡按需排查网页问题 |
| H6 | [两名首次用户及两人改版复测](feedback-1216/follow-up.md)、[52 窗与 24 次整件审核](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/blob/8124e324a096ea13daf49a631e6acf72a30ff9d3/docs/assignment-3/evidence/hu/review-1216/README.md)、[100 次交互](timing.json)、[九页幻灯](Group3_A3_Demo.pptx)和[逐页讲稿](presentation.md) | 三人按主、备用路线各计时一次 |
| H7 | [反馈与提交核对表](presentation.md)、[第 8、9 项](report.md) | 课堂原话、组员签认、正式页码和回执待实际发生后核对 |

本次复核基于 `main` 的 `c60cb3a`，包含 [PR #36](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/36) 的 A2 课堂副本。A3 直接读取仓库中的 Z3 文件，录像不依赖个人临时目录。
