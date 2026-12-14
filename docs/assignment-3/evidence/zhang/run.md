# 张茗博 · 执行端操作与复现

[证据索引](README.md) · [报告片段](report.md) · [部署源图](deployment.svg) · [分工](../../zhang.md)

## 普通电脑

从仓库根目录启动，使用 Python 3.9 以上版本。命令行联调和单测只需标准库。每次换一个新的输出目录。

```powershell
python docs/assignment-3/starter.py --part adapter
python -m tools.simulation.a3.exercise --out runs/zhang-01
python -m unittest discover -s tests/a3_adapter
python -m unittest discover -s tests/a3_core -t .
python -m tools.simulation.a3.analyze --out runs/replay-01
```

- A 拒绝未准备的请求，再接受启动，运行三个正常段。B 注入观测异常，刷新前检，重抓一次，重送同一命令。C 缺输入且只有停止回执，预期 FAILED、UNCONFIRMED、派发为空。D 首次归还失败，再接管、归还。F 在命令已交设备后暂停，重送和旧代均不得再次派发，阶段不符应拒绝继续，最后终止。
- `stops.json` 提供完整样本、残余运动、队列占用、过旧、只有回执、活动段和缺通道。时间来自可控时钟。只读 `budget.json` 对账，不能据此报实际账单。重放分析只读库内 A2 记录。
- 组合入口调用 `from a3.adapter import create_adapter`，传 `{"mode":"synthetic"}` 得到 send、poll(0)、capabilities、close。单个 Engine 是唯一可信发送方。支持新增 OBSERVE，阶段映射见合成端能力。命令用 folding-a3/1，消息带会话、任务、代次和顺序号。已确认 B 恢复命令的字段集合，原样发送他人会话消息时拒绝。实现没有独立凭据签发机构。
- `{"mode":"isolated_simulation"}` 只协商受限能力。当前核心初始化应返回 UNSUPPORTED_EVIDENCE。禁止用替身的 true 覆盖实测未知项。恢复连接重新建立会话并重新核验，旧会话无法自动解锁。真实端未实现人工调整，D 仅在合成任务运行。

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
