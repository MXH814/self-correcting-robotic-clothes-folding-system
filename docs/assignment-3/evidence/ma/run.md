# 复跑说明 · 马祥珲

[总览](README.md) · [接线表](handoff.md) · [结果](evaluation.md)

请保留完整 Git 导出目录并从仓库根目录执行命令。只复制 `a3/` 和测试目录会缺少 [候选检查依赖](../../../../research_tools/recovery_gate.py)。编号 `run-01` 是例子，再跑一次换成新编号。软件替身无需浏览器、NVIDIA 驱动、Isaac 或外部服务。运行目录 `runs/` 已由 Git 忽略。命令只写本地测试产物。

## 1　快速验收

```powershell
python -V
python -m a3.run
python -m a3.run --case B --out runs/run-01 --db runs/run-01/task.sqlite3
python -m a3.core.handoff --out runs/run-01/ports.json
python -m unittest discover -s tests/a3_core -v
```

`python -m a3.run` 每行一个 JSON，总共六行。这里的 `COMPLETED` 仅表示合成观测满足在线完成窗口且确认静止。所有输出 `evaluation_eligible=false`，没有模拟器实测成绩。

| 路径 | 要看什么 | 预期记录 |
|---|---|---|
| A | 准备不足的请求被拒绝，再启动并重送 | 首次无任务号，后一次只分配一个任务。三段 NORMAL，最终静止 |
| B | 首次告警、停止、取新帧、复测、恢复、把同一命令重送 | 仅一次 RECOVERY。后续三段 NORMAL，局部 HELD，质量 NOT_ASSESSED |
| C | 持有阶段缺少模型输入，设备只给停止回执 | 先显示 MODEL_OR_CALIBRATION_UNAVAILABLE，后为 FAILED / REST_TIMEOUT / UNCONFIRMED，零动作 |
| D | 人工调整后归还失败，检查调整权限，再接管并归还 | 失败时 WAITING_ASSISTANCE、NONE，第二次接管方可调整。两次 ADJUST，人工参与为真 |
| E | 局部恢复后又求助，人工协助，最后缺质量证据 | COMPLETED、HELD、manual=true、NOT_ASSESSED、自主成功为假。另测终止后补评 PASS 与完成后补评 FAIL |
| F | 第一段后暂停，送回旧代完成消息，再终止 | OLD_GENERATION 只入审计，额外动作 0。迟到之前已有一次 NORMAL |

三种最短失败输出可从 `python -m a3.run --case C`、[D 的测试](../../../../tests/a3_core/test_controls.py)和下一节的 `stale` 分支复核。完整 B 的 `inputs` 留存首次与重送回执，`transitions` 是变更时的视图，`record.events` 按顺序保存接受、准备派发、发送和确认。用下列命令从关闭后的文件中回放，不启动 Engine。

```powershell
$trace = Get-Content -Raw -Encoding UTF8 runs/run-01/B.json | ConvertFrom-Json
python -m a3.run --db runs/run-01/task.sqlite3 --record $trace.record.view.task_id
```

离线 CLI 仅用于固定测试身份。真实账户由网关鉴别。SQLite 单写者独占文件，应用运行时用 `engine.record`，不要并开第二个 Engine。

## 2　用一个故障检验设计

```powershell
python -m a3.core.stale_alert --out runs/run-01/alert.json
python -m a3.core.authorization_probe --out runs/run-01/authorization.json
python -m unittest discover -s tests/a3_core -p 'test_deadlines.py' -v
```

第一条从[历史 B 第 87、92 号事件](../../../research/zhangmingbo/pre-abc-evidence-20261109/B/pre-demo-events.jsonl)计算时间差，向替身输入四种后续情况。持续异常且完成复测时只发出一次恢复，其余情况零次。第二条跑 10 类反例，并在临时目录测量内存和本地文件的提交开销。对照只读已接受命令 ID，不能连接设备。最后一条覆盖已接受后写保护、慢推理、过期输入、旧代返回、三次超时。

## 3　计时、成本与汇总

```powershell
$cpu = (Get-CimInstance Win32_Processor | Select-Object -ExpandProperty Name)
python -m a3.core.latency --cpu $cpu --polling --out runs/run-01/poll
python -m a3.core.latency --cpu $cpu --out runs/run-01/wake
python -m a3.core.latency --cpu $cpu --isolate --out runs/run-01/cold
foreach ($n in 1,2,3) {
    python -m a3.core.latency --cpu $cpu --isolate --prewarm --out "runs/run-01/overlap-$n"
}
python -m a3.core.study --study pilot --out runs/run-01/pilot-gap.json
python -m a3.core.study --study formal --out runs/run-01/formal-gap.json
```

在其他系统可省略 `--cpu $cpu`。计时刻意使用真实等待和工作线程，运行时不要同时训练模型。保留 `t18-decisions.csv`、摘要以及本机数据库。只把脱敏小表和摘要带入报告。`.002` 秒是请求等待间隔，实际调度有抖动。前两组是线程对照。`--isolate` 用单独的评分进程，`--prewarm` 将启动和初始停稳检查部分重叠。服务模式默认使用后者。1.90 秒后，当帧已不可能有效时开始终止本次评分，预留 100 毫秒核对退出。分别检查子进程退出、控制器发现及日志事件三列。进程停止没有替代设备停止。费用列按本地未租用计费 GPU 记录，未接云账单。P4 冻结、配对与导入口径见[验收表](evaluation.md)。

## 4　用真实历史输入复现第二个方法

这条路径需私有原件。依赖为 Python 3.9.13、PyTorch 2.8.0 CPU、NumPy 2.0.2、Pillow 11.3.0，编码脚本还用到仓库现有的模型依赖。训练与回放目录只读。查看[历史档案清单](../../../research/zhangmingbo/shared-pre-artifacts-20261109/archive-manifest.json)。本机以下目录已核过，其他机器需挂载相同版本。仅克隆 Git 足够运行前面三节。

```powershell
$cpu = (Get-CimInstance Win32_Processor | Select-Object -ExpandProperty Name)
$original = 'tmp/pr26-packages/extracted'
$assets = '../archive/pr31-assets-20261109/extracted'
$weights = 'checkpoints/detection/resnet18-f37072fd.pth'
python -m a3.core.data_audit --original $original --assets $assets --out runs/run-01/t10.json
python -m a3.core.replay --original $original --assets $assets --weights $weights --out runs/run-01/p2
python -m a3.core.conflict --assets $assets --weights $weights --centroids runs/run-01/p2/centroids.json --out runs/run-01/bridge.json
Get-FileHash -Algorithm SHA256 -LiteralPath runs/run-01/p2/predictions.jsonl
python -m a3.core.policy_latency --assets $assets --weights $weights --centroids runs/run-01/p2/centroids.json --cpu $cpu --out runs/run-01/rms
```

原始输入为三条 `normal-01…03`、两条额外校准轨迹、两个 official A/B 文件夹以及 `detector-b9df07d4`。先检查归档清单与输入指纹，再加载模型。生成的质心文件仅供本机复核。四次原环境逐帧文件 SHA-256 为 `6c0da57bbd3b3a15a927d973df40d7dccd556195a83d67ed4910acf9118cc23e`。运行时间随环境变化。更换硬件或数值库后先核身份、历史分类和误差，不能只改摘要哈希。原 RND 的 `online_authorized=false`，保留在历史回放路径。

最后一条仅取历史 A 左右袖各 7 帧经冻结编码器生成的特征，重用这些向量计时。验算 292 次评分路径、164 次滑窗预热、128 次非预热决策和 6 次故障。图龄由软件替身设置，不复用旧观测作为新动作许可。先核对帧号、质心和模型指纹，再比较时间。

## 5　接入两位组员后再运行

```powershell
python -m a3.run --serve --source synthetic --case B --db runs/run-01/web.sqlite3
python -m a3.run --serve --with-adapter --case B --db runs/run-01/joint.sqlite3
python -m a3.run --serve --source simulation --config runs/run-01/isolated.json --db runs/run-01/sim.sqlite3
```

第一条装配胡的 `a3.gateway.serve` 和本地替身。第二条经张的合成执行端再到本地替身，按现有端口只允许一次固定重抓。见[三方复测与前置条件](integration.md)。第三条需要张的 `a3.adapter.create_adapter`、胡的网关、冻结配置和与审查记录一致的距离法质心。默认仅绑定 `127.0.0.1:8030`。未接入时预期分别报 `MISSING_GATEWAY`、`MISSING_ADAPTER`。未公布部署地址或试用账号。这里的 `--case` 在服务模式只设置设备侧条件，交互由用户发起。A–F 完整脚本只在离线命令运行。仿真不接受脚本场景参数，不自动降级。

## 6　完整回归和资料生成

```powershell
$env:PYTHONPATH = (Resolve-Path tmp/pr29-review-deps).Path
python -m unittest discover -s tests -p 'test_*.py'
python docs/assignment-3/evidence/ma/figures.py
```

`tmp/pr29-review-deps` 是本机旧测试所用的临时依赖目录。若依赖已经安装，可直接执行第二条。完整回归还需 A2 图像和模型测试环境。核心套件没有这些要求。导出图形使用标准库，原地按图源更新三份 SVG。

以下两条只使用 Python 标准库。第一条按 60 组固定种子推进 10,800 次，检查撤权、时效、计次和未授权派发。它同时核对证据分母、时延分位数、配对分歧和文档链接。第二条将原始计数、分歧、时间线和三张图嵌入组内只读网页，可离线打开。如果输入证据不变，按 UTF-8 与 LF 重新生成的 HTML 应与本目录的 `Group3_A3_Ma_Review.html` 完全一致。

```powershell
python docs/assignment-3/evidence/ma/verify.py
python docs/assignment-3/evidence/ma/brief.py --out runs/run-01/brief.html
```
