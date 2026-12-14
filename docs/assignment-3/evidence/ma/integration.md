# 12 月 14 日联调记录

[总览](README.md) · [接口](handoff.md) · [联合检查程序](check_web.py) · [一轮脱敏记录](joint-results.json) · [局部试次复算](p4-diagnostic.json)

**现在能演示什么？** 在普通电脑上，浏览器可经网关和任务核心走到执行适配器的软件端。能演示异常、暂停、接管、归还与回放。面向用户的关键判断是，收到停止回执后仍然不能动手。需要等系统确认静止，再由用户明确接管。

复测使用[核心 1b67391](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/1b6739127fe4c533e063e6cf31fb0a11b10a34b9)、[胡知鱼 #38 的 69e5d3e](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/tree/69e5d3ea6fe75cb8daefd490e08e97e63d300e24)和[张茗博 #39 的 8af9c7f](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/tree/8af9c7fae1273c504869c70bcd1b7e66c320274a)。后两份提交仅在隔离目录组合。网页与下方的时间测试使用两份原始提交。另列的参考补丁结果只说明本地修法可行。[#36](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/36) 已合入，作为原课堂离线版本保留，单独核对压缩包和文件校验值。

## 组员更新后的复测

以下初测数据保留原版本。另用 [#38 的 1c17499](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/1c17499d4055a450ee90d65a002798bbb604dd50) 和 [#39 的 f61bd90](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/f61bd908aa4ae9e29d747d1f26a7d4e74650c31d) 组合复跑。执行端升级为 `zhang-gate/2`。[本轮原始摘要](joint-v2.json)记录了 8 种中断、128 个时点和 Edge A–D，均符合预期。浏览器按键时机不同，A 在首个动作完成前就成功暂停，因此该轮完成动作数为 0。

- **胡知鱼**　第二次启动期间两个回放入口均锁定，Edge 复测通过。Python 3.9.13 下无参数快照仍有 3 项返回 422。当前分支还需按动作清单检查 `realign`，详见[最新正式评审](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/38#pullrequestreview-6329105755)。
- **张茗博**　F 与 F-mismatch 已拆开，适配器测试 30 项通过。队列取消与阶段错位分别验证。该结果针对软件执行端，在线 Isaac 路径仍锁定。

## 浏览器真正走过的四条路径

Edge 149、Python 3.12.16，服务由 `python -m a3.run --serve --with-adapter` 启动。每例新建私有数据库和会话，逐项核对页面、同一任务的只读记录及 SQLite 中的命令与完成事件。最终配置连续跑了三轮，表中给出其中一轮。点击与轮询时间不同会改变事件数。验收看结果、顺序和次数，不能要求事件总数相同。

| 场景 | 页面操作与裁决 | 核对结果 |
|---|---|---|
| A 准备与终止 | 未勾选准备时拒绝，确认后启动，暂停、刷新、终止 | 首次拒绝没有任务号。刷新后仍暂停，终止后停稳已确认 |
| B 左袖异常 | 同一任务重抓一次，再完成左袖、右袖与收尾 | 4 条动作完成，剩余重抓次数 0。局部持有成立，整件质量未评 |
| C 缺输入 | 只返回停止回执，接管按钮保持禁用 | 0 条运动，仅一次停机请求。超时后再观察 2.2 秒，保留 FAILED、REST_TIMEOUT 和 UNCONFIRMED，权限列表为空 |
| D 人工介入 | 先暂停求助，调整后首次归还校验失败。重新接管并再次归还 | 2 次调整、3 个正常段。第一次归还即撤权，第二次通过后才继续，最终明确标记为有人工参与 |

上述试验的数据源均为 `synthetic`，执行端版本为 `zhang-gate/1`。完成记录与实际设备运动仍有区别。没有发出 Isaac 或实体机器人指令，也没有启动付费资源。

## 暂停和证据过期为什么需要单独试

1. **暂停能否赶在实际派发前？** 在 A 的首个正常动作、B 的首次重抓已进入执行端队列时，分别注入暂停、终止、页面掉线和设备掉线。8 种情形各追踪 100 个控制周期，新增派发均为 0，停机请求各 1 次。页面掉线后暂停，设备掉线则失败并保持停稳未证实。已授权的重抓仍计次。
2. **同一按钮在不同时间点击是否一致？** 在 [e2a49dc](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/e2a49dc) 上，启动前按 50 毫秒间隔等 0 至 31 步，直接使用软件替身仅 25/32 完成，经执行端仅 24/32 完成。原因是校验、派发或排队期间原停稳证据过期。修复后两条路径的启动与暂停后继续各 32/32，共 128 例。每例最终只派发左袖、右袖、收尾各一次。
3. **重新测量能否引起重复执行？** 实时服务在启动与继续进入运行态之前先测量，人工调整也在需要时重测。普通动作若在派发前过期，撤销原授权，重新测量并重新取帧决策，最多一次。若已交到传输队列，只有明确支持的合成执行端同时给出匹配的撤销回执与停稳测量，才能确认旧命令从未到达执行点。收到拒绝本身不足以重发。中途暂停、终止、断联或再次过期都会中止这次自动接续。
4. **为什么网页只显示一次重抓？** 当前执行端只支持第 1 次固定重抓。带 `--with-adapter` 的软件服务使用一次上限。暂停已授权但未执行的重抓后，继续时若仍存在异常，核心转入求助。独立核心仍支持最多三次的配置。不得重置已用次数来绕过执行端限制。

早期联调中出现过过期转求助和暂停请求被判为旧代次。现场按键同时读取请求处置和最新快照。旧请求仍会被拒绝，页面不得自动重发。首次修复后另做 12 次 A/D 快速操作，均完成预期路径。对应的[停止顺序](../../../../tests/a3_core/test_preemption.py)、[重新测量](../../../../tests/a3_core/test_proof_renewal.py)、[断线与心跳](../../../../tests/a3_core/test_link.py)和[组装及权限](../../../../tests/a3_core/test_composition.py)均有独立回归。

## 两份 PR 还要改什么

本节保留初审时的要求，后续状态见[组员更新后的复测](#组员更新后的复测)。在 Python 3.9.13 下，原始两份提交与上述核心组合，339 项中 5 项失败。两份本地参考补丁一起验证时，340 项全部通过。增加的一项显式构造真实的阶段不一致。参考补丁也通过了 Edge 的延迟回执、权限和 A–D 检查。两份 PR 仍需各自更新并按新提交复核。

| 负责人 | 复现方法和原因 | 验收条件 |
|---|---|---|
| 胡知鱼 · [#38](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/38) | Python 3.9 下无查询参数的快照返回 422，影响 3 项测试。旧任务结束后启动新任务，延迟回执，此时还可从结果页打开历史 | 空查询按默认游标处理，非空查询仍严格校验。两个历史入口在请求处理中均禁用。调整按钮同时核对 `allowed` 与 `adjustments`，不发送未获授权的选项 |
| 张茗博 · [#39](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/39) | F 原来依赖暂停前多执行一次导致的阶段错位。现在待派发动作被及时撤销，2 项测试继续等待错位直至超时 | 暂停时断言 0 次执行。继续后只接受新代次、新观测和新授权。另建阶段错位输入，仍须停在 PAUSED、无控制权、无派发。同步更新旧 F 的说明与运行记录 |

## 左袖试验能支持的结论

[复算程序](../../../../a3/core/pilot_audit.py)读取[固定提交的原始汇总](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/blob/8af9c7fae1273c504869c70bcd1b7e66c320274a/docs/assignment-3/evidence/zhang/combined-trials.json)，按单调时钟起点还原顺序，排除独立的 A、B、C。剩下 12 次与[未冻结的六块排程](p4-pilot-draft.json)同序。试次号无重复，计时、重置和派发计数自洽。未核实每次初态完全相同，原始帧和轨迹仍须对照离线归档。

| 条件 | 恢复方式 | 局部终点 | 实际秒中位数，含重置 | 仿真秒中位数 |
|---|---|---|---:|---:|
| 正常 | 关闭 | 3/3 到左袖段结束 | 30.19 | 6.25 |
| 正常 | 固定 | 3/3 到左袖段结束 | 29.75 | 6.25 |
| 提前开手 | 关闭 | 3/3 立即求助，随后无派发 | 20.95 | 4.08 |
| 提前开手 | 固定 | 3/3 进入复检，待判读 | 35.19 | 8.08 |

提前开手的 6 次里，持有窗口的几何参考均为 HELD，观测通道均为 BLOCK。固定重抓后的 3 次复检，几何参考仍为 HELD，观测通道均为 UNKNOWN。仅凭指尖附近仍有衣料，无法证明曾经失去控制并重新夹稳。**两个局部终点相差约 14.24 实际秒。** 不能据此推断用户少等、多等多久，或最终少求助几次。网页 B 是另一个可控软件场景，两组数据不可相互补证。

[严格配对的 P4](p4-pilot-gap.json)仍为 0/12，[正式 T17](t17-formal-gap.json)仍为 0/180。下一步需要独立盲判、可核实的初态和注入、真实停止屏障、统一时钟及同一任务到整件终点的记录。正式报告应分开写局部复检、人工介入、整件质量和全程自主结果。

## 怎样复跑

在含上述两个 PR 模块的同一份独立源码目录运行。第一条仅需标准库与执行端代码。第二条还需要网关、Python Playwright 和本地 Edge。第三条读取张的原始汇总并逐项核对已公布复算结果。输出路径使用新文件名。

```powershell
python -S docs/assignment-3/evidence/ma/check_web.py --stops-only
python docs/assignment-3/evidence/ma/check_web.py --out runs/joint-demo-01.json
python -S -m a3.core.pilot_audit docs/assignment-3/evidence/zhang/combined-trials.json --check docs/assignment-3/evidence/ma/p4-diagnostic.json
```

只含主线时，运行 `python -S docs/assignment-3/evidence/ma/verify.py` 核实仓库已有证据与链接。它不会连接浏览器或设备。联调命令缺少任一依赖时会指出缺失模块，不能把普通脚本的 A–F 结果当网页证据。
