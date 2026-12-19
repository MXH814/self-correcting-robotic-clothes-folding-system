# 张茗博｜新版家庭端与 Isaac 最终联调任务书

第三组 · Assignment 3 · 2026 年 12 月 18 日 · 工作站负责人 张茗博

**请用工作站上的 Isaac Sim，从“叠好”首页真正发起任务，现场看到左袖动作、异常处理和停稳，再从同一页面回看刚才那一次。** 请把联调中遇到的接线、画面、操作、记录和复现问题一并修到可交付，最后交一套别人能核验、课堂能重开的版本。

已有 [#48 实时相机及回放](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/48) 和 [#49 新版家庭端](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/49)。胡知鱼在没有 Isaac 的电脑上保留了软件示例，这个设计继续保留。你负责新版在工作站上的全部联调、修复、复跑、演示机和备份。无需等待另外两人上线。马祥珲收到材料后离线复核、确定展示范围，胡知鱼据此更新讲解和组织排练。

**时间安排（上海时间）**　建议 12/18 晚先打通自动八场，12/19 10:30 前交人工三场和可复核材料，留出复跑时间。组内已定 12/19 13:30 前完成主、备两轮计时，每轮 12 分钟含问答。12/20 13:30 前计划上传，12/21 13:30 开课，我们在第 2 组之后汇报。若启动受阻，先报卡点和已有证据，同步准备备份，继续修复。

**12/19 复测结果**　[运行版 ef254a0 与核验入口](evidence/zhang/final-ef254a0/README.md) · [人工三场](evidence/zhang/final-ef254a0/web-joint/cases.csv) · [录像校验清单](evidence/zhang/final-ef254a0/media-packages.json)。本任务书保留原有步骤，复查本轮记录请使用交接中的完整运行 SHA。

## 01　先看交付时要演示什么

**最有说服力的是 B。** 家庭用户发现左袖滑落，不用去看程序日志。屏幕告诉他系统正在处理，机械臂在本次仿真中重新抓取，复检后才继续。结束时他能看出左袖是否夹稳、整件衣服有没有评估，也能回到刚才那段动作。再用 C 说明，无法判断时系统为什么选择停下。

| 老师关心的问题 | 现场给出的证据 | 交回的材料 |
|---|---|---|
| 谁在用，为什么值得做 | 从家庭首页开始，能看懂摆放、开始、等待、求助与结束。投影时不打开调试台解释按钮 | 一段从操作到结果的连续演示，写下哪里曾令人误解、怎样复测 |
| 换执行端会不会重写系统 | 同一家庭页经 Gateway、Engine，到隔离执行适配器。网页只提交用户意图。用软件 D 和 Isaac B 展示能力差异 | 画出实际调用路径，标出本轮改过的文件、未改的公共接口和一项拒绝越权的证据 |
| 仿真和家庭应用还差什么 | B 依赖仿真几何复检，C 缺输入仍有画面却不派发，只有回执时保持锁定 | 给出可观测量、缺失量、系统选择、迁移到实机还需什么。不要把几何真值写成单靠画面识别 |

**验收范围。** 当前在线入口为固定桌面、单类上衣、左袖诊断，`source=simulation`、`isaac-sleeve/1`、`left-aperture/1`。A、C、B 必须在新版上重新实跑。D 的人工调整和交还在独立软件任务验证。整件实验、自动纠错对照和本轮在线任务分开记。已有整件两批先导各 12 次，质量通过 0/12、9/12，不能换算成本轮自主叠好率。没有新的整件动作、释放、轮廓与停稳证明，就保留“未评估”。不为演示解除设备限制。

| 可直接复用 | 这次还需要做 |
|---|---|
| [12/17 人工三场](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/tree/main/docs/assignment-3/evidence/zhang/joint-66151f2) 在 `66151f2` 跑通，104 条事件、13 个停稳窗口。旧版缺连续运动录像 | 新版本另建目录，重新生成任务、实时画面、录像和证据。事件条数按实记录 |
| [`f77e221`](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/48) 已在工作站检验实时相机、录像和八种情形 | 在 #49 家庭端完整复跑，尤其检查主页入口、暂停重绑和历史切换 |
| [新版软件回归](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/blob/main/docs/assignment-3/evidence/ma/home-71468ca.md) 已覆盖 A–D、页面、权限和旧数据回放 | 新一轮八场自动、三场真人操作、同场录像核验、独立重启和断网试播，均待工作站实测 |

**交付顺序。** 先让自动检查通过，再做人工三场，接着单独验证课堂入口和备份，最后提交版本与脱敏证据。每个阶段发现的问题由你追到第一处分歧，修复后复验。安全、来源和记录正确性优先于画面流畅度。

## 02　准备一份能反复运行的版本

在原 Windows 工作站接通电源，沿用已验证的 Isaac Sim 4.5.0、DexGarmentLab 和资产。确保只有一个仿真实例，预留录像空间，确认 GPU、驱动、桌面缩放和投影分辨率。先在不投屏的桌面运行命令。下面各段使用**同一个 PowerShell 7 会话**。准备最新 `main` 的干净副本，在仓库根目录操作。工作区有改动就另取干净副本，保留原文件。

合并点为 [`71468ca`](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/71468ca928377ab7ad44be8b0594efb6e8f901bf)。旧版交付脚本曾在主页等待隐藏的“开始折叠”。[`3022da9`](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/3022da9c15e4da04f94c58290b5118accf19d71a) 已补上“进入叠衣”，并检查尚未创建任务。**从包含这项修正的版本开始**，不要只切回合并点。以本次命令打印的完整 SHA 为准。

```powershell
$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSVersion.Major -lt 7) { throw 'Use PowerShell 7' }
if (git status --porcelain) { throw 'Choose a clean checkout' }
git fetch origin main
if ($LASTEXITCODE) { throw 'Fetch failed' }
git switch main
if ($LASTEXITCODE) { throw 'Switch failed' }
git merge --ff-only origin/main
if ($LASTEXITCODE -or (git rev-parse HEAD) -ne (git rev-parse origin/main)) { throw 'Use a fresh clone of main' }
git merge-base --is-ancestor 3022da9c15e4da04f94c58290b5118accf19d71a HEAD
if ($LASTEXITCODE) { throw 'Missing the updated Edge acceptance script' }
```

如需修复，在源仓库另开开发分支，提交后从**下一段**重新开始。同一轮自动和人工必须指向同一个提交。后续只增加说明、表格和脱敏包时，分别列明运行 SHA 和材料 SHA。不要用提交材料的版本号倒填先前的运行。

```powershell
if (git status --porcelain) { throw 'Commit fixes before running' }
$rev = git rev-parse --verify HEAD
if ($LASTEXITCODE -or $rev -notmatch '^[0-9a-f]{40}$') { throw 'Invalid revision' }
$root = (Resolve-Path -LiteralPath $env:ROBOTICS_ROOT).Path
foreach ($rel in 'isaacsim-4.5.0/python.bat','DexGarmentLab','python-deps') {
    if (!(Test-Path -LiteralPath (Join-Path $root $rel))) { throw "Missing $rel" }
}
$webPython = (Get-Command (Read-Host 'Python with Playwright (python.exe full path)') -CommandType Application | Select-Object -First 1).Source
$videos = (Resolve-Path -LiteralPath (Read-Host 'Folder with A3-ABC.mp4 and A3-P4-IPC.mp4')).Path
$base = (Resolve-Path -LiteralPath (Read-Host 'Existing short output folder outside repo')).Path
$run = Join-Path $base ("a3-" + $rev.Substring(0,7) + "-" + (Get-Date -Format yyyyMMdd-HHmmss))
$auto = Join-Path $run 'auto'
$joint = Join-Path $run 'joint'
$share = Join-Path $run 'handoff'
New-Item -ItemType Directory -Path $run | Out-Null
$rev
$run
nvidia-smi --query-gpu=name,driver_version,memory.free --format=csv
if ($LASTEXITCODE) { throw 'GPU unavailable' }
python -S -c "import sys, sqlite3; print(sys.executable)"
if ($LASTEXITCODE) { throw 'Check python.exe on PATH' }
& $webPython -c "import playwright.sync_api"
if ($LASTEXITCODE) { throw 'Check Python Playwright' }
node -p "require.resolve('playwright')"
if ($LASTEXITCODE) { throw 'Check NODE_PATH for the clean clone' }
```

- 输入路径时不带引号。第一个路径指向装有 Python Playwright 的解释器，另需 Edge。Node 的 Playwright 要能从新克隆目录加载，必要时在本会话把 `NODE_PATH` 指向原有 node_modules。Isaac Python 还需 Pillow 及 imageio-ffmpeg 或支持 libx264 的 FFmpeg。
- 旧备份见[已交付的两个视频](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/releases/tag/zhang-a3-workstation-20261216)。`offline.cjs` 校验原字节，目录内文件名为 `A3-ABC.mp4`、`A3-P4-IPC.mp4`。若下载文件带 `03-` 前缀，另复制一份用这两个名称，保留原件。新录素材另存。
- 建议短路径，例如 `D:\A3Runs`。只创建上面的父目录，`auto`、`joint` 由各自脚本新建。检查脚本会在 `auto/source` 克隆指定版本。若要在记录器里保留人工下载的校验值，启动前先看第 05 节。每次重跑都换一套输出目录。

## 03　先跑自动八场，逐项看失败是否符合预期

使用 [check_delivery.ps1](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/blob/main/tools/simulation/a3/check_delivery.ps1)。它在新副本里跑三组测试、历史包复核、软件 HTTP 和 Edge、旧视频离线播放、Isaac 八场及版本校验。`-SoftwarePlayback` 只让旧视频用软件解码，后面仍会实际启动 Isaac。

```powershell
./tools/simulation/a3/check_delivery.ps1 -Revision $rev -Out $auto -Root $root -Videos $videos -WebPython $webPython -SoftwarePlayback
$checks = Get-Content -Raw -LiteralPath "$auto/checks.json" | ConvertFrom-Json
if ($checks.status -ne 'automated checks passed' -or $checks.revision -ne $rev -or $checks.passed.Count -ne 11) {
    throw 'Inspect the first failed check'
}
python -S -m tools.simulation.a3.verify_live "$auto/web-check" --revision $rev --compare "$auto/index.json"
if ($LASTEXITCODE) { throw 'Check the automatic run' }
```

| 场景 | 必须看到的行为 | 实派 / 完成 | 操作结束后 |
|---|---|---|---|
| A 正常 | 左袖抬升、释放，两次普通动作。只完成左袖 | 2 / 2 | 已终止，已停稳 |
| C 缺输入 | 仍能看到静态观测，模型或标定不足，求助后终止 | 0 / 0 | 已终止，已停稳 |
| B 提前松手 | 一个恢复动作，经新观测复检夹稳，再普通释放。一次恢复，不重复抓 | 2 / 2 | 已终止，已停稳 |
| timeout 只有回执 | 收到 HALT_ACK，缺停稳采样，超时锁定，接管和继续均不可用 | 0 / 0 | 失败，停稳未确认 |
| interrupt 恢复中终止 | 恢复被打断，记录被中断的命令，结果显示“未证实已夹稳” | 1 / 0 | 已终止，已停稳 |
| disconnect 设备掉线 | 原动作中断，显式重连并重新核验停稳，旧任务不自动继续 | 1 / 0 | 失败，已停稳 |
| pause 网页暂停重绑 | 暂停后刷新、页面离线约 5.6 秒、重新绑定，再明确继续。恢复前无派发，画面随后更新 | 2 / 2 | 已终止，已停稳 |
| deadline 判断超时 | 连续三次独立超时，逐次确认工作进程在 2 秒内退出，求助后终止 | 0 / 0 | 已终止，已停稳 |

**怎么看结果。** 对照 `auto/index.json` 的 8 行及 `auto/web-check/<场景>/browser.json`。timeout 和 disconnect 都应以失败结束，停稳结论不同。`launch.json` 在异常退出时也可能存在。必须有 `complete.json`，并通过版本与原始记录校验。自动记录通过后，仍需你亲自操作新版。

## 04　亲自做一轮 A → C → B

等自动进程完全退出。保持源仓库干净、版本不变。先只执行这一段，Edge 会按顺序打开三场。每场从浏览器启动计约 5 分钟，请提前准备好核对表。

```powershell
if ((git rev-parse HEAD) -ne $rev -or (git status --porcelain)) { throw 'Source changed' }
./tools/simulation/a3/run.ps1 -Root $root -Out $joint -Batch web-joint
```

1. **准备。** 核对“叠好”首页和“实时仿真 · 仅左袖”。点击“进入叠衣”，看摆放说明、准备画面及可用按钮。到这一步不应有任务号或动作。确认台面和衣物后勾选准备项，点一次“开始折叠”。
2. **观察。** 确认预览切换为新任务，动作在画面右侧。逐场对照下表。记录当前任务号、动作和状态变化。故障时先保证停止，异常场次如实保留。正常验收中勿额外暂停、接管、回退、重发启动或手动关窗。
3. **结束。** 等到 `WAITING_ASSISTANCE` **且** `CONFIRMED`。任务求助和已停稳两项都确认后，只点一次“终止任务”。等到 `TERMINATED / CONFIRMED`。展开“折叠详情”与“设备与任务详情”，核对结果和任务号。
4. **回看。** 点击“回看本次叠衣”。核对同一任务的开头、中段、末帧和关键事件。播放、拖到中段、全屏再退出、下载 MP4。展开回放的折叠详情。确认没有新控制请求，再点“当前任务”让记录器结束本场，等待下一场。每场只允许 `START → TERMINATE` 两个控制意图。

| 顺序 | 等到什么再终止 | 在本次画面和回放中确认 |
|---|---|---|
| ① A | `SLEEVE_ONLY`，恢复 0 次 | 看到左袖抬起和释放，任务结局与“整件未评估”同时成立 |
| ② C | `GRASP_SENSOR_UNAVAILABLE`，恢复 0 次 | 提示缺少抓持检测输入，零派发。录像标明静止画面，不能拿上一场动作填充 |
| ③ B | `SLEEVE_ONLY`，恢复 1 次 | 依次找出松手、重抓、复检、释放。`RECOVERY_VERIFIED` 恰好一次，`HELD` 只说明衣袖已夹稳 |

运行版 `d8a162f` 开始单列 C 的传感器缺失原因。旧版的 `MODEL_OR_CALIBRATION_UNAVAILABLE` 无法区分具体原因，保留原始记录。整件重抓后越出原袖口或缺少材料点也会求助，分别记录 `ORIGINAL_CUFF_UNCONFIRMED` 和 `MATERIAL_TRACKING_UNAVAILABLE`，不能据此声称之前未执行动作。

三场结束后再运行下段。确认任务、试次、设备会话和请求没有跨场复用，实派与完成分别为 2/2、0/0、2/2。自动八场和人工三场各自独立，不能凑成一轮。中断时保留失败目录，重新建目录完整跑三场。如果改了代码，则从新 SHA 重跑自动与人工。

```powershell
python -S -m tools.simulation.a3.verify_live $joint --revision $rev --out "$run/joint-index.json"
if ($LASTEXITCODE) { throw 'Joint evidence incomplete' }
python -S -m tools.simulation.a3.verify_live $joint --revision $rev --compare "$run/joint-index.json"
if ($LASTEXITCODE) { throw 'Joint evidence mismatch' }
```

## 05　核实镜头、停稳和结果，补齐机器看不到的细节

**先看真实使用。** 在实际演示分辨率和 1366 × 768、100% 缩放下走一遍。预览、动作、求助、已终止四个状态都要看。远处能辨认袖口和夹爪，衣物不被裁掉，画面比例正确，提醒不遮住暂停和终止，首屏能找到下一步。再检查 390 × 844 及横屏，长任务号能换行，操作可达，详情可收起。修正工作站上出现的遮挡、闪烁、画面挤压和误导文案，保留现有首页、色板和布局风格。

### 画面和录像必须属于同一个任务

| 核对点 | 验收方法 |
|---|---|
| 准备与实时 | `GET /api/v1/camera/latest` 的 JPEG 为 640 × 480。`X-Task` 从 `preview` 切至当前任务号。运动时核对 `X-Frame` 推进、衣袖真实移动、页面状态同步。A、B、pause 在自动记录中分别至少 3 个不同的可见实时帧。这是检测断流的底线，还要亲眼能看清关键动作 |
| 暂停、卡顿和中断 | 暂停和等待时可停留在最后一帧。正常活动时超过约 1 秒无新帧应提示“画面暂未更新”，请求失败提示连接中断。只断相机不应伪造停稳、切换示例或重发任务。恢复后仍绑定原任务。额外断流实验单开会话 |
| 本次录像 | `GET /api/v1/tasks/<任务号>/video` 的 `X-Task` 等于当前任务号。下载 `Isaac-<任务号>.mp4`，与同场 `media/<任务号>/replay.mp4` 比 SHA-256。A、B 要有运动，C 明确是静态观测。10 fps 按采集顺序编码，省略等待并延长首尾，计时用原事件时间 |
| 历史和隔离 | 在额外会话里查本家庭已结束的任务、筛选、返回和无效任务号。换记录或查错后旧画面、播放地址和下载地址须清空。工作站每场独立数据库，不要求跨进程自动汇总。多记录、翻页和跨家庭拒绝用软件回归补证，不能串任务 |

**下载核对要在关窗前安排好。** 现有 `live_browser.cjs` 只在自动 A 场对下载文件逐字节比较，人工三场只观察操作和回放身份。先用一次测试会话确认能否保留下载。若受控 Edge 在关窗时清除临时下载，给人工记录器加只读的 `download` 监听，等待下载完成，按建议文件名与本次任务号核对，并比较下载内容和本地录像的 SHA-256。只保留摘要，不自动点击按钮。记录器有改动就先提交，再按新版本复跑两批。

**主动查一次流畅度。** 用本机屏幕录制或观察记录写明从点开始到首个本次画面、运动中最长可见卡顿、点击回看到可播放的等待。注明测量方式、录屏开关与分辨率。区分相机采样、浏览器刷新、MP4 帧率和实际动作耗时。若快速抬升或松手完全看不清，先查取帧、磁盘、解码和主线程阻塞，再修渲染。不能用插帧、循环播放、延迟停止或放宽超时来换流畅度。

### 每场对一次完整记录

1. **身份。** 用完整 `request_id → task_id → trial_id` 关联浏览器、Gateway、Engine、适配器与 Isaac。补记设备会话、代次、观测、判决、授权、命令号及反馈序号。查接受、派发、完成、撤销的先后关系。重绑不新开任务，旧授权和重复请求不增加派发。
2. **时间。** UTC 或上海时间用于标记运行。比较耗时用校准后的单调墙钟，仿真秒另列。同步误差上界 2 ms，动作之前核对观测时效与授权期限，过期即停止。新证据以 [接口 v1](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/blob/main/docs/assignment-3/interfaces.md) 和 [verify_live.py](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/blob/main/tools/simulation/a3/verify_live.py) 为准。
3. **T07 停稳。** 逐次匹配 `stop_request_id`、HALT 命令、末次实派、设备会话、代次和时钟。回执只表示已收到。确认队列空、无在途动作、屏障就位，68 路齐全。每个有效窗口有 6–512 个新样本，跨度至少 100 ms、相邻不超过 20 ms。旋转速度绝对值 ≤0.01 rad/s，直线及夹爪开度速度绝对值 ≤0.005 m/s。接受至确认 ≤1 秒。缺证据时保持锁定，记录原因。
4. **T08 结果。** 对照终态视图与只读回放的六项。人工 A、C、B 均为已终止、整件未评估、请求过帮助、无人接管、未自主叠好。重新抓取只在 B 显示“已重新夹稳”。保存本轮核对表。`check_t08_home` 只复核 `66151f2` 的两批历史记录，不能替代这一步。

## 06　再开一场自由操作，验证课堂和备用路径

**先独立重启一次。** 在完成并退出正式两批后，按下面命令开普通实时会话，验证从冷启动到可操作的时间、实际投影和主页返回。此处 `web` 自动准备普通左袖场景，只有这一场。需要展示 B 时，请使用已验证的 `web-joint` 顺序或清楚标明本次录制的 B。不要在课堂上寻找并不存在的故障切换按钮。

```powershell
$demo = Join-Path $run 'demo'
$demo
./tools/simulation/a3/run.ps1 -Root $root -Out $demo -Batch web
```

在第二个 PowerShell 7 窗口，输入上一步打印的 `demo` 绝对路径。等待 `manual/open-local.txt` 出现后，在非投屏桌面进入本机页面。会话约 5 分钟。不要展示、发送或截录登录链接。

```powershell
$demo = Read-Host 'Absolute demo folder'
$link = Join-Path $demo 'manual/open-local.txt'
$url = (Get-Content -Raw -LiteralPath $link -ErrorAction Stop).Trim()
if ($url -notmatch '^http://127\.0\.0\.1:[0-9]+/#') { throw 'Unexpected local link' }
Start-Process -FilePath $url
```

试一次不勾选准备就开始，确认被拒且没有创建任务。再勾选启动，回到“叠好”主页，确认仍有当前任务提示、暂停和终止入口，进入后任务号不变。检查提示、完成后查历史、错误任务号和回放。需要独立注入断流或中断时每次另开新目录。若在动作中暂停造成路径失效，按系统提示终止、确认停稳、重新准备，禁止强行续跑。确认任务终止且停稳、检查结束后，在第二个窗口执行下段，再等待第一个窗口正常退出。

```powershell
New-Item -ItemType File -Path (Join-Path $demo 'manual/close') -ErrorAction Stop | Out-Null
```

**软件 D 与负例。** 在第一个窗口单独运行下面的入口，使用它打印的本机家庭链接。启动后立即暂停、请求帮助，等确认停稳，显式接管、调整、交还。第一次归还检查失败后调整权应立即收回，再次接管、调整、交还，验证通过后继续。终态保留求助和人工参与，回放无动作。同步检查软件 C 只有回执时不允许接管。错过暂停则另开任务。D 首次归还拒绝已经触发后，重演时要重启服务并换新数据库。结束后在终端用 Ctrl+C 停服。需要手动复测 C 时换成 `--case C` 和新数据库。

```powershell
python -m a3.run --serve --with-adapter --case D --db "$run/software-D.sqlite3"
```

**备份要在断网后真正播放。** 除了已核验的两段旧片，再从本轮保留一段连续的网页操作录屏和本任务回放，优先覆盖 B，带上 C 的静止观测和求助。裁出只含演示内容的副本，隐藏账号、地址栏、终端、令牌与私人路径。注明运行 SHA、场景、来源、是否剪辑或变速。保留原片，课堂副本通过小组受控渠道交付。用将要上台的设备断网、全屏、从头播到尾，检查清晰度、首末帧、拖动和切换耗时。按[组内计时安排](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/blob/main/docs/assignment-3/presentation.md)，B 的讲解与演示共约 2 分 05 秒。上台前预热，现场切换卡住超过 10 秒就切本地备份，明确说明“接下来播放的是本轮工作站实录”。切换到录像只改变投影内容，仍须处理任务停止与状态确认。保留一个能现场操作的软件行为。12/21 在教室另记投影、播放、时间和见证人。

## 07　出错时从哪里查

| 现象 | 先查什么 | 修复后怎样证明 |
|---|---|---|
| Edge 在主页等待，或点进入就开始 | 对比 `docs/assignment-3/evidence/ma/check_web.py`、`tests/a3_adapter/live_browser.cjs` 和 `prototypes/a3/app.js`。查 `#enter`、准备勾选及网络请求 | 进入只打开准备页。未准备被拒，合法启动只创建一次。不要靠强制点击隐藏按钮过测试 |
| 打开的是软件示例或没有准备画面 | 核对启动批次、`live_scene.py`、`live_web.py` 的 `source` 与 `TaskMedia` 装配，再看 `a3/gateway/server.py` 的 camera 标记、任务号与响应 | 准备画面、新任务和最后画面能区分。切断相机只报连接问题，绝不播放示例充当当前任务 |
| 帧号推进但画面错位或卡住 | 比较 `live_scene.py` 每四个运动步及末步的采集、`live_media.py` 落盘、相机接口和 `app.js` 的任务切换。检查是否被旧响应覆盖 | 实时与同一任务录像中，袖口运动方向、抓取顺序和释放一致。重绑后也能更新 |
| 能查事件但没录像或下载串场 | 看本场媒体目录和编码器，核对 FFmpeg 的 libx264、权限、`X-Task`、视频地址清理与 `X-Motion` | 播放、定位、全屏、下载字节一致。无效任务不保留旧下载。保留缺编码器时事件仍可读的行为 |
| 掉线、超时或权限异常 | 依次看 `isaac.log`、场景内 `browser.json`、`transport.json`、`device.json`、事件和 `verify_live` 失败项。区分浏览器离线、设备掉线和单独断流 | 旧代无新增实派。仅回执不解锁，设备重连不自动续跑。查清原因后复跑对应负例和正常路径 |
| 某一场失败或录像影响停稳 | 记录第一次偏离预期的时刻和事件，保留失败目录，检查 GPU、窗口遮挡、编码、调度和采样。仅更改一个可检验条件 | 交失败现象、原因、改动、相同条件复测结果。不要调宽停稳阈值、删掉负例或重命名旧结果 |

**必须先修再交。** 任务串号、错放录像、界面遮挡停止、无证据解锁、重连自动执行、结果夸大、运行版本错配或不能从干净目录复现，任何一项都阻止该实时路径封版。优先修当前连接与操作问题，保持现有状态机和授权边界。如需改公共接口，附最小复现、影响和建议方案交马祥珲确认，同时继续不受影响的验证。

**可留到展示后。** 新衣类、扩展整件在线控制、实机迁移、正式大样本对照，以及不影响理解和操作的视觉微调，单列为扩展或风险。若主路径仍有阻塞，清楚写明哪一步不能展示，先交可验证的较小范围和备用实录，不勾选“全部联调通过”。

## 08　导出两份证据，并交给下一阶段

在原仓库根目录、最初的 PowerShell 窗口执行。下面命令按批次复查原始记录、导出脱敏包，再脱离原目录读取压缩包。两批各保留自己的 `index.json` 和 `records.zip`。如果导出曾中断，另设新的 `$share`，保留已产生的文件。

```powershell
New-Item -ItemType Directory -Path $share -ErrorAction Stop | Out-Null
foreach ($batch in 'web-check','web-joint') {
    if ($batch -eq 'web-check') {
        $raw = Join-Path $auto 'web-check'
        $index = Join-Path $auto 'index.json'
        $count = 8
    } else {
        $raw = $joint
        $index = Join-Path $run 'joint-index.json'
        $count = 3
    }
    $data = Get-Content -Raw -LiteralPath $index | ConvertFrom-Json
    if ($data.launch.batch -ne $batch -or $data.launch.commit -ne $rev -or $data.rows.Count -ne $count) { throw "Wrong batch $batch" }
    $dest = Join-Path $share $batch
    New-Item -ItemType Directory -Path $dest | Out-Null
    Copy-Item -LiteralPath $index -Destination "$dest/index.json"
    python -S -m tools.simulation.a3.review_live --revision $rev --index "$dest/index.json" --export $raw --archive "$dest/records.zip"
    if ($LASTEXITCODE) { throw "Export failed $batch" }
    python -S -m tools.simulation.a3.review_live --revision $rev --index "$dest/index.json" --archive "$dest/records.zip"
    if ($LASTEXITCODE) { throw "Archive review failed $batch" }
    Get-FileHash -Algorithm SHA256 -LiteralPath "$dest/index.json","$dest/records.zip" |
        ForEach-Object { $_.Hash.ToLowerInvariant() + '  ' + (Split-Path -Leaf $_.Path) } |
        Set-Content -Encoding ascii -LiteralPath "$dest/SHA256SUMS.txt"
}
```

**交付一个 PR。** 从本次运行的版本建立或沿用 `feat/`、`fix/` 或 `docs/` 开头的工作分支。代码修复与证据整理分开提交。建议落在 `docs/assignment-3/evidence/zhang/final-<短SHA>/`，沿用 [上一轮结构](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/tree/main/docs/assignment-3/evidence/zhang/joint-66151f2)。在 PR 里指出运行 SHA、材料 SHA、复现入口、失败与修复、剩余限制和推荐展示路径。对照首页任务清单附链接。

| 交付项 | 应包含的内容 |
|---|---|
| 运行说明及版本 | 环境、启动顺序、完整运行 SHA、干净检出、从启动到可操作的时间。说明自动与人工各自的设备、时间和结果。记录配置与种子（如有）、人工用时、GPU 用时、费用依据和失败处置。估计与实支分开 |
| 两批可复核文件 | 上述两个子目录，另附检查过隐私的 `checks.json` 和按场景整理的表。列任务、试次、请求、设备会话、实派/完成、回放事件数、终态和停稳。标出 B 的复检、C 的零派发和超时反例 |
| 停稳、画面和 T08 | 每次停止的回执、样本数量、跨度、最大间隔、确认耗时或未确认原因。每场记帧变化、静态或动态、播放和下载比对、六项结果及回放一致性。记录手机与投影检查、软件 D 和重启复现 |
| 演示与报告素材 | 一条主路线、一条备用路线、各段时长及切换方法。给出脱敏片名、哈希和受控交接位置。提供一张实际调用图或已有部署图的改动、一例失败与修复、尚未实现的能力和风险。供第 3、4、5、7 项直接引用 |

**隐私检查。** 原数据库、登录链接、密钥、原始帧、浏览器原始请求、原录屏、录像、截图和个人路径留在工作站。只提交经过检查的脱敏记录和文字摘要。不要整目录上传 `$run`。视频通过受控渠道单独交接，表格只写必要的标识、校验值和结果。

**可以转入汇报与报告准备的条件。** 同一版本自动八场和人工三场均符合预期，真实画面、停稳、回放、软件人工交还、重新启动与离线备份均实测，有可复核记录，且当前展示路径没有未解决的阻塞。张茗博交付后，马祥珲复核版本与证据、锁定范围，胡知鱼据已验证的场景准备讲解与主备两轮计时。排练、上传及最终课程提交各自另行确认。
