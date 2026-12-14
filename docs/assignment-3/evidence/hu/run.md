# 从空目录复跑家庭控制台

[索引](README.md) · [验证边界](evaluation.md)

## 本机演示

Windows、Python 3.12.9、Edge 159.0.4402.55。服务只用 Python 标准库。使用 Git 克隆，或用支持 UTF-8 文件名和长路径的工具解压。Windows 自带 tar 在本机曾跳过中文录像名。请从仓库根目录启动，不要双击 HTML。

```powershell
python -m a3.gateway --case D --port 8030
```

服务只监听 127.0.0.1。分别用终端打印的 HOUSEHOLD、MAINTAINER 完整链接打开两个独立浏览器上下文。启动密钥只在本进程生效，登录后页面去掉地址片段，令牌保存在当前标签页，会话一小时到期。不要录制终端或分享登录链接。维护视图只读。普通用户共享同一演示家庭，不提供多户注册。Ctrl+C 停止。默认内存库随进程结束清空。

| 复验 | 输入及预期 |
|---|---|
| A | 换成 `--case A`。不勾选直接开始，出现准备失败且无任务号。勾选后启动，点暂停，等确认后继续或终止。刷新不会再发启动 |
| B | 换成 `--case B`。观察正在恢复、复检、继续、完成。结果为重新夹稳且质量未评估。复制任务号，在结果页拖动时间轴、跳转事件和下载脱敏摘要 |
| C | 换成 `--case C`。首次运行缺输入，求助期间不能接管，超时锁定。重启测试进程才能重新演示，切勿在同一任务中补造停稳 |
| D | 按[首页](README.md)顺序操作。可在暂停后断网超过 5 秒，再用原服务的家庭链接登录。只读核对原任务，重新绑定，显式选择继续或协助 |
| E、F | `python -m a3.run --case E` 和 `python -m a3.run --case F` 由脚本注入协助和迟到消息。浏览器用独立补评反例验证 E。F 的迟到注入只在测试端，服务参数本身不执行这两个剧本 |

## 统一入口

```powershell
New-Item -ItemType Directory -Force runs/hu-local | Out-Null
python -m a3.run --serve --case B --port 8031 --db runs/hu-local/demo.sqlite3
```

调用 [serve(engine, host, port)](../../../../a3/gateway/server.py)，由组合入口负责控制循环和隔离评分。单机 FakeEngine 复用核心规则，使用内联计算、内存记录和 50 ms 控制循环。两种入口都不在 HTTP 线程执行 tick。不要把本机数据库提交到仓库。重启后通过家庭页面按任务号查询。CLI 的 fixture-user 与网关的 local-home 不同，不能混用身份查记录。

## 复验命令

```powershell
python docs/assignment-3/starter.py --part ui --case D
# 分别在 Python 3.9 和 3.12 环境中运行下一条命令
python -S -m unittest tests.a3_ui.test_gateway -v
python -m unittest discover -s tests/a3_ui -v
python -m unittest discover -s tests/a3_core
node --check prototypes/a3/app.js

# 下两项另需 Playwright 和已安装的 Edge
python -m pip install playwright
$env:PYTHONPATH = "tests;."
python -m a3_ui.browser --out runs/hu-recheck
python -m a3_ui.combined runs/hu-recheck/combined.json
```

首个浏览器脚本运行 A–D、离线补评、断网和录像，再执行 20 组计时。加 `--trials 0` 可只做功能回归。第二个脚本自动选择端口和临时 SQLite 文件，使用统一入口跑一次拒绝和一次 B。若使用其他平台，将 PYTHONPATH 分隔符改为冒号并选用已安装的浏览器。组合脚本固定使用 Edge。任务号、时间和毫秒值每次不同。

## v1 接口复核

- 兼容 [B 样例](../ma/handoff-B.json) 的 QUEUED、DUPLICATE.original 和局部 HELD。HTTP 仅允许六个请求字段，网关从可信快照补 schema_version 与 source，客户端自带角色、版本或证据一律拒绝。启动时任务和代次均为空，后续向核心交回当前二者。
- `POST /api/v1/session` 用服务端密钥换短期 Bearer 令牌。只允许同源页面。心跳、提交、重绑和退出分别对应 heartbeat、intents、bind、disconnect。浏览器失联即冻结，不补发旧请求。恢复必须重新登录，原任务失联后由核心裁决绑定，绑定本身不启动动作。
- 快照约每 250 ms 读取一次。按游标去重，reset 时清空，任务号相同时核对序号和代次。启动拒绝可使无任务快照的序号重新起算。记录与摘要均先走核心所有权检查。回放停止控制轮询与保活。
- 相同键不同请求、旧代次为 409，字段无效为 422，无效会话为 401，权限拒绝为 403。入队 202 以后的业务失败看快照。C 只有 HALT_ACK 时直接接管为 403。D 首次归还失败码实际为 INSIDE_WORKSPACE_REQUIRED，页面兼容早期样例 RETURN_CHECK_FAILED。
- 登录后，`GET /api/v1/snapshot` 与 `?after=0` 等价。缺少等号、重复键、未知字段、空游标或非法游标均返回 422。
- 页面只支持 `realign`。显示按钮和提交前都要检查 `view.allowed` 包含 `ADJUST`，且 `view.adjustments` 是包含 `realign` 的数组。清单缺失、为空、格式错误或仅含其他调整项时，页面提示无法调整，不发送调整请求。归还控制权单独按 `RETURN` 授权。
- 仿真入口应由马按审核后的配置装配，不能把合成记录改 source 充当仿真。
