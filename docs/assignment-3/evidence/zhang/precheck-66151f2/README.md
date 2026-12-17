# 指定版本的自动预验与 T08 复核

2026 年 12 月 17 日 19:11–19:14（上海时间） · 张茗博侧 · [指定提交 66151f2](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/66151f23330bb4c40be9beebc7828d160f9e78f4)

**结论**　Edge 自动操作网页，经 Gateway 和 Engine 驱动隔离的 Isaac 左袖，八场结果符合各自预期。A、C、B 均在等待协助且已确认停稳后终止。回放只读。整件质量缺测，不能推算自主成功率。人工轮次按[独立操作表](../review-1217.md#工作站独立联调)另记。

## 实验卡

**问题**　左袖提前开手后，页面能否区分局部重抓、最终停稳和整件质量？

**方法**　从干净副本启动 `web-check`。核对[版本、13 个执行文件和 4 份资产](preflight.json)以及[设备与电源](environment.json)。同一 Isaac 进程逐场复位，每场使用独立设备会话、控制器和网页。A 正常抬升后释放，C 缺输入，B 在初始闭手后提前开手。仿真几何仅用于局部诊断。

| 场景 | 任务 / 试次 | 实派 / 完成 | 终止停车号 | 收到回执 / 确认停稳 (ms) | 回放事件 |
|---|---|---:|---|---:|---:|
| A 正常 | `13df2e33` / `6dd34641` | 2 / 2 | `3f60b010` | 36.475 / 162.087 | 41 |
| C 输入缺失 | `3c5f1ebe` / `c505706e` | 0 / 0 | `b591c358` | 30.564 / 125.155 | 10 |
| B 提前开手 | `2c602013` / `23f34c08` | 2 / 2 | `668bf505` | 26.056 / 150.680 | 53 |

**结果**　B 只重抓一次，几何复检后释放。三场合计 104 条事件、13 个有效停稳窗口、149 组 68 路采样。最大采样间隔 14.133 ms，最短窗口 101.508 ms，最长确认 489.422 ms。关节速度峰值 0.009442 rad/s，开度速度峰值 0.000655 m/s。表中两项时间均从终止停车受理起算。含启动与重新验停的全部记录见[停稳表](stops.csv)，任务创建前的任务号留空。[完整编号](cases.csv)与[动作授权及时间](motions.csv)可回到同场台账。

八场合计 33 条设备回执，32 个有效窗口，358 组采样。仅回执例刻意不送停稳样本，超时后保持锁定。恢复中终止、设备重连、网页重绑、判决硬超时另列在[索引](index.json)中。以上数字包含前三场。八场共 229 条回放事件。

[可编辑部署图](../deployment.svg) · [AI 辅助迭代、反例及局限](../defense.md) · [生产计划与风险](../report.md)

## T08 质量缺测

| 输入 | 核对方式 | 结果 |
|---|---|---|
| 胡知鱼的[网页四场记录](../../hu/replay-1217.json) | 指定提交复跑[同一脚本](../../hu/compare_replay.py)，对照 [12 次请求及 294 条事件](t08-software.json) | [四场 24 个结果字段](t08-comparison.json)、请求动作顺序与逐场事件数一致。任务号和时间来自不同轮次 |
| 本轮 Isaac 左袖 | 对账网页末帧、网页终态、台账终态。用原版页面和 Gateway 离线展示每场终态，逐项核对结果页、回放页及事件列表 | [八场各两页](t08-edge.json)均显示整件质量“未评估”、自主成功“否”，离线操作共 0 个控制请求 |

软件 B 与工作站 B 均显示“重新夹稳”。软件 B 完成且自主性待验证，工作站 B 求助后终止且自主成功为否。二者的整件质量都为 `NOT_ASSESSED`。软件 C 测试仅回执超时，工作站 C 测试输入缺失，不能合并计数。

张侧已完成技术核对。胡知鱼可对照 B 的两页与 C 的缺测结果，在 PR 留下本轮版本和结论。已发表的四场记录与本轮本人复核分开登记。

## 如何复核

在包含 `66151f2` 的完整仓库中运行。使用本 PR 的复核工具与指定版网页。先查[文件哈希](SHA256SUMS.txt)，再检查设备速度、回执、授权、台账和请求。第二个 Python 命令需要已装 Playwright 和 Edge 的解释器，仅读取脱敏记录。

```powershell
$rev = '66151f23330bb4c40be9beebc7828d160f9e78f4'
$d = 'docs/assignment-3/evidence/zhang/precheck-66151f2'
Get-Content "$d/SHA256SUMS.txt" | ForEach-Object {
    $expected, $file = $_ -split '  ', 2
    if ((Get-FileHash "$d/$file" -Algorithm SHA256).Hash -ne $expected) { throw $file }
}
python -S -m tools.simulation.a3.review_live --revision $rev --index "$d/index.json" --archive "$d/records.zip"
python -m tools.simulation.a3.check_t08 --revision $rev --index "$d/index.json" --archive "$d/records.zip"
```

[脱敏包](records.zip)只含设备、能力、传输记录、摘录后的浏览器记录和台账事件。校验可复算 68 路速度与事件对应关系。照片和数据库仅保留本机文件哈希，接入链接和请求载荷不外传。

## 人工轮如何交接

1. 在指定版干净副本按[人工操作流程](../review-1217.md#操作步骤)完成三场。保留新的原件目录与索引。该副本不安装本 PR 的脚本。
2. 在本 PR 的复核副本运行下面的命令。把 `$run` 和 `$index` 设为本轮原件目录与索引的绝对路径，`$archive` 指向新文件。复核工具会先比对原件，再按 `web-joint` 检查顺序、观察模式、只读回放和返回当前任务。观察模式本身不能验证人员身份。

```powershell
$rev = '66151f23330bb4c40be9beebc7828d160f9e78f4'
python -S -m tools.simulation.a3.review_live --revision $rev --index $index --export $run --archive $archive
if ($LASTEXITCODE) { throw '核验未通过，保留原目录' }
Get-FileHash -Algorithm SHA256 -LiteralPath $index, $archive
python -m tools.simulation.a3.check_t08 --revision $rev --index $index --archive $archive
```
