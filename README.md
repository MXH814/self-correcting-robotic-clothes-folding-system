# Self Correcting Robotic Clothes Folding System

同济大学《系统分析与设计》第三组。「叠好」是整烫与包装之间的成衣折叠工位。上游交付平铺的上衣，操作员启动仿真流水线，同侧双臂逐件折叠。整件质检合格后，载板将成衣送往包装工位。遇到需要人工处理的异常，系统停线并提示操作员。

## Assignment 3 任务清单

**01/01 · [左袖抓放调整与六组连续输送实测 #60](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/60) 已合入 `main`。** 在 Isaac Sim 中对同款上衣做了六组共 60 件测试，每件的初始位置沿横、纵两轴分别随机偏移，幅度均不超过 3 毫米。[逐件记录](docs/assignment-3/evidence/zhang/station-line/seed60/items.csv)显示，**58 件质检合格，57 件有送达回执，56 件送达且通过交接复核**。第 53 件虽有送达回执，交接时的横向偏移仍超过 3 毫米限值。

[连续流水线启动与操作](prototypes/a3/README.md#连续折叠流水线) · [六组实测与复核命令](docs/assignment-3/evidence/zhang/station-line/seed60/README.md) · [四件异常分析](docs/assignment-3/evidence/zhang/station-line/seed60/diagnostics/README.md) · [前端复测](docs/assignment-3/evidence/hu/dispatch-1231/README.md)

**单件工位资料**　[三人交接单](docs/assignment-3/station/README.md) · [状态与文案](docs/assignment-3/station/states.md) · [接口与异常](docs/assignment-3/station/contract.md) · [复跑与回填](docs/assignment-3/station/receipt.md) · [工位验收单](docs/assignment-3/station/handoff-1225.html)

| 阶段 | 负责人 | 下一步 |
| --- | --- | --- |
| 实测资料交接 | [张茗博](#张茗博) | 按[六组实测](docs/assignment-3/evidence/zhang/station-line/seed60/items.csv)、[连续输送](docs/assignment-3/evidence/zhang/station-line/README.md)和[静态工位](docs/assignment-3/evidence/zhang/station-main/index.csv)的索引，交接报告所需的原片和测量文件。 |
| 工位界面 | [胡知鱼](#胡知鱼) | [首次派发提示与质检差额](docs/assignment-3/evidence/hu/dispatch-1231/README.md)已复核，本阶段前端任务已完成。 |
| 报告与提交 | [马祥珲](#马祥珲) | 整理展平探索与课堂反馈，更新设计图和最终报告。分别说明质检、送达和交接结果，核对原片、数据与提交包。 |

### 胡知鱼

- [x] 提交 [工位前端与 H01–H07 自测记录](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/blob/fb80131c9083919262d996603db78eb236b31711/docs/assignment-3/evidence/hu/station-1226/README.md)，覆盖来料确认、暂停、接管、质检和回放。
- [x] 完成 [H08 首次看图试用](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/blob/fb80131c9083919262d996603db78eb236b31711/docs/assignment-3/evidence/hu/station-1226/README.md#h08-观察记录)。1 名首次接触 `170b99c` 的同学答对了三道看图题。[后续文案修订](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/blob/fb80131c9083919262d996603db78eb236b31711/docs/assignment-3/evidence/hu/console-1231/README.md) 已做软件回归，未另做真人复测。
- [x] 修正[场景 C 的动作提示](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/57#pullrequestreview-6572014838)和[质检差额显示](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/54#discussion_r5106696479)。首次派发前显示“正在核对抓持信号”，缺信号时依次提示停稳和求助。已补充[浏览器复测与截图](docs/assignment-3/evidence/hu/dispatch-1231/README.md)。

### 张茗博

- [x] [#55](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/55) 更换准备画面或工位配置时撤销旧确认，重新核对来料后才能启动。
- [x] [#56](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/56) 用同一作业快照检查四种窗口尺寸，保留软件演练中的暂停、求助、终止和回放测试。
- [x] 在原场景接通新版工位实时相机和同任务回放。[回退实测](docs/assignment-3/evidence/zhang/station-main/README.md)使用 `82bbb64`。
- [x] 完成[静态工位与原场景对照](docs/assignment-3/evidence/zhang/station-main/README.md)，保留操作员逐件确认来料的入口。
- [x] 整件 A、C、B 人工联调、两轮自动复测、五类异常及相机断流均已核验。[证据索引](docs/assignment-3/evidence/zhang/station-main/index.csv)已整理。
- [x] 修正[阶段顺序检查](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/eaa071607e7d383b2c848073d96163ccf06e0589)和[相机测试计时](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/3a3382698866be0435b30a7afb38857c55b503eb)，重抓后可继续当前阶段，阶段倒退会被检出。
- [x] 完成[横向输送 A、C、B](docs/assignment-3/evidence/zhang/station-line/f7dcf1f-acb.json)复测。A 正常送达，C 缺信号时未派发折叠动作，B 重抓一次后通过整件质检。
- [x] 完成[十件顺序输送](docs/assignment-3/evidence/zhang/station-line/e686532-ten.json)和[十件同步输送](docs/assignment-3/evidence/zhang/station-line/d4e9ecd-synchronized.json)。同步批次 `d4e9ecd` 每件停稳后采样 25 次，最大出料滑移 30.62 毫米，限值为 35 毫米。
- [x] 在 `90661a4` [另测前两件](docs/assignment-3/evidence/zhang/station-line/README.md)，核对后台录像编码、下载一致性和本件后停线。
- [x] 按左袖口到位位置调整抓取点，根据夹持后的相对位置修正落点。完成[六组 60 件测试](docs/assignment-3/evidence/zhang/station-line/seed60/README.md)，每件停稳后采样 25 次。前 6 件的摆放条件曾用于调参，其余 54 件中有 52 件取得送达回执。
- [x] 完成[四件异常分析与 33 次部件对照试验](docs/assignment-3/evidence/zhang/station-line/seed60/diagnostics/README.md)。第 1、31 件左袖偏差超限，第 52 件出料滑移超限，第 53 件交接偏移超限。部件试验单列，保留原批次判定。
- [x] 修复[离线复核漏检](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/f1fe899b0cec9dea44d7d04a43120019ab8e4bbb)。遇到已登记的交接失败后继续核对出料、回执和质检记录，逐件比对 58 条出料轨迹的滑移峰值。
- [ ] 按批次、任务号和试次号私下交接原片与测量文件，保留原始数据库。

### 马祥珲

- [x] 12/25 [确定工序与操作员职责](docs/assignment-3/station/README.md)，发布[状态文案](docs/assignment-3/station/states.md)、[接口边界](docs/assignment-3/station/contract.md)与两端验收表。
- [ ] 整理展平探索与课堂反馈记录（原计划 12/26）。
- [x] 核对前端交接记录，复测 [`fb80131`](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/fb80131c9083919262d996603db78eb236b31711)。21 项单测与工位检查通过，11 件历史回放未发出控制请求。
- [x] [复审并批准 #54](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/54#pullrequestreview-6571242259)，将新版前端合入主线，发布[工作站联调版本](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/tree/d3749cc04cb1ba8c985e201f47a1ee2c8b14bb91/prototypes/a3)。
- [x] [复审并批准 #57](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/57#pullrequestreview-6572100520)。已核对 Z01–Z08 的 16 场[任务与试次](docs/assignment-3/evidence/zhang/station-main/index.csv)、停稳记录和 16 项[地标对照](docs/assignment-3/evidence/zhang/station-main/landmarks.csv)。[5 场未完成记录](docs/assignment-3/evidence/zhang/station-main/incomplete.json)单列。
- [x] 复审 [#58](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/58#pullrequestreview-6575813893) 和 [#59](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/59#pullrequestreview-6573960733)，核对三份脱敏索引的 23 条记录，复测停稳编号、采样时刻和衣物网格不一致的反例。
- [x] [复审并批准 #60](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/60#pullrequestreview-6582175447)，按逐件表和回执索引重算三项结果。用临时样本确认复核程序能检出回执冲突、滑移量误填和录像帧数不符。
- [ ] 收到原片后核对文件哈希、任务和测量结果，确认报告引用的画面与数据来自同一场。
- [ ] 完成需求变更说明、设计图与最终报告，复核九项材料和提交版本。

### 共同交接与截止时间

- [x] 12/31 前端分支已整合 [预览保护](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/792879db528982f0fcd4db9f4bc5487279c1bc36) 和 [布局测试](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/fb80131c9083919262d996603db78eb236b31711)。
- [x] 12/31 [#54 合入 `main`](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/d3749cc04cb1ba8c985e201f47a1ee2c8b14bb91)，前端代码与通过复测的 `fb80131` 一致。
- [x] 在静态工位人工操作整件 A、C、B，核对[画面、动作、停稳和质检结果](docs/assignment-3/evidence/zhang/station-main/README.md)。
- [x] 完成两轮自动复测、[重复性对照](docs/assignment-3/evidence/zhang/station-main/landmarks.csv)和异常处理核验。
- [x] 12/31 [#57 合入 `main`](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/bd85c82f1c5ed2023369378e1b460968ed01065b)。[复审时](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/57#pullrequestreview-6572100520) 498 项 Python 测试和 4 项 Node 测试全部通过。
- [x] 12/31 [#59](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/782f1e89acbf91c5f87d81daf5403d06d24951af) 与 [#58](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/58) 完成集成。[集成版本 `f1cff89`](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/f1cff8962909d4c5d912317054e2082f93256d1c) 通过 537 项 Python、5 项 Node 测试和 Edge 工位回归。11 件 T08 只读回放均未发送控制请求。
- [x] 01/01 [#60 合入 `main`](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/c7eec4f3cee635619a1f89f04ce349bceb40afb6)。[复审版本 `f1fe899`](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/60#pullrequestreview-6582175447) 通过 552 项 Python 测试和 5 项 Node 测试，六组实测索引及异常分析表均已核对。
- [ ] 完成原片与测量文件的交接核对。
- [ ] 复核提交包。
- [ ] 完成 Canvas 上传并保存提交回执。

**北京时间**　原计划 12/31 18:00 复核提交包，当前仍待复核。计划于 2027/01/01 17:00 上传，Canvas 截止时间为当日 19:00。

[主线界面代码](prototypes/a3/) · [整件工作站历史记录](docs/assignment-3/evidence/zhang/final-ef254a0/README.md) · [阶段计划](docs/assignment-3/README.md) · [课程交付要求](docs/assignment-3/presentation.md)

<details>
<summary>课堂阶段存档 · 12 月 21 日前的家庭端任务、记录和排练安排</summary>

> **12/21（周一）13:30 开课 · 第 2 组之后，第三组第二个汇报。** 全员到场。汇报和演示约 10 分钟，问答约 2 分钟。幻灯片与演示视频须在本组上台前上传 Canvas。

**12/20 · [家庭端界面更新 #52](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/52) 已合入 [`a996ac6`](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/a996ac602bee16cff3a76e4b7d7359f549aa0e89)。** 首页保留一个叠衣入口，首屏可查看摆放指引。运行中返回首页仍可暂停或终止任务。Isaac 工作站实测版本仍为 `ef254a0`，本次未更改课件和演示录像。

**12/20 · [正式答辩版](docs/assignment-3/presentation.md#现场十分钟余下两分钟问答)已备齐。** 第 3 页展示家庭端和整件动作，第 4–7 页对照两版设计，第 8–11 页演示使用过程与试用改进，第 12–16 页说明验证结果、AI 编程和实机计划。三人排练、Canvas 上传复核和教室试播待完成。

**[新版家庭端与 Isaac 整件联调 #50](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/50) · [工作站记录](docs/assignment-3/evidence/zhang/final-ef254a0/README.md)**　运行版 [`ef254a0`](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/ef254a0f70d3fe1f13d4763abec8e83e30f7e914)。左袖自动八场、张茗博操作三场、整件两轮共六场和异常五场，合计 22 个任务。图龄从渲染前计，过期帧不计入重抓成功。三种求助原因均可从历史追溯到原观察。

**[整件实测](docs/assignment-3/evidence/zhang/final-ef254a0/fold-check/results.json)与[复跑](docs/assignment-3/evidence/zhang/final-ef254a0/repeat/results.json)**　两轮 A、B 均合格，C 零运动且未评估。[T16 逐地标对照](docs/assignment-3/evidence/zhang/final-ef254a0/t16/landmarks.csv)的 16 个误差差值均为零。仅限本工作站、固定 TCLC_018、种子 17。[旧版两场 B 的不同结论](docs/assignment-3/evidence/zhang/final-f7de19c/README.md)和失联记录单列。[家庭端源码](prototypes/a3/) · [复审结论](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/50#pullrequestreview-6422445087)

<details>
<summary>此前已合入的工作站版本与备用材料</summary>

**12/19 · [#51](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/51) 已合入 [`4e103cc`](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/4e103ccafba043bc50fba971e84746a1c32159e5)。** 保留工作站记录与复现命令。

**12/18 · [工作站人工联调 #47](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/47) 和 [Isaac 实时相机与本次任务录像 #48](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/48) 已合入 [`476003f`](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/476003f7aa5adf9c69b3ab399ecc9ac15bd8e58d)，合并后本地 451 项自动测试通过。** [新版工作站操作说明](prototypes/a3/README.md) · [家庭端源码](prototypes/a3/)

张茗博在 `66151f2` 上完成[人工联调](docs/assignment-3/evidence/zhang/joint-66151f2/README.md)，三场脱敏记录已通过离线校验。实时相机在 `f77e221` 上有独立工作站自动测试记录。

[判读复核](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/42)、[用户复测与汇报材料](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/45)、[工作站回执与终态校验](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/46)已合入 [`66151f2`](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/66151f23330bb4c40be9beebc7828d160f9e78f4)，该版 434 项自动测试通过。

[软件候选 bbdeb47](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/tree/bbdeb4780e59739958c218f51440e5df82dbb9ab) 包含[工作站实测 #40](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/40)和[交互验证与答辩材料 #41](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/41)。现场可[操作软件原型](docs/assignment-3/evidence/ma/run.md)，故障时播放 [C、D 备用录像](docs/assignment-3/evidence/ma/Group3_A3_Software_CD.mp4)。当时工作站入口只开放固定左袖诊断，通用探针、人工调整和整件在线控制仍锁定。演示时区分实时仿真、软件替身和历史录像。

</details>

| 负责人（点击看清单） | 下一步 | 详细分工与记录 |
|---|---|---|
| [马祥珲](#马祥珲) · 核心与集成 | 主讲第 1–7、17 页，组织排练，上传课件和视频，更新英文合稿 | [任务书](docs/assignment-3/ma.md) · [证据](docs/assignment-3/evidence/ma/README.md) |
| [张茗博](#张茗博) · 仿真与工作站 | 主讲第 12–16 页，保留工作站和原片，按反馈补测 | [本轮交接](docs/assignment-3/evidence/zhang/final-ef254a0/README.md) · [联调任务书](docs/assignment-3/zhang-final-integration.md) · [个人任务书](docs/assignment-3/zhang.md) |
| [胡知鱼](#胡知鱼) · 交互与评估 | 主讲第 8–11 页，演示家庭端与任务回看，说明试用改进，补记 T08 三场个人判读，核对贡献和回执 | [任务书](docs/assignment-3/hu.md) · [走查与判读](docs/assignment-3/evidence/hu/walkthrough.md) |

[共同交接与截止时间](#共同交接与截止时间) · [三人总计划](docs/assignment-3/README.md) · [接口约定 v1](docs/assignment-3/interfaces.md) · [12/17 联调记录](docs/assignment-3/integration-checklist.md) · [实验与验收](docs/assignment-3/validation.md) · [九项交付与答辩](docs/assignment-3/presentation.md)

> **更新方式**　每人完成一项，随代码或材料一起把本页对应的 `- [ ]` 改成 `- [x]`，补上测试记录、交付物或 PR 链接，更新页首日期。只在这里维护勾选状态。

### 课堂阶段 · 马祥珲

- [x] M1–M2 实现任务状态、动作授权、暂停与终止优先级、重复请求去重和恢复预算。[核心代码](a3/core/)
- [x] M3 用 SQLite 保存事件，支持重启核对和只读回放。[运行与复核](docs/assignment-3/evidence/ma/run.md)
- [x] M4、M6 用同一段记录对照 RND-OE 与 RMS，复核第 989 帧的分歧，完成 P1、P2 和 T18 测量。[实验记录](docs/assignment-3/evidence/ma/evaluation.md)
- [x] M5 提供[统一入口](a3/run.py)，用网页发起 A–D 场景，验证核心和软件执行端联动。[联调复审](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/38#pullrequestreview-6329646472)
- [x] M3 实现空闲时调整后续任务配置、本人确认删除历史软件回放与审计，已验证权限、重启和引用保护。限[核心接口](a3/core/maintenance.py)。
- [x] M5 登记组长确认的场次，核实[三端接口版本](docs/assignment-3/interfaces.md)，完成[任务号、试次号、时间和停稳检查表](docs/assignment-3/integration-checklist.md)及[软件复测](docs/assignment-3/evidence/ma/contract-v1.json)。
- [x] M5 复核[工作站原包](docs/assignment-3/evidence/ma/workstation.json)的能力指纹、108 个时钟探针、68 路速度与 8 次运动停稳。记录[独立实验与在线入口的区别](docs/assignment-3/evidence/ma/integration.md)。
- [x] M6 分别复算[直接接触和简化接触垫](docs/assignment-3/evidence/ma/p4-pilots.json)各 12 次试验，逐条核对预检结果，保留未判和求助项。完成 [P1–P4 与 T01–T18 证据清单](docs/assignment-3/evidence/ma/evaluation.md)。
- [x] M6 固定软件候选并完成[空目录回归](docs/assignment-3/evidence/ma/regression-rc.json)、[网页 A–D 复跑](docs/assignment-3/evidence/ma/joint-rc.json)与[备用录像核验](docs/assignment-3/evidence/ma/software-cd.json)。已[打包排练材料](docs/assignment-3/evidence/ma/run.md#课堂排练包)并在本机[解压试播](docs/assignment-3/evidence/ma/classroom-check.json)。
- [x] M6–M7 合并第 1–4、6 项[英文稿](docs/assignment-3/evidence/ma/Group3_A3_Ma_Integration_Draft.docx)，第 9 页为个人实验记录。更新[四幅图源](docs/assignment-3/evidence/ma/figures.py)、A2 变更、三人 AI 迭代、[讲稿与九项索引](docs/assignment-3/evidence/ma/defense.md)。
- [x] M5 用[离线校验程序](tools/simulation/a3/review_live.py)复算 `66151f2` 的[同轮脱敏包](docs/assignment-3/evidence/zhang/joint-66151f2/README.md)。A、C、B 分别派发并完成 2、0、2 次动作，三场共 [104 条回放事件](docs/assignment-3/evidence/zhang/joint-66151f2/cases.csv)。13 条回执对应 [13 个停稳窗口](docs/assignment-3/evidence/zhang/joint-66151f2/stops.csv)，共 171 个样本，最长确认耗时 432.077 ms。三场均为已终止、已停稳，整件质量未评估。
- [x] M5 适配[家庭端软件验收入口](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/3022da9c15e4da04f94c58290b5118accf19d71a)，在[新克隆的副本](docs/assignment-3/evidence/ma/home-71468ca.md)完成 A–D、8 类中断、128 个时点及两段旧片离线试播。
- [x] M5 [独立复核 #50](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/50#pullrequestreview-6422445087) 的 22 个任务，核对版本、授权、停稳、整件质量与[素材清单](docs/assignment-3/evidence/zhang/final-ef254a0/media-packages.json)。人工三场共 104 条事件，13 个有效停稳窗口。原片在工作站。
- [x] M5 完成[三批工作站记录离线复核](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/46#pullrequestreview-6386815527)，核对 24 个任务、99 条回执与 96 个有效停稳窗口。
- [x] M5 [复核家庭端 #52](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/52#pullrequestreview-6430488355)。在 23 种屏幕尺寸下检查首页入口、暂停、终止和未停稳提示，确认整件回看分别显示折叠进度和质量结论。
- [ ] M6 将[判读复核](docs/assignment-3/evidence/zhang/live-1217.md#解盲与判读分歧)、[用户首测与复测](docs/assignment-3/evidence/hu/feedback-1216/follow-up.md)和[工作站实测](docs/assignment-3/evidence/zhang/final-ef254a0/README.md)写入英文合稿及 P3、P4、T13 记录。区分辅助判读与独立盲评，缺同轮停稳证据的试次不计自主成功。
- [x] M6 完成[正式课件与演示准备](docs/assignment-3/presentation.md#课前文件核对)。17 页主讲、9 页隐藏备答，备注只保留口播。主讲与演示计划用时 9 分 31 秒。
- [ ] M6 组织三人计时排练，分别走现场演示和备用录像流程。
- [ ] M7 课前上传 PPT 和五段视频，保留 Canvas 回执。
- [ ] M7 展示后据实际问答修订并收齐九项成果。

### 课堂阶段 · 张茗博

- [x] Z1 记录工作站、仿真环境和启动结果，绘制[部署图](docs/assignment-3/evidence/zhang/deployment.svg)。
- [x] Z2–Z3、Z5 实现适配器，在软件端验证撤权、去重、旧指令拒绝和无法确认停稳时锁定。[联调记录](docs/assignment-3/evidence/zhang/software.json)
- [x] Z4 在 Isaac 单独跑通左袖正常、提前释放和模型缺失三种场景。[A/B/C 实录索引](docs/assignment-3/evidence/zhang/A3-ABC.json)
- [x] Z6 完成[同进程停稳测量](docs/assignment-3/evidence/zhang/t07-v2.json)、[P3 历史回放](docs/assignment-3/evidence/zhang/p3-replay.json)和 [12 次局部对照](docs/assignment-3/evidence/zhang/combined-trials.json)。
- [x] Z5 完成[跨进程固定手势停稳实测](docs/assignment-3/evidence/zhang/workstation-1216.md)。运动中 8/8 次确认停稳，16 条重复或旧代命令均未新增派发。范围限独立试验。
- [x] Z6 已向胡交付 [P3 的 52 个匿名图窗、两批 P4 终态及两段实录](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/releases/tag/zhang-a3-workstation-20261216)，并提供原始试次。工作站已离线试播。
- [x] Z6 完成两批整件先导，各 6 对。两批逐次核对质量结果，分别为 0/12 与 9/12，保留失败与求助样本。[第一批记录](docs/assignment-3/evidence/zhang/workstation-1216.md) · [第二批记录](docs/assignment-3/evidence/zhang/pad/README.md)（均含结果，个人判读后再看）
- [x] Z5 网页通过 Gateway 和 Engine 驱动 Isaac 左袖。[修复后原始证据及复核](docs/assignment-3/evidence/zhang/review-1217.md)覆盖 A、C、B、仅回执、恢复中终止、设备失联重连、网页暂停重绑和判决硬超时。[指定版 66151f2 自动预验](docs/assignment-3/evidence/zhang/precheck-66151f2/README.md)另有八场实测，含 A、C、B 的 104 条回放事件。
- [x] Z5 张茗博按指定版独立操作网页和 Isaac，完成[同轮 A → C → B 及回放核对](docs/assignment-3/evidence/zhang/joint-66151f2/README.md)。[脱敏记录](docs/assignment-3/evidence/zhang/joint-66151f2/records.zip) · [索引](docs/assignment-3/evidence/zhang/joint-66151f2/index.json) · [哈希](docs/assignment-3/evidence/zhang/joint-66151f2/SHA256SUMS.txt) · [首轮中断记录](docs/assignment-3/evidence/zhang/joint-66151f2/first-attempt.json)
- [x] Z5 接入 [Isaac 实时相机和本次任务 MP4 回放](prototypes/a3/README.md)，支持播放、拖动、全屏和下载。张茗博在 `f77e221` 上完成[八场工作站自动测试](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/48)，含重绑后恢复画面。缺输入时仅显示静态观测。
- [x] Z5 在 `ef254a0` 的新版家庭端完成[自动八场](docs/assignment-3/evidence/zhang/final-ef254a0/web-check/cases.csv)与[张茗博本人 A → C → B](docs/assignment-3/evidence/zhang/final-ef254a0/web-joint/cases.csv)。核对 104 条回放事件、[13 个停稳窗口](docs/assignment-3/evidence/zhang/final-ef254a0/web-joint/stops.csv)、T08、播放、拖动、全屏和同任务下载。
- [x] Z5–Z6 [重启、相机断流与网页重绑](docs/assignment-3/evidence/zhang/final-ef254a0/restart.json)、[软件 D 和 C](docs/assignment-3/evidence/zhang/final-ef254a0/software.json)及[备份离线试播](docs/assignment-3/evidence/zhang/final-ef254a0/offline-left.json)已复测。[脱敏包、索引、校验和失败记录](docs/assignment-3/evidence/zhang/final-ef254a0/README.md)
- [x] Z5 完成[整件双轮和五场异常](docs/assignment-3/evidence/zhang/final-ef254a0/README.md)。复核[原袖口](docs/assignment-3/evidence/zhang/final-ef254a0/fold-check/B-cuff.csv)、[图龄与求助](docs/assignment-3/evidence/zhang/final-ef254a0/camera-controls.json)、[历史重开](docs/assignment-3/evidence/zhang/final-ef254a0/reopened.json)和[同配置复现](docs/assignment-3/evidence/zhang/final-ef254a0/t16/comparison.json)。超限、失联和中断样本单独留存。
- [x] Z6 完成[解盲与逐窗核对](docs/assignment-3/evidence/zhang/live-1217.md#解盲与判读分歧)。按[胡知鱼的复核表](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/blob/8124e324a096ea13daf49a631e6acf72a30ff9d3/docs/assignment-3/evidence/hu/review-1216/README.md#L9-L92)单列 7 个计划松手窗。45 个预期持有窗从初判的持有 31、未持有 11、不确定 3，调整为[持有 28、未持有 11、不确定 6](docs/assignment-3/evidence/zhang/rechecked-1217.json)。复核时已知动作和交叉统计，不计作独立盲评。
- [x] Z6 工作站预热并完成[两段离线试播](docs/assignment-3/evidence/zhang/offline-1217.json)。课堂设备与投影另按 12/21 现场检查。
- [x] Z7 按 [#50 回执](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/50#issuecomment-7864134940) 要求，[移除重复课堂安排](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/51)，保留开发记录、复现命令、原始素材和校验数据。
- [x] Z7 更新[部署图](docs/assignment-3/evidence/zhang/deployment.svg)和[第 5、7 项生产计划与风险](docs/assignment-3/evidence/zhang/report.md)，从[空目录复跑候选版](docs/assignment-3/evidence/zhang/review-1217.md#指定提交复验)。
- [ ] Z7 展示后按课堂反馈补测，最终封版从空目录再次核验该版交付。

### 课堂阶段 · 胡知鱼

- [x] H1–H4 完成五个页面、接管与归还流程、权限提示、断线恢复和只读回放。[交互流程](docs/assignment-3/evidence/hu/flow.svg)
- [x] H5 接入任务核心，验证重复请求、空查询和设备不支持调整时的按钮状态。[合并记录](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/38)
- [x] H6 完成 [100 次自动交互计时](docs/assignment-3/evidence/hu/timing.json)，写好[首次使用走查方案](docs/assignment-3/evidence/hu/walkthrough.md)。
- [x] H6 完成[九页幻灯初稿](docs/assignment-3/evidence/hu/Group3_A3_Demo.pptx)、讲稿和[报告分稿](docs/assignment-3/evidence/hu/report.md)。
- [x] H6 整理 [U01 首次试用](docs/assignment-3/evidence/hu/feedback-1216/U01.md)和 [U02 窄屏复测](docs/assignment-3/evidence/hu/feedback-1216/U02.md)，改进启动提示与回放事件名称。
- [x] H6 收到匿名图窗和两批整件终态，冻结 AI 初判并完成[辅助复算](docs/assignment-3/evidence/hu/handoff-1216/README.md)（含判读结果，独立判读前请勿打开）。
- [x] H5 核对[四场软件任务及工作站自动记录](docs/assignment-3/evidence/hu/verification-1217.md)。软件端 12 条请求、294 条回放事件与后台一致。工作站 A、C、B 三场另核启动和终止请求。
- [x] H6 完成 [U03 首次试用及 U01、U02 改版复测](docs/assignment-3/evidence/hu/feedback-1216/follow-up.md)。首次使用者按 U01、U03 统计，2/2 独立启动，1/2 现场识别回执。
- [x] H6 提交 [P3、P4 审核与复核记录](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/42)。45 个预期持有窗复核后为持有 28、未持有 11、不确定 6，另列 7 个计划松手窗。P4 两批分别为 0/12、9/12。[手填记录和辅助判读](docs/assignment-3/evidence/hu/evaluation.md)分列，全表未在解盲前冻结，不能算独立盲评。
- [x] H6 按工作站实测、P3 复核、P4 质量和用户复测更新[九页幻灯与讲稿](docs/assignment-3/evidence/hu/presentation.md)，本机离线试播两段实录。
- [x] H7 更新[第 8、9 项](docs/assignment-3/evidence/hu/report.md#8-ai-tools-reflection)，列出工具使用、失误、复验和三人分工。
- [x] H1–H6 [家庭端重设计 #49](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/49) 已合并。完成首页与摆放指引、实时画面区、停稳与接管提示、本次回放、历史筛选和窄屏操作。软件与隔离相机数据已验证。
- [x] H6 提供[新版 T08 离线回归](tools/simulation/a3/check_t08_home.py)，[主线复跑](docs/assignment-3/evidence/ma/home-71468ca.md)旧版人工 3 场、自动 8 场均通过。
- [x] H1–H6 [统一首页、任务操作和记录回看页面](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/52/files)。更新[摆放指引](prototypes/a3/README.md#家庭端入口)和[浏览器测试](tests/a3_ui/browser.py)，验证返回顶部后焦点回到叠衣入口。
- [ ] H6 独立复核 [`66151f2` 人工三场](docs/assignment-3/evidence/zhang/joint-66151f2/t08-edge.json)，登记版本和判读结论。无需操作 Isaac。
- [ ] H6–H7 核对三人贡献和工具使用记录。
- [ ] H6–H7 下载并核对课前上传文件和回执，记录课堂问答与后续修改。

### 课堂阶段 · 共同交接与截止时间

以下均为上海时间。组内倒排按 12/21 13:30 开课计算，上台时间随前一组进度。

- [x] **12/16 18:00 前 · 已提前交付**　三份独立版本已合入主线，含启动命令、测试记录和异常样例。[核心](docs/assignment-3/evidence/ma/run.md) · [执行端](docs/assignment-3/evidence/zhang/run.md) · [控制台](docs/assignment-3/evidence/hu/run.md)
- [x] **12/17 工作站联调**　张完成指定版 A → C → B 实操及回放核对，[同轮脱敏记录](docs/assignment-3/evidence/zhang/joint-66151f2/README.md)通过离线校验。
- [x] **12/18 主线回归**　合并 #47、#48 后运行 `python -m unittest discover -s tests`，451 项通过。最终演示版工作站复跑和计时排练单列。
- [x] **12/18 新版家庭端**　[#49](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/49) 已合入，合并点及验收脚本修正后的干净副本各通过 [453 项测试](docs/assignment-3/evidence/ma/home-71468ca.md)。历史回放验证不增加仿真试次。
- [ ] **12/18 13:30 前**　各自核对一页实验记录、可编辑图源和 AI 开发迭代的交付位置。
- [x] **12/18 T08 · 张茗博**　核对[三场结果页和回放页](docs/assignment-3/evidence/zhang/joint-66151f2/README.md#t08-质量缺测)，质量缺测均显示“未评估”。
- [ ] **T08 · 胡知鱼**　补记 [`66151f2` 人工三场](docs/assignment-3/evidence/zhang/joint-66151f2/t08-edge.json)的个人判读结论。自动回归结果已单独登记。
- [ ] **三人贡献确认**　胡汇总[第 8、9 项](docs/assignment-3/evidence/hu/report.md)，三人分别确认工具使用、个人贡献、版本和日期。
- [x] **排练前 · 张茗博**　[新版工作站联调与交接](docs/assignment-3/evidence/zhang/final-ef254a0/README.md)。同一版本自动八场、人工三场，备份已在本机 Edge 离线全屏播放。教室投影待现场检查。
- [x] **12/19 主线复核 · 马祥珲**　[#50](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/50) 合并后复跑 `python -m unittest discover -s tests`。495 项通过。另核对 [12/18 整件](docs/assignment-3/evidence/zhang/whole-1218/)、[重启](docs/assignment-3/evidence/zhang/final-b6ec7f5/)、[旧版对照](docs/assignment-3/evidence/zhang/final-f7de19c/)和[本轮实测](docs/assignment-3/evidence/zhang/final-ef254a0/)。
- [x] **12/19 合并复验**　[#51](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/51#pullrequestreview-6422897117) 合并点通过 495 项自动测试和上述四套离线核验。工作站 83 项文件校验通过，只有说明文档的校验值变更。
- [x] **12/20 主线复验**　[#52 合并后](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/a996ac602bee16cff3a76e4b7d7359f549aa0e89)，495 项单元测试与 [Edge A–D 操作测试](tests/a3_ui/browser.py)通过。[T08](tools/simulation/a3/check_t08_home.py) 只读复核 3 场人工记录和 8 场自动记录，控制请求为 0。[整件回看](tests/a3_ui/fold_history.py) 18 组测试通过。
- [x] **12/20 展示材料**　[正式课件和五段录像](docs/assignment-3/presentation.md#课前文件核对)已核对，独立视频与内嵌版本逐份一致。PowerPoint 放映已试播。解压后在 Windows 桌面端和 Edge 复测了正常启动、再叠一件、接管与交还、记录回看和停稳超时。
- [ ] **三人排练**　现场操作和备用录像各计时一轮，每轮 12 分钟含问答。分别记录实测用时和切换问题。
- [ ] **12/20 13:30 前（组内目标）**　马祥珲上传 1 份 PPTX、5 段 MP4 到 Canvas，保存回执。
- [ ] **上传后复核**　胡知鱼[下载并核对文件、权限和回执](docs/assignment-3/evidence/hu/verification-1217.md)。本组场次开始前完成课前提交。
- [ ] **12/21 13:30 开课**　全员提前到场。马祥珲组织教室投影、点播和切屏实测，第二组结束后上台。
- [ ] **展示后 24 小时内**　胡记录老师原话与问答，三人认领调整项，12/30 前补齐修改理由和复测证据。
- [ ] **12/31 17:00 内部封版**　张从空目录复跑，马合稿打包并提交，胡复核隐私、文件和回执。**官方截止 2027/01/01 19:00。**

</details>

[老师反馈与设计修订](docs/design/presentation-feedback.md) · [A2 诊断能力边界](docs/design/pre-current-runtime-contract.md) · [仿真环境约定](docs/research/shared-simulation-workflow.md) · [合成样例自检](docs/assignment-3/starter.py)

<details>
<summary>历史记录 · Assignment 2 课堂准备、旧版演讲安排和研究进度（2026 年 11 月）</summary>

**PR30 / PR31 / PR32已审合并，当前新包的数值复核已完成。** 四个原始ZIP共801,546,907字节、228个内部文件核验通过；用完整RGB和checkpoint重算A 465次、B 493次记录调用（含1次前检刷新），判定字段一致。本机205项软件测试通过。[独立审阅与重算证据](docs/reviews/pr30-31-review.md) · [团队原始材料下载](docs/research/zhangmingbo/shared-pre-artifacts-20261109/README.md)

**已实际运行正常A、告警恢复B和缺包求助C。** B由RGB告警触发五步宏，宏后13份几何报告包含12次预热与1份HELD，之后建立新代次基线并进行23次接续检查，最终区域2002/2048。恢复接续依赖声明的仿真内部几何。胡已交最新案例判读及可见分离区间，新增两条正常性的独立技术审核也已通过PR32验收；统计效果、正式质量和产品停车保留各自验收。[当前设计和时序](docs/design/pre-current-runtime-contract.md) · [ADR-MA-007](docs/design/decisions/ADR-MA-007-phase-conditioned-detection-and-verified-continuation.md) · [案例表](docs/design/hu-abc-case-review.md)

**当前优先课程Pre，研究训练暂缓。** 中文精简课堂版已更新为12页，其中正文9页、备份3页，配套讲稿与嵌入视频已同步；实际设备检查、三人计时、上传和课堂反馈由张统筹，马终审技术。当前任务与历史研究计划分别见[组长剩余清单](docs/research/ma-remaining-checklist.md)和[第一阶段计划](docs/first-stage-plan.md)。

**当前中文版展示文件：** [可编辑PPTX](docs/design/slides/Group3_Assignment2_Design_Pre.pptx) · [静态PDF](docs/design/slides/Group3_Assignment2_Design_Pre.pdf) · [Word逐页讲稿](docs/design/slides/Group3_Assignment2_Design_Pre_Script.docx) · [讲稿Markdown](docs/design/slides/Group3_Assignment2_Design_Pre_Script.md) · [播放与问答](docs/design/slides/Group3_Assignment2_Design_Pre_QA.md)。胡第1—3页78秒，张第4—5页75秒，马第6—9页165秒，另留42秒交接；第8页直接播放28.95秒B视频，计入该页50秒预算。张继续维护最终版，三人实际排练及Canvas回执未登记完成。

**第三组尚未展示，已改到下周。** 组长11月9日确认改期；原公告下周场次为11月16日13:30–15:05，具体安排以老师最新通知为准。最终截止仍为11月20日19:00。[改期来源与影响](docs/course/assignment-2/presentation-reschedule-20261109.md)

**模型与个人确认补充：** [诊断类/交互及产品映射](docs/design/models/pre-diagnostic-models.md)已明确1次请求、1次宏接受、5项操作和61条SDK派发的层级，并对13份预热/持有报告和双日志刷新去重进行了源绑定复核。马已本人确认理解核心设计、认可个人贡献并练过旧版个人讲解；新版页序和分段须再练，全组计时、课堂展示及回执另行登记。[个人确认范围](docs/design/ma-owner-confirmation-20261109.md)

同济大学《系统分析与设计》课程第三组项目。

面向仿真环境的机器人叠衣系统，覆盖失败检测、自主恢复、人工协助与任务结果回放。

## 当时进度

已完成选题、软件需求规格说明（SRS）、九张可编辑系统模型和五屏界面原型。
胡知鱼分工已有可操作测试桩原型、需求追踪、数据规范、用户走查材料和英文 Design 工作稿，具体证据与待办见 [Design 交付状态](docs/design/delivery-status.md)。
已收到并复核双臂运行时 I/O、可见仿真 RGB、完整正常折叠取景、投影检查、组件停止与初态重置诊断。马祥珲已完成组件记录、动作前492维输入、后续执行片段与停止证据的离线接入；系统模型源已整合。PR #15/#18/#20/#21已合并：五条衣物轨迹1051帧/946派发已实际接入，两个完整Fold Tops结局已独立复算；完整恢复宏编码、序列评分训练/推理原型及独立试次描述已实现，91项Python测试通过。真实恢复监督训练、强基线/校准与产品闭环仍待完成；界面原型仍不连接机器人或云服务。

**追加 #22：** 指尖近景补采三条试次已核验合并，408帧/448派发也已接入；合计1459帧/1394条底层派发输入（不是1394个恢复样本）。肩/下摆均值与接触几何标签为待审核提案；移动近景与固定视角分开记录。[最新算法进展](docs/research/garment-algorithm-progress.md)

当前执行计划为 **[第一阶段：研究问题验证与系统设计](docs/first-stage-plan.md)**。
本阶段同时推进 2025—2026 年相关工作、research gap 诊断、仿真最小验证和课程 Design，按任务依赖与证据验收推进。
计划已依据 Assignment 2 正式 PDF 与 Canvas 页面更新；已形成马祥珲的研究/AI设计成果及可运行离线诊断工具，组件与正常流程已有实测，恢复研究实验、产品闭环与全组设计定稿仍待完成。

**仿真安排已确认：马祥珲已在张茗博电脑上复跑，基础复跑事项关闭。后续仿真、采集及恢复闭环实验统一在张茗博电脑运行，不要求组长电脑安装或换机重跑。** 详见[共享仿真执行安排](docs/research/shared-simulation-workflow.md)；真实接口、停止和恢复实验继续分别验收。

**第三组展示已调至下周，尚未展示。** 原公告下周场次为2026-11-16 13:30–15:05，具体安排以老师最新通知为准；每组6分钟、全员出席、所属场次开始前上传Slides。当前优先整合三架构、关键决策及理由、重要交互、需求变化与开放问题，见 **[展示计划、三人分工与验收](docs/design/presentation-plan.md)**。

**Pre 总负责人现为张茗博：整组 PPTX/PDF、完整逐页演讲稿与三人交接、备份问答、排练计时、课前 Canvas 上传核对和课堂反馈原始记录均由张茗博统筹。马祥珲终审核心技术事实；胡知鱼交 UI/需求变化素材并负责后续报告变更追踪。讲解仍按胡→张→马分段，三人均到场。** 具体交付和公告逐条覆盖见[展示计划](docs/design/presentation-plan.md)。

**Assignment 2最终截止仍为2026-11-20 19:00。** 展示后纳入实际课堂反馈，完成 **[九项正式交付与验收清单](docs/assignment-2-checklist.md)**；完整训练和研究诊断不是本次展示的前置条件。

</details>

## A1 / A2 资料导航

| 路径 | 内容 |
| --- | --- |
| [最终 SRS 提交目录](submissions/assignment-1/Group3_Assignment1_SRS/) | 英文 PDF 与九页可编辑 Draw.io 模型，保留课程提交命名 |
| [英文 Word 源文件](docs/requirements/SRS_EN.docx) | 继续编辑需求文档的有效源文件 |
| [选题说明](docs/idea/Idea_Submission_EN.pdf) | Idea Submission，记录选题背景；范围以最新 SRS 为准 |
| [界面原型](prototypes/ui/index.html) | 用浏览器打开即可查看五个界面 |
| [Design 英文工作稿](docs/design/system-design.md) | 九项报告章节及待团队确认的内容 |
| [交互设计与复验](docs/design/interaction-design.md) | 五屏流程、测试桩操作与异常路径 |
| [需求变更](docs/design/requirements-changes.md) / [追踪表](docs/design/traceability.md) | 英文 SRS 基线、待审建议及 30 项需求与 18 项测试 |
| [记录与评价规范](docs/design/data-design.md) | 标签、分母、数据划分与空白案例模板 |
| [用户走查](docs/design/user-walkthrough.md) | 主持流程、参与者任务与匿名记录，实际走查待补 |
| [Design 交付状态](docs/design/delivery-status.md) | 九项证据、缺项、复核人与交接 |
| [协作约定](CONTRIBUTING.md) | 分工、分支和证据记录要求 |
| [第一阶段详细计划](docs/first-stage-plan.md) | 近期论文、候选问题、三人任务、Design 交付、依赖与完成标准 |
| [马祥珲第一阶段成果](docs/research/ma-task-workbook.md) | 四篇精读、比较、问题卡、实验协议、AI详细设计及课程材料；待本人/团队评审，实验未执行 |
| [研究工具运行说明](docs/research/execution-guide.md) | 数据校验/分组、B0–B4离线基线、统计、评分诊断、门禁子集和资源估算；无仿真依赖 |
| [张茗博环境与文献成果](docs/research/zhangmingbo/README.md) | 已审查合并的三篇笔记、Isaac Sim 4.5 / DexGarmentLab可行性和历史复现记录 |
| [张茗博交接与后续待办](docs/research/zhangmingbo/handoff-tasks.md) | 最小交接包H01–H05、后续仿真/控制任务、课程Design职责、提交位置与验收标准 |
| [马祥珲数据接入进展](docs/research/ma-data-intake-progress.md) | 两条正常轨迹153帧已实际校验；数值导出、阶段内历史、环境及恢复实验剩余输入 |
| [PR #6/#7审查与数据接收](docs/reviews/pr6-7-handoff-review.md) | 架构素材已合并，两个正常数据包153帧已实际校验；80/81关闭，环境/profile/恢复数据仍待完成 |
| [三架构展示素材](docs/design/architecture-presentation-draft.md) | 张茗博的逻辑/部署图源、技术取舍、交互及135秒讲解候选稿，待整合Slides |
| [马祥珲两页展示素材](docs/design/ma-presentation-materials.md) | 可编辑SVG/PNG核心图和风险图，中英讲解、决策对比与答辩问答 |
| [153帧真实观测编码](docs/research/normal-observation-integration.md) | 固定RGB/关节/历史编码已运行、真实预览和可复跑入口；无恢复标签或科研结论 |
| [评分与并发契约澄清](docs/design/contract-clarifications.md) | 后续成功/整试次指标、旧代不可用计数及adapter代次屏障的精确定义 |
| [PR #8固定环境准备审查](docs/reviews/pr8-environment-review.md) | 固定源码/依赖/资产材料已补齐；换机部署不再是当前任务，真实控制与恢复待验证 |
| [仿真接入与审查结论](docs/research/dex-integration-plan.md) | 平台已选定，组长确认同机复跑完成；继续验证在线来源、真实接口及恢复数据 |
| [动作前因果输入接入](docs/research/preaction-integration-progress.md) | PR #12/#13已合并；492维输入、后续片段和原始字节交接已验证；失败/恢复标签仍缺 |
| [真实衣物输入与核心算法进展](docs/research/garment-algorithm-progress.md) | 946条因果输入、17维恢复宏、序列评分训练/推理和独立试次工具；真实训练标签仍待审核 |
| [共享配置与代理监督协议](docs/research/shared-context-and-proxy-protocol.md) | 冻结共享头、首条自动数值代理样本、五种对照和固定先导采集，不修改原始标签 |
| [先导采集配置](configs/research/pilot-macro-collection-v1.json) | 一轮5个宏偏置位置，保留全部试次/失败/未知；不是充分训练或统计规模 |
| [恢复评分训练样本契约](docs/research/recovery-sample-contract.md) | 同次预决策宏计划/上下文/执行/结局、划分与审核要求，拒绝低层派发冒充恢复样本 |
| [PR #15/#18/#20/#21最新审阅](docs/reviews/pr15-18-20-review.md) | 四PR已合并，七包指纹/两次点云评分与UI实测核验；91项软件测试通过 |
| [PR #11–#16历史审查](docs/reviews/pr11-16-readiness.md) | 控制/课程/动作前输入成果已合并，保留当时快照；原始字节/快照问题现已解决，当前以#15/#18/#20审阅为准 |
| [不可比中段的分块先导方案](docs/research/blocked-trial-pilot-plan.md) | 区分实际试次与同根候选池，处理遗留效应和失败标签边界，不生成虚构研究结论 |
| [运行时动作／观测接入](docs/research/runtime-component-integration.md) | 实测 60 通道、历史／候选编码、停止复算及动作后 RGB 防泄漏；本批已运行 |
| [实测输入与分支有效性决定](docs/design/decisions/ADR-MA-005-measured-input-and-branch-validity.md) | 重置误差的实验影响、后备设计、记录细化与局部分母决定 |
| [马祥珲最终剩余清单](docs/research/ma-remaining-checklist.md) | 已完成项、真实环境/数据阻塞、队友最小交付与个人/课程事项 |
| [Assignment 2 要求与验收](docs/assignment-2-checklist.md) | 九项交付、三人分工、展示/反馈、词数与打包检查 |
| [第三组课堂展示执行计划](docs/design/presentation-plan.md) | 已确认场次、课前上传、三人素材与讲解分配、六页建议结构及验收 |
| [展示上传与反馈记录](docs/design/presentation-feedback.md) | 实际排练、Canvas回执、全员展示及反馈修订的待办/证据登记 |
| [用户截图保存索引](docs/course/user-screenshot-index.md) | 本次及历史课程要求原图、其他可访问历史截图的本地归档与校验索引 |
| [老师新展示公告](docs/course/assignment-2/presentation-announcement.md) | 原始截图与排期、6分钟和展示内容要求的准确摘录 |
| [Assignment 2 官方说明](docs/course/assignment-2/System%20Analysis%20%26%20Design%20Assignment_2.pdf) | 原要求 PDF；本地作业目录同时保留 |
| [项目路线图](docs/roadmap.md) | 第一阶段与 SRS G1—G4 的关系及后续验收 |

Draw.io 模型是系统图的编辑源。修改后需同步 Word 和最终 PDF。
英文 SRS 是当前需求基线；历史中文版未跟随最新英文修订，不作为当前基线。

## 项目范围

当前按[成衣折叠工位的边界](docs/assignment-3/station/README.md)重构。在固定款式的仿真场景中完成整件折叠、指定滑落纠偏与质量检查。手动调整和交还只在支持该能力的演练环境验证。上游自主展平、连续产线、自动包装和实体部署不计入当前已实现范围。

## 本地历史归档

旧提交、压缩包、中文版、审阅报告、生成工具链与渲染截图保存在课程目录的
`archive/2026-11-02-initial-organization/`，不上传 Git。
课程课件继续保留在课程目录。迁移及校验记录同样保存在本地归档内。
