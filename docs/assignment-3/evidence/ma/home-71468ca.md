# 新版家庭端合并后回归 · 12/18

[家庭端合并点 `71468ca`](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/71468ca928377ab7ad44be8b0594efb6e8f901bf) · [更新后的验收脚本 `3022da9`](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/commit/3022da9c15e4da04f94c58290b5118accf19d71a) · [下一轮工作站任务书](../../zhang-final-integration.md)

本机验证软件路径与已归档数据，本轮新增 Isaac 试次为 **0**。Edge 149.0.4022.98，浏览器脚本使用 Python 3.12.14。下列结果不能代替工作站画面、真人首次使用测试、排练或课堂设备签认。

## 合并版

| 执行项 | 结果 |
|---|---|
| `python -B -m unittest discover -s tests` | 453 项通过 |
| `python -B -m tests.a3_ui.browser --out <新目录> --trials 20` | 软件 A–D、相机测试数据、横屏、停稳警示和 5 类调整权限负例通过。100 次自动交互，回执 P95 为 5.8 ms，页面变化 P95 为 20.0 ms。只计本机软件交互 |
| `python -B -m tests.a3_ui.combined <新文件.json>` | 软件 B 先拒绝未准备的启动，再接受有效启动，回放 98 条事件 |
| `python -B -m tools.simulation.a3.check_t08_home` | 用新版页面只读检查 `66151f2` 的人工 3 场和自动 8 场，结果与回放六项一致，整件质量均为“未评估”，未产生控制请求 |

## 交付脚本兼容性

旧 [check_web.py](check_web.py) 在首页直接等待 `#START:enabled`，12 秒后报告按钮隐藏。[交付程序](../../../../tools/simulation/a3/check_delivery.ps1) 因此会在 Edge 步骤退出。`3022da9` 单独更新软件验收入口，先点击“进入叠衣”，再确认准备页没有创建任务。保留原有启动、权限、异常和回放断言。产品代码与合并点相同。

从 `3022da9` 新克隆的干净副本独立执行以下检查，结束时工作树无改动。

- 全量仍为 453 项。交付程序选用的核心 121、适配器 104、界面与网关 21 项均通过，属于全量测试的子集。`python -S -m tools.simulation.a3.review_live` 通过旧包核验，`check_contract.py` 的软件 A、B、C 实派为 3、4、0。
- `python docs/assignment-3/evidence/ma/check_web.py --out <新文件.json>` 通过 8 个中断用例、128 个时点与下表四场。C 故意不给停稳证明，按预期锁定。D 为软件人工交还。事件数按当次实录列出，复跑可能随暂停时机改变。
- 再跑一次 `check_t08_home`，历史人工 3 场、自动 8 场的结果与只读回放均一致，控制请求 0。原始采集和页面版本分别核对。
- `node tests/a3_adapter/offline.cjs <旧片目录> <新文件.json> --software` 校验两段历史备份的 SHA-256 并在离线 Edge 读完。A3-ABC 19.2 秒、A3-P4-IPC 24 秒，均为 1280 × 720，本机软件解码各丢 0 帧。

| 软件场景 | 终态 | 停稳 | 事件 |
|---|---|---|---|
| A 暂停后刷新、终止 | TERMINATED | CONFIRMED | 32 |
| B 恢复 | COMPLETED | CONFIRMED | 98 |
| C 只有回执 | FAILED | UNCONFIRMED | 7 |
| D 两次交还 | COMPLETED | CONFIRMED | 118 |

尚待在授权工作站运行完整 `check_delivery.ps1`、`web-joint` 和独立 `web` 会话。软件和历史包的数字均不填入这一轮实测。
