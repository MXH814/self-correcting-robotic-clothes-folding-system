# 成衣折叠工作站 · 主线合入后联调

张茗博负责工作站与联调脚本。使用 [#54 合并提交](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/d3749cc04cb1ba8c985e201f47a1ee2c8b14bb91) 所含的成衣工位页面，基线 `82bbb64b8a97e587ddc4fb8ea611aee8d6dbc713`。执行版本 `970d5958f602a9832b2ec18d82167b3d8253761f`。后续材料提交不改变运行代码。实验日期取自工作站 UTC 记录，表中按北京时间归档。

[逐场索引](index.csv) · [分场证据](evidence.json) · [逐点对照](landmarks.csv) · [网格核对](meshes.json) · [校验清单](SHA256SUMS.txt)

**范围**　Isaac Sim 4.5.0，Windows，RTX 4060 Laptop 8 GiB，驱动 617.71，Edge 159.0.4402.78。DexGarmentLab，TCLC_018 单件长袖，双 UR10e，种子 17。静态输送工位从上游已将衣物平铺到位开始。操作员目视核对并勾选，未确认不能启动。导轨、滚筒、带面和停靠线是场景几何，未驱动衣物，不计入自动进料能力。未接实体设备。

## 验收结果

工作站记录日期 2026-12-31。原场景单件先通过。按工作站安排先做自动检查，随后由操作员在独立 Edge 窗口依次进行 A → C → B，浏览器观察器只读。操作者已另行确认。表中三场指人工轮、自动首轮和自动复测。Z01–Z08 在下述静态工位范围内完成自测，待组长复核。Z01 另保留 C 首次提示与实际动作不一致的问题，详见界面反馈。

| 项目 | 实测与判定 | 索引批次 |
|---|---|---|
| Z01 前端接线 | 原场景 A 通过，353 帧，停稳已确认，网页回放与相机原片同任务。静态工位从 640 × 480 准备画面切到任务相机，左袖、右袖、下摆顺序与派发一致 | original、joint |
| Z02 正常整件 | 三场 A 通过，各发出 30 条运动命令。均无重抓和求助，停稳后质检合格 | joint、first、repeat |
| Z03 缺信号 | 三场 C 均未派发运动命令。缺少抓持信号，求助和停稳后终止，末次停稳已确认。单帧静止，未评估 | 同上 |
| Z04 指定滑落 | 三场 B 通过，各发出 31 条运动命令。各重抓一次，三次新观察核对同一左袖后再折叠。人工场复查发生在 9.833、9.933、10.033 仿真秒，最终整件合格 | 同上 |
| Z05 进料边界 | 采用静态工位。自动首轮 A 与原场景初始、终点网格哈希分别相同。未验证同件连续进料 | original、first |
| Z06 中断与重连 | 五种异常处置均符合预期，具体终态见下表。停稳超时场保留未确认 | stress |
| Z07 重复性 | 两轮 A、B 共 16 项地标的最大误差差值最高为初始衣宽的 0.01301%，限值 1%。C 两次均为零运动 | first、repeat |
| Z08 断流与回放 | 拦截 11 次响应，涉及 6 个不同帧。网页冻结在第 8 帧，恢复至同一任务第 15 帧。无示例代播，暂停和终止可用。两轮历史重开均无新指令。全部 16 个独立任务的下载与本次 MP4 对应 | gap 及各批次 |

在证据目录运行 `python -B check.py` 即可离线核对哈希、任务对应、终态和地标差值。该检查依赖导出的结果。重新判定须使用工作站的原始数据及下文复跑命令。

### 单件及异常结果

停稳列为末次停止请求到确认的毫秒数。三项指标依次为轮廓重合度、中心偏差和袖口偏差，后两项均以初始衣宽为分母。完整任务号、试次号、原片哈希及测量引用见索引。

| 批次 | 场景 | 任务号前缀 | 终态 | 停稳 ms | 成品结论 | 三项指标 |
|---|---|---|---|---:|---|---|
| 原场景回退 | A | `7bd82db770` | COMPLETED | 719.9 | 合格 | 91.13% / 3.14% / 3.87% |
| 自动首轮 | A | `3bfb33d55e` | COMPLETED | 731.2 | 合格 | 91.13% / 3.14% / 3.87% |
| 自动首轮 | C | `f031a86fa8` | TERMINATED | 361.4 | 未评估 | 未评估 |
| 自动首轮 | B | `689f819129` | COMPLETED | 699.6 | 合格 | 92.01% / 2.13% / 5.44% |
| 自动复测 | A | `6760f2fd24` | COMPLETED | 779.3 | 合格 | 91.13% / 3.14% / 3.86% |
| 自动复测 | C | `456df5c283` | TERMINATED | 324.4 | 未评估 | 未评估 |
| 自动复测 | B | `3fc6f2ee8f` | COMPLETED | 730.7 | 合格 | 92.01% / 2.13% / 5.44% |
| 五种异常 | interrupt | `f493589776` | TERMINATED | 710.5 | 未评估 | 未评估 |
| 五种异常 | timeout | `a6e23209d5` | FAILED | 未确认 | 未评估 | 未评估 |
| 五种异常 | disconnect | `2b0892340b` | FAILED | 900.4 | 未评估 | 未评估 |
| 五种异常 | pause | `c903644b32` | COMPLETED | 701.1 | 合格 | 91.13% / 2.46% / 4.89% |
| 五种异常 | deadline | `292a53fb99` | TERMINATED | 670.4 | 未评估 | 未评估 |
| 网页断流 | A | `9f28bb8742` | COMPLETED | 749.0 | 合格 | 91.13% / 3.14% / 3.87% |
| 人工联调 | A | `2189344d7a` | COMPLETED | 778.6 | 合格 | 91.13% / 3.14% / 3.86% |
| 人工联调 | C | `747b7b821c` | TERMINATED | 497.9 | 未评估 | 未评估 |
| 人工联调 | B | `36fb131734` | COMPLETED | 702.2 | 合格 | 92.01% / 2.13% / 5.44% |

暂停断线后须重新绑定并明确继续。设备断联时任务失败，重连后重新核对停稳。重抓中断时保留未证实夹稳。停稳超时即使已有应答也不能放行。判定连续超时三次后求助并终止。只有暂停恢复场走完整件流程并取得合格测量。

**界面反馈**　两轮自动 C 在启动后均短暂显示“正在折入左袖”，约 0.25 秒后转入停稳与求助。此时处于左袖阶段，实际运动命令为零。详见 `evidence.json` 的 `phases`、`moves` 和静态帧数。建议前端负责人复查首次动作前的提示。

## 复核方法与边界

- 每行给出任务号、试次号、事件首末 UTC、动作、终态、停稳、录像及测量摘要。设备时钟用仿真秒，浏览器轨迹用导航后毫秒，停止应答和停稳确认按单调时钟计时。视频省略空等，不能据视频时长推算节拍。页面可能跳过采集帧。
- 停稳凭据按请求逐次核验。最后一次没有确认时延表示该次未证实停稳。轮廓与中心取停稳前末 1 仿真秒，轮廓重合度至少 85%，中心偏差至多初始衣宽的 5%。停稳后 2 仿真秒取 25 组八地标测量。成品结论取自整套规则，重抓通过本身不能证明成品合格。
- 公开文件仅列可核对的结构化结果与哈希。按批次和场景查找私下交接目录 `records/<批次>/<场景>/`，相机 MP4 为 `replay.mp4`，有整件测量时附 `quality-input.json`。自动主轮、复测、断流及人工实录另有 `workstation.webm`。原始数据库、完整链路和身份确认留在工作站。文件哈希用于核对内容一致性。
- 首次在原场景运行时，翻折下摆过程中设备通信中断，末帧为 265，状态为 `FAILED / ADAPTER_DISCONNECTED / UNCONFIRMED`。未取得停稳证据，已保留失败批次。更换目录、关闭额外网页录屏后在同一主线重启，仍保留本次相机原片和界面截图。未更改停稳及超时阈值。无法由一次重跑确定初次失联的原因。
- [未完成批次](incomplete.json)另计。前两批设备断联后收到停止应答，但未能在 1 秒内确认停稳。首批 41 次采样中 30 次用时超过 20 ms，第二批将仿真进程调为 AboveNormal，38 次中仍有 33 次超限。两次终态均为失败且停稳未确认。中止等待中的自动测试驱动，保留设备与传输日志。释放资源后使用相同代码、默认进程优先级、原有采样和超时阈值另跑完整批次。重测不能排除资源紧张时再次超时的风险。
- 首次人工 A 已停稳且整件合格，但在作业记录中打开了示例录像。未记录到本任务下载及返回，窗口关闭后该轮不计入验收。第二轮 A 已成功下载本次录像并返回，但另一次下载无法匹配，触发 WRONG_DOWNLOAD。两轮资料独立留存，随后从新目录重跑整轮。
- 进料取舍参考合入前独立载板试验，暂停重连后四种配置的袖口偏差均超限。该试验只用于选型，未并入正式试次。原场景、静态工位分别验证，未将单独进料片段接到成品视频中。

## 从干净检出复跑

使用完整 Git 历史和[工作站依赖](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/blob/970d5958f602a9832b2ec18d82167b3d8253761f/docs/assignment-3/evidence/zhang/run.md)，每次选择新的输出目录。先在 `82bbb64` 根目录验证原场景。

```powershell
$env:A3_CAPTURE_TRIAL = '0'
$trial = Join-Path $env:ROBOTICS_ROOT ("runs/original-" + (Get-Date -Format yyyyMMdd-HHmmss-fff))
./tools/simulation/a3/run.ps1 -Root $env:ROBOTICS_ROOT -Out $trial -Batch fold-smoke
if ($LASTEXITCODE) { throw "Original scene failed" }
python -B -m tools.simulation.a3.verify_fold $trial --revision (git rev-parse HEAD) --out "$trial/index.json"
```

随后在 `970d595` 根目录执行以下 PowerShell 7 命令。人工批次需要操作者在场。相机断流选项仅限单独的自动 A，只拦截浏览器媒体读取，设备录像保持采集。

```powershell
$rev = git rev-parse HEAD
$root = $env:ROBOTICS_ROOT
$out = Join-Path $root ("runs/station-" + (Get-Date -Format yyyyMMdd-HHmmss-fff))
$env:A3_CAPTURE_TRIAL = '1'
function Invoke-StationRun([string]$Name, [string]$Batch, [bool]$Gap = $false) {
    $folder = Join-Path $out $Name
    ./tools/simulation/a3/run.ps1 -Root $root -Out $folder -Batch $Batch -Station static -CameraGap:$Gap
    if ($LASTEXITCODE) { throw "Run failed $Name" }
    python -B -m tools.simulation.a3.verify_fold $folder --revision $rev --out "$folder/index.json"
    if ($LASTEXITCODE) { throw "Verification failed $Name" }
}
Invoke-StationRun first fold-check
Invoke-StationRun repeat fold-check
Invoke-StationRun stress fold-stress
Invoke-StationRun gap fold-smoke $true
Invoke-StationRun joint fold-joint
python -B -m tools.simulation.a3.station_receipt --revision $rev --first "$out/first" --repeat "$out/repeat" --stress "$out/stress" --gap "$out/gap" --joint "$out/joint" --out "$out/receipt"
```

核验器从各批原始资料重新计算，调用 `compare_fold` 生成两轮对照。只复核自动批次时省略 `--joint` 和其参数，人工项显示待核。浏览器观察器不代替操作者确认。独立回归使用 `python -B -m unittest tests.a3_adapter.test_station` 及 `node --test tests/a3_adapter/camera_gap.test.cjs`。

## 软件回归

运行版本 `970d595`。使用 Isaac Python 3.10.15 执行 `python -B -m unittest discover -s tests -p "test_*.py" -q`，497 项通过。独立相机断流 Node 测试通过。外部 Python 3.14.4 的 21 项界面单测、工位测试、A–D 软件演练、18 组历史样本、组合入口 B 的 98 条事件均通过，T08 两批 11 件离线回放控制请求为零。这些软件测试单独计数，不计入 Isaac 正式试次。

[播放器补充核对](player.json)基于三份人工场的原片，逐一核对 MP4 哈希后，用独立 Edge 实例自动播放、跳转开头中段末尾、进入和退出全屏。人工回看及操作确认另记。首场 A 两次下载均匹配同一任务。16 份相机 MP4 和 10 份网页 WebM 均用 FFmpeg 全片解码通过。
