# 修复后工作站交接与现场联调

[部署图](deployment.svg) · [生产计划与风险](report.md) · [英文合稿片段](report-update-en.md) · [联调检查表](../../integration-checklist.md) · [P3 判读来源](live-1217.md#解盲与判读分歧)

## 联调记录验收

[组长在 #43 合并后的补审](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/43#pullrequestreview-6385974843)指出，旧版会接受终止请求错配和混版拼接。两轮原始数据分别有效，修订的是后续记录的验收规则。

- **终止请求**　现场 A、C、B 每场只允许一条网页 `TERMINATE`，任务号与本场一致，请求号不得复用。逐项核对 `INTENT_ACCEPTED`、终止 `HALT_REQUESTED` 的 `trigger_request_id`、停车应答、停稳确认、网页末帧和台账终态。任务事件序号须连续，末序号与回放总数、网页终态及台账终态一致。恢复途中先发停车命令时，事件当前请求号仍指向前一条请求，触发号必须指向本次终止。
- **运行版本**　先指定完整 Git 提交号。新采集在每场记录提交号和 13 个执行文件的 SHA-256。生成整轮索引前，逐场比对清单、提交与源文件，允许 Git 检出导致的 LF 与 CRLF 差异。旧采集没有逐场提交号，仅按五个已知提交固定的整份指纹清单复核。历史提交若执行文件完全相同，仅凭旧清单无法区分。
- **复核包**　从原工作站记录重新导出两份压缩包，网页摘录的每条请求补回 `task_id`。设备、传输、场景配置与台账逐字节未变，原索引不变。[合并时的旧包](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/tree/c60cb3a/docs/assignment-3/evidence/zhang)可作对照。
- **回归测试**　[测试](../../../../tests/a3_adapter/test_joint_evidence.py)在内存副本上模拟观察与回放返回。两轮同版 A、C、B 分别通过。在 `c350396` 三场各做 36 种破坏，包括组长复现的 9 个错例、删掉事件后改小回放计数等，108 次均拒绝。逐一换入 `1ad878d` 的 A、C 或 B 也均拒绝，含任务 `297f5798`。这些负例不计作新实测。

### 设备回执与终态复核

**求助与质量显示**　复核工具现在从本任务进入等待协助时的停车事件核对“曾求助”。即使网页末帧、网页终态和台账终态都将该字段写错，仍会拒绝。人工轮还逐帧核对已停稳的求助画面，检查任务、请求、代次、事件序号、原因、尝试次数和质量字段。C 的两次观察可以指向同一帧，不能用后一帧掩盖前一帧的错误。[回归测试](../../../../tests/a3_adapter/test_joint_evidence.py)只修改内存副本，原始记录和索引不变。

按 [#46 的回执意见](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/46#discussion_r4958439454)和[终态意见](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/46#discussion_r4958439466)，从 `0acd56f` 起，首次生成索引与离线复核使用相同的逐条校验。三份原始包与索引未变。

每条实际发出的 HALT，必须按顺序找到同一设备会话、任务、控制代次、命令号及停车请求号的唯一 `HALT_ACK`。发送和接收用网关时钟，跨进程接收时刻按本轮时钟探针误差核对。设备消息序号和台账序号分开计数。缺失、重复、错号、先确认后收到回执，均拒绝生成索引。断线时未送达设备的本地停车请求单列，重连后的显式验停仍须完整对账。

以 [`bf17687` 的 A 场](live-1217-bf17687.zip)为例，任务 `2ffb5cba`、设备 `5c9f28c9`、代次 4、命令 `d948c218`、停车号 `95a836e3`。以下时间均从终止 HALT 受理时刻起算。表中缩写仅用于定位，程序比较完整编号。

| 动作 | 传输记录 | 台账事件 |
|---|---|---|
| 请求停车 | 发出命令 13，0.097 ms | HALT_REQUESTED 38，0.127 ms |
| 收到回执 | 收到消息 73，29.280 ms | HALT_ACK 40，29.396 ms，仍为 STOPPING |
| 确认停稳 | 收到样本消息 76，154.442 ms | REST_CONFIRMED 41，154.676 ms |

网页末帧 `browser.views[-1]`、网页终态 `browser.last` 与台账终态 `ledger.view` 必须逐项一致。三处来源都应为 `simulation`，评价资格必须是布尔值 `false`。比较完整的 `result`，并核实终止或失败、质量未评估、无人工操作和无自主成功。终态校验也覆盖故意扣留样本和失联重连的失败任务。

| 采集版本 | 任务数 | 匹配的回执 | 有效窗口 | 68 路采样组数 |
|---|---:|---:|---:|---:|
| `1ad878d` | 8 | 33 | 32 | 539 |
| `c350396` | 8 | 33 | 32 | 505 |
| `bf17687` | 8 | 33 | 32 | 298 |
| 合计 | 24 | 99 | 96 | 1,342 |

每轮有一条回执刻意不提供停稳样本，因此每轮只有 32 个有效窗口。回归测试逐条删除、复制后重编号、改错停车号，共 297 次均拒绝。另在三批 A、C、B 上验证终止回执的各项身份及时间，并直接改动内存复核包的三处终态，覆盖单改来源、评价资格或自主成功。复算与负例都不需要启动 Isaac。

```powershell
python -S -m unittest tests.a3_adapter.test_joint_evidence.StopAndResultEvidence -v
$e = 'docs/assignment-3/evidence/zhang'
$revisions = @(
    '1ad878d8eea573e05612b39270d22fa06ff2a264'
    'c350396233158391ab0d7e24036bca8c87853295'
    'bf176871c2dfb622d9dc071a2c4697bcc4e321cd'
)
foreach ($revision in $revisions) {
    $run = $revision.Substring(0, 7)
    $index = "$e/live-1217-$run.json"
    python -S -m tools.simulation.a3.review_live --revision $revision --index $index --archive "$e/live-1217-$run.zip"
    if ($LASTEXITCODE) { throw "复核未通过 $run" }
}
```

## 组长如何独立复核

### 补审修复后的复跑

[`bf17687` 整轮索引](live-1217-bf17687.json)与[脱敏复核包](live-1217-bf17687.zip)来自同一轮空目录实测。复核包 SHA-256 为 `67f9eb89068588ac411519c29b396cbe1824048b3e5eebc6b5038ff40c4865eb`。新记录需要本地 Git 对象库包含指定提交，以便核对 13 个文件。浅克隆缺少该提交时先执行 `git fetch origin bf176871c2dfb622d9dc071a2c4697bcc4e321cd`。从仓库根目录执行以下命令。

```powershell
$e = 'docs/assignment-3/evidence/zhang'
$revision = 'bf176871c2dfb622d9dc071a2c4697bcc4e321cd'
python -S -m tools.simulation.a3.review_live --revision $revision --index "$e/live-1217-bf17687.json" --archive "$e/live-1217-bf17687.zip"
```

| 场景 | 任务 → 试次 | 实派 / 完成 | 终态与可核对的结果 |
|---|---|---|---|
| A | `2ffb5cba` → `64b3dba6` | 2 / 2 | 正常抬升、释放各 58 步 |
| C | `80163ebe` → `651fb19b` | 0 / 0 | 缺输入时求助，零实派 |
| B | `387536ea` → `518dd9aa` | 2 / 2 | 恢复一次，几何复检后释放 |
| 仅回执 | `15426f45` → `6ccd522a` | 0 / 0 | 故意扣留证据，超时锁定，FAILED / UNCONFIRMED |
| 恢复中止 | `4f605175` → `78c6c7bb` | 1 / 0 | 第 5 步终止，885.309 ms 后确认停稳，局部恢复未证实 |
| 断管重连 | `ff68833e` → `9e432a2c` | 1 / 0 | 第 30 步断开，重连后重新验停，任务仍为 FAILED |
| 网页重绑 | `a4128bd5` → `76bae4ba` | 2 / 2 | 重绑未自动恢复，显式继续后才执行 |
| 评分硬超时 | `336eb1a7` → `6103cc7f` | 0 / 0 | 3 次确认评分进程退出，转入求助 |

Isaac 批次用时 144.13 秒。32 个有效窗口共 298 组 68 路样本，最长采样间隔 18.959 ms，最大实派图龄 345.900 ms。启动时可用显存 2,776 MiB。恢复中止的确认耗时离 1 秒上限仅余 114.691 ms，演示前应释放多余渲染负载并重测。禁止放宽验停条件。所有任务的整件质量保持未评估。

### 原轮次复算

[组长复审](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/43#pullrequestreview-6385644896)确认 `52b8649` 的首步修复。原审查核对了 `1ad878d` 的汇总索引。现在也可直接读取[该轮原始设备、传输和停稳记录](live-1217-1ad878d.zip)，核对[原索引](live-1217-1ad878d.json)中的 32 个有效窗口、539 组样本和最长确认 380.265 ms。压缩包 SHA-256 为 `29c4021aaea22c76761a2559450535dc72d85cfc88dc63e04fcbebeb178cddd1`。组长的批准针对当时的修复提交，后加的现场入口与三人验收另记。

```powershell
$e = 'docs/assignment-3/evidence/zhang'
python -S -m tools.simulation.a3.review_live --index "$e/live-1217-1ad878d.json" --archive "$e/live-1217-1ad878d.zip"
```

以下命令也从本 PR 根目录执行，仅需 Python 标准库。第一条命令读取增加现场入口后的[八项工作站记录](live-1217-c350396.zip)，对照[同一轮索引](live-1217-c350396.json)复算。第二条用可控时钟重放首步过期，另测篡改样本、缺少相机引用、冒用现场记录及回放未完成等情况。

```powershell
python -S -m tools.simulation.a3.review_live
python -S -m unittest tests.a3_adapter.test_sleeve tests.a3_adapter.test_review_live tests.a3_adapter.test_joint_evidence -v
```

复核包为 `c350396` 自动联调的 40 份 JSON，SHA-256 为 `1cd4d63dd979dce88e3001ff83d06b6a61e77841e38bb1d3a70c338b438f750c`。每场的 `device.json`、`transport.json`、`profile.json` 与工作站原件字节相同。另有台账事件正文与终态视图、去掉请求载荷和幂等键的网页记录。设备会话号用于对账。登录凭据、SQLite 数据库、原始图像、系统日志和盲判私钥未放入复核包。

- **对账**　核对能力指纹、两端进程、时钟探针、请求、任务、试次、命令、授权和实派。用观测与图像时间戳、同代次所用停稳证明检查实派时效。离线包只查图像索引、引用和时间。检查图像文件和数据库原件须用工作站包。
- **验停**　核对 HALT 和 ACK、停止号、末次实派、队列、活动段和屏障。从每步 60 个关节速度与指尖坐标复算 68 路样本，核对采样间隔、窗口跨度和 1 秒时限。故意扣留样本的场景必须保持未确认，不能计作有效窗口。
- **写入前复查**　恢复增益并构造动作后再读钟。命令、图像、本次使用的停稳证明，三者中最早到期时刻减 2 ms 为首步上限。在 11.090 秒进入、11.100 秒到期的用例中，准备耗时 5 ms 允许实派一次，20 ms 则拒绝。三项分别超时均不写运动目标、不计实派。设备锁定、制动并作废许可，核心收到 `DISPATCH_EXPIRED` 后失败并发出 HALT。停稳须另证。假时钟测试和下表的 Isaac 运行各自计数。

### c350396 的八项工作站实测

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

工作站目录 `A3_1217交接` 另存以下原始包及各自的 `.sha256` 文件。前两包各 69 个文件，新包 70 个文件，包括完整 `isaac.log`、数据库、帧、设备与传输记录和索引。三包均已解压核对。只在授权工作站使用。

| 采集版本 | 本机文件 | SHA-256 |
|---|---|---|
| 修复版远程检出 `52b8649` | `A3-PR43-52b8649-workstation.zip` | `673ae77afccc2213aca188b0c7dbd733118f68b0d5a034dfd51310a1085530e6` |
| 增加现场入口 `c350396` | `A3-PR43-c350396-workstation.zip` | `9cdb4ea92f17252b3dbd8a4ad2feffc4ebab8de48d139434d988c7e3109f1b4a` |
| 补审核验版 `bf17687` | `A3-bf17687-workstation.zip` | `7a5b97f4024d06a173bcdab0c253047d63cd0b5507c9056799c1574205d13688` |

将 `A3_RAW` 指向对应解压目录，按同包索引核验。不同轮次的任务号与实际时延会变化。

```powershell
python -S -m tools.simulation.a3.verify_live "$env:A3_RAW/web-check" --compare "$env:A3_RAW/index.json"
```

## 自动排练和拒绝记录

`bf17687` 的 `web-joint` 入口另做两轮自动排练。外部脚本在无界面 Edge 操作页面，记录器仅观察。两轮都没有三人现场签认，未填入现场表。

| 轮次 | 条件及结果 |
|---|---|
| [第一次 · A 场停止](aborted-rehearsal-bf17687.json) | 任务 `d0817be2`。两次撤销时最近一组停稳样本距当时分别为 1007.923 ms、1184.248 ms。重新验停后再次过期，转入 `REST_EXPIRED` 求助。零派发、零运动步，终止后停稳。A 未满足预期，未继续 C、B，未生成整轮索引。 |
| [新目录 · A、C、B](automated-rehearsal-bf17687.json) | 仅对排练用 Edge 进程加 `--disable-gpu`，Isaac 保持 GPU 仿真。任务依次为 `27f0d00f`、`49f11c51`、`2432595a`。实派 2、0、2，回放 41、12、53 个事件并返回当前任务。13 个有效停稳窗口共 115 组样本，最长确认 601.992 ms。三场与指定版本一致。 |

两轮启动时可用显存分别为 2,452 MiB 和 3,297 MiB。负载也发生了变化，不能把结果差异单独归因于浏览器选项。两份工作站包的 SHA-256 见对应记录。第二轮解包到 `A3_RAW` 后可用以下命令复验。

```powershell
$revision = 'bf176871c2dfb622d9dc071a2c4697bcc4e321cd'
python -S -m tools.simulation.a3.verify_live "$env:A3_RAW/auto-dry-run-only-bf17687-r2" --revision $revision --compare "$env:A3_RAW/index.json"
```

## 工作站独立联调

**12 月 17 日 19:29–19:32（上海时间）**　张茗博本人确认完成三场独立操作并逐场核对回放。[本轮验收记录](joint-66151f2/README.md) · [完整编号与起止时间](joint-66151f2/cases.csv) · [整轮索引](joint-66151f2/index.json) · [脱敏包](joint-66151f2/records.zip) · [SHA-256](joint-66151f2/SHA256SUMS.txt)。首轮 A 后管道关闭中断，已[单列首个偏差](joint-66151f2/first-attempt.json)。下表只采用第二轮。

**同版预验**　[66151f2 八场自动实测及 T08 对照](precheck-66151f2/README.md)使用 `web-check`，包含三场的设备、台账、回放明细与停稳采样。下表仅填写另起的 `web-joint` 人工场次。

**张茗博独立操作网页和 Isaac，马祥珲收到记录后离线复核。** 本轮限定 [`66151f2`](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/66151f23330bb4c40be9beebc7828d160f9e78f4) 的隔离左袖诊断。无需等其他人上线。胡知鱼按需处理网页问题。课堂排练另行计时。

在已配置 [Isaac、Edge 和 Node Playwright 的工作站](live-1217.md#从新目录复跑)使用指定提交的干净副本。先核对[接入前检查项](../../integration-checklist.md#进入在线仿真前)、电源、设备和停止条件，避免多个 Isaac 实例并行。设备能力以该版本 `a3/adapter/sleeve.py` 的 `CAPABILITIES_SHA256` 为准。来源、版本或能力不符立即停止。链接和终端仅在本机查看。

### 操作步骤

保留本页作为操作说明，运行时在指定版本的仓库根目录用 PowerShell 7 执行下方命令。脚本依次打开 A、C、B 三个 Edge 会话，每场限时 5 分钟，只接受一个任务。记录器只观察，三场均由张手动点击。

1. 每场确认网页显示实时仿真和几何诊断，检查设备会话、场景及输出目录。勾选准备项并启动。
2. A 应抬升并释放，C 缺输入时应求助且零实派，B 应只重抓一次、复检再释放。逐场等到求助且停稳已确认后终止。终态打开“查看本次回放”，核对来源、任务、事件和结果，点击“当前任务”结束本场。
3. 若异常，按停止流程终止并核对停稳，未证实静止时保持锁定。停止该轮，记录首个偏差和复现步骤。保留失败目录，下一轮从 A 开始，不拼接其他轮的场次。

```powershell
$revision = '66151f23330bb4c40be9beebc7828d160f9e78f4'
if (-not $env:ROBOTICS_ROOT) { throw '请先配置工作站的 ROBOTICS_ROOT' }
if ((git rev-parse HEAD) -cne $revision -or (git status --porcelain)) {
    throw '请使用指定提交的干净副本'
}
$run = 'runs/joint-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
$index = "$run.json"
./tools/simulation/a3/run.ps1 -Root $env:ROBOTICS_ROOT -Out $run -Batch web-joint
if ($LASTEXITCODE) { throw "本轮中断，保留 $run" }
python -S -m tools.simulation.a3.verify_live $run --revision $revision --out $index
if ($LASTEXITCODE) { throw "整轮核验失败，保留 $run" }
Get-FileHash -Algorithm SHA256 -LiteralPath $index
```

### 交接与复核

- 张按[检查表](../../integration-checklist.md)记录操作者、上海时间、完整提交号、设备会话、三场标识、终态和首个偏差。通过后交接整轮索引、SHA-256 和脱敏摘要。核验失败时交失败记录，保留未测项。原始数据库、照片、会话链接和凭据不进仓库。
- 马核对索引哈希、版本、13 个文件指纹与三场任务、试次、授权、实派和停稳记录，检查终态和回放。需要核对原件时，在获授权的同轮目录运行 `python -S -m tools.simulation.a3.verify_live $run --revision $revision --compare $index`。只有摘要或索引时注明复核范围，不能据此确认未查看的原件。
- 实操和复核分栏填写。只有完成本轮实测才可填入新任务号。自动排练、历史实录及独立软件场景另列。

三场原件核验后，可在含[离线工具](../../../../tools/simulation/a3/review_live.py)的复核副本中按[导出说明](precheck-66151f2/README.md#人工轮如何交接)生成脱敏包。采集副本保持在指定提交。

| 场景 | 本轮任务、试次和停止号 | 张核设备、网页及回放 | 马离线复核 | 结论 |
|---|---|---|---|---|
| A | `60507980 / f55b0338 / bb084c88` | 抬升、释放，2 次实派完成，终止停稳 165.291 ms，41 条回放 | 待复核 | 张侧通过 |
| C | `8e85ece9 / 95e46404 / 92309a1f` | 输入缺失，零实派，终止停稳 145.288 ms，10 条回放 | 待复核 | 张侧通过 |
| B | `b71cf841 / a5916035 / c1dfc058` | 一次重抓、复检、释放，终止停稳 157.030 ms，53 条回放 | 待复核 | 张侧通过 |

## 指定提交复验

**指定版 `66151f2`**　12 月 17 日 19:48–19:51，使用新目录和 Edge 软件解码完成[11 项交付检查](delivery-66151f2.json)。该提交的核心 121 项、适配器 91 项、网页与网关 15 项通过。HTTP 三场、Edge 四场、8 类中断和 128 个时点均符合预期。两段视频断网、静音播放 192 帧和 240 帧，均无丢帧。未接教室投影。

这次自动复验另起八场，33 个匹配回执、32 个有效停稳窗口、415 组采样，最长确认 473.975 ms。仅回执场景故意缺样本，按预期超时锁定。与 19:11 的八场预验、19:29 的三场人工联调分别保存。三批的任务号、试次号和设备会话互不重复。摘要中列出原件索引和脱敏包的哈希，工作站保留本次复验文件。

[补审后的空目录检查](delivery-bf17687.json)固定 `bf17687`，全部 11 项通过。核心 121、适配器 84、网页与网关 14 项测试通过。另核对 HTTP A–C、Edge A–D、8 类中断、128 个时点、两段离线录像及上面的八场 Isaac 记录。随后 `8f7e020` 加入事件序号检查，已按六轮八场和两轮三场的原始索引重新核对 54 场。

第一次在 `3969845` 检查时，两段录像分别丢 3 帧和 4 帧，整轮在 Isaac 启动前中止。单独用默认解码复测仍丢 4 帧和 5 帧。该次 `checks.json` 的状态为 `incomplete`，旧脚本会先把播放步骤写入通过清单。`bf17687` 改为先查播放质量。独立使用 Edge 软件解码及空目录整轮重验均按原速播完 192 帧和 240 帧，无丢帧。仅在无界面静音环境测过，投影及现场输出另验。

[前次空目录检查](delivery-0694d53.json)使用候选提交 `0694d53`。A3 核心 121、适配器 73、界面及网关 14 项通过，HTTP A–C、Edge A–D、8 类中断、128 个时点和两段离线试播均通过。另起 Isaac 完成八项，32 个有效窗口、521 组样本、最长确认 391.759 ms。该轮与上面的复核包分开。使用已有驱动、运行时及获授权资产，未重装操作系统。组长冻结后以实际提交号重跑。

```powershell
git fetch origin
./tools/simulation/a3/check_delivery.ps1 -Revision bf17687 -Out runs/delivery-01 -SoftwarePlayback -Root $env:ROBOTICS_ROOT -Videos "$env:A3_PACKS/03_课堂离线备份" -WebPython python
```

使用 PowerShell 7。`-SoftwarePlayback` 仅对这次 Edge 试播关闭 GPU 加速，省略时使用默认设置。两种模式都要求文件哈希匹配、离线完整播放且零丢帧。将 `-Revision` 替换为组长指定提交，`-Out` 指向新目录，`-WebPython` 指向安装 Python Playwright 的解释器。脚本从本机已有的 Git 对象克隆，检查未提交差异，核对录像指纹并离线播完两部原片，保留 `checks.json`、各软件记录、Isaac 原始目录与新索引。现场接投影、反馈和人员签认单独记录。

- **12 月 21 日 13:30 开课前**　接电、确认显示比例和投影文字，关闭多余渲染实例，提前启动工作站。确认备用视频可断网播放，临时链接不投屏。无响应超过十秒切换到标明来源的本地录像，未证实停稳时保持锁定。
- **展示之后**　逐条记录老师原问、影响的结论和复测输入，优先补影响最大的实验。把测试版本、失败样本、修改与复测结果回填，再用最终提交号从新目录重验。当前无现场反馈。
