# Assignment 3 三端接口约定 v1

> **12/25 · [成衣折叠工位](station/README.md)**　整件场景以[当前字段和权限](station/contract.md)为准。保留现有 API，整件采用 isaac-fold/1。早期探针和局部诊断的能力限制只适用于各自入口。

---

[联调检查表与实测记录](integration-checklist.md) · [总计划](README.md) · [实验与验收](validation.md) · [任务清单](../../README.md#assignment-3-任务清单)

**生效范围**　2026-12-14 由马祥珲按合入 #37、#39、#38 后的[主线代码 749ee2f](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/749ee2ffc3f6a7f22765309d30a3872e9934fee6)整理。合成 A/B/C 有[软件记录](evidence/ma/contract-v1.json)。12/17 新增[左袖隔离诊断与跨进程停稳](evidence/zhang/live-1217.md)，本轮由张独立操作，马离线复核，见[工作站流程](evidence/zhang/review-1217.md#工作站独立联调)。

| 从哪里看 | 本轮约定 | 复核位置 |
|---|---|---|
| 胡知鱼 · 浏览器与网关 | 本机 HTTP `/api/v1/`，会话由网关管理，页面只呈现核心公布的状态与许可 | [页面](../../prototypes/a3/) · [路由](../../a3/gateway/server.py) |
| 马祥珲 · 任务核心 | 消息 `schema_version=folding-a3/1`，配置 `profile_version=shirt-1`，衣物 `TCLC_018`，目标 `fold-tops/1`。仅 Engine 修改任务状态和权限 | [组合入口](../../a3/run.py) · [Engine](../../a3/core/engine.py) · [状态与命令](../../a3/core/runtime.py) |
| 张茗博 · 软件执行端 | `--with-adapter` 选 `zhang-gate/2`，下接 `software-double/1`，`source=synthetic`。本组合最多一次固定诊断恢复，授权时计次，撤销不退 | [执行端](../../a3/adapter/__init__.py) · [软件替身](../../a3/core/fixtures.py) |
| 张茗博 · Isaac 端 | 当前 `isaac-probe/1` 仅支持本地 HALT 回执，`scope=local_lock_only`。四项证明能力均缺，预期拒绝 `UNSUPPORTED_EVIDENCE` | [能力检查](../../a3/core/guards.py) · [隔离配置](../../a3/core/assembly.py) |
| 张茗博 · 工作站左袖 | `isaac-sleeve/1` 仅限私有管道与单任务，OBSERVE、NORMAL、RECOVERY、HALT。固定 `left-aperture/1`，一次诊断恢复，无 ADJUST。左袖完成后 `SLEEVE_ONLY` 请求结束 | [适配器](../../a3/adapter/sleeve.py) · [逐任务记录](evidence/zhang/live-1217.json) |

版本号各有用途。HTTP 路径、消息格式、场景配置、适配器实现可独立升级。PR 应写明受影响的字段和测试。新增可选字段先验证两端能读，严格白名单须同步更新。改变必填字段、单位或含义时升主版本并给出迁移与拒绝旧输入的测试。历史样例不回填新值。

## 先跑同一个版本

仓库根目录，Python 3.9 及以上。第一条命令自动检查本机 HTTP → Engine → 张的软件执行端 → 回放。第二条用于手工操作，换轮时换新的数据库文件名。

```powershell
python -S docs/assignment-3/evidence/ma/check_contract.py
python -m a3.run --serve --with-adapter --case B --db runs/joint-01/B.sqlite3
```

打开终端给出的 HOUSEHOLD 本机链接，不录制密钥。用完按 Ctrl+C。省去 `--with-adapter` 会直连软件替身。`python -m a3.run` 仅跑核心自检。[starter.py](starter.py) 和[早期 B 片段](evidence/ma/handoff-B.json)供理解字段，不能用于签发动作、推断本轮预算或证明仿真接入。

## 胡知鱼与马祥珲 · 网页请求和任务状态

马在同一应用进程启动 Engine 循环，胡提供 `serve(engine, host, port)`。网关限 `127.0.0.1` 与同源请求，用会话生成 `principal={user_id,session_id,role}`。页面不调用设备，不自行推进任务。以下路径都省略前缀 `/api/v1/`，POST 使用 JSON。

| 方法与路径 | 必要输入 | 成功响应与限制 |
|---|---|---|
| POST `session` | `{"key":"…"}` | 换取本机会话 token，后续使用 Bearer。HOUSEHOLD 负责操作，MAINTAINER 仅可查询维护能力 |
| POST `intents` | 下表六个字段 | `submit(intent, principal)` 返回 `request_id, disposition, reason_code`。202 QUEUED 后轮询核实，200 DUPLICATE 读 `original` |
| GET `snapshot` | 可选 `after=N` 和 `task_id`，各最多一个，默认 `after=0` | `snapshot(principal, task_id=None, after=0)` 返回 `view, events, cursor, reset`。保存 cursor，按 event_cursor 去重。reset 为真时用新 view 覆盖并丢弃旧增量 |
| POST `heartbeat` / `disconnect` | 空对象 `{}` | 返回 `ok`。控制会话建议每秒保活，活跃或校验中超过 5 秒触发失联处理。查询快照和回放不续租。退出撤销旧会话 |
| POST `bind` | 仅 `task_id` | 新会话只可重绑本人已失联的 PAUSED 或 WAITING_ASSISTANCE 任务。核对 `ok`，仍需显式继续或接管 |
| GET `tasks` | 可选 `outcome`（COMPLETED、FAILED 或 TERMINATED）和上一页返回的 `before` 游标 | 仅列出当前家庭已结束的任务，按创建顺序从新到旧，每页最多 12 条。返回 `read_only=true`、`items`、`next_before`，游标为空表示已到末页。用时从首次任务事件算到首次进入终态，进程中断时无法确认则留空。补充质检不会改变排序或用时 |
| GET `tasks/{id}/record` | 本人任务号 | `record(principal, task_id)` 的只读投影，含 view、events、result、assets。外层 `source=replay, read_only=true`，内部保留原来源，allowed 为空 |
| GET `tasks/{id}/export` / `maintenance` | 分别为本人任务号、维护者会话 | 前者只输出脱敏结果和状态事件，后者当前 `capabilities=[]`。两者均不能发动作 |

使用同一数据库可在重启后查看历史。例：`python -m a3.run --serve --case D --port 8032 --db runs/home-history.sqlite3`。请使用当次启动的家庭链接。仅在本机保存记录，勿将数据库或登录链接放入提交包。`python -m a3.gateway` 使用独立的临时记录，适用于每人从空记录开始的走查。

**浏览器提交六字段**　`request_id` 是本次请求号，`idempotency_key` 是重试键，另带 `action, task_id, control_generation, payload`。重试原样发送。网关补写 `schema_version, source`，浏览器多传身份、来源、许可或任意未知字段均拒绝。

| action | task_id / control_generation | payload |
|---|---|---|
| START | 两者均为 null | `{"profile_version":"shirt-1","prepared":true}`。false 可入队，但校验拒绝，不分配任务号 |
| CANCEL_START | 两者均为 null | `{"request_id":"原 START 请求号"}` |
| PAUSE、RESUME、ASK_HELP、TAKE_CONTROL、RETURN、TERMINATE | 最新快照的任务号与整数代次 | `{}` |
| ADJUST | 同上 | `{"adjustment_id":"realign"}`。页面仅在 allowed 含 ADJUST 且 adjustments 明列 realign 时启用并提交 |

- 同一用户重送相同请求只返回原处置。复用键或请求号且内容冲突返回 409 IDEMPOTENCY_CONFLICT。旧任务或代次返回 409 OLD_GENERATION。401 查会话，403 查角色、来源或当前权限，422 查字段和能力，503 保留故障记录。遇到冲突先刷新，不能改键盲目重试。
- `view` 核对 `schema_version, source, profile_version, task_id, request_id, control_generation, sequence_no`。另读 `state, stop, authority, allowed, adjustments, reason_code, stage, attempts, remaining, last_confirmed_at, result, evidence_mode, evaluation_eligible`。不得由页面从状态名推导权限，断线时进一步禁用。
- 任务状态有 READY、VALIDATING、RUNNING、RECOVERING、PAUSED、WAITING_ASSISTANCE、ASSISTING、COMPLETED、FAILED、TERMINATED。停止状态另记 NOT_REQUESTED、REQUEST_ACCEPTED、STOPPING、CONFIRMED、UNCONFIRMED，控制权为 NONE、AUTO、MANUAL。确认静止后仍需取得对应权限。
- 终止优先于暂停，二者先于迟到的策略结果。启动、继续、归还校验失败分别回准备、暂停、待协助。归还先撤人工权限，失败需重新接管。结果分列 `outcome, local_recovery, help_requested, manual, quality, autonomous_success`。本轮 `evaluation_eligible=false`，缺质量证据保留 NOT_ASSESSED。

## 马祥珲与张茗博 · 执行和反馈

张提供 `create_adapter(config)`。马只调用 `capabilities()`、`send(order)`、`poll(timeout_ms)`，poll 交回反馈列表。胡与张不直接调用。设备只报告事实。动作是否接续由核心判定。

### 接入前核对

1. 核对版本表、`source, device_session, adapter_version, clock_domain`。`clock_comparable, can_measure_rest, queue_visible, generation_barrier` 必须有独立证据并全为 true。设备会话改变后重新装配和验证。心跳独立于图像，设备超过 1 秒无有效联系按失联处理。
2. `channels` 列全受控通道及 rad/s 或 m/s。`stages` 有序且不重复，`phase_rules` 覆盖每个阶段，列出合法 phase 和 expected_hold。`operations` 至少有 HALT、OBSERVE、NORMAL。缺 RECOVERY 时不许重抓。ADJUST 与非空 `adjustments` 同时出现。
3. 仿真必须显式选择 `source=simulation` 与 `mode=isolated_simulation`。先离线核对资产、设备和时钟，再用 `capability_id(caps)` 固定除 device_session 外的指纹。通用配置入口仍要求 `adapter, profile, centroids, capabilities_sha256` 和已批准的 `phase-centroid-rms/1`。禁用脚本 case、自动切换来源或把软件证明改标签复用。
4. [工作站专用入口](../../tools/simulation/a3/live_web.py)由 Isaac 启动，使用同一 Gateway、Engine、隔离评分器与任务账本。仅接受匹配的能力指纹、左袖规则和单次恢复配置。几何诊断只用于复检，禁止计费、接管和计入正式评估。页面不传入故障、检测器、仿真地址或关节目标。该入口不授予通用配置新增权限。

### 消息及顺序

每条 order 带 `schema_version, source, device_session, task_id, control_generation, sequence_no, command_id, profile_version, operation`。feedback 复用身份、代次及关联命令号，含自己的 `sequence_no, event, device_sim_s`。两个方向独立编号，心跳可无动作号。旧代、外来会话、倒序、重复或失配的完成消息不能推进任务。故障独立处理。

| 方向与消息 | 必查字段及行为 |
|---|---|
| → OBSERVE | 只读，purpose 为 START、RESUME、RETURN、MONITOR、PREFLIGHT、VERIFY 或 ADJUST。启动前可无任务号。按 command_id 等待 OBSERVATION |
| ← OBSERVATION | `observation` 含 observation_id、frame_id、stage、phase、expected_hold、采样与读取时间、相机和关节引用等。见[字段白名单](../../a3/core/guards.py)。禁用未来帧、注入标签及最终成绩。几何诊断要明确标注 |
| → NORMAL / RECOVERY / ADJUST | 带 `stage, phase, observation_id, decision_id, authorization_id, proof_id, proposal_ref, clock_domain, capture_wall_monotonic_s, valid_until_wall_s, duration_sim_s, max_wall_s`。执行前重查候选、观测新鲜度、授权、代次、预算、去重及路径约束。`proof_id` 允许在不要求新停稳证明时为空 |
| → 两种特定动作 | RECOVERY 另带 `recovery_request_id, attempt, policy, conditional_full_task_success`，本软件组合仅 `fixed_diagnostic` 且 attempt=1。ADJUST 另带获准的 `adjustment_id` |
| ← SEGMENT_FINISHED | 对应实际派发的命令，含 `queue_empty=true, segment_active=false, evidence_ref`。正常阶段结束核对 `stage_complete, stage`。恢复后再取同阶段新窗口复检，未知或冲突求助 |
| → HALT | 撤销原代次、阻断旧队列，带 `stop_request_id, last_command_id, accepted_at`。不可等普通动作或慢推理完成。末次命令可为空 |
| ← HALT_ACK / REST_SAMPLES | ACK 仅证收到。用本次停止号、命令、代次、时钟、队列、屏障和逐通道样本核实静止，见下节 |
| ← HEARTBEAT / REJECTED / FAULT | 分别用于存活、拒绝原因、故障。拒绝不能证明动作从未执行。断联后保留未证实状态，恢复连接不重放旧动作 |

**左袖首步时限**　`isaac-sleeve/1` 在恢复控制参数、构造动作对象后，登记实派和首次写入前重新读钟。取命令到期时刻、图像采集开始后 1 秒、本次所用停稳证明末样本后 1 秒的最早值，再预留 2 ms 时钟误差。无需新证明的后续动作不沿用旧窗口。超过时限则锁定、制动、作废授权，不写运动目标、不计实派，返回 `REJECTED / DISPATCH_EXPIRED`。核心把任务置为失败并发出 HALT，停稳仍须独立验证。

**合成端的撤销例外**　仅 `source=synthetic` 且 `can_attest_undispatched=true` 时，HALT 可另带 `previous_command_id`。若末次动作已排队但未派发，ACK 和样本必须给出相同的 `undispatched_command_id`，样本里的末次已执行命令等于前一条命令。普通动作可按规则重测一次。禁止把这个例外沿用到仿真，调整和重抓不自动重发。

## 跨端追踪与停稳

| 核对对象 | 对齐方法 | 不能接受的做法 |
|---|---|---|
| 请求 → 任务 | START 先留 request_id，`VALIDATION_ACCEPTED` 后取得 task_id。用同一任务号查页面、核心、设备及回放 | 给拒绝的启动虚构任务号，刷新后重开任务 |
| 任务 → 试次 | 当前 Gate 在首次有任务号的 OBSERVE 建立 `trials[task_id]`。按执行端审计的 trial_id 对照任务号，保留设备会话和提交号。试验表另记 block_id | 要求网页上报 trial_id，或按时间最近拼接。未进入设备观测的任务注明无试次 |
| 观测 → 派发 → 结果 | observation_id → decision_id → authorization_id → command_id → 执行端派发与完成 → 同任务 view。停止另连 stop_request_id。跨代后不再接纳旧授权 | 把 ORDER_ACCEPTED、DISPATCH_PREPARED、HTTP 202 或本地 ACK 计为设备已执行 |
| 时钟 | 核心 `wall_monotonic_s`、HALT `accepted_at`、采样 `wall_s` 和采集 `capture_wall_monotonic_s` 在可比单调时钟中以秒计。`device_sim_s, sim_time_s` 仅计物理进度，UTC 供审计。图龄须在 0–1 秒 | 混用仿真秒和实际秒，直接相减不同进程的计数器。跨端须记录同步方法、偏差、误差上界，界限内无法判定时禁止放行 |

**T07 合格条件**　从本次 HALT 的 `accepted_at` 到核心确认不超过 1 实际秒。`REST_SAMPLES` 要与设备会话、来源、任务、代次、HALT 命令号、停止请求号、末次实际命令号和时钟域一致。任务建立前按设备会话和停止请求核对。以下条件缺一不可。

- `queue_empty=true`、`segment_active=false`、`barrier_installed=true`，且有可查的队列与在途动作记录。
- `samples` 为 6–512 个新样本，每个含 `wall_s` 与全通道 `velocities`。时间在接受与核验之间，严格递增，间隔 ≤0.020 秒，总跨度 ≥0.10 秒。
- 每个样本所有值有限。旋转关节绝对速度 ≤0.01 rad/s，直线关节与夹爪开度绝对速度 ≤0.005 m/s。单位以能力表为准。
- 缺证据保持锁定。活跃任务超时应见 FAILED / UNCONFIRMED，禁止自动恢复。先做[联调表的反例](integration-checklist.md)，再判断能否展示接管。整件质量和自主成功按[独立验收口径](validation.md)另判。

## 代码与交接责任

马维护 `a3/core/`、`a3/run.py`、`tests/a3_core/` 和共享约定。张维护 `a3/adapter/`、`tools/simulation/a3/`、`tests/a3_adapter/`。胡维护 `a3/gateway/`、`prototypes/a3/`、`tests/a3_ui/`。各自只写本人证据目录，原始日志不改写。按[协作约定](../../CONTRIBUTING.md)交固定提交和回归记录。历史设计见 [A2 接口](../design/interfaces.md)和[验收澄清](../design/contract-clarifications.md)。

## 12/16 补充　任务之间的本地核心操作

以下是 [Engine 的直接接口](../../a3/core/engine.py)。消息版本仍为 `folding-a3/1`。未增加 HTTP 路由，不改变现有 S04、S05 的按钮或维护能力列表。网关后续接入时从已验证会话取得 principal，拒绝由网页声明角色、用户或来源。只在合成模式提供，不能下发动作。参见[实现](../../a3/core/maintenance.py)和[临时库反例](../../tests/a3_core/test_maintenance.py)。

| 调用 | 权限与输入 | 返回或拒绝 |
|---|---|---|
| `settings(principal)` | MAINTAINER | 下一任务的 revision、profile 和 limits 副本。revision 是本地设置序号，设备协议仍用 shirt-1 |
| `save_settings(principal, expected_revision=…, changes=…)` | MAINTAINER。先读取版本，只提交变更字段 | 返回新版本。过期写入为 STALE_SETTINGS，未知字段为 UNSUPPORTED_SETTING。运行、待启动、停稳未确认或断联时拒绝。下次启动时才采用，VALIDATION_ACCEPTED 固定版本与完整设置 |
| `preview_removal(principal, task_id)` | HOUSEHOLD 本人的历史合成任务。当前显示的任务、未确认停稳、完整性异常或有补评引用的任务受保护 | 返回任务号、事件数、一次性 confirmation 和 60 秒有效期。界面应说明删除范围并要求用户明确确认。不要记录或转发确认值 |
| `confirm_removal(principal, task_id, confirmation)` | 同一用户、同一会话、同一任务，提交前重查引用和内容。每会话只保留最近一次预览 | 在单个事务中移除本地回放和事件正文，保留请求去重回执、序号与代次上界、终态和散列审计。过期、换会话、重放、出现补评或存储错误均不得删除内容 |

**配置边界**　attempts 为正整数，max_active_s、max_segment_s 为正仿真秒，cap_usd 为正美元金额，均不得超过启动上限，分段不得长于任务。recovery 为布尔值，不能开启启动配置禁用的恢复。已实测的网页执行端最多一次固定重抓。衣物、场景、计费来源、模型、几何权限和设备版本不可通过该接口改动。保存设置不代表已支付或申请 GPU。

**后续联调**　只用新建临时库检查权限、版本冲突、重新加载、回放不可见和失败回滚。现阶段仅覆盖应用内合成回放和补评引用，外部数据集、模型、备份与文件删除未接入。确认值不得写入 URL、日志或导出文件。网页导出沿用现有脱敏路径。
