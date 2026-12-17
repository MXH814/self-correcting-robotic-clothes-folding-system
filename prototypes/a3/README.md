# Isaac 实时画面与本次任务回放

适用于带相机功能的新版工作站。原 `66151f2` 的人工联调记录只有稀疏观测图与事件，无法补出运动过程。新运行单独建目录，不回填旧记录。

## 启动

使用已配置的 [Isaac 工作站](../../docs/assignment-3/evidence/zhang/live-1217.md#从新目录复跑)，在干净的仓库根目录用 PowerShell 7 执行。需要本机 Edge、Node 能加载 Playwright，Isaac Python 能导入 Pillow。MP4 使用 `imageio-ffmpeg` 或 PATH 中支持 libx264 的 FFmpeg。

```powershell
$run = Join-Path $PWD ("runs/isaac-camera-" + (Get-Date -Format yyyyMMdd-HHmmss))
$revision = git rev-parse HEAD
./tools/simulation/a3/run.ps1 -Root $env:ROBOTICS_ROOT -Out $run -Batch web-joint
python -S -m tools.simulation.a3.verify_live $run --revision $revision --out "$run/index.json"
```

1. 等待 Edge 依次打开 A 正常、C 缺输入、B 滑脱恢复。每场限时 5 分钟。核对“实时仿真 · 几何诊断”和准备画面，勾选后开始。当前仅执行左袖诊断，抬升和释放在画面右侧。
2. 运动时查看相机。暂停、等待协助及终态会保留最近一次采集。停稳以设备状态为准。C 缺少判定输入，仍有相机图像，零派发时只显示静态观测。缺少质量证据时整件质量仍为“未评估”。
3. 正常流程下，等到求助且已确认停稳，再终止任务。打开“查看本次回放”，点击播放，可拖动、全屏、下载 MP4。视频按采集顺序每秒 10 帧，省略等待，首尾各停留 0.5 秒和 1.5 秒。事件时间轴保留原时间。核对后点击“当前任务”结束本场，进入下一场。
4. 工作站会话关闭后可在 `<运行目录>/<场景>/media/<任务号>/replay.mp4` 播放。缺少编码器时可检查帧目录和本机 FFmpeg，网页仍能看事件。切勿提交本机链接、帧、录像、截图或原始数据库。

## 接口和回归

- 只有本机仿真网关提供画面。家庭用户以现有会话请求 `GET /api/v1/camera/latest`。返回 JPEG、任务号及帧序号，带上已显示的 `X-Frame` 可跳过重复帧。准备帧只在任务创建前使用。
- `GET /api/v1/tasks/<任务号>/video` 先核验记录归属及终态，再返回本任务的 MP4。未结束返回 409，缺帧返回 404。媒体只读、禁止缓存，不发送动作，不延续控制心跳。A2 历史片独立播放。
- 运动中每 4 个物理步及段尾渲染一次，每步仍只推进一次物理仿真。停稳采样不渲染。录像与停稳证明分别保存，网页录像不用于判定抓持或整件质量。
- 改用 `-Batch web-check` 和新目录可自动复测八个场景，核查 Edge 显示更新、播放、拖动、下载、窄屏布局和错误任务号。自动运行不代替人工联调。
