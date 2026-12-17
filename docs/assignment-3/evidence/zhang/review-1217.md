# 修复后工作站交接与现场联调

[部署图](deployment.svg) · [生产计划与风险](report.md) · [英文合稿片段](report-update-en.md) · [三人检查表](../../integration-checklist.md) · [P3 判读来源](live-1217.md#解盲与判读分歧)

## 组长如何独立复核

[组长复审](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/43#pullrequestreview-6385644896)确认 `52b8649` 的首步修复。原审查核对了 `1ad878d` 的汇总索引。现在也可直接读取[该轮原始设备、传输和停稳记录](live-1217-1ad878d.zip)，核对[原索引](live-1217-1ad878d.json)中的 32 个有效窗口、539 组样本和最长确认 380.265 ms。压缩包 SHA-256 为 `3842a8ef15b479fe1ca05a6f8a0daa2a899ddc86be342cb6cce99f2d96cd1150`。组长的批准针对当时的修复提交，后加的现场入口与三人验收另记。

```powershell
$e = 'docs/assignment-3/evidence/zhang'
python -S -m tools.simulation.a3.review_live --index "$e/live-1217-1ad878d.json" --archive "$e/live-1217-1ad878d.zip"
```

以下命令也从本 PR 根目录执行，仅需 Python 标准库。第一条命令读取增加现场入口后的[八项工作站记录](live-1217-c350396.zip)，对照[同一轮索引](live-1217-c350396.json)复算。第二条用可控时钟重放首步过期，另测篡改样本、缺少相机引用、冒用现场记录及回放未完成等情况。

```powershell
python -S -m tools.simulation.a3.review_live
python -S -m unittest tests.a3_adapter.test_sleeve tests.a3_adapter.test_review_live -v
```

复核包为 `c350396` 自动联调的 40 份 JSON，SHA-256 为 `90d2d9f1ecd618ab56227cde33d30bad97718c476f882624d6987076739aaa4b`。每场的 `device.json`、`transport.json`、`profile.json` 与工作站原件字节相同。另有台账事件正文与终态视图、去掉请求载荷和幂等键的网页记录。设备会话号用于对账。登录凭据、SQLite 数据库、原始图像、系统日志和盲判私钥未放入复核包。

- **对账**　核对能力指纹、两端进程、时钟探针、请求、任务、试次、命令、授权和实派。用观测与图像时间戳、同代次所用停稳证明检查实派时效。离线包只查图像索引、引用和时间。检查图像文件和数据库原件须用工作站包。
- **验停**　核对 HALT 和 ACK、停止号、末次实派、队列、活动段和屏障。从每步 60 个关节速度与指尖坐标复算 68 路样本，核对采样间隔、窗口跨度和 1 秒时限。故意扣留样本的场景必须保持未确认，不能计作有效窗口。
- **写入前复查**　恢复增益并构造动作后再读钟。命令、图像、本次使用的停稳证明，三者中最早到期时刻减 2 ms 为首步上限。在 11.090 秒进入、11.100 秒到期的用例中，准备耗时 5 ms 允许实派一次，20 ms 则拒绝。三项分别超时均不写运动目标、不计实派。设备锁定、制动并作废许可，核心收到 `DISPATCH_EXPIRED` 后失败并发出 HALT。停稳须另证。假时钟测试和下表的 Isaac 运行各自计数。

### 八项工作站实测

每个任务独立初始化，Edge 自动点击网页，经 Gateway 和 Engine 接入另一进程的 Isaac Sim 4.5。只验证左袖。表中使用前八位定位，完整编号在索引中。所有场景均保留整件质量未评估。

| 场景 | 任务 → 试次 | 实派 / 完成 | 观察结果 |
|---|---|---|---|
| A 正常 | `730c83ea` → `cdb48c12` | 2 / 2 | 抬升、释放各 58 步，求助后终止 |
| C 缺输入 | `52e1ba74` → `1bd8efee` | 0 / 0 | 首次持有检查求助，确认停稳 |
| B 提前开手 | `155039da` → `03207755` | 2 / 2 | 仅一次重抓，新观测通过几何复检后释放 |
| 仅回执 | `de2e8fd3` → `c10fd0c2` | 0 / 0 | 故意扣留本次样本，超时，FAILED / UNCONFIRMED |
| 恢复中止 | `d1b46897` → `9de359ce` | 1 / 0 | 第 25 步停止，366.513 ms 确认停稳，恢复未证实 |
| 断管重连 | `2845e1be` → `5ae53526` | 1 / 0 | 第 30 步断开，显式重验停，任务保持失败 |
| 网页重绑 | `3ce6cd3e` → `1224ac20` | 2 / 2 | 重绑后仍暂停，显式继续并重新验停后执行 |
| 评分硬超时 | `ea56d738` → `7add1e57` | 0 / 0 | 3 次确认评分子进程退出，连续不可用后求助 |

初始化 25.87 秒，整批 98.08 秒。32 个有效停稳窗口共 505 组样本，最大采样间隔 11.610 ms，最长接受至确认 457.312 ms。最大实派图龄 271.029 ms。能力指纹为 `d4ea0856b98ec49e5c89dbd09f05a7d2bcdc9700e19e022943880783c131e548`。

工作站目录 `A3_1217交接` 另存以下原始包及各自的 `.sha256` 文件。每包 69 个文件，包括完整 `isaac.log`、数据库、帧、设备与传输记录和索引。两包均已解压核对。只在授权工作站使用。

| 采集版本 | 本机文件 | SHA-256 |
|---|---|---|
| 修复版远程检出 `52b8649` | `A3-PR43-52b8649-workstation.zip` | `673ae77afccc2213aca188b0c7dbd733118f68b0d5a034dfd51310a1085530e6` |
| 增加现场入口 `c350396` | `A3-PR43-c350396-workstation.zip` | `9cdb4ea92f17252b3dbd8a4ad2feffc4ebab8de48d139434d988c7e3109f1b4a` |

将 `A3_RAW` 指向对应解压目录，按同包索引核验。不同轮次的任务号与实际时延会变化。

```powershell
python -S -m tools.simulation.a3.verify_live "$env:A3_RAW/web-check" --compare "$env:A3_RAW/index.json"
```

## 三人现场操作

先按[进入在线仿真前检查](../../integration-checklist.md#进入在线仿真前)由马独立核对能力、版本及停止条件。需要已配置 [Isaac、Edge、Node Playwright 的工作站](live-1217.md#从新目录复跑)。每轮换新目录。脚本自动打开三个独立 Edge 会话，顺序为 A、C、B。每个会话只接受一个任务，限时 5 分钟。浏览器记录器只观察用户操作。现场不加载自动点击脚本。

```powershell
git rev-parse HEAD
git status --short
./tools/simulation/a3/run.ps1 -Root $env:ROBOTICS_ROOT -Out runs/joint-01 -Batch web-joint
if ($LASTEXITCODE -eq 0) {
    python -S -m tools.simulation.a3.verify_live runs/joint-01 --out runs/joint-01.json
}
```

1. 张在非投屏的工作站启动，确认接电和唯一的 Isaac 实例。每场重置场景后核对输出目录的场景名和设备会话。连接链接只在本机使用。
2. 胡核对网页显示实时仿真和几何诊断，勾选准备项后启动。A 应抬升、释放，C 缺输入零实派，B 仅重抓一次、复检再释放。三场均等求助及停稳确认后终止。终态打开“查看本次回放”，核对来源、任务和结果，检查完点击“当前任务”结束本场。
3. 马核对同一任务的请求、授权、末次实派与停止记录，张核对设备试次、代次及采样。任一场未达到预期，记录首个偏差并停止该轮。未证实静止时不得解锁。出现异常先终止并核对停稳，保留失败目录。
4. 三人按[检查表](../../integration-checklist.md)记录本轮人员、时间、提交和结论。检查程序能验证记录，无法证明人员身份。外部自动脚本首次因 Windows 路径转义错误未启动，修正后在新目录完整排练，A、C、B 各为 2、0、2 次实派，均已回放。以下现场行仅由参验人填写。

| 场景 | 本轮任务、试次和停止号 | 张核设备 | 胡核网页 | 马核台账 | 结论 |
|---|---|---|---|---|---|
| A | 待采集 | | | | 未签认 |
| C | 待采集 | | | | 未签认 |
| B | 待采集 | | | | 未签认 |

## 指定提交复验

[本次空目录检查](delivery-0694d53.json)使用候选提交 `0694d53`。A3 核心 121、适配器 73、界面及网关 14 项通过，HTTP A–C、Edge A–D、8 类中断、128 个时点和两段离线试播均通过。另起 Isaac 完成八项，32 个有效窗口、521 组样本、最长确认 391.759 ms。该轮与上面的复核包分开。使用已有驱动、运行时及获授权资产，未重装操作系统。组长冻结后以实际提交号重跑。

```powershell
git fetch origin
./tools/simulation/a3/check_delivery.ps1 -Revision 0694d53 -Out runs/delivery-01 -Root $env:ROBOTICS_ROOT -Videos "$env:A3_PACKS/03_课堂离线备份" -WebPython python
```

使用 PowerShell 7。将 `-Revision` 替换为组长指定提交，`-Out` 指向新目录，`-WebPython` 指向安装 Python Playwright 的解释器。脚本从本机已有的 Git 对象克隆，检查未提交差异，核对录像指纹并离线播完两部原片，保留 `checks.json`、各软件记录、Isaac 原始目录与新索引。现场接投影、反馈和人员签认单独记录。

- **12 月 21 日 13:30 开课前**　接电、确认显示比例和投影文字，关闭多余渲染实例，提前启动工作站。确认备用视频可断网播放，临时链接不投屏。无响应超过十秒切换到标明来源的本地录像，未证实停稳时保持锁定。
- **展示之后**　逐条记录老师原问、影响的结论和复测输入，优先补影响最大的实验。把测试版本、失败样本、修改与复测结果回填，再用最终提交号从新目录重验。当前无现场反馈。
