# 复跑指引与交接记录

**胡知鱼先交页面，张茗博再交工作站实测。** 所有命令从仓库根目录执行。每批使用新目录，失败日志保留。马祥珲按最终提交号核对，不要求两人另写报告。

## 前端回归

本机使用 Python 3.12、Playwright 1.66.0 与 Edge。缺少依赖时在项目虚拟环境安装 playwright、imageio-ffmpeg 和 numpy。浏览器回归跳过性能计时。fold_history 用本地样本检查整件记录，无需工作站。

```powershell
python -B -m unittest discover -s tests/a3_ui
python -B -m tests.a3_ui.browser --channel msedge --trials 0
python -B -m tests.a3_ui.fold_history
python -B -m tests.a3_ui.combined "runs/hu-$(Get-Date -Format yyyyMMdd-HHmmss-fff)/B.json"
```

优先保留控件标识。改动时一并核对 [browser.py](../../../tests/a3_ui/browser.py)、[combined.py](../../../tests/a3_ui/combined.py)、[fold_history.py](../../../tests/a3_ui/fold_history.py)、[check_t08_home.py](../../../tools/simulation/a3/check_t08_home.py) 和 [live_browser.cjs](../../../tests/a3_adapter/live_browser.cjs)。重点查 #enter、#prepared、#START、#cameraFrame、#summary、#inspect、#taskVideo、#saveVideo 及“25 次采样”“整件质量未评估”等断言。修改文案时保留对应行为检查和原始证据。

## 整件工作站

[本轮验收及完整复跑命令](../evidence/zhang/station-main/README.md)使用 `970d595`。下面的基础命令未指定 `-Station`，默认沿用原场景。复跑本轮须在各批次加上 `-Station static`，启动前设 `$env:A3_CAPTURE_TRIAL = '1'`。网页断流另外用 `-Batch fold-smoke -CameraGap -Station static`，不与人工操作混跑。五批完成后使用 `python -B -m tools.simulation.a3.station_receipt` 从原始文件核验。

先按[工作站环境说明](../evidence/zhang/run.md)准备 Isaac Sim 4.5、DexGarmentLab、外部 Python、NumPy、Node Playwright、Edge 与 FFmpeg。用 PowerShell 7 在干净版本运行，确认 ROBOTICS_ROOT 指向工作站资源目录。

```powershell
$rev = git rev-parse HEAD
$run = Join-Path $env:ROBOTICS_ROOT ("runs/station-" + (Get-Date -Format yyyyMMdd-HHmmss-fff))
./tools/simulation/a3/run.ps1 -Root $env:ROBOTICS_ROOT -Out $run -Batch fold-joint
python -B -m tools.simulation.a3.verify_fold $run --revision $rev --out "$run/index.json"
```

人工场按 A、C、B 依次操作。web-joint 只验证局部动作。每场核对本次回放后返回当前作业。另跑两轮 fold-check 和一轮 fold-stress，每轮换新目录并校验。用 [compare_fold](../../../tools/simulation/a3/compare_fold.py) 对照两轮。按[既有复跑示例](../evidence/zhang/final-ef254a0/README.md)替换运行提交号与输出路径。**生成索引后仍要查看 A、B 质量和 C 零运动。**

## 在 PR 中按项回填

| 记录 | 必填内容 |
| --- | --- |
| 公共 | 负责人、运行提交号、日期与环境、H 或 Z 编号、通过／失败／待验证／受阻、证据位置。 |
| 前端补充 | 页面与视口、控件和文案变化、测试命令、未覆盖项。描述受阻条件和后续负责人。 |
| 工作站补充 | 场景和进料方式、任务号、试次号、时间戳与时钟、停稳依据、动作与质量结果、录像和测量引用。 |

原片、会话链接、操作者身份和原始数据库留在本地。公开记录只提交脱敏材料。新版改动影响某项结果时，重新核验该项并标明对应版本。
