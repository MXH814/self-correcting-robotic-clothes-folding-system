# 工位界面复核记录

张茗博 · 2026-12-27 · 按 [PR #54 的复核意见](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/54) 补测。基线 `0945c36`，复测提交 `e95d8754237d792d08da7c20800e9433a4cfd2c8`。环境为 Windows、Edge 159.0.4402.78、Python 3.14.4、Playwright 1.66.1。

## 修正后的画面

| [首帧未到](preview-wait.png) | [总览显示需复核](home-fail.png) | [总览显示未评估](home-not_assessed.png) |
| --- | --- | --- |
| ![等候相机，确认框及启动键禁用](preview-wait.png) | ![袖口偏差未通过，提示人工复核](home-fail.png) | ![测量不完整，提示核查记录](home-not_assessed.png) |

这三张图来自 1366 × 768 的 Edge 隔离测试。首帧用 HTTP 204 复现，后两张使用临时 SQLite 样本及页面自带的工位示意图。另在有相机测试帧的总览上检查底栏。截图仅用于检查交互。

## 复现与判定

| 项目 | 旧版现象 | 本轮复测 |
| --- | --- | --- |
| H02、H05 | 服务允许启动但未收到准备帧时，确认框仍可用。 | 整件仿真等待本场 `X-Task=preview` 的有效帧完成解码和绘制。首帧未到、错误任务、缺帧号、解码失败或相机不可用时无法确认，强制启用控件也没有启动请求。换帧需重新确认。成功显示后收到 204 保留原帧和确认。撤回服务许可后不能启动。恢复许可后人工确认，双击仅发出一条请求。 |
| H03、H06 | 在总览等到采样结束，未通过提示随操作栏消失。 | 同一件从运行、采样进入合格、未通过或未评估时，总览保留结论和下一步。仅已停稳且合格可提示交接。终止、失败和未确认停稳另测，切换页面无控制请求。 |
| H01、H04、H07 | 保留现有操作和回放约定。 | 在 1280 × 720、1366 × 768、1920 × 1080、390 × 844 核对关键控件。D 的接管和调整、权限缺失、断流保留暂停与终止、重新打开记录及缺录像提示通过。 |
| H08 | 首次试用尚未交接。 | 待胡知鱼请未看过本版的同学独立判断，用[原观察表](../../hu/station-1226/README.md#h08-观察记录)记录身份类别、首次回答、误读和复查结果。 |

两条新增回归在旧版分别停在确认框和总览结果可见性断言。另在原版与修改版都复现了软件 B 的重抓阶段偶尔短于页面轮询周期。浏览器测试现在仅暂缓软件适配器的完成反馈，核对已执行的重抓命令、次数和可见文案后放行。服务、仿真时序和质检阈值保持原样。

## 从仓库根目录复跑

```powershell
$run = "runs/frontend-" + (Get-Date -Format yyyyMMdd-HHmmss-fff)
python -B -m unittest discover -s tests/a3_ui
python -B -m tests.a3_ui.browser --channel msedge --trials 0
python -B -m tests.a3_ui.station --out "$run/screen"
python -B -m tests.a3_ui.fold_history
python -B -m tests.a3_ui.combined "$run/B.json"
python -B -m tools.simulation.a3.check_t08_home
```

六组检查均通过。单元测试 21 项，软件 A 至 D、18 组历史样本、组合 B 的 98 条事件及 T08 两批共 11 件历史记录均已复核。T08 的控制请求为零。未做性能计时。正式 [Z01 至 Z08](../../../station/workstation.md) 从包含交接前端的主线另行运行。
