# 接口与异常文案对照

**保持现有接口。** 以下字段取自 [任务服务](../../../a3/core/runtime.py)、[本机网关](../../../a3/gateway/server.py)和[整件页面](../../../prototypes/a3/fold.js)。现有功能以 c125e62 为准，分支从最新 main 建立。无需新增工业账号、订单服务或输送带命令。

## 启动、相机和回放

| 环节 | 程序取值与约束 |
| --- | --- |
| 角色 | 工位操作员沿用 HOUSEHOLD。MAINTAINER 只看现有维护信息，不获得作业控制或任意历史读取权限。 |
| 场景 | 整件界面要求 view.source 为 simulation 且 task_scope 为 whole_garment。synthetic 标成“操作演练”，局部诊断单列，历史回放只读。 |
| 操作 | /api/v1/snapshot 返回的 view.allowed 决定操作权限。START 的 payload 仅传 profile_version 和布尔值 prepared。QUEUED 只表示已排队。 |
| 身份 | START 与 CANCEL_START 的 task_id、control_generation 均为 null。取消时 payload 带原启动请求号。后续控制带当前 task_id 与 control_generation。同一请求重试复用幂等键，刷新与切页不重发命令。 |
| 相机 | camera/latest 以 X-Task 匹配准备画面 preview 或当前完整任务号，以 X-Frame 区分帧。204 仅表示无新帧。旧任务迟到的图像要丢弃。 |
| 归档 | tasks/{id}/record 与 tasks/{id}/video 对同一任务。等待录像时显示“录像准备中”，确无文件显示“本次无录像”，仍可查事件。 |
| 测量 | 只有当前整件作业完成、停稳、fold_sampling 为真、quality_reason 为 NO_REVIEW 且尚未判分时才显示采样中。已判分但缺明细保留原结论。 |

整件适配器 isaac-fold/1 不提供 ADJUST。暂停后以 RESUME 或 ASK_HELP 许可为准。演练中即便已接管，也要同时具备 ADJUST 许可与 realign 能力才可发送调整。

## 故障用语按原因选择

| 信号 | 操作员文案 |
| --- | --- |
| GRASP_SENSOR_UNAVAILABLE | 缺少抓持检测输入，无法确认衣物是否夹稳。 |
| MATERIAL_TRACKING_UNAVAILABLE | 衣料位置追踪中断，无法核对原袖口。 |
| ORIGINAL_CUFF_UNCONFIRMED | 无法确认夹住的是原袖口。 |
| GRASP_EVIDENCE_INVALID | 抓持信息异常，请复核本次作业。 |
| THREE_UNUSABLE | 连续三次未能完成判断，已请求协助。 |
| REST_TIMEOUT | 停稳确认超时，请勿触碰衣物。 |

**三个连接分别判断。** 相机中断提示“画面暂未更新”，保留最后一帧和来源。会话中断提示“重新连接原作业”，重新绑定后按许可继续或终止。设备失联锁定控制。仅凭停止应答或静止画面都不能判定停稳。
