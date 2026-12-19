# 叠好｜工作站第二次复审交接

2026 年 12 月 19 日 · 张茗博 · [PR #50 复审](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/50#pullrequestreview-6421938448) · [联调任务书](../../../zhang-final-integration.md) · [课堂片源与讲解](../defense.md) · [部署图](../deployment.svg) · [文件清单](SHA256SUMS.txt)

**运行版 [`ef254a0f70d3fe1f13d4763abec8e83e30f7e914`](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/ef254a0f70d3fe1f13d4763abec8e83e30f7e914)**。下表五批都从同一份干净检出运行，材料提交另列在 PR。自动八场、张茗博本人操作的三场、整件两轮和五场异常均已核验。两轮整件 A、B 各自合格，C 均为零运动、未评估。两轮配对的 16 个地标误差差值均为 0，符合这一次 T16 对照。此前两版的超限、失联和未完成记录保留在下文。

| 复审要求 | 本版结果 | 可核对的记录 |
|---|---|---|
| [FR03、NFR05、T18](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/50#discussion_r4986509303) | 图龄包含渲染、落盘、录像和排队。三个过期复检都被丢弃，未确认夹稳，触发停机求助 | [新鲜与延时对照](camera-controls.json) · [推理入口](inference.csv) · [实际派发](dispatch.csv) |
| [FR05、FR11、T08、T09](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/50#discussion_r4986509307) | 越出袖口、材料点缺失、传感输入不可用分别求助。终止和重开保留原观察号，回放零控制 | [求助与重开](reopened.json) · [六项结果和点击时点](display.json) |
| [NFR03、T16](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/50#discussion_r4986509313) | 同配置复跑，初次停稳与重抓前步数对齐，原停稳期限不延长 | [逐地标表](t16/landmarks.csv) · [配置和轨迹](t16/comparison.json) · [停稳后逐步记录](t16/preflight.json) |
| [自然掉线追查](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/50#discussion_r4986509319) | 旧版 `e7c11538` 失联的根因未确定，保持失败锁定。新版单列设备心跳及写图耗时 | [原时间线](disconnect-e7c11538.json) · [22 个任务的设备摘要](device-timing.json) |
| [课堂片源](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/50#discussion_r4986509323) | 主讲人工左袖 B `12eda1ab`。整件 B 两次合格，另备旧版合格与不合格同步对照 | [课堂讲解](../defense.md) · [实录清单与哈希](media-packages.json) |

## 无工作站时复核

在包含上述运行提交的完整 Git 克隆根目录，用 Python 3.10 或更新版本执行。只需标准库与 Git。脚本重新读取两份左袖脱敏包及两份中间版自动包，校验源码、停稳窗口、动作、观察号、时间、原袖口和质量证据，复算三版 T16 与 T18 分位数。最后一行说明材料和计算已核对。每一版的 T16 结论单独输出，历史 FAIL 仍属超限。

```powershell
$d = 'docs/assignment-3/evidence/zhang/final-ef254a0'
python -B -S "$d/check.py"
```

| 批次 | 上海时间 | 任务 / 回放事件 | 已确认窗口 / 匹配应答 | 窗口内有效样本 | 最慢确认 |
|---|---|---:|---:|---:|---:|
| [自动八场](web-check/cases.csv) | 15:14:27–15:16:53 | 8 / 227 | 32 / 33 | 314 | 727.802 ms |
| [整件首轮](fold-check/results.json) | 15:17:01–15:20:04 | 3 / 841 | 11 / 11 | 227 | 420.814 ms |
| [整件复跑](repeat/results.json) | 15:20:09–15:22:55 | 3 / 838 | 11 / 11 | 228 | 362.602 ms |
| [整件异常](fold-stress/results.json) | 15:22:58–15:25:40 | 5 / 541 | 18 / 19 | 343 | 504.942 ms |
| [本人操作](web-joint/cases.csv) | 15:27:11–15:29:50 | 3 / 104 | 13 / 13 | 114 | 630.684 ms |

每场独立任务、试次、数据库和设备会话。时间按启动记录的 UTC 与历时换算，含加载和退出。两批各有一个 `timeout` 仅回执反例。两次故意断线期间各有一个未收到应答的停止请求，计入设备摘要，未计入表中的匹配应答。重连后用新请求验停，原任务仍失败。

- [11 项交付检查](checks.json) · [自动索引](web-check/index.json) · [自动脱敏包](web-check/records.zip) · [自动哈希](web-check/SHA256SUMS.txt) · [自动停稳](web-check/stops.csv) · [自动动作](web-check/motions.csv) · [自动画面](web-check/media.csv)
- [人工索引](web-joint/index.json) · [人工脱敏包](web-joint/records.zip) · [人工哈希](web-joint/SHA256SUMS.txt) · [人工停稳](web-joint/stops.csv) · [人工动作](web-joint/motions.csv) · [人工画面与下载](web-joint/media.csv)

## 左袖人工轮和异常处置

张茗博本人确认操作并核对三场回放。Edge 的观察器只记录操作，每场控制意图均为 `START → TERMINATE`。三场都有进入、启动、终止、打开回放、播放至末尾、拖动、全屏及退出、下载、返回当前任务记录。下载在返回之前，三份 MP4 与本任务原片逐字节相符。页面打开详情的细项不同，见[原时点摘要](display.json)。另用 Edge [自动只读复核原片](playback-validation.json)，逐场重新播放、定位正中、全屏和下载，135 帧零丢帧、无额外控制请求。

| 场景 | 任务 / 试次前八位 | 实派 / 完成 | 事件 | 页面用时 | 采集图 / 录像 | 首个可见帧 / 活动中最长可见间隔 / 回看就绪 |
|---|---|---:|---:|---:|---|---|
| A 正常 | `b4de0d0b` / `f9df29e2` | 2 / 2 | 41 | 34.945 s | 36 张 / 5.6 s | 587 / 199 / 867 ms |
| C 输入缺失 | `805f422b` / `23adfb2a` | 0 / 0 | 10 | 26.391 s | 1 张静态图 / 2.1 s | 458 / 不适用 / 681 ms |
| B 滑脱重抓 | `12eda1ab` / `2fd68549` | 2 / 2 | 53 | 35.299 s | 38 张 / 5.8 s | 654 / 195 / 814 ms |

人工页面合计 96.635 秒，每场均少于 5 分钟。1366 × 768 内容区全程录制。表内间隔按观察器在回看前的可见帧标签变化计，首帧从点击开始计，回看从打开到 `canplay`。相机为 640 × 480，任务录像按采集顺序以 10 fps 编码，省略等待并延长首尾。设备耗时以事件时钟为准。

**T08 六项。** 终态和只读回放一致。三场均为任务已终止、整件未评估、请求过帮助、没有人工接管、未自主叠好。局部恢复仅 B 为“已重新夹稳”，A、C 为“暂无结论”。B 恰有一次 `RECOVERY_VERIFIED`。人工点击启动与人工接管是两种操作。旧轮的独立复核状态仍单列。

**T07。** 自动与人工左袖的时钟误差上界最大分别为 0.0785 和 0.0603 ms。匹配应答后仍需核实任务、设备、代次、末次实派、队列、活动段和屏障。有效窗口要求 68 路速度、6–512 个样本、跨度至少 100 ms、相邻间隔不超过 20 ms。旋转速度绝对值不超过 0.01 rad/s，线速度及开度速度绝对值不超过 0.005 m/s。受理至确认不超过 1 实际秒，缺证据保持锁定。

| 异常 | 左袖自动 | 整件自动 |
|---|---|---|
| 恢复中终止 | `87355ccd`，重抓第 12 步中断 | `32df5e63`，重抓第 7 步中断。均已终止、停稳、未确认夹稳 |
| 只有停止应答 | `94eac7f9`，零派发 | `670ce410`，零派发。均失败、停稳未确认 |
| 主动断线 | `f62e7f9c`，第 30 步中断 | `df28cbb6`，第 30 步中断。均重连后验停，无续动 |
| 暂停重绑 | `52e75711`，显式继续后完成两段再终止 | `b6046749`，继续后完成整件并合格 |
| 评分硬超时 | `c0265ba6`，零运动 | `ec8fd74b`，已派发前三段。各三次超时后求助，终止并停稳 |

## 图龄、复检与求助原因

[采集](../../../../../tools/simulation/a3/live_scene.py)在渲染前读单调钟，每次观察取新帧。RGB、编码器、IPC、台账、隔离评分、授权和首步用观察号串联。原图时间贯穿全链，编码器读数另记。推理入口和派发分别受 1 实际秒限制。恢复增益及构造动作后，设备在首次写入前按命令、图像及所用停稳证明中最早到期者预留 2 ms。物理暂停不冻结实际时钟。[逐帧核验](../../../../../tools/simulation/a3/verify_frames.py)同时检查没有直接派发动作的 VERIFY、三次连续复检和确认顺序。超龄会中断连续窗口。

**组合延迟复现。** [测试夹具](../../../../../tests/test_a3_camera.py)使用受控 RGB、材料接触与停稳样本，经过真实隔离评分进程及 SQLite。它与工作站 Isaac 试次各自记录。[新鲜组](camera-controls.json)三次入口图龄为 502.60、10.43、10.12 ms，重抓确认一次，结果 HELD，状态恢复 RUNNING。反例前两次正常，从第三帧起增加录像写入和评分排队。

| VERIFY | 录像写入 | 提交到推理入口 | 含采集等环节的原始图龄 | 结果 |
|---|---:|---:|---:|---|
| 第 3 帧 | 420.10 ms | 720.49 ms | 1150.33 ms | STALE_AT_INFERENCE，连续不可用 1 次 |
| 第 4 帧 | 420.18 ms | 720.71 ms | 1151.21 ms | 同上，连续不可用 2 次 |
| 第 5 帧 | 420.47 ms | 720.68 ms | 1150.97 ms | 同上，连续不可用 3 次，THREE_UNUSABLE |

延迟组未写入 `RECOVERY_VERIFIED`，恢复未确认，只有 HALT，无新运动。入口时刻按隔离评分进程与父进程 READY 往返时间取得保守上界，可能略晚于父进程接收结果的时刻。核验分别检查入口上界与接收时刻，不能用两者相减估计纯计算时间。

**T18 工作站时延。** 以 [latency.py](../../../../../a3/core/latency.py) 的判决号归并，从 DECISION_STARTED 记到首次 FINDING、DECISION_TIMEOUT 或 UNUSABLE。分位数取排序后第 ⌈pn⌉ 个。四批自动共 224 次启动判决，`pause` 有 1 次在暂停撤权后丢弃迟到结果，单列在 [cancelled](latency.json)，未发动作，未进入耗时分母。其余 223 次含 217 个结果与 6 次故意硬超时，超时与后续不可用事件只计一次。最慢评分进程退出为 1924.3241 ms。

| 批次 | 判决数 | P50 / P95 毫秒 | 最大入口图龄毫秒 |
|---|---:|---:|---:|
| 自动左袖 | 28 | 12.7857 / 1914.6712 | 98.7767 |
| 整件首轮 | 77 | 13.5566 / 16.7105 | 120.9361 |
| 整件复跑 | 77 | 12.3888 / 15.6990 | 101.9311 |
| 整件异常 | 41 | 12.8040 / 1914.1495 | 132.4785 |
| [四批自动合计](latency.json) | 223 | 13.0287 / 17.1696 | 132.4785 |
| [人工轮单列](web-joint/latency.json) | 14 | 13.5079 / 16.3346 | 100.1814 |

含超时的两批 P95 接近 2 秒，合计 P95 不能代替分批结果。自动 [168 次实派](dispatch.csv)中，71 次对应持有阶段的评分，97 次为非持有阶段 OTHER。设备最大派发图龄 156.0275 ms。人工 [14 次评分](web-joint/inference.csv)与 [4 次实派](web-joint/dispatch.csv)分开，最大实派图龄 128.6003 ms。四个 B 各有三次连续复检，均按观察号匹配相机和入口，复检本身没有直接派发动作。当前数据只覆盖本机负载和所列注入条件。

**求助对照。** 以下三项为受控设备故障。分别核对求助、终止、重开历史和回放。任务保留 `help_reason` 和 `help_observation_id`，原始明细在观察事件，最终用户终止另记。页面按业务原因解释。缺证据时禁止接管，三个求助状态确认停稳后仅允许终止，故障后无新增运动。前两项可能发生在重抓动作之后。未知输入按 `GRASP_EVIDENCE_INVALID` 停止求助。

| 设备明细 | 业务原因 | 任务 / 原观察前八位 | 页面要点 |
|---|---|---|---|
| OUTSIDE_CUFF | ORIGINAL_CUFF_UNCONFIRMED | `165d35a1` / `97f74ac0` | 无法确认夹住的是原袖口 |
| MISSING_MATERIAL_POINTS | MATERIAL_TRACKING_UNAVAILABLE | `dad2e85f` / `788f1057` | 缺少追踪衣料位置所需的材料点 |
| MISSING_SENSOR | GRASP_SENSOR_UNAVAILABLE | `bba6bc73` / `2e40679c` | 缺少抓持检测输入 |

[Edge 重开](reopened.json)另含 18 组临时 SQLite 对照和 7 份工作站记录的 21 次重开。匹配、重建、缺失、异任务、过期停稳及错误证据分别检查。缺明细时保留已存评价，未评估的历史页等待 11 秒也不会显示正在采集。回放均无控制动作。[13 组评分基准对照](reference-tests.json)以本轮 A 的隔离副本检查原样合格、只移动 L07 不合格、连同目标一起移动或基准异常时未评估，未向设备发令。

## 整件折叠与 T16

每轮均按 A → C → B 运行。A 为 `9af21042 / 6fd80063` 和 `241ec198 / eb414a9a`，C 为 `124d6013 / 3179b36b` 和 `20539466 / 4fa4cdae`，B 为 `b51eeb0b / a33ad88c` 和 `59b4d581 / efb2fa6e`。斜线前后分别是任务和试次的前八位。[首轮](fold-check/results.json)与[复跑](repeat/results.json)各 30、0、31 次运动，A、B 完成并确认停稳，C 仅一张静态观测，终止且未评估。完整 A、B 均无人工接管和求助，评价资格关闭，自主成功保留“本次不评价”。

- A 的初始衣宽 362.639 mm，轮廓 IoU 91.13%，中心偏差 3.14%，两袖最大偏差 3.86%。[首轮 A](fold-check/A.json) · [复跑 A](repeat/A.json)
- B 的初始衣宽 361.865 mm，轮廓 IoU 92.01%，中心偏差 2.13%，两袖最大偏差 5.44%。[首轮 B](fold-check/B.json) · [复跑 B](repeat/B.json)
- [首轮袖口](fold-check/B-cuff.csv)和[复跑袖口](repeat/B-cuff.csv)均在重抓完成后以三个新观察确认。原抓点与重抓点各追踪 12 个点，其中 6 个相同。原材料片高度从预检约 22.47 mm 升至第三次复检约 194.62 mm。确认观察分别为 `5516d115` 和 `602c380e`，后续搬运另有新观察与授权。局部 HELD 只允许接续，整件仍需完成双袖、下摆、释放、停稳和独立测量。

**复算口径。** [比较程序](../../../../../tools/simulation/a3/compare_fold.py)按同一版本内的 A/A、B/B 配对。核对运行提交、源码指纹、机器和驱动、初始网格和面片、六项基准、装配与物理设置、种子 17、步长 1/60 秒、提前松开标志和停稳配置。每对任务号和试次号必须不同。配置不一致报 NOT_COMPARABLE，终态、停稳、评价资格或结果标签变化报 FAIL。检查标签包括求助、局部恢复、人工参与、质量和自主成功。版本之间用于定位变更，不混作同一对。

初始衣宽 W₀ 取肩宽和下摆宽的均值。对每个地标、每次试验，在停稳后 2 仿真秒内的 25 个采样点上，求该地标到自身目标的三维距离除以 W₀，取最大值。对两次最大值作绝对差。八个差值都应 ≤0.01，即 1 个百分点。表中末帧另给参考。单场袖口上限 0.08 W₀、单场相邻帧位移上限 0.01 W₀ 分别判定，不参与替换跨轮容差。

| 运行版 | 场景与代表地标 | 首轮 → 复跑 | 两轮差（百分点） | 同版 T16 |
|---|---|---:|---:|---|
| [f7de19c](t16-f7de19c/landmarks.csv) | A · L03 | 6.4246% → 4.6264% | 1.7982 | FAIL，两场单独均合格 |
| f7de19c | B · L07 | 3.0514% → 11.7917% | 8.7403 | FAIL，合格 → 不合格 |
| [d8a162f](t16-d8a162f/landmarks.csv) | A · L04 | 4.6032% → 4.5908% | 0.0124 | PASS |
| d8a162f | B · L07 | 10.2790% → 4.6450% | 5.6340 | FAIL，不合格 → 合格 |
| [ef254a0](t16/landmarks.csv) | A · L03 | 6.7820% → 6.7820% | 0 | PASS，八个地标均相同 |
| ef254a0 | B · L07 | 5.4426% → 5.4426% | 0 | PASS，八个地标均相同 |

### 从哪一步开始分开

1. [旧版轨迹](t16-f7de19c/comparison.json)与[原记录](../final-f7de19c/README.md)。A 两次运动前的停稳采样步数为 14 + 14 和 16 + 18，B 为 14 + 12 和 19 + 18。首个动作相差 6 步和 11 步。旧版没有起步地标快照，最早可比的首次夹取时 L07 位置已相差 0.251 和 0.329 mm。B 预检时 L07 相差 34.205 mm，重抓中心相差 44.424 mm，沿 x 的轨迹补偿分别约 1.474 和 14 mm。左袖 lower 用 23 / 24 步，对应 clear 段用 44 / 45 步。首轮 B 的 4.12% 是两袖较大值，不能代替 L07 的 3.05%。仅对末帧，L07 仍差 8.6992 个百分点。[重抓前时间](t16-f7de19c/preflight.json)
2. [中间版 d8a162f](t16-d8a162f/comparison.json)为整件停稳采集设置 22 个原始物理步的下限，同时继续要求合格速度窗口。两轮起步及第一次夹取的地标一致。B 两轮停稳用了 31 和 22 步。首轮[原始间隔](t16-d8a162f/preflight.json)中有 20.159、20.491、22.271 ms 三个超限间隔，须重新累计连续有效窗口。预检在 8.750 和 8.600 仿真秒，L07 相差 0.365 mm。重抓中心相差 0.121 mm，两次补偿均已到 14 mm 上限，目标序列指纹仍不同。保留 [B 不合格的首轮](diagnostic/d8a162f/fold-check/results.json)、[合格的复跑](diagnostic/d8a162f/repeat/results.json)和[异常五场](diagnostic/d8a162f/fold-stress/results.json)。
3. [当前版](t16/comparison.json)继续保留有效窗口、速度和期限要求。重抓前保持锁定及同一证明，目标不动，只让布料在监测下继续演化。已采 n 步时补 max(0, 36 − n) 步。每步核对目标、物理步、速度和原截止时间。两轮均为 22 + 14 步，预检在 8.833 仿真秒，八地标和实际目标序列指纹相同。[重抓实派](t16/preflight.json)距原末采样 299.1027 和 278.1987 ms。被动观察不续期、不补进停稳窗口。若原采样已超过 36 步，仍按实测推进，不能倒退或抹掉差异。

这三组对照定位了时间步和材料轨迹的分离，未证明它是唯一原因。只验证固定平铺 TCLC_018、已知网格与双仿真接触垫。更高负载、未见衣物、其他种子、两类故障识别的独立验证、真实手部传感与正式自主成功率仍缺证据。下一步固定参数按负载分组复跑，逐对报告超限和失联，再扩展衣物和接触条件。[生产计划和风险](../report.md)

### 自然掉线与本轮额外会话

[旧版 B `e7c11538`](disconnect-e7c11538.json)在右袖 transfer 阶段失联。以核心末次收到心跳为零点，渲染前 −683.565 ms，旧版报告采集 −631.015 ms，实派 −568.533 ms，最后动作完成落账 +46.297 ms，受理停止 +1003.875 ms，设备收到 +1004.068 ms。设备后续有 26 个本地样本。核心没有收到对应回执与有效停稳证明，按 FAILED / UNCONFIRMED 锁定。此前约 52.55 ms 只包含可见的取图至旧时间戳区间，无法拆分渲染、写盘或录像阻塞。历史数据不足以确定失联根因，组合延迟反例和故意断线均不能据此解释这次自然失联。[旧版未完成的四次尝试](../final-f7de19c/exceptions.json)

本轮 22 个任务的[设备摘要](device-timing.json)分别保留发送与接收心跳计数、最大间隔、图像耗时、停止时点和末次心跳。最大发送间隔 284.249 ms，最大接收间隔 280.778 ms。取图、PNG、观察帧录像与运动帧写入的最大值分别为 62.969、45.504、19.464、31.183 ms，来自不同区间，不能相加充当同一帧耗时。

[单独重启检查](restart.json)均为从新目录启动普通 `web`，使用本地 Edge 自动操作，结束时确认停稳。启动至可操作时间从观察器启动计至主页进入后预览可见，含预热。

| 任务前八位 | 可操作 | 可见实时标签 | 核对结果 |
|---|---:|---:|---|
| `1f774761` | 39.046 s | 34 | 未准备时拒绝启动，主页返回保留原任务。检查历史筛选、错误任务号、下载、只读和画面清除 |
| `ebf63bd1` | 35.732 s | 18 | 已有本次画面后注入无更新，观测时已间隔 1336.5 ms，显示“画面暂未更新”。请求失败显示“相机连接中断”。恢复后同任务继续显示，无额外启动或虚假停稳 |
| `cd9fe4db` | 38.584 s | 30 | 暂停后刷新，Edge 离线 5.6 秒，返回时控制不可用。重新绑定仍暂停，显式继续后才执行 |

[首次断流测试](exceptions.json)在首张任务图之前就返回 204，观察器 11.5 秒内未等到旧帧提示，执行终止并确认停稳。该次未纳入通过批次。改为观察到首个任务实时帧后才开始注入，保持相同运行提交。左袖自动八场中的 pause 在重载后记录 31 个标签，原观察器没有可靠的可见性样本，表中可见列留空。上述独立重绑会话另以画面边界、中心命中和实时标志确认 30 个不同标签。

[布局记录](restart.json)覆盖 1366 × 768、1706 × 930、390 × 844 和 844 × 390 的准备、求助和终止状态，运行中另查暂停及终止可达。软件端 Edge A–D、相机和调整权限检查通过。[软件 D](software.json)第一次交还被拒绝并收回调整权，再次接管后交还通过，保留人工参与。软件 C 只有应答，零实派且停稳未确认。工作站没有开启实机或手动调整。

## 复现与交付

Windows 11，RTX 4060 Laptop 8 GB，驱动 617.71，Isaac Sim 4.5、DexGarmentLab、双 UR10e 和 Shadow Hand、9,844 点网格。外部 Python 3.14 + NumPy 2.4.4，网页测试 Python 3.12 + Playwright，Node Playwright 1.62.1，Edge 159.0.4402.55。五批主测的 Isaac 进程累计 816.444 秒。三次独立重启 151.788 秒，首次断流测试 57.125 秒另计。中间版 [d8a162f 自动八场](diagnostic/d8a162f/web-check/index.json)和 [149df6a 自动八场](diagnostic/149df6a/web-check/index.json)分别留存，连同 d8a162f 三个整件批次共 877.652 秒。均含加载和等待，未单独测量 GPU 忙时。使用已有工作站，无新增云租赁或计费 API 支出，电费未单独计量。

**工作站复跑。** 在保留运行提交的干净仓库，用 PowerShell 7 按[任务书第 02 节](../../../zhang-final-integration.md)设置 `$root`、`$webPython`、`$videos`、`$run`、`$auto` 和 `$joint`，每批使用新目录，一次只开一个 Isaac。下面流程把两次整件和异常排在人工轮前。新任务会生成新编号，不能拼接旧记录。受控实验与整件测量使用能导入 NumPy 的 Python。

```powershell
$ErrorActionPreference = 'Stop'
$rev = 'ef254a0f70d3fe1f13d4763abec8e83e30f7e914'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONUTF8 = '1'
./tools/simulation/a3/check_delivery.ps1 -Revision $rev -Out $auto -Root $root -Videos $videos -WebPython $webPython -SoftwarePlayback
$checks = Get-Content "$auto/checks.json" -Raw | ConvertFrom-Json
if ($LASTEXITCODE -or $checks.passed.Count -ne 11 -or $checks.revision -ne $rev -or $checks.status -ne 'automated checks passed') { throw 'Delivery check failed' }
Set-Location "$auto/source"
if ((git rev-parse HEAD) -ne $rev -or (git status --porcelain)) { throw 'Check revision' }
python -B -m tests.test_a3_camera --out "$run/controls"
if ($LASTEXITCODE) { throw 'Timing or help control failed' }
foreach ($name in 'fold-check','repeat','fold-stress') {
    $dest = Join-Path $run $name
    $batch = if ($name -eq 'repeat') { 'fold-check' } else { $name }
    ./tools/simulation/a3/run.ps1 -Root $root -Out $dest -Batch $batch
    if ($LASTEXITCODE) { throw "Run failed $name" }
    python -B -m tools.simulation.a3.verify_fold $dest --revision $rev --out "$dest/index.json"
    if ($LASTEXITCODE) { throw "Evidence mismatch $name" }
}
python -B -m tools.simulation.a3.compare_fold "$run/fold-check" "$run/repeat" "$run/t16"
if ($LASTEXITCODE) { throw 'T16 comparison failed' }
Get-Content "$run/t16/landmarks.csv"
& $webPython -B -m tests.a3_ui.fold_history --cases "$run/fold-check/A" "$run/fold-check/C" "$run/fold-check/B" "$run/repeat/A" "$run/repeat/C" "$run/repeat/B" "$run/fold-stress/pause" --help-cases "$run/controls" --out "$run/reopened.json"
if ($LASTEXITCODE) { throw 'History checks failed' }
```

比较程序分别输出 A、B 的判定，超限时保留表和输入。人工轮由操作者到场后按[任务书第 04–06 节](../../../zhang-final-integration.md)执行，需网页内容区实录时预设 `$env:A3_CAPTURE_TRIAL='1'` 和 Playwright 录制依赖。三场都先下载再返回。随后用第 08 节复验并导出两批脱敏记录。

```powershell
./tools/simulation/a3/run.ps1 -Root $root -Out $joint -Batch web-joint
if ($LASTEXITCODE) { throw 'Keep the interrupted run' }
python -B -S -m tools.simulation.a3.verify_live $joint --revision $rev --out "$run/joint-index.json"
if ($LASTEXITCODE) { throw 'Check joint evidence' }
```

**全仓测试。** 冻结版用 Isaac Python 运行 495 项，全部通过。另在网页测试环境执行 `& $webPython -B -m tests.a3_ui.browser --trials 0`。在独立 PowerShell 窗口从干净检出根目录运行全仓测试，`$root` 为已配置的工作站根目录。

```powershell
$env:PYTHONPATH = Join-Path $root 'python-deps'
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:MKL_CBWR = 'COMPATIBLE'
$env:MKL_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
& "$root/isaacsim-4.5.0/python.bat" -B -m unittest discover -s tests -p 'test_*.py' -q
```

**备用路径。** [五份压缩包清单](media-packages.json)记录本机受控目录 `A3_1219复审交接` 的四个分包和一个合集。完整解压 `叠好-课堂实录合集-ef254a0.zip`，打开 `从这里开始.html`。人工 B、C、A 的网页内容区连续原速录制 35.60、27.68、35.96 秒，另有本任务相机原片。[离线全屏复播](offline-left.json)共 2,616 帧，零丢帧，切换 53–112 ms。两轮整件分别 783 帧，均零丢帧。旧版两次 B 在 4.0、5.6、37.3 秒同步定位。检查使用 Edge 无头离线上下文和软件解码，真实教室断网、投影、预热、计时与见证留待现场。

**交接边界。** 仓库仅提供任务号、必要的局部观测与地标、停止证据、脱敏事件及摘要。工作站保留原始网格、数据库、登录链接、视频和截图。离线核验不能由摘要还原原片或辨认操作者。课堂推荐顺序、故障切换和历史片源见[讲解稿](../defense.md)，由组长复核后确定展示范围。
