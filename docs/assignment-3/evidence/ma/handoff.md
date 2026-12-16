# 一次合流需要对齐什么

[运行](run.md) · [正式约定 v1](../../interfaces.md) · [可执行样例](handoff-B.json) · [边界测试](../../../../tests/a3_core/test_boundaries.py)

**12/16 更新**　联调先读[当前三条路径](integration.md)与[合同复测](contract-rc.json)。仿真配置的 `mode` 和 `adapter.mode` 必须同时为 `isolated_simulation`，执行端仍须通过能力与证据检查。05 包的 `isolated_stop_lab` 只验证固定动作与停止，不能把它的指纹填入在线配置。任务间配置调整和历史回放删除的权限见[正式接口约定](../../interfaces.md)，目前只在软件核心调用。

**历史交接稿**　以下记录合并前的实现提案。合并后按[正式约定](../../interfaces.md)与[联调检查表](../../integration-checklist.md)复核，现有早期样例保留原貌。新样例中的 `intent` 和 `receipt` 发生在分配任务之前，`accepted` 开始带任务号。`messages` 只截取 17 条关键消息，省略心跳和重复采样。先核一条成功接续和一条拒绝，再联调完整 A–F。旧 `starter.py` 继续用来理解字段，缺少证据的示例不能直接当作动作许可。

[12 月 14 日联调](integration.md)使用隔离源码。旧 B 样例保留初版字段和预算。新版网页读当前能力和任务剩余次数。

## 胡知鱼 · 网关只需要知道这些

在 `a3/gateway/__init__.py` 暴露 `serve(engine, host, port)`。由组合入口创建并运行 Engine。网关不调用 `tick()`，不启动第二个计时线程，不向浏览器开放模型、调价或设备复位接口。先按 [软件替身视图](handoff-B.json)编写页面，再用下面的真核心接口复查。

| 调用 | 输入和返回 | 页面应该怎么做 |
|---|---|---|
| `submit(intent, principal)` | `principal` 由可信会话生成，含 user_id、session_id、role。家庭控制要求 HOUSEHOLD。返回 request_id、disposition、reason_code | QUEUED 只显示已提交。DUPLICATE 读取 original。通过新 view 确认真正状态 |
| `snapshot(principal, task_id=None, after=0)` | 返回 view、events、cursor、reset。增量事件含 event_cursor。过去任务按用户隔离 | 保存服务端 cursor。reset=true 用 view 覆盖，放弃旧增量。空轮询不算心跳 |
| `heartbeat(principal)` | 返回 `{"ok": true}` 或 false | 控制会话建议每秒一次。超过 5 秒主动撤权。读取历史不能续租 |
| `disconnect(principal)` | 服务端会话关闭时调用。旧会话将被拒绝 | 重新认证后，先只读查询本人任务 |
| `bind(principal, task_id)` | 新会话只可绑定本人已失联的 PAUSED 或 WAITING_ASSISTANCE 任务 | 绑定后仍需明确继续或接管。不能自动重放最后一个操作 |
| `record(principal, task_id)` | 外层 source=replay、read_only=true，原 view 保留原 source，allowed 恒空。assets 目前为空 | 将时间轴放在浏览器。不得把回放游标传成控制动作 |

- START 携 `{"profile_version":"shirt-1","prepared":true}`，任务和代次均为 null。prepared 对应确认展开、无结、台面清空并已阅读说明。机器判断另取服务端观测。
- CANCEL_START 的 payload 为 `{"request_id":"原始启动请求号"}`，其余动作使用当前 task_id 和 control_generation。ADJUST 只接受登记 ID，替身为 `{"adjustment_id":"realign"}`。PAUSE、RESUME、ASK_HELP、TAKE_CONTROL、RETURN、TERMINATE 使用空对象。
- `idempotency_key` 与 `request_id` 在同一用户下唯一。重送必须保持请求体一致。相同键不同内容报 IDEMPOTENCY_CONFLICT。旧代次报 OLD_GENERATION。越权可能抛 PermissionError，游标或字段错误返回拒绝或 ValueError。网关按[提案](../../interfaces.md)映射 HTTP 状态。
- 三个状态分别读 `state / stop / authority`，可点按钮只读 `allowed`。停止回执阶段只保留允许的终止操作。`last_confirmed_at` 是上一次有效测量的单调时间，不能单靠它解锁。`result` 分列 outcome、local_recovery、help_requested、manual、quality、autonomous_success。null 表示证据不足或不适用。
- 读取当前 `view.adjustments` 作为可选调整 ID 列表。仅有 ADJUST 权限的当前会话可见非空列表，回放及其他会话均为空。旧样例缺这个字段时不要猜测动作。新任务回执未确定时，两个历史入口均须锁定，保持轮询并同步最新权限。
- 处理展示文案时优先给出具体下一步。`PREPARATION_REQUIRED` 返回准备检查。`REST_TIMEOUT` 锁定并提示设备复核。`CONFLICT_OR_HOLD_UNCONFIRMED` 提示持有状态未证实。`INSIDE_WORKSPACE_REQUIRED` 提示重新接管并检查台面。`LOG_WRITE_FAILED` 禁止继续。

| 校验来源 | 通过条件 | 失败去向 |
|---|---|---|
| START | 先验证准备和设备，再原子建立任务和版本快照 | READY，无 task_id，无任务终态 |
| RESUME | 确认停稳、原任务与阶段一致、预算仍在。恢复中的支持偏差需再走候选检查 | PAUSED，保留尝试和已用时间 |
| RETURN | 撤销手动控制，取得末次调整后的新停稳证明，再检查当前阶段和场景 | WAITING_ASSISTANCE，authority=NONE，必须重新接管 |

请交回网页首个成功和拒绝的请求、同一任务的状态变化及时间。两名首次用户和至少 100 个交互事件分表。另交按 trial_id 关联的质量和盲判记录，格式见[评价](evaluation.md)。未审核质量请保留 NOT_ASSESSED。

## 张茗博 · 适配器需要落实的接口

在 `a3/adapter/__init__.py` 暴露 `create_adapter(config)`。返回对象提供 `capabilities()`、`send(order)`、`poll(0)`，可选 `close()`。控制循环假设发送和轮询有界且不阻塞。大量帧与 SDK 调用留在隔离进程。`poll(0)` 返回有序列表，单批最多 256 条。SDK 调用若会同步卡住停止路径，先保持拒绝派发并给出测量。

| 位置 | 当前实现需要的字段或约束 |
|---|---|
| 能力快照 | 见样例 capabilities。source 由受信组合入口指定。profile_version、device_session、adapter_version、clock_domain 必须有效。clock_comparable、can_measure_rest、queue_visible、generation_barrier 需有证据支持 |
| 阶段配置 | stages 按执行顺序列出。phase_rules 对每个阶段列合法 phase 和 expected_hold。channels 覆盖所有受控通道，单位 rad/s 或 m/s。动作能力含 HALT、OBSERVE、NORMAL。缺 RECOVERY 时不允许恢复。缺 ADJUST 时 adjustments 为空 |
| **新增的只读 OBSERVE** | 不带运动许可。purpose 为 START、RESUME、RETURN、MONITOR、PREFLIGHT、VERIFY 或 ADJUST。OBSERVATION 复用读请求 command_id。命令顺序号与反馈顺序号各自单调。首次合流需确认这一项，原提案没有定义主动取帧消息 |
| 身份与时间 | 各消息带 schema_version、source、device_session、task_id、control_generation、sequence_no、command_id。设备启动证明的 task_id 可为 null。反馈提供单调 device_sim_s。HEARTBEAT 不依赖动作或图像，建议每 0.25 秒以内更新。超过 1 秒断联 |
| 快照和检测 | 只接收[字段白名单](../../../../a3/core/guards.py)。保留 observation_id、frame_id、相机和关节引用、阶段、期望持有、采样及读取时间、衣物目标、置信、姿态、工作区、标定、队列和释放状态。持有阶段输入需与登记的 encoder_reference、context_reference 和维数一致 |
| 恢复候选 | 当前只接受一个经适配器解析的诊断 proposal_ref。关联 profile_version、observation_id、operation、duration_sim_s、max_wall_s 和 adjustment_id，提供路径、速度、边界和前置条件验证。禁止黏贴坐标或把布料点、注入标签、未来帧、最终分数传给策略 |
| 发出动作 | NORMAL、RECOVERY、ADJUST 必须有有效 authorization_id、command_id、时钟域、生成代次、有效期、观测和已注册引用。恢复另带本次 decision_id 和原始 recovery_request_id。执行端最后一刻复查代次、去重、权限、原目标与路径，记录实际派发。发送日志不能证明执行 |
| 完成和复检 | SEGMENT_FINISHED 绑定命令，记录空队列、无活动段、完成时间、阶段和证据。恢复动作结束后另取同阶段的新窗口。camera_gripper 证据须对应当帧。geometry_diagnostic 只允许显式诊断。冲突、未知和缺证据保持锁定并求助 |
| 停止 | HALT 必须打断普通路径。HALT_ACK 表示收到。REST_SAMPLES 绑定本次 HALT、代次、末次命令和时钟域。测量、间距、单位、队列和屏障按[验收表 T07](../../validation.md)逐项检查。超时后只允许主管显式重新检查，不自动恢复 |
| 主管复核 | `engine.recover_device()` 只在无活动任务、无待验证请求、存储可用且原设备能力一致时重新请求停稳。设备进程更换 session 时需重新装配并完成启动核对 |

### 取消排队中动作的证明

合成传输端只有在能查清最后一个命令是否到达执行点时才可声明 `can_attest_undispatched=true`。核心有未决动作时，HALT 除最近发送的 `last_command_id` 外，另带前一条命令的 `previous_command_id`，可以为空。若末次动作确实未派发，HALT_ACK 和 REST_SAMPLES 需给出相同的 `undispatched_command_id`。测量中 `last_command_id` 必须等于实际执行的前一条命令。原有的任务、时钟、速度、队列、屏障和代次条件继续生效。真实仿真和缺能力的端口不启用这个例外。

实时服务在启动、继续、归还时先取新停稳证据。普通动作出现证据过期时先撤销旧授权，最多重测一次。已经交给执行端的动作需要上述双重证明。调整和重抓均不自动重发。重抓从授权时计次，撤销也不退还。控制代次改变后页面只按新快照开放操作。

### 仿真配置准备

先由张独立导出 capabilities，核实单位、采样频率、标定、可用时钟和动作上限。只有隔离模拟器可声明 `mode=isolated_simulation`。用 `a3.core.assembly.capability_id(caps)` 计算除会话号外的冻结指纹。不能先由程序接受任意上报值，再把同一值当审核结果。

本机 `runs/run-01/isolated.json` 由四类信息和模式组成。`profile` 使用 [Profile](../../../../a3/core/guards.py) 的字段。`adapter` 是传给张的受信本地配置。`centroids` 指向复算生成的质心文件。`capabilities_sha256` 来自预先审核的能力快照。当前组合入口限定未租用计费资源的隔离诊断模式，只允许登记的同阶段距离法。真实硬件、计费运行和历史 RND 在线发布均未接通。

服务的评分进程与设备进程相互独立。评分进程按主机往返时长保守校验图龄。设备与控制器仍需实测时钟映射，尤其不能直接比较 Windows Python 3.9 不同进程的 `perf_counter()` 绝对值。合流时同时交时钟域、同步方法、误差上界和过期拒绝样例。

请交回同一配置的 A/B/C 与可行的 D、旧代和重复命令拒绝、停止测量、时钟映射误差、执行端三类时间、资源实支与试次清单。P3 与胡的盲判共用观测 ID，P4 按冻结的 block_id 和 trial_id 关联。首次合流前无需等待网页。

## 合流顺序

1. 胡和张先各自在本人测试里读同一条 B 样例，确认一个成功和一个拒绝。马核对差异，同步共享合同，未签字前保留提案标识。
2. 胡接软件替身运行 A–F，张同时用假核心验证 SDK 停止和屏障。各自保留输入、首个错误输出和 commit。
3. 替换真实执行端，核对同一 task_id 下的 intent、decision、order、feedback、view。优先拒绝错误执行，再优化延迟。缺关键证据时保留软件演示和清楚的限制。
