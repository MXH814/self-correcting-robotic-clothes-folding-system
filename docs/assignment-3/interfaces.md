# 两条接口，三套独立开发环境

[总计划](README.md) · [马](ma.md) · [张](zhang.md) · [胡](hu.md)

这是供第一阶段确认的 **v1 提案**，没有假定三人已经签字或代码已经存在。沿用 [A2 逻辑合同](../design/interfaces.md) 和 [验收澄清](../design/contract-clarifications.md)。本页固定联调时需要对齐的最小字段。旧记录保留原始 schema 和 trial_id，由读取端做显式映射。

## 直接试用

**2026-12-14 马侧实现**　用 `python -m a3.run` 运行完整软件场景。接线前先核对[共享任务样例](evidence/ma/handoff-B.json)与[实现提案](evidence/ma/handoff.md)。新增只读 OBSERVE 请求、阶段与持有映射 phase_rules、设备会话和 UI 重绑，仍待胡、张确认。此处原有片段保留最小语义，不能作为直接派发凭据。

在仓库根目录运行，Python 3.9+，不安装新包。带参数时每行一个 JSON。可在自己的测试中导入 `examples()`，或通过子进程读取标准输出。

```powershell
python docs/assignment-3/starter.py
python docs/assignment-3/starter.py --part core
python docs/assignment-3/starter.py --part adapter --case B
python docs/assignment-3/starter.py --part ui --case D
```

A 含拒绝及接受两次启动，B 含相同指令重送，C 含回执和超时，D 含归还失败，E 含未评估结果，F 含撤权后的旧反馈。每个片段从独立前置状态开始，省略中间测量。最外层 case、step 只给测试驱动程序，kind 决定方向，**只有 message 交给被测接口**。片段检查验证字段和示例预期，不执行产品逻辑、校准、设备控制或性能测试。切勿把样例改成 simulation 送进仿真。D 样例只含归还失败片段，完整验证还要实际调整及再次归还。

## 模块和文件边界

| 区域 | 唯一修改人 | 独立运行方法与交接方向 |
|---|---|---|
| `a3/core/`、`a3/run.py`、`tests/a3_core/` | 马 | 注入虚拟时钟、内存设备和预录检测报告。实现 Engine，组合根装配真实或替身端口 |
| `a3/adapter/`、`tools/simulation/a3/`、`tests/a3_adapter/` | 张 | 命令行驱动假核心，向适配器发 order，收 feedback，接线到原有仿真工作站 |
| `a3/gateway/`、`prototypes/a3/`、`tests/a3_ui/` | 胡 | 网关接本地 FakeEngine，浏览器只调用同源接口。提供可由马装配的 serve 函数 |
| `docs/assignment-3/evidence/{ma,zhang,hu}/` | 各人只写本人目录 | 各交 run.md、证据索引、图源和报告片段。结果文件以人名或试次号区分。合稿从索引读，不复制改写原日志 |

路径是建议新增的开发位置。`a3` 作 Python 命名空间包，先不共改顶层初始化文件。已存在的 `research_tools` 由马维护，`tools/simulation` 由张维护，`prototypes/ui` 的 A2 历史版本保持可回放。优先包一层适配，避免改动有指纹绑定的原始证据、历史算法和课堂原型。旧代码中的设备状态机只描述设备执行，任务权属只由马的 Engine 修改。

## 边界一 · 胡与马

同一 Python 应用进程。胡提供 `serve(engine, host, port)`，仅本地监听。马提供 `engine.submit(intent, principal) -> dict` 和 `engine.snapshot(principal, task_id=None, after=0) -> dict`。提交快速入队，耗时计算不占用停止路径。网关转换 HTTP 和会话，不做第二份业务状态机。胡先按相同签名写 FakeEngine。

| 浏览器接口 | 内部对象 | 关键约定 |
|---|---|---|
| `POST /api/v1/intents` | intent → receipt | request_id、idempotency_key、action、payload，已创建任务再带 task_id、control_generation。START 请求的 task_id 与 control_generation 均为 null。receipt 返回 request_id、disposition（QUEUED / REJECTED / DUPLICATE）、reason_code；回执不代表动作完成 |
| `GET /api/v1/snapshot?after=N`，可带 task_id | 最新 view 和增量 events | 返回 `{view, events, cursor, reset}`。首次 after=0，断档 reset=true 用完整快照覆盖，按游标排重。命令与轮询分离，先用 250 ms 轮询测量，推送为备选 |
| `GET /api/v1/tasks/{id}/record` | `engine.record(principal, task_id)` | 返回只读 `{view, events, result, assets}`。可见性由核心复查。asset 为授权后的逻辑资源引用。回放光标仅在浏览器内变化 |
| `POST /api/v1/heartbeat` | `engine.heartbeat(principal)` | 活跃控制会话显式保活，返回 ok。记录心跳与显示数据的新鲜度，读历史不得续期控制权 |

- 网关用服务器维护的会话关联 `principal={session_id,user_id,role}`，角色为 HOUSEHOLD 或 MAINTAINER。浏览器不自报角色、证据或授权。来源和版本由服务端写入，网关和核心双重校验。相同键同载荷返回原处置，不生成新任务或动作；同键异载荷报 IDEMPOTENCY_CONFLICT。鉴权失败返回 401/403，版本或代次冲突 409，字段错误 422，接受入队 202。
- 动作固定为 START、CANCEL_START、PAUSE、RESUME、ASK_HELP、TAKE_CONTROL、ADJUST、RETURN、TERMINATE。启动载荷含 profile_version 与 prepared，DR01 其余测量来自服务端。调整仅传已登记的 adjustment_id，缺能力时禁用。取消初始校验在载荷引用原请求。终止不因普通计算超时排队等待。
- view 由核心单向生成。固定 schema_version、source、task_id、control_generation、sequence_no、state、stop、authority、allowed、reason_code、evaluation_eligible；相关请求补 request_id。页面仅按 allowed 开放操作，可因失联进一步收紧。完整版本增加 stage、attempts、remaining、last_confirmed_at、profile_version、本人可见 result，缺值显示待验证。状态和文字映射由胡维护。
- 双方按同一任务序列显示 READY、VALIDATING、RUNNING、RECOVERING、PAUSED、WAITING_ASSISTANCE、ASSISTING、COMPLETED、FAILED、TERMINATED。stop 独立为 NOT_REQUESTED、REQUEST_ACCEPTED、STOPPING、CONFIRMED、UNCONFIRMED，authority 为 NONE、AUTO、MANUAL。RUNNING 不自动等于有权执行。COMPLETED 需满足 DR03 且已静止。
- 传输层 source 用 synthetic、simulation、replay。历史记录保留原始来源和版本，回放外层加 replay 只读标识。实测仿真若使用几何、脚本目标或诊断配置，额外标注 evidence_mode 与限制，默认不进入正式验收。

## 边界二 · 马与张

马只依赖 `adapter.send(order)`、`adapter.poll(timeout_ms) -> list[feedback]`、`adapter.capabilities() -> dict`，张提供 `create_adapter(config)`。先以同机消息队列或进程间 JSON Lines 对接，适配器内部封装 Isaac 环境。停止与撤权通道可打断正常队列，不能只等同步宏全部返回。禁止在 HTTP 线程初始化 Isaac。

| 消息 | 最小内容 | 谁决定 |
|---|---|---|
| capabilities | profile_version、设备版本、单位与坐标系、可读通道、支持的操作、队列可见性、时钟域、能否给停稳证据 | 张报实情，马根据所选模式判断是否允许启动 |
| order | schema_version、source、task_id、control_generation、sequence_no、command_id、operation | 马提交已授权的 NORMAL、RECOVERY、ADJUST 或独立 HALT。HALT 有 stop_request_id，不因缺图、缺模型或记录故障失效 |
| 执行载荷 | profile_version、observation_id、clock_domain、capture_wall_monotonic_s、valid_until_wall_s、proposal_ref；恢复另有 decision_id | proposal_ref 解析为已冻结、可检验的候选、单位、路径和前置条件。张在最后派发点核验权限凭据、时效、代次、去重和约束，不能擅自改目标 |
| feedback | 身份、代次、反馈序号、event、对应命令或停止请求、观测或测量引用、时钟 | OBSERVATION、HEARTBEAT、SEGMENT_FINISHED、HALT_ACK、REST_SAMPLES、FAULT、REJECTED。观测和心跳没有对应命令时用 null。报告事实，不切任务态 |
| REST_SAMPLES | stop_request_id、last_command_id、同代各样本时间与通道值、单位、queue_empty、segment_active、证据引用 | 张采样，马验证。缺字段、过旧、旧代、队列有残留或只收到 HALT_ACK 时不解锁 |
| Observation | observation_id、阶段、相机与关节引用、采样时间、配置、缺失原因、已执行历史 | 张提供白名单，马只读当时可用字段。材料点、注入标签、未来帧和事后成绩另存，禁止混入可观测模式 |

开发机用 synthetic 端口，仿真端只接受受信应用开启的 simulation 通道。样例中的 proposal_ref 是占位引用，不能生成许可。首次有效静止证明在任务建立前关联设备会话与 stop_request_id，无 task_id；接受任务后才绑定任务号。控制代次单调递增。反馈与命令在各自流内排重，消息顺序不能代替实际采样顺序。

## 联调争议提前定好

1. 时间一律标单位。wall_monotonic_s 用于时效和超时，sim_time_s 用于物理窗口，UTC 用于审计。不同进程先验证单调时钟可比性，映射不可靠时不给动作许可。浏览器往返在浏览器计，跨端显示延迟须校时并保留误差。
2. 核心只持有一个任务和一份有效控制权。终止高于暂停，高于策略结果。恢复接受先记账再派发，旧代命令在执行端二次拦截。未知方法或缺失证据默认阻断，预热和非持有阶段按原因处理。
3. 12/14 前各自确认一个成功例和一个拒绝例，建议在各人的 PR 描述记版本、疑点、兼容处理。马维护共享文本。v1 冻结后可增可选字段，不改字段含义。破坏性调整写 v2 映射和受影响测试，旧版留到下一阶段切换。
4. 胡与张不相互调用。故障分界只查四个位置：浏览器发出的 intent、核心发出的 order、设备返回的 feedback、核心公布的 view。第一处与预期偏离的输出由其生产者修复。对方保留同一个输入作为回归例。
5. 各人遵循[协作约定](../../CONTRIBUTING.md)。张、胡以独立 feat 分支提 PR，马按固定 SHA 复核。一个人分支延迟不妨碍另两人合并各自带替身验证的独立工作。大型数据和个人记录不上 Git。
