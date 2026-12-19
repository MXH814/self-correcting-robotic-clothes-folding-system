# 张茗博｜仿真执行与停稳证据

2026-12-19 · 第三组 · [组长任务书](../../zhang.md) · [运行说明](run.md) · [第 2–5、7 项合稿](report.md) · [讲解与反思](defense.md) · [可编辑部署图](deployment.svg)

**[课堂讲解](defense.md) · [现场操作与备份](run.md)**　[组长复审](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/pull/50#pullrequestreview-6422445087)已通过 `3daaf24`。演示机运行版仍为 `ef254a0`。按 1:45–3:50 和 6:50–7:55 两段定位，区分人工左袖、合成软件和自动整件。

**[12 月 19 日第二次复审 · ef254a0](final-ef254a0/README.md)**　当前工作站版本。左袖[自动八场](final-ef254a0/web-check/cases.csv)、[张茗博本人三场](final-ef254a0/web-joint/cases.csv)、整件双轮与[异常五场](final-ef254a0/fold-stress/results.json)分别登记。[图龄正反例](final-ef254a0/camera-controls.json) · [重开页面](final-ef254a0/reopened.json) · [T16 对比](final-ef254a0/t16/landmarks.csv) · [历史掉线](final-ef254a0/disconnect-e7c11538.json) · [复核入口](final-ef254a0/check.py) · [本机备份清单](final-ef254a0/media-packages.json)

**[12 月 19 日第一次复审 · f7de19c（历史）](final-f7de19c/README.md)**　新版左袖自动八场、人工 A → C → B 与整件三场、五项异常各自留档。两轮整件 B 均记录原袖口抬升，末态分别为合格和不合格。可对照[袖口轨迹](final-f7de19c/fold-check/B-cuff.csv)、[重开对照](final-f7de19c/reopened.json)和[复核脚本](final-f7de19c/check.py)。

**[12 月 18 日新版家庭端交接 b6ec7f5](final-b6ec7f5/README.md)**　左袖自动八场和张茗博操作的三场分别导出，可从[自动包](final-b6ec7f5/web-check/records.zip)与[人工包](final-b6ec7f5/web-joint/records.zip)离线核验。含结果页与回放、下载、重启、软件交还和[课堂备份清单](final-b6ec7f5/media-packages.json)。实录不入仓。

**[12 月 18 日整件折叠与实测质量](whole-1218/README.md)**　使用单件 TCLC_018 和双臂仿真接触垫。页面提供实时相机、本轮回放和八地标测量。[同版记录及录像哈希](whole-1218/b6ec7f5/results.json)可用[离线脚本](whole-1218/recheck.py)核对。自动测试与下方左袖人工联调分别记录。

**[独立人工联调 66151f2](joint-66151f2/README.md)**　张茗博逐场操作 A → C → B 并核对回放。三场任务、停稳、回放和脱敏原件见[索引](joint-66151f2/index.json)与[交接包](joint-66151f2/records.zip)。首轮中断单独保留。

**[指定版 66151f2 实验卡与 T08 复核](precheck-66151f2/README.md)**　含八场自动预验、A → C → B 明细、13 个停稳窗口、网页质量缺测对照和文件校验值。人工轮另见[工作站独立联调](review-1217.md#工作站独立联调)。

**[12 月 17 日修复后交接与现场操作](review-1217.md)**　网页经 Engine 在线驱动隔离 Isaac 左袖。见[八项实测索引](live-1217-bf17687.json)、[离线复核包](live-1217-bf17687.zip)、[终止与版本核验](review-1217.md#联调记录验收)、[解盲与分歧](live-1217.md#解盲与判读分歧)、[复核统计](rechecked-1217.json)、[离线播放记录](offline-1217.json)。人工调整、整件在线控制和正式成功率不在本轮范围。下列旧版结论按实验日期保留。

## 12 月 16 日交接

**[整件复测及逐项核验](pad/README.md)**　新增独立的简化抓持批次 `166bd22`。按原八地标与阈值复算，[预检 9/12 通过](pad/p4-precheck.json)，[查看十二次终态](pad/endpoints.png)。正常 6/6、固定重抓 3/3 通过，另 3 次关闭恢复后求助。原灵巧手批次及两部视频保持原样。两轮均待独立复核。

**[工作站实测、交接顺序与复现](workstation-1216.md)**　[跨进程停车记录](ipc.json)覆盖启动 1/1、运动中 8/8，最慢 858.701 ms。[P4 冻结计划](p4-plan.json)完成 6 对、12 次，见[汇总输入](p4-runs.json)及[复核](p4-checks.json)。9 次走完动作，3 次求助。候选地标预检 12 次均未达标，独立质量待评。网页到 Isaac 仍锁定。52 张盲判图、整件复核材料、原始记录及两部视频可从 [GitHub Release](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/releases/tag/zhang-a3-workstation-20261216) 下载。请先独立评判，后查看含分组信息的文件。

## 12 月 14 日交接清单

| 接收方 | 材料 | 使用方式 |
|---|---|---|
| 马祥珲 | [接口实测样例](software.json) · [适配器](../../../../a3/adapter/) · [测试](../../../../tests/a3_adapter/) | 主线 6a2c790，软件复测 b9238b0（zhang-gate/2）。核对 F 和 F-mismatch 的 resume_check、B/C 反馈、7 组停稳证据与 joint_checks |
| 马祥珲 | [批次索引](trials.csv) · [新窗口与原始指纹](combined-trials.json) · [历史对照](p3-replay.json) | P01–P06 顺序以 start_wall_s 为准，CSV 按名称排列。15 条均为独立诊断编号，禁止直接写入冻结的正式试次表 |
| 胡知鱼 | [视频时间和观测编号](A3-ABC.json) · [观测与复核工具](../../../../tools/simulation/a3/review.py) | 工作站授权共享 A3-ABC.mp4 与 blind 目录。52 张新盲判图逐行从左到右，每张 8 次读帧。仅给 blind 文件夹，回收后再按 key.json 对齐，7 个计划释放单列 |
| 演示机 | [启动尝试](startup.json) · [无衣料计时](cpu-stop.json) · [带衣料计时](combined-stop.json) | CPU 实测 4d25efb，完整批次 11c6115。原始目录 cpu03 与 batch05，脚本源字节和哈希保留在本机。新批次总耗时 493.68 s，含启动与退出。不要在台上冷启动 |

## 验收与限制（12 月 14 日基线）

| 项目 | 状态 | 可核验结果与缺口 |
|---|---|---|
| T02 | 部分验证 | 软件端先取观测再派发，改目标、场景变化或过期均拒绝。A 完成左袖短段。缺完整衣物轮廓 IoU、中心误差、最终静止和整任务顺序 |
| T05 | 部分验证 | F 暂停撤销待发，重送与旧代命令均未执行。继续后凭新代次、观测及授权执行一次并终止。F-mismatch 注入右袖观测，返回 STAGE_MISMATCH，保持 PAUSED、无控制权、零派发。网页 A–D 已在隔离副本联调，真实端待测 |
| T07 | 同进程仿真通过 | [复测数据](t07-v2.json)含启动 1/1、运动中 8/8。原版 10 次未通过，分别保留。终态失联拒绝旧证明，人工调整断线为合成测试。12/16 已另测隔离进程间停车，网页接管未验证 |
| T15 | 部分验证 | 可控时钟以 0.25 s 间隔采样，假费率 360 美元/小时，重复预留和超限预留均拒绝，缺价拒绝。2.75 s 结束时 0.275 美元超过模拟上限 0.25，保留超支。未接计费平台 |
| T16 | 部分验证 | 同配置重复 A–F 及 F-mismatch 对比操作与结果，版本冲突、迟到反馈、暂停和恢复中终止单测。固定种子不能复现相同布料初态，八地标偏差与完整非法转移矩阵仍待测 |
| T06 / T08 / T17 | 支持材料 | D 的两次归还及撤权、A/B/C 未评估状态和 12 个局部试次。真实接管、质量 PASS、正式 180 次均未验证 |

## 停稳复核

新版复核见 [run.md](run.md) 的 T07 段。旧版 verify 命令仅检查先前的 15 条衣物诊断与 10 次旧停车记录。两批证据不混算。

## 校验

从根目录执行 `python -m tools.simulation.a3.verify`。已授权工作站另可加入 `--cpu <CPU原始目录> --batch <GPU原始目录>`，用 NumPy 复核初态差、原始关节记录、RGB 文件编号和试次指纹。未提供原始目录时只核库内索引、顺序、计数和历史回放。大文件留在工作站。

**后续交接**　张按[独立联调流程](review-1217.md#工作站独立联调)新建任务，马离线核对，页面异常由胡排查。演示后按真实问题补一组最影响结论的实验，附提问、采纳决定、改动与复测。
