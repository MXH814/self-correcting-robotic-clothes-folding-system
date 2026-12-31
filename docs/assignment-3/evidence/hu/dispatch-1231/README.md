# 工位首次派发与质检差额复测

胡知鱼 · 2026-12-31 · 基线 `c44317c` · [前端提交 e060667](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/e0606679e707d4fe10f4adeb856650253cb591e4)

本次在 Windows 上用 Edge 159.0.4402.78、Playwright 1.65.2 和 Python 3.12.9 复测。下列截图取自浏览器模拟快照，没有接入相机。未重跑 Isaac，未增加真人试用样本。

## 场景 C 缺少抓持信号

[#57 的联调记录](../../zhang/station-main/README.md)中，三轮 C 的运动指令均为零。自动首轮从 1593 到 1844 ms、自动复测从 1508 到 1759 ms，页面都曾显示“正在折入左袖”约 251 ms。此时 `LEFT` 只是计划阶段。人工轮最先看到的是“已请求停止”。

修复后，当前任务收到首次自动动作的 `ORDER_SENT` 才显示折叠动作。这个事件表示指令已发出，不能用来证明衣袖已折好。动作获批、准备派发、人工调整和上一任务的派发均不会触发切换。

| 浏览器检查 | 复测结果 |
| --- | --- |
| [启动后尚未派发](pre-dispatch.png) | 标题为“正在核对抓持信号”，进度条停在第一步。左袖未高亮，暂停和终止可用。 |
| [缺信号且已停稳](missing-signal.png) | 先提示停止进度，确认停稳后显示“需要协助”，说明缺少抓持检测输入。整件仿真仅提供终止操作。 |
| 收到派发后 | 左袖动作正常显示。即使首条派发已移出最近五条记录，暂停后继续仍显示左袖。切换任务时清除旧记录，事件游标重置后可从当前任务的只读记录恢复右袖动作。 |

另按 [evidence.json](../../zhang/station-main/evidence.json) 的三组 C 记录逐项构造页面快照。沿用 `phases` 的状态和阶段，依据停止提示还原停止状态，并按空的 `moves` 不注入动作事件。只核对提示顺序，不复现原始时延。18 个状态点中，两轮自动检查的首条提示改为“正在核对抓持信号”，其余 16 条与原记录一致。未发送操作请求。

## 质检超出量

按 [#54 的评审样例](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/54#discussion_r5106696479)检查相邻帧位移。用原始测量值与“上限加 0.01 个百分点”比较，避免先做浮点减法导致边界误判。页面仍沿用服务端给出的失败项和质检结论。

| 实测值 | 上限 | 摘要和图表的超出量 | 放行提示 |
| --- | --- | --- | --- |
| [1.01%](threshold.png) | 1% | 0.01 个百分点 | 质检未通过，禁止交包装 |
| 1.009% | 1% | 不足 0.01 个百分点 | 质检未通过，禁止交包装 |

实测值栏保留两位小数，因此两行都显示 1.01%。第二行的实际差额是 0.009 个百分点。另核对了五个测量项各自的边界值和略低于边界的值，全部通过。

## 回归与复跑

依照[工位前端复跑步骤](../station-1226/README.md#复跑)执行。此次未做性能计时。测试依赖包括 imageio 2.38.0 和 Node 端的 Playwright 1.65.2，均装在本机临时目录。

| 检查 | 结果 |
| --- | --- |
| Python 全仓 / Node 适配器 | 498 项 / 4 项通过。单独复跑的 21 项界面单测已包含在 498 项内。 |
| Edge 工位 | 派发前后、停稳与求助、相机中断、质检和总览通过。检查 1366 × 768、1920 × 1080、1280 × 720 和 390 × 844 四种视口。 |
| 浏览器 A–D、组合入口 B | A–D 通过，组合入口 B 共 98 条事件。 |
| 整件历史、T08 | 18 组 SQLite 样本通过。T08 复核 11 件只读历史，控制请求 0 次。 |

在仓库根目录运行以下命令可复核本次新增的页面断言、全仓测试和指定版本的只读回放。T08 需使用与前端提交一致的页面文件。

```powershell
python -B -m tests.a3_ui.station --out "runs/dispatch-$(Get-Date -Format yyyyMMdd-HHmmss-fff)"
python -B -m unittest discover -s tests
node --test tests/a3_adapter/camera_gap.test.cjs tests/a3_adapter/stage_order.test.cjs
python -B -m tools.simulation.a3.check_t08_home --page-revision e0606679e707d4fe10f4adeb856650253cb591e4
```
