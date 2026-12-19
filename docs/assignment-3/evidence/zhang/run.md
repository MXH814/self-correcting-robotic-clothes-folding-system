# 张茗博 · 执行端操作与复现

[证据索引](README.md) · [报告片段](report.md) · [部署源图](deployment.svg) · [分工](../../zhang.md)

**12 月 19 日当前运行版 [ef254a0](final-ef254a0/README.md)**　从干净检出按[家庭端说明](../../../../prototypes/a3/README.md)启动。人工左袖使用 `web-joint`，B 的课堂片源为 `12eda1ab`。整件另开 `fold-joint`，已有自动 B 为 `b51eeb0b`、`59b4d581`。每次新开都会生成新任务号。先核对范围和版本，再按[片源表](defense.md)选任务。仅需检查材料时，在完整仓库根目录运行 `python -B -S docs/assignment-3/evidence/zhang/final-ef254a0/check.py`。

## 课堂操作

12 月 19 日复审后，按[组内讲解顺序](defense.md)预开现场软件与备用实录。课堂包 `叠好-课堂演示-ef254a0.zip` 通过组内受控渠道交接。[片源、文件哈希与试放记录](classroom-ef254a0.json)随仓库核对。它与[原工作站交接包](final-ef254a0/media-packages.json)分别保留，原片与数据库留在本机。

1. **解压与预热。** 用 `Get-FileHash -Algorithm SHA256 .\叠好-课堂演示-ef254a0.zip` 核对清单里的 `archive.sha256`。完整解压到可写目录。用 Edge 打开 `从这里开始.html`，按 F 全屏。数字 1–6 切换，空格播放或暂停，Home 从头播放，点击时间点暂停定位。课堂页只放本地录像和历史数据。
2. **现场软件。** 在解压目录的 `现场软件` 中运行 `启动软件演示.cmd`，它依次执行 `python -B -S start.py --check` 和 `python -B -S start.py`。[启动程序](../ma/classroom.py)只开本机合成端。先开 D 再开 C，在首页等候，终端保持打开。投屏隐藏终端和地址栏。现场先操作 C，再切到 D，启动 D 后立即暂停。首次交还被拒后需重新接管。打开本次回看，展开折叠详情。使用结束在终端按回车，下一次启动会建立新任务。保留原 ZIP，勿转发运行后的目录或会话链接。
3. **切换备份。** 现场超过 10 秒无响应就切本机实录，说明来源。处理原任务的终止和停稳，未确认停稳时保持锁定。切换画面不会停止设备。预热、投影、切换耗时和见证人仍需在教室登记。

| 按键 | 来源及任务号前八位 | 片内定位 |
|---|---|---|
| 1、2 | Isaac 人工左袖 B `12eda1ab`，C `805f422b` | B 网页 7 秒重抓，C 网页 5 秒求助。V 切同任务相机片。网页为原速连续录屏，相机片按采集帧播放，省略等待、首尾延帧 |
| 3、4 | 软件补录 C `76c135c9`，D `54315dc5` | 自动操作录屏。C 3.6 秒等待，6 秒锁定。D 12 秒首次拒绝，第 37 条事件收回权限，第 58 条接受交还，27 秒看六项结果。示例动画与任务无关 |
| 5 | [历史第 989 帧对照](../ma/p2-conflict.json) | 切换查看两种方法各自的阈值、冲突和派发数，未现场运行新模型 |
| 6 | 自动整件 B，旧版 `d652e809`、`87300950`，新版 `b51eeb0b`、`59b4d581` | 4.0 秒提前松手，5.6 秒重抓，37.3 秒末态。Z 放大或还原。四路按片内时间一起定位，评价数值另查[逐地标表](final-ef254a0/t16/landmarks.csv) |

**复测范围。** 从新目录解压，Edge 无头离线上下文以 1366×768 全屏试播，检查拖动、暂停、继续和切换。10 段原速播至结尾，浏览器在完整播放阶段报告 0 丢帧。七次选片从按键到媒体就绪为 26–187 ms。软件服务单独启动，在 Python 3.12.14 复测三轮、3.14.4 两轮，五轮均校验软件 A–F、HTTP、Edge 中的 C 和 D、只读回放及落库结果。用自动浏览器替代默认浏览器打开动作。这些是本机技术检查，三人计时和教室投影另记。

**排查记录。** 之前用临时测试入口联调时，软件 D 两次连续判定超时并停止求助，一次报告适配器失联且停稳未确认。首个入口在 Windows 子进程重复加载时缺少参数，另两次的根因未确定。三次均列入[排查清单](classroom-ef254a0.json)，与上述五轮分开。若现场出现类似现象，保留任务号和状态，按备份流程处理。

## 早期交接与命令

**12 月 18 日交接（历史）**　先核对[运行版与两批证据](final-b6ec7f5/README.md)，按[新版入口](../../../../prototypes/a3/README.md)操作。首页“进入叠衣”只进入准备，勾选后再启动。新建目录后按需录屏，正常回放无需录制网页。下方旧版命令与历史记录均按日期保留。

**12 月 18 日新增**　[整件折叠、相机与实测质量](whole-1218/README.md)使用 `fold-joint`，网页依次操作 A、C、B。自动核验使用 `fold-check` 和 `fold-stress`。原 `web-joint` 保留左袖诊断范围，不能给历史录像补整件评分。

**12 月 17 日新增**　先看[原始证据复核、工作站独立联调和整版重验](review-1217.md)，再查[单任务交互、解盲及离线试播](live-1217.md)。旧探针仍拒绝在线控制。

**12 月 16 日新增**　跨进程停车、整件先导试次、核验命令及备用视频见[工作站交接](workstation-1216.md)。另见[简化抓持批次与两轮预检复算](pad/README.md)。下文保留 12 月 14 日的基线与复现方法。

## 普通电脑

从仓库根目录启动，使用 Python 3.9 以上版本。命令行联调和单测只需标准库。每次换一个新的输出目录。

```powershell
python docs/assignment-3/starter.py --part adapter
python -S -m unittest tests.a3_adapter.test_port -v
python -S -m tools.simulation.a3.exercise --out runs/zhang-review-02
python -S -m unittest discover -s tests/a3_adapter
python -S -m unittest discover -s tests/a3_core -t .
python -S docs/assignment-3/evidence/ma/check_web.py --stops-only
python -m tools.simulation.a3.analyze --out runs/replay-01
```

- A 拒绝未准备的请求，再接受启动，运行三个正常段。B 注入观测异常，刷新前检，重抓一次，重送同一命令。C 缺输入且只有停止回执，预期 FAILED、UNCONFIRMED、派发为空。D 首次归还失败，再接管、归还。E 在固定重抓复检为 HELD 后引入人工调整，归还后完成，保留人工参与标记，整件质量未评。
- `stops.json` 提供完整样本、残余运动、队列占用、过旧、只有回执、活动段和缺通道。时间来自可控时钟。只读 `budget.json` 对账，不能据此报实际账单。重放分析只读库内 A2 记录。
- 组合入口调用 `from a3.adapter import create_adapter`，传 `{"mode":"synthetic"}` 得到 send、poll(0)、capabilities、close。单个 Engine 是唯一可信发送方。支持新增 OBSERVE，阶段映射见合成端能力。命令用 folding-a3/1，消息带会话、任务、代次和顺序号。已确认 B 恢复命令的字段集合，原样发送他人会话消息时拒绝。实现没有独立凭据签发机构。
- `{"mode":"isolated_simulation"}` 只协商受限能力。当前核心初始化应返回 UNSUPPORTED_EVIDENCE。禁止用替身的 true 覆盖实测未知项。合成端断线后撤销待发和授权。恢复连接时由核心重新核验，设备能力一致且收到新代次 HALT 才可重新取证，旧命令不会自动恢复。真实端未实现人工调整，D、E 仅在合成任务运行。

### 暂停与继续的两条路径

2026-12-14 在 [b9238b0](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/b9238b02ed5e465d989a96d5599ef2d3bf31867b) 的干净导出目录复跑，主线 [6a2c790](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/6a2c790788ba7b6944c9bdacfb1a7b313a45a760)，执行端 `zhang-gate/2`，Python 3.14.4。按[组长联调记录](../ma/integration.md)拆分旧 F。原先等待的错位源于暂停前误派发，主线修正了处理顺序，继续时需重新核对实际观测。指定的 23 项测试全部通过，包含原先超时的 `test_boot_and_all_scenarios` 和 `test_frozen_repeat`。全量适配器 30/30（含这 23 项），核心 100/100。

两例均在左袖动作进入待发队列时暂停。确认 `PAUSED / CONFIRMED` 后，队列为空，执行 0 次。停止回执和停稳样本的 `undispatched_command_id` 都指向撤销的命令。此时再次提交原命令及另一个旧代命令，分别收到 `DUPLICATE`、`OLD_GENERATION`。再推进一轮，迟到完成反馈被拒绝，仍无待发和执行。

| 输出 | 继续时的输入与核对 | 结果 |
|---|---|---|
| `F.json` | 同一任务仍为左袖。被撤销的动作属第 1 代、观测为 `obs-4`。实际首发属第 2 代，对应停稳后采集的 `obs-8`，决策、授权和命令编号均已更换 | 仅派发一次 NORMAL，随即终止并确认停稳，`TERMINATED / CONFIRMED` |
| `F-mismatch.json` | 独立任务仍预期左袖，仅将 RESUME 观测设为 `RIGHT`、`RIGHT_SLEEVE_HOLD`、`expected_hold=true`。沿用核心阶段校验 | 返回 `STAGE_MISMATCH`。再观察 5 轮，仍为 `PAUSED / CONFIRMED`，控制权 `NONE`，执行 0 次 |

[本轮软件记录](software.json) 的 `cases` 保留每例的审计、操作与终态。核对两个 F 的 `resume_check` 可查看原命令、回执、停稳样本、重试前后计数及对应观测。复跑会生成独立任务号和授权编号，按关联关系和次数比对。上述记录均为合成端结果。

### 与组长联调记录对照

`--stops-only` 可独立复核 8 种中断和 128 个启动、继续时序。8 种中断各观察 100 个周期，新增派发均为 0，停机请求各 1 次。128 例全部完成。另在隔离目录叠加 [#38 的 1c17499](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/tree/1c17499d4055a450ee90d65a002798bbb604dd50) 的 `a3/gateway` 和 `prototypes/a3`，使用 Python 3.12.14、Playwright 和 Edge 159 运行以下命令。网页代码未并入本分支。

```powershell
python docs/assignment-3/evidence/ma/check_web.py --out runs/joint.json
```

网页 A 暂停刷新后终止，B 一次重抓后完成，C 缺输入且停稳超时后保持锁定，D 两次调整后归还并完成人工参与任务。结果见 `software.json` 的 `joint_checks`。网页只测 A–D，F 的两条路径在命令行验证。未连接 Isaac 或实体设备。

## 已配置工作站

使用[原环境](../../../research/shared-simulation-workflow.md)与本地已授权资产。将环境变量 ROBOTICS_ROOT 指向含 isaacsim-4.5.0、DexGarmentLab 和 python-deps 的父目录。使用 PowerShell 7 和 nvidia-smi。启动器检查完成标记，原始试次目录只写一次。不要直接打开两个完整渲染实例。

```powershell
$root = $env:ROBOTICS_ROOT
./tools/simulation/a3/run.ps1 -Root $root -Out runs/cpu-01 -Batch cpu
./tools/simulation/a3/run.ps1 -Root $root -Out runs/batch-01 -Batch combined
python -m tools.simulation.a3.analyze --cpu runs/cpu-01 --batch runs/batch-01 --out runs/readout
python -m tools.simulation.a3.review --batch runs/batch-01 --out runs/review
```

最后一条需 Pillow。只做带衣物计时用 probe，只跑三个场景用 abc，按六个分块跑对照用 pilot。combined 在同一进程顺序运行探针、A/B/C 与 12 次局部诊断，逐次 reset。先看 profile、stop、各试次 trial、dispatch、visible 和 geometry，再查 complete 与 launch。若只生成启动日志，保留失败，不拼接另一轮结果。CPU 模式使用 Kit 的 PhysX 张量和真实双臂 USD，零重力，无布料或 RGB。GPU 模式用 Isaac Sim 4.5、D3D12、接触与补丁预算各 262144，单件 TCLC_018。

## T07 同进程停稳复测

以下命令从仓库根目录运行。工作站新跑需要原有授权环境，复核已留存的数据只需标准 Python。新跑结果与原封存批次的时间和随机 ID 理应不同，不要对新跑结果强制比对旧哈希。

```powershell
./tools/simulation/a3/run.ps1 -Root $env:ROBOTICS_ROOT -Out runs/rest-01 -Batch rest
python -m tools.simulation.a3.verify_rest runs/rest-01
```

将原始证据包解压，在仓库根目录执行下列命令，将示例目录换为解压位置。复核程序独立从三维坐标复算速度，并比较原始文件指纹。

```powershell
python -m tools.simulation.a3.verify_rest ../实测/rest-frozen01 --manifest docs/assignment-3/evidence/zhang/t07-v2.json
```

固定配置见 frozen.json，原始步级数据见 00–08 各 JSON，任务管理器事件见 events.json，终态失联见 connection.json。若任一试次未确认，采集程序保留记录并退出，后续试次不得继续。该进程使用专用 StopPort，未替换在线 LockedIsaac。

## 演示和资料交接

```powershell
python -m tools.simulation.a3.review --batch runs/batch-01 --out runs/movie --font $env:CJK_FONT --ffmpeg $env:FFMPEG
python -m tools.simulation.a3.media --archive $env:B_ARCHIVE --out runs/history --font $env:CJK_FONT --ffmpeg $env:FFMPEG
```

视频导出需 Pillow、FFmpeg、可显示中文的字体文件。历史片另需 NumPy 与旧 B 原始 NPZ，程序核 SHA-256。新片每个窗口按读帧顺序播放 8 帧，每帧显示 0.4 秒，跨窗口有剪切。只把 blind 子目录交给盲判人，保持 key.json、条件名与几何结果分离。待独立填写后按 key 中原始 ID 连接。原图、完整视频、模型、试次包保留在张的工作站，由组内授权后按清单校验复制。个人路径与大文件不随代码提交。
