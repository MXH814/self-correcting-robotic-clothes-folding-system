# 叠好｜PR #50 工作站复测

2026 年 12 月 19 日 · 张茗博 · [组长复审意见](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/50#pullrequestreview-6413165062) · [联调任务书](../../../zhang-final-integration.md) · [运行说明](../../../../../prototypes/a3/README.md) · [文件校验值](SHA256SUMS.txt)

**运行提交 [`f7de19c67d396910878e83020e3e807102acbd3a`](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/f7de19c67d396910878e83020e3e807102acbd3a)**。四批均从同一干净检出运行。其后的材料提交仅补说明与离线复核。左袖人工三场均确认停稳，同任务下载逐字节相符。整件 B 的两次完整运行均抬起原袖口，最终质量一次合格、一次不合格。另有一次整件 B 掉线中止，未能证明停稳。建议课堂讲左袖 B 和 C，整件作为质量判定对照。

## 一次复核

在保留运行提交的完整 Git 克隆根目录，用 Python 3.10 或更新版本执行。第一条只需标准库和 Git。它读两份脱敏包、核对源码指纹、动作与停稳、重算原袖口跟随和五项地标指标，并核对历史显示与离线片清单。第二条复查原有三版 18 份整件 JSON。

```powershell
$d = 'docs/assignment-3/evidence/zhang/final-f7de19c'
python -B -S "$d/check.py"
python -B -S docs/assignment-3/evidence/zhang/whole-1218/recheck.py
```

| 批次 | 上海时间 | 场次 / 回放事件 | 结果与入口 |
|---|---|---:|---|
| [web-check](web-check/cases.csv) 自动 | 12/18 23:59:17–12/19 00:01:24 | 8 / 234 | [11 项检查](checks.json) · [索引](web-check/index.json) · [记录](web-check/records.zip) · [哈希](web-check/SHA256SUMS.txt) |
| [web-joint](web-joint/cases.csv) 张茗博操作 | 00:47:55–00:50:32 | 3 / 103 | [索引](web-joint/index.json) · [记录](web-joint/records.zip) · [哈希](web-joint/SHA256SUMS.txt) |
| [fold-check](fold-check/results.json) 自动 | 00:25:35–00:27:59 | 3 / 838 | A、B 合格，C 零派发、未评估 |
| [fold-stress](fold-stress/results.json) 自动 | 00:28:03–00:30:26 | 5 / 534 | 恢复中止、仅回执、断线、暂停重绑、判断超时 |
| [额外的启动器复跑](repeat/results.json) 自动 | 00:57:25–00:59:22 | 3 / 839 | A 合格，C 零派发，B 仅袖口一项超限 |

每场独立任务、试次、请求、设备会话与数据库。网页左袖入口和整件入口分开统计。下表及记录中时间为上海当地时间，仿真时钟以各场为准。原始网格、数据库、会话地址、截图、网页录像和 MP4 只保存在工作站。仓库提供必要的任务标识、局部坐标、地标样本、事件和文件摘要。离线脚本不能据摘要还原网格、辨认操作者或证明实物抓持。

## 左袖人工轮

张茗博本人确认逐场操作、核对同任务片头、中段、末帧及关键事件。Edge 观察器仅记录，三场控制意图均只有 `START → TERMINATE`。进入准备后启动，等求助并确认停稳再终止。终止后展开折叠及设备详情，回看、拖至中段、全屏从头播至末尾、退出、下载并返回。三场均有关键事件与回放详情展开记录。[操作时点与六项结果](display.json) · [实派与授权](web-joint/motions.csv) · [停稳窗口](web-joint/stops.csv) · [画面与下载](web-joint/media.csv)

| 场景 / 任务前八位 | 实派 / 完成 | 回放事件 | 页面用时 | 图像 / 静态或动态 MP4 | 回看就绪 |
|---|---:|---:|---:|---|---:|
| A `3230da98` | 2 / 2 | 41 | 41.243 s | 34 张，抬升和释放 5.4 s | 551 ms |
| C `7c1eaeb8` | 0 / 0 | 10 | 36.319 s | 1 张，静态 2.1 s | 315 ms |
| B `0e23299d` | 2 / 2 | 52 | 35.083 s | 36 张，重抓和释放 5.6 s | 404 ms |

三场均为终止并确认停稳，合计 13 个停稳窗口、172 个速度样本，确认最长 413.307 ms。共 112.645 秒网页操作，均在每场五分钟内。T08 六项原值在任务与回放逐项相同。三场均曾求助、没有人工接管、没有自主叠好，整件均未评估。只有 B 确认重新夹稳。启动网页与接管设备分别记录。

准备画面来自 `preview`，开始后相机与录像均匹配任务号。A、B 分别记录 19、22 个可见标签，C 有 1 张静态观测，故意缺判断输入。三次下载的文件名、内容、SHA-256 均匹配本次录像。[只读补验](playback-validation.json)在相同原片另核对中点、全屏、结束与下载，解码 131 帧，无丢帧，无新增意图。

### 左袖自动八场与重启

[动作与中止](web-check/motions.csv) · [停止回执及采样](web-check/stops.csv) · [录像与实时标签](web-check/media.csv) · [重启和断流](restart.json) · [软件交还](software.json)

- A、C、B 实派与完成分别为 2/2、0/0、2/2。B 只恢复一次。共 33 条停止回执，32 次有完整证明，403 组样本，最长 692.698 ms。`timeout` 末次 25.123 ms 收到回执但没有样本，保持失败和未确认。
- `interrupt` 在恢复第 4 步中止，未证实已夹稳。`disconnect` 第 30 步中断，显式重连只重验停稳，原任务失败。`deadline` 三个进程分别在 1.920、1.906、1.907 秒内退出并转求助。
- `pause` 暂停、刷新、离线约 5.6 秒后重绑，操作者明确继续才重新派发。自动轮记录 20 个实时标签，重载后原观察器无法可靠判断遮挡，表内可见数留空。另开 `web` 会话按画面命中、可见性和标签变化核对，重绑后有 21 个不同可见标签。
- 独立重启三次，从启动检查到预览可操作约 30.9、31.4、34.9 秒。检查未准备拒绝、返回首页、相机卡顿、单独断流、恢复、历史筛选和无效任务清空。1366 × 768、100% 下核对准备、动作、求助和终态。1706 × 930、390 × 844、844 × 390 补查准备、求助和终态，未发现横向溢出或关键按钮遮挡。未实测教室远距可读性。
- 软件 D 首次交还被拒，重新接管、调整并再次交还后通过。软件 C 只有回执，没有停稳证明，保持锁定。两者都是独立软件用例。

## 整件重抓与评价

### B 的原袖口和实际重抓点

家庭用户希望少看管设备。袖子滑落后，夹爪附近有布并不足以证明抓回了原袖口。首次闭合时固定 12 个原材料点，重抓时另存最近的 12 点。依据初始平铺网格，全部点在 L07 的 65 mm 范围内，每个新点距原区域不超过 54 mm。两组点的中心和各自过半点都要在垫中心 80 mm 内并达到 120 mm 高度，另验指关节变化和接触分数。原点缺失、留在桌面、抓到衣身均不能恢复搬运。

| 观测 | [B 首轮 d652e809](fold-check/B-cuff.csv) | [B 复跑 87300950](repeat/B-cuff.csv) |
|---|---:|---:|
| 原 12 点与新 12 点重合数 | 2 | 4 |
| 重抓前原区中心高度 | 26.042 mm | 29.968 mm |
| 连续三次复检的原区高度 | 181.203 / 193.481 / 197.089 mm | 181.835 / 193.948 / 197.607 mm |
| 最后验证观测号前八位 | `9f6dd659` | `be915110` |
| 末次停稳确认 | 158.101 ms | 160.427 ms |
| 整件袖口偏差 / 上限 | 4.12% / 8% | 11.79% / 8% |

首轮 B 在事件 32 观察到松手，39 预检，45 下发恢复，46 完成。47、51、55 三次复检相隔 0.1 仿真秒，59 写入 `RECOVERY_VERIFIED`。后续新观察 68 关联事件 74 的首次搬运。[完整对应关系](fold-check/results.json)的 `cuff.pinches`、`cuff.observations`、`sequence` 与 `moves` 可交叉核对。工作站 `verify_fold` 从原网格重建最近点和各帧位置。公开脚本复核给出的材料点、局部坐标、命令、复检先后和统计。

[首轮 A](fold-check/A.json)、[首轮 B](fold-check/B.json)、[重绑后完成](fold-stress/pause.json)及[复跑 A](repeat/A.json)通过。[复跑 B](repeat/B.json)成功抬起原袖口，整件完成并停稳，但首个末态样本左袖口 L07 误差 42.67 mm，初始衣宽 361.86 mm，超过 28.95 mm。其他四项通过。两轮 C 均无动作、未评估。只说明固定平铺 TCLC_018、已知网格和仿真接触垫下的结果。人工操作、局部恢复、整件质量和家庭自主成功不可互换。

整件异常五场中，`interrupt` 中止恢复且未确认夹稳，`timeout` 故意缺样本而锁定，`disconnect` 在第 30 步中止且重连不续跑，`pause` 经重绑和明确继续后完成，`deadline` 连续三次判决超时转求助。仅 `pause` 具备完整末态样本。

### 基准和历史对照

- [在线发布的 13 组受控对照](reference-tests.json)取首轮 B 的副本，不移动设备。原输入合格，L07 横移 200 mm 不合格，目标同时移动后拒绝评分，再删冻结目标仍拒绝。逐一删去六个基准字段、错误维数、非有限数、替换配置摘要均保留具体原因，未写入测量明细。
- [新旧计算对照](score-comparison.json)保留胡知鱼旧程序及其哈希。15 份旧向量和 5 份新向量计算结果一致。移除文档目录后另行加载执行端，使用 `-I -S` 对 5 份新向量独立运行程序评分模块。计算口径一致不能代替独立的人工作业复核。
- [历史重开](reopened.json)用临时 SQLite 验证三种评价 × 正常明细、重建媒体、无媒体、其他任务、过期停稳、错误证据共 18 种组合。无评价的归档页等待 11 秒也不显示正在采集。另用 7 条真实台账副本重开 21 次。`d652e809` 保留合格、`87300950` 保留不合格，缺明细时提示“测量明细暂不可用”。对应明细经任务、末次停稳、证据摘要匹配后显示 25 次采样。全部回放只读。
- [旧版 B 重开](legacy-history.json)覆盖 `985fbd9d` 与 `0fbdd774`，六次重看保留原结论。旧版[左袖](../final-b6ec7f5/README.md)和[整件](../whole-1218/README.md)沿用原提交、原样本和原哈希。旧 B 无本版的材料跟随证明，不能反推当时发生了误抓。历史评分缺项风险、明细丢失和误报采集分别用受控对照复现，不回填旧结果。

## 接线、复现与风险

[部署图](../deployment.svg)和[报告第 5、7 项](../report.md)配合下图使用。受信装配核对版本、能力哈希、配置和检测器，生成任务策略。更换检测实现需要更新装配白名单，单场限制、派发过期、求助、停稳与授权仍由核心执行。家庭端按任务范围展示，旧检测名只在历史兼容处解释。已用等价检测策略和未注册配置验证。

```mermaid
flowchart LR
  UI[叠好] --> GW[Gateway]
  GW --> Core[Engine 与 Runtime]
  Policy[装配白名单与任务策略] --> Core
  Core --> IPC[隔离适配器]
  IPC --> Isaac[Isaac 左袖或整件执行端]
  Isaac -->|观察与停稳采样| IPC
  IPC --> Core
  Isaac -->|任务帧| Media[相机及回放]
  Media --> GW
  Isaac -->|冻结基准与末态样本| Eval[程序内评分]
  Eval -->|绑定末次停稳与证据| Core
  Core --> Ledger[SQLite 台账]
  Ledger -->|只读历史| GW
```

**环境。** Windows 11、RTX 4060 Laptop、驱动 617.71、Isaac Sim 4.5、DexGarmentLab、Edge 159.0.4402.55。物理步 1/60 秒，固定 9,844 点网格，未另设随机种子。外部 Python 3.14 + NumPy 2.4.4，网页测试 Python 3.12 + Playwright，Node Playwright 1.62.1。四批 Isaac 进程累计 571.879 秒，三次额外重启和整件复跑 242.118 秒，排除的四次尝试 352.829 秒。含启动、浏览器操作和等待，未单独测 GPU 忙时。使用现有工作站，无计费 API 或云租用增量，电费未计量。

**复跑。** 按[任务书第 02–04 节](../../../zhang-final-integration.md)设置路径、检查旧视频和新输出目录，将 `$rev` 固定为本页运行提交。使用 `check_delivery.ps1` 通过 11 项检查后，从 `auto/source` 运行人工轮。录屏前设置 `$env:A3_CAPTURE_TRIAL='1'`，每场都下载后再返回。整件批次在同一检出另开空目录串行执行。以下在 PowerShell 7 运行，变量沿用任务书，`$foldRoot` 选新目录。

```powershell
Set-Location "$auto/source"
if ((git rev-parse HEAD) -ne $rev -or (git status --porcelain)) { throw 'Check revision' }
$foldRoot = Join-Path $run 'whole'
foreach ($name in 'fold-check','fold-stress') {
    $dest = Join-Path $foldRoot $name
    ./tools/simulation/a3/run.ps1 -Root $root -Out $dest -Batch $name
    python -B -m tools.simulation.a3.verify_fold $dest --revision $rev --out "$dest/index.json"
    if ($LASTEXITCODE) { throw 'Check raw run' }
}
python -B -m unittest tests.test_a3_fold_geometry tests.a3_adapter.test_fold -q
& $webPython -B -m tests.a3_ui.fold_history --cases "$foldRoot/fold-check/A" "$foldRoot/fold-check/C" "$foldRoot/fold-check/B" "$foldRoot/fold-stress/pause"
```

[31 项专项回归](../../../../../tests/a3_adapter/test_fold.py)含[几何与错布反例](../../../../../tests/test_a3_fold_geometry.py)。全仓 485 项通过，含专项用例。在单独窗口按以下方式加载原有模型依赖。

```powershell
$env:PYTHONPATH = Join-Path $root 'python-deps'
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:MKL_CBWR = 'COMPATIBLE'
$env:MKL_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
& "$root/isaacsim-4.5.0/python.bat" -B -m unittest discover -s tests -p 'test_*.py' -q
```

**失败留档。** [四次未完成尝试](exceptions.json)保留在独立目录，均未并入成功轮次。整件 `e7c11538` 在右袖段事件 206 后失联，207 请求停止，原记录没有停稳证明。失联根因尚未单独定位，未放宽时限，重启后用两个新场景重跑。人工轮首次在求助前终止，后两次分别在 A、C 漏下载。补充本机操作提示后，从新目录完整运行。没有拼接旧场次。

**课堂备份。** 本机受控目录 `A3_1219交接` 的[三份压缩包及视频哈希](media-packages.json)对应 `叠好-课堂离线演示-f7de19c.zip`、`整件实测-f7de19c.zip`、`整件复测-含B不合格-f7de19c.zip`。完整解压打开 HTML。左袖 B、C、A 网页内容区连续原速录制 36.52、36.56、42.88 秒，另附同任务相机片 5.6、2.1、5.4 秒。相机以 10 fps 播放，省略等待、延长首尾。解压后[六段左袖片](offline-left.json)在 Edge 无头离线上下文全屏播放、定位中点和切换，3,030 帧，丢帧 0，切换 56–103 ms。两组整件各 783 帧、丢帧 0。[旧备份](legacy-offline.json)另测 432 帧。

建议 125 秒中，先用 12 秒提出家庭少看管的需求，38 秒展示 B，25 秒解释原片与停稳，38 秒展示 C，12 秒切到软件 D。卡住超过 10 秒切本机备份，先说明正在播放本轮工作站实录。切换投影后仍须处理停止与确认。未证实停稳时保持锁定。浏览器离线模式不等于整机断网或教室实投。组内传片、实排和 12/21 现场预热、投影、离线播放、计时与见证另行确认。
