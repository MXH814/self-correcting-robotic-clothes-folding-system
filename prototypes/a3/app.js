"use strict";
const $ = id => document.getElementById(id);
const states = {READY:"请确认来料", VALIDATING:"正在检查启动条件", RUNNING:"作业运行中", RECOVERING:"正在检查抓持情况",
  PAUSED:"作业已暂停", WAITING_ASSISTANCE:"需要协助", ASSISTING:"已由人工接管", COMPLETED:"折叠完成",
  FAILED:"作业未完成", TERMINATED:"作业已终止"};
const stops = {CONFIRMED:"已确认停稳", STOPPING:"正在确认停稳", NOT_REQUESTED:"未请求停止",
  REQUEST_ACCEPTED:"已请求停止", UNCONFIRMED:"尚未确认停稳"};
const rights = {NONE:"暂未接管", MANUAL:"由你控制", AUTO:"设备自动控制"};
const stages = {LEFT:"左袖",RIGHT:"右袖",FINISH:"收尾"};
const graspReasons = {
  ORIGINAL_CUFF_UNCONFIRMED:"无法确认夹住的是原袖口",
  MATERIAL_TRACKING_UNAVAILABLE:"衣料位置追踪中断，无法核对原袖口",
  GRASP_SENSOR_UNAVAILABLE:"缺少抓持检测输入，无法确认衣物是否夹稳",
  GRASP_EVIDENCE_INVALID:"抓持信息异常，请复核本次作业"
};
const reasons = {
  PREPARATION_REQUIRED:"准备检查未通过。请确认衣物和台面，仍无法开始时请刷新页面。",
  REST_TIMEOUT:"停稳确认超时，请勿触碰衣物。",
  DISPATCH_EXPIRED:"设备未能及时开始动作。请重新准备衣物。",
  INSIDE_WORKSPACE_REQUIRED:"衣物超出台面范围。请重新接管，调整后再交还。",
  RETURN_CHECK_FAILED:"交还检查未通过。请重新接管并检查衣物位置。",
  MODEL_OR_CALIBRATION_UNAVAILABLE:"暂时无法判断衣物位置，已请求协助。",
  CONFLICT_OR_HOLD_UNCONFIRMED:"无法确认衣袖是否夹稳，已请求协助。",
  SLEEVE_ONLY:"整件上衣还没折完。请终止本次作业。",
  RECHECK_REQUIRED:"正在复查衣袖的位置。", RECOVERY_ACCEPTED:"设备准备重新抓取衣袖。",
  EXECUTING_RECOVERY:"设备正在自行处理，请勿触碰衣物。", HOLD_CHECK_PENDING:"正在检查衣袖是否夹稳。",
  LOCAL_HOLD_ONLY:"衣袖已重新夹稳，整件还需检查。",
  LOG_WRITE_FAILED:"无法保存记录，操作已锁定。请联系维护人员。",
  UI_DISCONNECTED:"连接已中断。请在详情中核对任务号。",
  OLD_GENERATION:"控制权已变化，请查看最新状态。",
  BIND_NOT_PERMITTED:"暂时无法连接。请核对任务号，确认原页面已断开。",
  ACTION_NOT_ALLOWED:"当前无法执行这一步。", TASK_NOT_VISIBLE:"找不到这次作业记录，请核对任务号。",
  NOT_CONTROLLER:"当前页面无法控制设备。", DEVICE_BUSY:"设备正在使用中，请稍后再试。",
  ADAPTER_DISCONNECTED:"设备连接中断，无法确认是否已停稳。",
  CANCELLED:"检查已取消。", REST_PENDING:"正在确认设备是否停稳。",
  IDEMPOTENCY_CONFLICT:"这次操作未重复提交，请核对作业记录。",
  TIME_EXHAUSTED:"本次操作已超时。", BUDGET_EXHAUSTED:"已达到本次作业的使用上限。",
  THREE_UNUSABLE:"连续三次未能完成判断，已请求协助。", STALE_OBSERVATION:"无法获取最新的衣物位置。",
  ADAPTER_REJECTED:"设备未能执行这一步。", ACQUISITION_TIMEOUT:"等待衣物位置更新超时。"
};
const names = {
  HALT_REQUESTED:"已要求设备停下", HALT_ACK:"设备已收到停止请求", REST_CONFIRMED:"设备已停稳",
  VALIDATION_ACCEPTED:"检查通过", VALIDATION_REJECTED:"检查未通过", VALIDATION_STARTED:"开始检查",
  INTENT_ACCEPTED:"已收到操作请求", ORDER_ACCEPTED:"已批准动作，等待派发", DISPATCH_PREPARED:"准备发送动作",
  ORDER_SENT:"已通知设备执行动作", SEGMENT_FINISHED:"本步动作结束", RECOVERY_VERIFIED:"已复查衣袖是否夹稳",
  OBSERVATION:"已更新衣物位置", FINDING:"已检查衣物状态", SCORE_FINISHED:"已评估调整方式", DECISION_STARTED:"正在判断如何调整",
  REST_TIMEOUT:"等待停稳超时", OLD_GENERATION:"已忽略过期的反馈", UI_REBOUND:"已重新连接任务", UI_SESSION_LOST:"控制页面已断开",
  EVALUATION:"已补充整件质量", REST_REJECTED:"未能确认停稳", UNUSABLE:"暂时无法判断衣物位置",
  VALIDATION_CANCELLED:"已取消检查", RECOVERY_CLEARED:"已结束本次纠正"
};
const sources = {synthetic:"操作演练",simulation:"实时仿真",replay:"历史回放"};
const accepted = {TAKE_CONTROL:"已由人工接管", ADJUST:"已收到调整请求", ASK_HELP:"已请求协助",
  PAUSE:"已收到暂停请求", TERMINATE:"已收到终止请求", CANCEL_START:"已取消启动检查"};
function eventLabel(e,transfer) {
  if (e.event === "REST_CONFIRMED" && transfer) return "双臂已停稳";
  if (e.event === "INTENT_ACCEPTED" && Object.hasOwn(accepted,e.action)) return accepted[e.action];
  if (e.action === "RETURN") {
    if (e.event === "VALIDATION_STARTED") return "已交还控制，正在检查";
    if (e.event === "VALIDATION_REJECTED") return "交还检查未通过";
    if (e.event === "VALIDATION_ACCEPTED") return "交还检查通过，已恢复自动折叠";
  }
  return names[e.event] || states[e.state] || "任务有更新";
}
const terminal = v => ["COMPLETED","TERMINATED","FAILED"].includes(v?.state);
const live = v => v && !terminal(v) && v.state !== "READY";
const awaitingRest = v => !!v?.pending_stop || ["REQUEST_ACCEPTED","STOPPING","UNCONFIRMED"].includes(v?.stop);
const value = x => x === true ? "是" : x === false ? "否" : x ?? "待确认";
const node = (tag,text) => Object.assign(document.createElement(tag),{textContent:text});
let token = sessionStorage.token, view, cursor = 0, events = [], pending, busy = false;
let beforeTermination;
// Keep dispatch evidence independently of the five recent events shown on screen.
let dispatch = {task:null, sent:false};
function foldOrder(e) {
  return e.event === "ORDER_SENT" && e.state !== "ASSISTING";
}
function beforeFirstFold(v) {
  return !!v.task_id && (dispatch.task !== v.task_id || !dispatch.sent);
}

// A cursor reset can omit the entire event stream (over 256 rows on reload).
// Recover only the current task's evidence without blocking polling or controls.
async function restoreDispatch(target) {
  try {
    const record = await api("tasks/"+encodeURIComponent(target.task)+"/record");
    if (dispatch !== target || !record.read_only || record.view.task_id !== target.task) return;
    if (record.events.some(e=>e.task_id === target.task && foldOrder(e))) target.sent = true;
  } catch {
    // Stay conservative until an actual dispatch arrives in a later snapshot.
  }
}
let mode = "login", epoch = 0, lastBeat = 0, lastOK = 0, timer, recording, uncheckedStart;

async function api(path, data, extra={}, onHeaders) {
  const clip = path.endsWith("/video");
  const abort = new AbortController(), timeout = setTimeout(()=>abort.abort(),clip ? 10000 : 1800);
  try {
    const headers = {...extra,Authorization:"Bearer "+(token || "")};
    const options = {headers,signal:abort.signal,cache:"no-store"};
    if (data !== undefined) {
      headers["Content-Type"] = "application/json";
      Object.assign(options,{method:"POST",body:JSON.stringify(data)});
    }
    const response = await fetch("/api/v1/"+path,options);
    if (response.status === 204) return null;
    onHeaders?.(response.headers);
    if (response.ok && (clip || path === "camera/latest"))
      return {headers:response.headers, blob:await response.blob()};
    if (response.ok && path === "archive/z3") return await response.blob();
    const body = await response.json();
    if (!response.ok) throw Object.assign(new Error(body.reason_code),{status:response.status});
    return body;
  } finally { clearTimeout(timeout); }
}

// Only the software demo may show the archive. A lost Isaac feed must stay visibly offline.
let archiveURL;
function getArchive() {
  archiveURL ??= api("archive/z3").then(blob=>URL.createObjectURL(blob)).catch(error=>{
    archiveURL = null;
    throw error;
  });
  return archiveURL;
}

const example = $("example"), toggleExample = $("toggleExample");
let exampleRequested = false, exampleFailed = false;
let examplePaused = matchMedia("(prefers-reduced-motion: reduce)").matches;
function updateExamplePlayback() {
  const canPlay = mode === "live" && !$("examplePanel").hidden && !document.hidden &&
    !$("landing").getClientRects().length && (terminal(view) || ["READY","RUNNING","RECOVERING"].includes(view?.state));
  toggleExample.hidden = !canPlay;
  toggleExample.classList.toggle("paused",examplePaused);
  setText("toggleExample",examplePaused ? "继续播放" : "暂停播放");
  if (!canPlay || examplePaused) {
    example.pause();
  } else if (example.readyState >= 2 && example.paused) {
    example.play().catch(err=>{
      if (err.name === "NotAllowedError") {
        examplePaused = true;
        updateExamplePlayback();
      }
    });
  }
}

function showExample(v) {
  const visible = v.source === "synthetic" && !exampleFailed;

  $("examplePanel").hidden = !visible;
  if (visible && !exampleRequested) {
    exampleRequested = true;
    getArchive().then(url=>{ example.src = url; }).catch(()=>{ exampleFailed = true; });
  }
  updateExamplePlayback();
  return visible;
}
// Loop only the normal folding sequence. Keep the complete recording in history.
example.onloadedmetadata = ()=>{ example.currentTime = 1; };
example.oncanplay = updateExamplePlayback;
example.ontimeupdate = ()=>{ if (example.currentTime >= 12.75) example.currentTime = 1; };
example.onerror = ()=>{ exampleFailed = true; };
toggleExample.onclick = ()=>{
  examplePaused = !examplePaused;
  updateExamplePlayback();
};
document.addEventListener("visibilitychange",updateExamplePlayback);

// Media reads are independent of the control poll. Never resend an intent or
// refresh the controller heartbeat on behalf of a viewer.
let cameraSession;
function cameraMatches(v) {
  return cameraSession?.task === (v.task_id || "preview") &&
    cameraSession.scope === v.task_scope && cameraSession.profile === v.profile_version;
}

// The optional line shows this workpiece's pre-start Isaac frames before the docked preview.
const arriving = () => cameraSession?.task === "preview" && /^in\d+$/.test(cameraSession.frame);
const transferring = v => ["INSPECTING","WAITING","OUTFEED"].includes(v?.transfer);
// Only a frame painted for this session can be confirmed. A task frame never qualifies.
function previewReady(v) {
  return v.state === "READY" && !v.task_id && cameraMatches(v) && !!cameraSession.frame && !arriving();
}

function startConfirmed(v) {
  if (window.autoFold) return window.autoFold.ready(v);
  return !whole(v) || (previewReady(v) && $("prepared").checked);
}

function stopCamera() {
  clearTimeout(cameraSession?.timer);
  if (!window.autoFold && cameraSession?.task === "preview") $("prepared").checked = false;
  cameraSession = null;
  $("camera").getContext("2d").clearRect(0,0,$("camera").width,$("camera").height);
  $("cameraPanel").hidden = true;
  $("overview").classList.remove("hasFeed");
  $("cameraStop").hidden = $("cameraInfo").hidden = true;
}

function holdDockForStart() {
  // Retire any in-flight preview read *before* sending START. The backend
  // can switch to task frames before the next state poll returns its ID.
  // Late replies must not erase the docked image or supply the new task.
  clearTimeout(cameraSession.timer);
  cameraSession = {...cameraSession, timer:null, held:true};
}

function syncCamera(enabled) {
  if (!enabled) {
    if (cameraSession) stopCamera();
    return;
  }
  const task = view.task_id || "preview";
  if (cameraMatches(view)) return;
  // Preserve only the same garment's displayed arrival or docked preview.
  // The new task still needs its own camera frame and never inherits consent.
  const inbound = task === "preview" && window.autoFold?.firstFrame;
  const docked = !!(view.task_id && cameraSession?.held && cameraSession.task === "preview" &&
    cameraSession.frame === "0" && cameraSession.profile === view.profile_version &&
    cameraSession.scope === view.task_scope && cameraSession.piece === view.line?.piece &&
    $("cameraError").hidden);
  if (inbound || docked) clearTimeout(cameraSession?.timer);
  else stopCamera();
  $("cameraPanel").hidden = false;
  $("cameraInfo").hidden = false;
  $("cameraTask").textContent = view.task_id ? task : "准备画面";
  $("cameraFrame").textContent = "";
  $("cameraState").textContent = inbound ? "本件进料实录" : docked ? "准备画面" : "等待画面";
  $("cameraState").dataset.live = "false";
  $("cameraError").hidden = true;
  cameraSession = {task, scope:view.task_scope, profile:view.profile_version, frame:"", updated:0,
    piece:view.line?.piece, docked};
  if (inbound) {
    cameraSession.frame = inbound;
    window.autoFold.firstFrame = "";
  }
  readCamera(cameraSession);
}

function invalidatePreview(session) {
  session.frame = "";
  if (!window.autoFold) $("prepared").checked = false;
  $("cameraFrame").textContent = "";
  const canvas = $("camera");
  canvas.getContext("2d").clearRect(0,0,canvas.width,canvas.height);
}

async function readCamera(session) {
  const preview = session.task === "preview" && whole(view);
  if (preview && arriving() && $("landing").open) {
    session.timer = setTimeout(()=>readCamera(session),100);
    return;
  }
  const previous = session.frame;
  try {
    const result = await api("camera/latest",undefined,{"X-Frame":previous},headers=>{
      // Revoke consent before waiting for the replacement body or decoding its pixels.
      if (!preview || !previous || session !== cameraSession || arriving()) return;
      if (headers.get("X-Task") === session.task && headers.get("X-Frame") === previous) return;
      invalidatePreview(session);
      setText("cameraState","等待画面");
      paint();
    });
    if (session !== cameraSession) return;
    if (preview && result && (result.headers.get("X-Task") !== session.task || !result.headers.get("X-Frame")))
      throw new Error("Invalid preview");
    if (result && result.headers.get("X-Task") === session.task &&
        result.headers.get("X-Frame") && (preview || result.headers.get("X-Frame") !== session.frame)) {
      const image = await createImageBitmap(result.blob);
      try {
        if (session !== cameraSession) return;
        const canvas = $("camera");
        canvas.width = image.width;
        canvas.height = image.height;
        canvas.getContext("2d").drawImage(image,0,0,canvas.width,canvas.height);
      } finally { image.close(); }
      session.frame = result.headers.get("X-Frame");
      session.updated = performance.now();
      if (!window.autoFold && preview && previous !== session.frame) $("prepared").checked = false;
      $("cameraFrame").textContent = arriving() ? "上游 → 折叠工位" : session.task === "preview" ? $("camera").width+" × "+$("camera").height : "采集帧 "+session.frame;
    }
    const waiting = !awaitingRest(view) && ["PAUSED","WAITING_ASSISTANCE","ASSISTING"].includes(view.state);
    const label = !session.frame ? (session.docked ? "准备画面" : "等待画面") : arriving() ? "本件进料实录" :
      view.transfer === "OUTFEED" ? "送往包装" : terminal(view) ? "最后画面" :
      !view.task_id ? "准备画面" : waiting ? "画面已暂停" :
      performance.now()-session.updated > 1000 ? "画面暂未更新" : "实时";
    setText("cameraState",label);
    $("cameraState").dataset.live = String(label === "实时");
    $("cameraError").hidden = true;
  } catch {
    if (session !== cameraSession) return;
    if (preview) invalidatePreview(session);
    setText("cameraState",preview ? "等待画面" : "画面暂未更新");
    $("cameraState").dataset.live = "false";
    $("cameraError").textContent = preview ? "未能读取准备画面，正在重试。" : "正在重新连接。请根据设备状态确认是否停稳。";
    $("cameraError").hidden = false;
  }
  if (preview && previous !== session.frame) paint();
  if (session === cameraSession && !(terminal(view) && !transferring(view) && session.frame && $("cameraError").hidden))
    session.timer = setTimeout(()=>readCamera(session),arriving() ? 90 : live(view) || transferring(view) ? 75 : 350);
}

function clearClip() {
  const player = $("taskVideo");
  player.onerror = null;
  player.pause();
  if (player.src) {
    URL.revokeObjectURL(player.src);
    player.removeAttribute("src");
    player.load();
  }
  $("saveVideo").removeAttribute("href");
  $("saveVideo").removeAttribute("download");
  $("videoMeta").textContent = "";
  $("taskClip").hidden = player.hidden = $("saveVideo").hidden = $("retryClip").hidden = true;
}

async function loadClip(id,stamp) {
  clearClip();
  $("taskClip").hidden = false;
  $("clipNote").textContent = "录像准备中";
  try {
    const {headers,blob} = await api("tasks/"+encodeURIComponent(id)+"/video");
    if (stamp !== epoch) return;
    if (headers.get("X-Task") !== id || blob.type !== "video/mp4") throw new Error();
    const player = $("taskVideo"), save = $("saveVideo");
    player.onerror = ()=>{
      if (stamp !== epoch) return;
      $("clipNote").textContent = "浏览器无法播放该录像，请下载 MP4 后查看。";
      $("retryClip").hidden = false;
    };
    player.src = save.href = URL.createObjectURL(blob);
    save.download = "Isaac-"+id+".mp4";
    player.hidden = save.hidden = false;
    $("videoMeta").textContent = "录像　"+headers.get("X-Frames")+" 帧 · 10 帧/秒 · 首尾画面有停留";
    $("clipNote").textContent = headers.get("X-Motion") === "1" ?
      "录像已跳过等待时间，步骤按实际时间记录。" : "本次只拍到了静止画面。";
  } catch(e) {
    if (stamp !== epoch) return;
    $("clipNote").textContent = e.status === 409 ? "录像准备中" :
      e.status === 404 ? "本次无录像" : "暂时无法播放录像，请稍后重试。";
    $("retryClip").hidden = false;
  }
}

// Keep selectable task numbers and expanded details stable during polling.
const previousFields = new Map();
function fields(id,rows) {
  const key = JSON.stringify(rows);
  if (previousFields.get(id) === key) return;
  previousFields.set(id,key);
  $(id).replaceChildren(...rows.map(([name,val,secondary])=>{
    const pair = node("div","");
    if (secondary) pair.className = "secondaryResult";
    pair.append(node("dt",name),node("dd",value(val)));
    return pair;
  }));
}

function expandResults(button,expanded) {
  button.setAttribute("aria-expanded",String(expanded));
  button.textContent = expanded ? "收起" : "查看全部";
}
for (const button of document.querySelectorAll(".expandResults")) {
  const section = button.closest("details");
  button.onclick = ()=>expandResults(button,button.getAttribute("aria-expanded") !== "true");
  section.addEventListener("toggle",()=>{
    if (!section.open) expandResults(button,false);
  });
}

const quality = {PASS:"合格",FAIL:"不合格",NOT_ASSESSED:"未评估"};
function recoverySummary(recovery,assessment) {
  if (recovery === "HELD") return assessment === "NOT_ASSESSED" ?
    "衣袖已重新夹稳，整件效果还未检查" : "衣袖已重新夹稳";
  if (recovery === "UNCONFIRMED") return "未能确认衣袖是否夹稳";
  if (recovery === "CHECK_PENDING") return "衣袖还需复查";
  return "";
}

function replayReason(r,record) {
  const cause = r.terminal_reason || record.view.reason_code;
  if (cause === "REST_TIMEOUT") return "等待设备停稳超时";
  if (cause === "PROCESS_INTERRUPTED") return "运行中断";
  if (cause === "ADAPTER_DISCONNECTED") return "折叠时设备连接中断";
  if (r.outcome === "FAILED") return ({
    TIME_EXHAUSTED:"折叠超时", BUDGET_EXHAUSTED:"已达到本次作业的使用上限",
    LOG_WRITE_FAILED:"未能保存作业记录", EXECUTION_UNCERTAIN:"未能确认设备动作是否完成"
  })[cause] || "";
  if (r.outcome !== "TERMINATED") return "";
  // Only attribute termination to the final help request if it was not resolved.
  const previous = priorEvent(record.view,record.events);
  const grasp = graspHelp(record.view,previous);
  if (grasp) return grasp;
  if (previous?.state !== "WAITING_ASSISTANCE") return "";
  if (previous.reason_code === "MODEL_OR_CALIBRATION_UNAVAILABLE") return "当时无法判断衣物位置，作业在等待协助时结束";
  if (previous.reason_code === "SLEEVE_ONLY") return "本次只折了左袖，整件上衣还没折完";
  return "";
}

function results(id,r,record=null) {
  const recovery = {HELD:"已重新夹稳",UNCONFIRMED:"未证实已夹稳",CHECK_PENDING:"等待复检"};
  // Completion describes the sequence, not the quality of the fold.
  const notes = [];
  const reason = record && replayReason(r,record);
  if (reason) notes.push(reason);
  if ((record || !whole(view)) && r.quality === "PASS") notes.push("整件质量合格");
  if ((record || !whole(view)) && r.quality === "FAIL") notes.push("整件质量不合格");
  const waiting = !record && measuring(view);
  const recovered = recoverySummary(r.local_recovery,waiting ? null : r.quality);
  if (record && whole(record.view) && r.outcome === "COMPLETED" && !assessed(record.view) && r.local_recovery !== "HELD")
    notes.push("整件质量未评估");
  if (recovered) notes.push(recovered);
  if (r.manual) notes.push("中途有人接管");
  else if (r.help_requested && !reason) notes.push("中途请求过帮助");
  else if (r.autonomous_success === true) notes.push("设备独立完成");
  setText(id === "summary" ? "resultNote" : "recordNote",notes.join(" · "));
  const task = record?.view ?? view;
  const autonomous = task.source === "simulation" && task.evaluation_eligible === false &&
    r.autonomous_success == null ? "本次不评价" : r.autonomous_success;
  // The third column marks secondary fields. Keep the same six values in both views.
  const rows = [
    ["作业结果",states[r.outcome] || "尚未结束"],
    ["整件质量",waiting ? "等待测量结果" : quality[r.quality] || "待确认",!assessed(task)],
    ["重抓结果",recovery[r.local_recovery] ?? "暂无结论",!recovery[r.local_recovery]],
    ["是否求助",r.help_requested,!r.help_requested],
    ["是否人工接管",r.manual,!r.manual],
    ["自主完成评价",autonomous,autonomous !== true]
  ];
  fields(id,rows);
  const button = document.querySelector(`.expandResults[aria-controls="${id}"]`);
  button.hidden = !rows.some(row=>row[2]);
  if (record || button.hidden) expandResults(button,false);
}

const adjustmentId = "realign";
function canAdjust(v) {
  return v.source === "synthetic" && v.allowed.includes("ADJUST") && Array.isArray(v.adjustments) &&
    v.adjustments.includes(adjustmentId);
}

function sleeveOnly(v) {
  return v.source === "simulation" && v.task_scope === "left_sleeve";
}

function disconnected(v) {
  return v.reason_code === "ADAPTER_DISCONNECTED" && (v.stop !== "CONFIRMED" || v.pending_stop);
}

function pausing(v) {
  return v.state === "PAUSED" && v.reason_code === "USER_PAUSE" &&
    (v.stop === "REQUEST_ACCEPTED" || v.stop === "STOPPING" || v.pending_stop);
}

function headline(v) {
  if (disconnected(v)) return "设备连接中断";
  if (v.stop === "UNCONFIRMED") return "尚未确认停稳，请勿触碰衣物";
  if (pausing(v)) return "已收到暂停请求，正在确认停稳";
  if (window.autoFold?.sent && v.state === "VALIDATING" && v.validation_origin === "START" && awaitingRest(v))
    return "进料已到位，正在确认停稳";
  if (awaitingRest(v)) return v.stop === "REQUEST_ACCEPTED" ? stops.REQUEST_ACCEPTED : stops.STOPPING;
  if (v.state === "VALIDATING") return ({RESUME:"正在检查继续条件",RETURN:"正在检查交还条件"})[v.validation_origin] || states.VALIDATING;
  if (v.state === "RUNNING" && beforeFirstFold(v)) return "正在核对抓持信号";
  if (v.state === "RUNNING") return ({LEFT:"正在折入左袖",RIGHT:"正在折入右袖",FINISH:"正在翻折下摆"})[v.stage] || states.RUNNING;
  if (v.state === "RECOVERING") return ({
    EXECUTING_RECOVERY:"正在重新抓取衣袖", HOLD_CHECK_PENDING:"正在复查抓持"
  })[v.reason_code] || states.RECOVERING;
  if (whole(v) && v.state === "COMPLETED") {
    if (v.transfer === "OUTFEED") return "正在送往包装工位";
    if (v.transfer === "DELIVERED") return "已送至包装工位";
    if (v.transfer === "BLOCKED") return "出料偏移超限，已停线";
    if (v.transfer === "WAITING") return "正在核对出料条件";
    if (measuring(v)) return "折叠完成，正在检查成品";
    if (v.result.quality === "PASS") return readyForPacking(v) ?
      "质检合格，可交包装" : "质检合格，等待停稳确认";
    if (v.result.quality === "FAIL") return "质检未通过，禁止交包装";
    return "质量未确认，暂缓交包装";
  }
  if (sleeveOnly(v) && v.reason_code === "SLEEVE_ONLY" && v.state === "WAITING_ASSISTANCE") return "左袖动作已结束";
  if (v.state === "WAITING_ASSISTANCE" && v.source === "synthetic" && permitted(v,"TAKE_CONTROL"))
    return "等待人工接管";
  return states[v.state];
}

function guidance(v) {
  const reason = reasons[v.reason_code] || "";
  if (disconnected(v)) return "控制已锁定，请勿触碰衣物。";
  if (v.reason_code === "ADAPTER_DISCONNECTED") return "设备重连后已重新确认停稳。";
  if (awaitingRest(v)) {
    if (v.stop === "UNCONFIRMED") {
      const status = terminal(v) ? states[v.state]+"。" : "";
      return status+(v.reason_code === "REST_TIMEOUT" ? reason : "请联系维护人员。");
    }
    if (pausing(v)) return "暂时无法继续作业，请等待设备停稳，勿触碰衣物。";
    const origin = {START:"已收到启动请求。", RETURN:"正在交还控制。", RESUME:"正在检查继续条件。"};
    const help = graspHelp(v);
    return (origin[v.validation_origin] || (help ? help+"。" : ""))+"停稳前请勿触碰衣物。";
  }
  if (v.state === "READY" && arriving()) return "衣物停靠后，请核对领口方向、双袖和下摆。";
  if (v.transfer === "OUTFEED") return v.line?.piece < v.line?.total ?
    "本件质检合格，正送往包装工位。下一件随载板同步进站。" : "整件质检合格，双臂已撤离。请等待载板到达下游。";
  if (v.transfer === "DELIVERED" && v.line?.finished)
    return "本批已处理 "+v.line.total+" 件，已送出 "+v.line.sent+" 件。可在作业记录中逐件回看。";
  if (v.transfer === "DELIVERED") return "本件已通过质检，回看可查看从进料到出料的全过程。";
  if (v.transfer === "WAITING") return "出料尚未确认，请等待。";
  if (v.transfer === "BLOCKED") return "载板上的衣物偏移超过 35 毫米，未确认送达。请先检查本件。";
  const hint = foldGuidance(v);
  if (hint) return hint;
  if (terminal(v)) {
    const help = graspHelp(v,beforeTermination);
    if (help) return help+"。";
    if (v.reason_code === "LOCAL_HOLD_ONLY") return "";
    if (v.reason_code === "PROCESS_INTERRUPTED") return "运行中断，请复核衣物状态。";
    if (v.state === "TERMINATED" && v.reason_code === "USER_TERMINATED") return "";
    return reason || (v.state === "FAILED" ? "请查看最近进展，核对停止原因。" : "");
  }
  if (!v.allowed.length && live(v)) return "当前仅可查看。重连前请核对作业编号，确认原页面已断开。";
  if (v.state === "READY") return reason || "核对领口方向，衣身居中、双袖展开，下摆在工作区内。";
  if (v.state === "RUNNING" || v.state === "RECOVERING") {
    return (v.result?.local_recovery === "HELD" ? "衣袖已重新夹稳。" : "")+"请等待，勿触碰衣物。";
  }
  if (v.state === "VALIDATING") return "检查通过后将自动折叠，请勿触碰衣物。";
  if (v.state === "ASSISTING") {
    if (canAdjust(v)) return "调整完成后，请将双手移出台面，再交还自动控制。";
    if (v.allowed.includes("RETURN")) return "当前无法调整衣物，可以交还自动控制。";
    return "正在处理调整，请等待。";
  }
  if (v.state === "WAITING_ASSISTANCE") {
    if (sleeveOnly(v)) return reason || "请终止本次作业，重新准备场景。";
    if (!v.allowed.includes("TAKE_CONTROL")) return reason || "暂时无法接管，请勿调整衣物。";
    return reason || "请先接管作业，再调整衣物。演练不会通知其他人。";
  }
  if (v.state === "PAUSED") {
    if (!permitted(v,"RESUME")) return reason || "请终止作业，重新准备场景。";
    if (v.source !== "synthetic") return "继续前会自动复查。仿真不支持人工调整。";
    return "继续前会自动复查。"+(permitted(v,"ASK_HELP") ? "如需自行调整，请申请人工介入。" : "");
  }
  return reason;
}

function setText(id,text) {
  if ($(id).textContent !== text) $(id).textContent = text;
}

function present(v) {
  const done = terminal(v), ready = v.state === "READY";
  const waiting = awaitingRest(v);
  const active = ["RUNNING","RECOVERING","VALIDATING"].includes(v.state);
  const warn = waiting || v.transfer === "BLOCKED" || ["WAITING_ASSISTANCE","FAILED","TERMINATED"].includes(v.state) ||
    v.result?.quality === "FAIL" || (whole(v) && done && !assessed(v) && !measuring(v));
  const showingExample = showExample(v);
  const elapsed = v.elapsed_active_sim_s;
  $("elapsedMetric").hidden = !Number.isFinite(elapsed) || (ready && elapsed === 0);
  if (Number.isFinite(elapsed)) setText("elapsed",elapsed.toFixed(1));
  $("retryMetric").hidden = !Number.isInteger(v.attempts) || (ready && v.attempts === 0);
  if (Number.isInteger(v.attempts)) setText("attemptCount",String(v.attempts));
  $("device").hidden = !!cameraSession || showingExample;
  if (!$("device").hidden) paintMeasurements(v);
  const moving = active || (v.state === "ASSISTING" && !v.allowed.includes("RETURN") && !canAdjust(v));
  const stopped = !waiting && !moving && !arriving() && v.stop === "CONFIRMED" &&
    !["WAITING","OUTFEED","BLOCKED"].includes(v.transfer);
  $("safety").hidden = !!cameraSession || waiting;
  setText("motion",stopped ? "设备已停稳" : "");
  setText("controlBy",moving && v.authority !== "NONE" ? rights[v.authority] || "" : "");
  $("cameraStop").hidden = !cameraSession || !stopped;
  setText("cameraStop",stopped ? "设备已停稳" : "");
  setText("state",ready && arriving() ? (window.autoFold?.dockOnly ? "正在确认进料停稳" : "上游来料送入中") :
    whole(v) && ready && permitted(v,"START") && !previewReady(v) ? "等待准备画面" :
    ready && window.autoFold ? (window.autoFold.armed ? "进料已停稳" : "已停靠") : headline(v));
  focusPanel.dataset.mark = warn ? "caution" : active ? "working" : "idle";
  $("overview").classList.toggle("hasFeed",!!cameraSession && mode === "live");
  if (!$("landing").classList.contains("returned")) $("landing").setAttribute("aria-labelledby",cameraSession ? "cameraTitle" : "landingTitle");
  const host = $("landing").open && cameraSession ? $("overview") : $("feed");
  if ($("cameraPanel").parentNode !== host) host.prepend($("cameraPanel"));

  const source = whole(v) ? "实时仿真 · 整件折叠" : sleeveOnly(v) ? "实时仿真 · 仅左袖" : sources[v.source];
  setText("source",source);
  setText("homeSource",source);
  $("context").textContent = whole(v) ? "整件仿真不支持人工调整。" : sleeveOnly(v) ? "左袖模式不支持人工调整。" : "";

  $("outcomeDetails").hidden = !done;
  if (!done) $("outcomeDetails").open = false;
  $("inspect").hidden = !done;
  $("inspect").classList.toggle("primary",done && !whole(v) && !v.allowed.includes("START"));
  $("waitForRest").hidden = !pausing(v) || v.stop === "UNCONFIRMED" || disconnected(v);
  setText("helpText",v.source === "synthetic" ? "申请人工介入" : "请求协助");
  $("consequence").hidden = !permitted(v,"TERMINATE");
  setText("consequence",stopped || pausing(v) ? "终止后无法继续本次作业。" : "终止后无法继续本次作业。停稳前请勿触碰衣物。");
  if (!window.autoFold) setText("prepLabel",done ? "下一件衣物已摆正，台面无杂物" : "衣物已摆正，台面无杂物");
  $("activity").hidden = !events.length;
  if (!window.autoFold) setText("startText",done ? "开始下一件" : "开始折叠");
  setText("takeText",["RETURN_CHECK_FAILED","INSIDE_WORKSPACE_REQUIRED"].includes(v.reason_code) ? "重新接管" : "接管作业");
}

function permitted(v,action) {
  if (disconnected(v)) return false;
  if (action === "bind") return !v.allowed.length && ["PAUSED","WAITING_ASSISTANCE"].includes(v.state);
  if (!v.allowed.includes(action)) return false;
  if (awaitingRest(v) && !["TERMINATE","CANCEL_START","PAUSE"].includes(action)) return false;
  if (["START","RESUME","ASK_HELP","TAKE_CONTROL"].includes(action) && v.stop !== "CONFIRMED") return false;
  if (whole(v) && ["TAKE_CONTROL","ADJUST","RETURN"].includes(action)) return false;
  return action !== "ADJUST" || canAdjust(v);
}

function stopLabel(v) {
  if (v.stop !== "CONFIRMED" || v.pending_stop) return stops[v.stop];
  if (v.transfer === "WAITING") return "双臂已停稳，等待出料";
  if (v.transfer === "OUTFEED") return "双臂已停稳，载板输送中";
  if (v.transfer === "BLOCKED") return "出料异常，待核查";
  return stops[v.stop];
}

function paint() {
  if (!view) return;
  const v = view, ready = (v.state === "READY" || (!window.autoFold && terminal(v))) && permitted(v,"START");
  window.lineState?.(v);
  const waitingPreview = whole(v) && ready && !previewReady(v);
  if (window.autoFold) {
    setText("hint",ready ? window.autoFold.hint() : guidance(v));
    window.autoFold.schedule(v);
  } else {
    $("prepared").disabled = !ready || waitingPreview || busy || !!pending;
    if (whole(v) && (!ready || waitingPreview)) $("prepared").checked = false;
    // PREPARATION_REQUIRED also covers a profile mismatch. Only blame the checkbox
    // when this tab submitted an unchecked START and the matching request failed.
    const missing = ready && v.reason_code === "PREPARATION_REQUIRED" && uncheckedStart &&
      v.request_id === uncheckedStart;
    const showError = !!missing && !$("prepared").checked;
    $("prepError").hidden = !showError;
    $("prepared").setAttribute("aria-invalid",String(showError));
    setText("hint",waitingPreview ? "画面显示后再确认来料。" :
      missing ? (showError ? "准备检查未通过。" : "已勾选，可以重新开始。") : guidance(v));
    $("prep").hidden = !ready;
  }
  $("results").hidden = !terminal(v);
  if (terminal(v)) results("summary",v.result);
  present(v);
  const previousRest = v.stop === "CONFIRMED" && ["RUNNING","RECOVERING","VALIDATING"].includes(v.state);
  fields("facts",[[previousRest ? "上次停稳检查" : "停止状态",stopLabel(v)],["控制方式",rights[v.authority] || "待确认"],["折叠阶段",beforeFirstFold(v) && !terminal(v) ? "尚未派发折叠动作" : stages[v.stage] ?? "未开始"],
    ["重新抓取",(v.attempts ?? "—")+" 次"+(v.remaining ? "，剩余 "+v.remaining.attempts+" 次" : "")],
    ["模拟剩余时间",v.remaining ? v.remaining.active_sim_s.toFixed(1)+" 秒" : "待确认"]]);
  const metadata = [
    ["任务号",v.task_id || "未创建"],["请求号",v.request_id],
    ["控制代次",v.control_generation],["事件序号",v.sequence_no],
    ["阶段代码",v.stage],["接口版本",v.schema_version],["配置版本",v.profile_version],
    ["状态代码",v.reason_code],["评估代码",v.result?.quality_reason],
    ["求助原因",v.help_reason],["关联观察号",v.help_observation_id],
    ["设备配置",[v.line ? "连续输送 · 同侧双臂" : "固定桌面 · 双臂 · 单件上衣",v.evidence_mode === "geometry_diagnostic" ? "几何诊断" : "",
     whole(v) ? "已知网格 · 仿真接触垫" : ""].filter(Boolean).join(" · ")]
  ];
  const awaitingUpdate = busy || !!pending;
  $("home").disabled = awaitingUpdate && !live(v);
  if ($("landing").open) {
    if ($("landing").classList.contains("returned")) updateHome();
    else if (v.state !== "READY" || (!ready && v.reason_code)) $("landing").close();
  }
  $("inspect").disabled = !terminal(v) || awaitingUpdate || transferring(v);
  $("past").disabled = live(v) || awaitingUpdate || transferring(v);
  for (const b of $("actions").children) {
    const allowed = permitted(v,b.id);
    b.hidden = !allowed;
    b.disabled = mode !== "live" || !allowed || (b.id !== "TERMINATE" && awaitingUpdate) ||
      (b.id === "START" && !startConfirmed(v));
  }
  paintFold(v);
  $("events").replaceChildren(...events.slice(-5).reverse().map(e=>{
    const li = node("li","");
    li.append(node("time",new Date(e.utc).toLocaleTimeString("zh-CN")),node("span",eventLabel(e,v.transfer)));
    return li;
  }));
  if (events.length) metadata.push(["事件编号",events.slice(-5).map(e=>e.sequence_no).join("、")]);
  fields("ids",metadata.filter(([,val])=>val != null && val !== ""));
}

function priorEvent(v,history) {
  return history.findLast(e=>e.task_id === v.task_id && e.state !== "TERMINATED");
}

function accept(packet) {
  const v = packet.read_only ? {...packet.view, fold_sampling:false} : packet.view;
  if (v.schema_version !== "folding-a3/1" || !["synthetic","simulation"].includes(v.source)
      || !Array.isArray(v.allowed) || !Object.hasOwn(states,v.state)) throw new Error("INVALID_VIEW");
  if (!packet.reset && (packet.cursor < cursor || (v.task_id && v.task_id === view?.task_id &&
      (v.sequence_no < view.sequence_no || v.control_generation < view.control_generation)))) return false;
  if (packet.reset || v.task_id !== view?.task_id) {
    events = [];
    beforeTermination = undefined;
    dispatch = {task:v.task_id, sent:false};
  }
  if (packet.reset) cursor = 0;
  const seen = new Set(events.map(e=>e.event_cursor));
  for (const event of packet.events) {
    if (v.task_id && event.task_id === v.task_id && event.event_cursor > cursor && !seen.has(event.event_cursor)) {
      if (foldOrder(event)) dispatch.sent = true;
      events.push(event);
      seen.add(event.event_cursor);
    }
  }
  events.sort((a,b)=>a.event_cursor-b.event_cursor);
  // A late acknowledgement can leave only terminal events in the five displayed rows.
  const prior = v.state === "TERMINATED" ? priorEvent(v,events) : v;
  if (prior) beforeTermination = {task_id:prior.task_id, state:prior.state, reason_code:prior.reason_code};
  events = events.slice(-5);
  view = v;
  cursor = packet.cursor;
  if (pending && (v.request_id === pending.id || performance.now()-pending.start > 2500)) {
    $("receipt").textContent = v.request_id === pending.id ? "" :
      "未收到确认，请先查看作业记录。操作没有重复发送。";
    pending = null;
  }
  return true;
}

function freeze(message) {
  stopCamera();
  clearClip();
  mode = "offline";
  window.lineState?.(view);
  $("examplePanel").hidden = true;
  $("safety").hidden = false;
  example.pause();
  $("home").disabled = true;
  $("landing").close();
  epoch++;
  clearTimeout(timer);
  focusPanel.dataset.mark = "caution";
  $("motion").textContent = "设备状态未知";
  $("controlBy").textContent = "操作已锁定";
  setText("state","会话连接中断");
  $("device").hidden = false;
  $("waitForRest").hidden = true;
  paintMeasurements(null);
  $("process").hidden = $("metrics").hidden = true;
  setText("source","连接中断");
  document.querySelector(".updated").hidden = true;
  $("results").hidden = $("consequence").hidden = true;
  if (!window.autoFold) $("prep").hidden = true;
  setText("hint","");
  $("banner").textContent = message+" 操作已冻结，请勿触碰衣物。"+
    (window.initStudio ? "请刷新本页，重新连接当前工位。" : "请用启动窗口中的完整链接重新连接原作业。");
  $("past").disabled = $("inspect").disabled = $("live").disabled = $("leave").disabled = true;
  for (const button of $("actions").children) button.disabled = true;
  sessionStorage.removeItem("token");
  if (token) api("disconnect",{}).catch(()=>{});
}

async function poll() {
  const stamp = epoch;
  if (mode !== "live") return;
  try {
    const packet = await api("snapshot?after="+cursor);
    if (stamp !== epoch) return;
    if (!accept(packet)) throw new Error("STALE_VIEW");
    if (packet.reset && packet.cursor > 0 && !packet.events.length && live(view) && view.task_id)
      restoreDispatch(dispatch);
    syncCamera(packet.camera && view.source === "simulation");
    lastOK = performance.now();
    const updated = new Date().toLocaleTimeString("zh-CN",{hour12:false});
    setText("sync","上次更新 "+updated);
    setText("updated",updated);
    $("updated").parentElement.hidden = false;
    paint();
    if (live(view) && view.allowed.length && lastOK-lastBeat >= 950) {
      const beat = await api("heartbeat",{});
      if (stamp !== epoch) return;
      if (!beat.ok) throw new Error("SESSION_LOST");
      lastBeat = performance.now();
    }
    timer = setTimeout(poll,250);
  } catch {
    if (stamp === epoch) freeze("无法获取设备状态。");
  }
}

async function act(action) {
  const automatic = action === "START" && window.autoFold;
  if (mode !== "live" || (!automatic && ($(action).disabled || $(action).hidden))) return;
  if (!permitted(view,action)) return;
  if (action === "START" && ($("landing").open || !startConfirmed(view) || busy || pending)) return;
  if (performance.now()-lastOK > 1500) return freeze("设备状态未及时更新。");
  const id = crypto.randomUUID(), initial = ["START","CANCEL_START"].includes(action);
  const payload = action === "START" ?
    {profile_version:view.profile_version,prepared:automatic ? true : $("prepared").checked} :
    {ADJUST:{adjustment_id:adjustmentId},CANCEL_START:{request_id:view.request_id}}[action] || {};
  const data = {request_id:id,idempotency_key:id,action,payload,task_id:initial?null:view.task_id,
    control_generation:initial?null:view.control_generation};
  const stamp = ++epoch;
  clearTimeout(timer);
  if (automatic) {
    holdDockForStart();
    automatic.sent = true;
  }
  if (action === "START") uncheckedStart = payload.prepared ? null : id;
  busy = true;
  pending = {id,start:performance.now()};
  paint();
  try {
    $("diagnostic").textContent = "";
    const receipt = action === "bind" ? await api("bind",{task_id:view.task_id}) : await api("intents",data);
    if (stamp !== epoch) return;
    if (action === "bind") {
      pending = null;
      $("receipt").textContent = receipt.ok ? "已重新连接原作业。" : "无法重新连接，请核对任务号。";
    } else {
      if (receipt.original) $("diagnostic").textContent = "上次处理结果 · "+receipt.original.disposition;
      if (action === "START" && !automatic) $("prepared").checked = false;
      $("receipt").textContent = receipt.original ? "这一步已提交过，没有重复执行。" : "正在等待设备确认。";
    }
  } catch (e) {
    if (stamp !== epoch) return;
    pending = null;
    if (!e.status || e.status === 401 || e.status >= 500) return freeze("未收到操作结果。");
    $("diagnostic").textContent = "最近一次操作提示 · "+e.message;
    $("receipt").textContent = reasons[e.message] || "操作未执行，请查看当前作业状态。";
  } finally {
    if (stamp === epoch) { busy = false; poll(); }
  }
}

const outcomeNames = {COMPLETED:"已完成",FAILED:"未完成",TERMINATED:"已终止"};
let outcome = "", nextBefore = null, listLoaded = false, listScroll = 0, lastSelection = null;
const replayPositions = new Map();

function duration(seconds) {
  if (seconds == null) return "用时未知";
  if (seconds < 1) return "不足 1 秒";
  const total = Math.round(seconds);
  return total < 60 ? total+" 秒" : Math.floor(total/60)+" 分 "+total%60+" 秒";
}

function localTime(utc) {
  return utc ? new Date(utc).toLocaleString("zh-CN", {
    year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit"
  }) : "时间未知";
}

function historyRow(item) {
  const row = node("div","");
  row.setAttribute("role","listitem");
  const button = node("button","");
  button.className = "pastTask";
  button.dataset.result = item.outcome;
  const time = node("time",localTime(item.started_at));
  if (item.started_at) time.dateTime = item.started_at;
  time.className = "date";
  const source = item.sleeve_only ? "仅左袖" : whole(item) ? "整件折叠仿真" : sources[item.source];
  const origin = node("span",item.piece ? "第 "+item.piece+" 件" : source);
  const elapsed = node("span",duration(item.duration_s));
  origin.className = "origin";
  elapsed.className = "duration";
  const result = node("span",outcomeNames[item.outcome] || "未知");
  result.className = "outcome";
  const notes = [];
  if (["PASS","FAIL"].includes(item.quality) || (whole(item) && item.quality === "NOT_ASSESSED"))
    notes.push("整件质量"+quality[item.quality]);
  if (item.transfer === "DELIVERED") notes.push("已送出");
  if (item.transfer === "BLOCKED") notes.push("出料异常");
  if (item.interrupted) notes.push("运行中断");
  const recovered = recoverySummary(item.recovery,item.quality);
  if (recovered) notes.push(recovered);
  else if (item.attempts) notes.push("重抓 "+item.attempts+" 次");
  if (item.help_requested && !item.manual) notes.push(graspReasons[item.help_reason] || "请求过帮助");
  if (item.manual) notes.push("有人接管");
  const assistance = node("span",notes.join(" · "));
  assistance.className = "assistance";
  const arrow = node("span","›");
  arrow.setAttribute("aria-hidden","true");
  arrow.className = "arrow";
  button.append(time,origin,elapsed,result,assistance,arrow);
  button.onclick = ()=>lookup(item.task_id,button);
  row.append(button);
  return row;
}

async function loadList(append=false) {
  const stamp = ++epoch, params = new URLSearchParams();
  if (outcome) params.set("outcome",outcome);
  if (append && nextBefore) params.set("before",nextBefore);
  $("more").hidden = $("emptyHistory").hidden = $("retryList").hidden = true;
  if (!append) {
    $("rows").replaceChildren();
    nextBefore = null;
    listLoaded = false;
  }
  $("notice").classList.add("loading");
  $("notice").textContent = "正在读取记录…";
  try {
    const data = await api("tasks"+(params.toString() ? "?"+params : ""));
    if (stamp !== epoch) return;
    if (!data.read_only || !Array.isArray(data.items)) throw new Error();
    const rows = data.items.map(historyRow);
    $("rows").append(...rows);
    listLoaded = true;
    nextBefore = data.next_before;
    $("more").hidden = !nextBefore;
    $("notice").textContent = "";
    $("emptyHistory").hidden = !!$("rows").childElementCount;
    $("emptyTitle").textContent = outcome ? "没有符合条件的记录" : "还没有作业记录";
    if (append && rows.length) rows[0].firstChild.focus({preventScroll:true});
  } catch(e) {
    if (stamp !== epoch) return;
    $("notice").classList.remove("loading");
    const legacy = e.status === 404 && e.message === "NOT_FOUND";
    $("notice").textContent = legacy ? "此服务仅支持按任务号查询。" :
      e.status === 401 ? "连接已失效，请重新打开完整链接。" : "暂时无法读取作业记录。";
    $("retryList").hidden = legacy || e.status === 401;
    $("retryList").onclick = ()=>loadList(append);
    if (legacy && view?.task_id && !outcome) {
      $("task").value = view.task_id;
      $("filters").hidden = true;
    }
  }
}

function returnToList() {
  epoch++;
  clearClip();
  $("record").hidden = true;
  $("historyList").hidden = false;
  $("notice").textContent = "";
  $("task").value = "";
  if (!listLoaded) {
    loadList();
    $("filters").querySelector('[aria-pressed="true"]').focus({preventScroll:true});
  } else {
    lastSelection?.focus({preventScroll:true});
    window.scrollTo(0,listScroll);
  }
}

for (const filter of $("filters").children) {
  filter.onclick = ()=>{
    outcome = filter.dataset.outcome;
    for (const b of $("filters").children) b.setAttribute("aria-pressed",b === filter);
    loadList();
  };
}
$("more").onclick = ()=>loadList(true);
$("backToList").onclick = returnToList;

function showFrame() {
  const i = Number($("seek").value), e = recording.events[i];
  replayPositions.set(recording.view.task_id,i);
  $("jump").value = i;
  $("seek").style.setProperty("--progress",100*i/Math.max(1,recording.events.length-1)+"%");
  $("frame").textContent = e ? [...new Set([eventLabel(e),states[e.state]])].filter(Boolean).join(" · ") : "暂无记录";
  $("seek").setAttribute("aria-valuetext",$("frame").textContent);
  $("position").textContent = e ? (i+1)+" / "+recording.events.length : "";
  fields("detail",e ? [
    ["控制方式",rights[e.authority]],["停止状态",stops[e.stop]],["事件序号",e.sequence_no],
    ["事件类型",e.event],["记录时间",e.utc],["状态代码",e.reason_code],["请求号",e.request_id]
  ].filter(([,val])=>val != null && val !== "") : []);
}

async function lookup(id,selection=null) {
  const stamp = ++epoch;
  clearClip();
  $("archive").open = false;
  listScroll = window.scrollY;
  lastSelection = selection;
  $("retryList").hidden = true;
  $("record").hidden = true;
  $("notice").classList.add("loading");
  $("notice").textContent = "正在打开记录…";
  try {
    const data = await api("tasks/"+encodeURIComponent(id)+"/record");
    if (stamp !== epoch) return;
    if (!data.read_only || data.source !== "replay" || data.view.task_id !== id) throw new Error();
    recording = data;
    $("record").dataset.result = data.result.outcome;
    $("recordTitle").textContent = states[data.result.outcome] || "作业记录";
    $("reviewDetails").open = $("eventDetails").open = false;
    $("original").textContent = [localTime(data.events[0]?.utc),sleeveOnly(data.view) ? "实时仿真 · 仅左袖" : sources[data.view.source]].filter(Boolean).join(" · ");
    $("qualityNote").textContent = "任务号　"+id+(data.result.quality_reason ? "\n评估代码　"+data.result.quality_reason : "")+
      (data.view.help_observation_id ? "\n求助观察号　"+data.view.help_observation_id : "");
    results("scores",data.result,data);
    $("seek").max = Math.max(0,data.events.length-1);
    $("seek").value = replayPositions.get(id) || 0;
    $("jump").replaceChildren(...data.events.map((e,i)=>new Option((i+1)+". "+new Date(e.utc).toLocaleTimeString("zh-CN")+"　"+eventLabel(e),i)));
    showFrame();
    $("notice").textContent = "";
    $("notice").classList.remove("loading");
    $("historyList").hidden = true;
    $("record").hidden = false;
    foldResults("foldReplay",data.view);
    if (data.camera && data.view.source === "simulation") loadClip(id,stamp);
    window.scrollTo(0,0);
    $("backToList").focus({preventScroll:true});
  } catch(e) {
    if (stamp !== epoch) return;
    $("historyList").hidden = false;
    $("notice").classList.remove("loading");
    $("notice").textContent = reasons[e.message] || "无法读取记录，请核对任务号或重新连接。";
    $("retryList").hidden = listLoaded;
    $("retryList").onclick = ()=>loadList();
  }
}

function switchTab(history,inspect=false) {
  if (history || mode !== "transition" || !window.autoFold?.firstFrame) stopCamera();
  clearClip();
  clearTimeout(timer);
  epoch++;
  mode = history ? "history" : "live";
  window.lineState?.(view);
  setText("banner",history && awaitingRest(view) ? "离开当前作业时还未确认停稳。请勿触碰衣物，请返回当前作业查看。" : "");
  if (history) example.pause();
  $("control").hidden = history;
  $("history").hidden = !history;
  $("past").setAttribute("aria-current",history);
  $("live").setAttribute("aria-current",!history);
  if (history) {
    $("overview").classList.remove("hasFeed");
    $("source").textContent = "只读回放";
    $("context").textContent = "回放时仅可查看作业记录。";
    $("sync").textContent = "";
    $("updated").parentElement.hidden = true;
    $("historyList").hidden = inspect;
    $("record").hidden = true;
    $("task").value = "";
    listLoaded = false;
    window.scrollTo(0,0);
    if (inspect && view?.task_id) lookup(view.task_id);
    else loadList();
  } else {
    $("video").pause();
    window.scrollTo(0,0);
    $("past").disabled = $("inspect").disabled = true;
    for (const button of $("actions").children) button.disabled = true;
    poll();
  }
}

async function connect() {
  const key = location.hash.slice(1);
  history.replaceState(null,"","/");
  try {
    if (key) {
      if (token) await api("disconnect",{}).catch(()=>{});
      const session = await api("session",{key});
      sessionStorage.token = token = session.token;
      sessionStorage.role = session.role;
    }
    if (!token) throw new Error();
    if (sessionStorage.role === "MAINTAINER") {
      const status = await api("maintenance");
      $("schema").textContent = "接口版本 "+status.schema_version;
      $("maint").hidden = false;
      $("identity").textContent = "维护人员 · 只读";
    } else {
      $("console").hidden = $("tabs").hidden = false;
      $("identity").textContent = "工位操作员";
      $("past").disabled = true;
      switchTab(false);
    }
    $("leave").hidden = false;
  } catch { $("login").hidden = false; }
}
for (const b of $("actions").children) { b.hidden = true; b.onclick = ()=>act(b.id); }
$("archive").ontoggle = async ()=>{
  if (!$("archive").open) return $("video").pause();
  if ($("video").src) return;
  try { $("video").src = await getArchive(); }
  catch { $("videoError").textContent = "录像加载失败，请检查连接或联系维护人员。"; }
};
$("query").onsubmit = e=>{ e.preventDefault(); lookup($("task").value.trim(),$("task")); };
$("retryClip").onclick = ()=>loadClip(recording.view.task_id,epoch);
$("taskVideo").onplay = ()=>$("video").pause();
$("video").onplay = ()=>$("taskVideo").pause();
$("prepared").onchange = ()=>{ if (mode === "live") paint(); };
$("seek").oninput = showFrame;
$("jump").onchange = ()=>{ $("seek").value = $("jump").value; showFrame(); };
$("download").onclick = async ()=>{
  try {
    const data = await api("tasks/"+encodeURIComponent(recording.view.task_id)+"/export");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
    a.download = "fold-summary.json";
    a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  } catch { $("notice").textContent = "下载失败，请确认连接后重试。"; }
};
// Keep the same session and controls, including pause and stop, while on the home page.
const focusPanel = document.querySelector(".work .focus");
function updateHome() {
  const finished = mode === "live" && terminal(view) && !measuring(view) && !awaitingRest(view);
  const showTask = (mode === "live" && (live(view) || terminal(view))) || awaitingRest(view);
  $("homeTask").classList.toggle("finished",finished);
  if ($("placement").hidden) setGuide(false);
  $("infeed").hidden = finished;
  $("homeResult").hidden = !finished;
  if (finished) {
    const facts = [["作业状态",view.transfer ? headline(view) : states[view.state]],
                   ["设备状态",stopLabel(view) || "待确认"]];
    if (whole(view)) facts.push(["整件质量",quality[view.result?.quality] || "未评估"]);
    facts.push(["处理建议",guidance(view) || "请查看作业结果。"]);
    fields("homeFacts",facts);
  }
  if (showTask && $("homeTask").hidden) {
    $("homeTask").append(focusPanel);
    window.scrollTo(0,0);
  }
  if (!showTask && !$("homeTask").hidden) document.querySelector(".work").append(focusPanel);
  $("homeTask").hidden = !showTask;
  if (mode === "history") setText("homeSource","只读回放");
  $("landing").setAttribute("aria-labelledby",showTask ? "state" : cameraSession ? "cameraTitle" : "landingTitle");
  const label = mode === "history" ? "返回作业记录" : finished ? "查看作业结果" : showTask ? "返回当前作业" : "进入工位";
  setText("entryLabel",label);
}

function setGuide(expanded) {
  $("placement").hidden = !expanded;
  $("showGuide").setAttribute("aria-expanded",String(expanded));
  setText("guideLabel",expanded ? "收起确认要点" : $("homeTask").classList.contains("finished") ? "下一件来料要求" : "来料确认要点");
}
$("showGuide").onclick = ()=>{
  const expand = $("placement").hidden;
  setGuide(expand);
  if (expand) {
    const behavior = matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth";
    $("placement").scrollIntoView({behavior,block:"nearest"});
  }
};
$("backToIntro").onclick = ()=>{
  setGuide(false);
  window.scrollTo(0,0);
  $("enter").focus({preventScroll:true});
};
$("home").onclick = ()=>{
  example.pause();
  $("video").pause();
  $("taskVideo").pause();
  setGuide(false);
  $("landing").classList.add("returned");
  updateHome();
  $("landing").show();
  if (cameraSession) $("overview").prepend($("cameraPanel"));
  window.scrollTo(0,0);
  $("enter").focus({preventScroll:true});
};
function restorePanel() {
  $("landing").classList.remove("returned");
  if (cameraSession) $("feed").prepend($("cameraPanel"));
  if (!$("homeTask").hidden) document.querySelector(".work").append(focusPanel);
  $("homeTask").hidden = true;
}
document.querySelector("#landing form").onsubmit = restorePanel;
$("landing").onclose = ()=>{
  if ($("landing").open) return;
  restorePanel();
  updateExamplePlayback();
  window.scrollTo(0,0);
  if (mode === "live" && view?.state === "READY") $("live").focus({preventScroll:true});
};

// A navigation click on the overview only switches panels. Never issue a job command.
function navigate(history) {
  if ($("landing").open) {
    restorePanel();
    $("landing").close();
  }
  if ((mode === "history") !== history) switchTab(history);
}
$("past").onclick = ()=>navigate(true);
$("inspect").onclick = ()=>switchTab(true,true);
$("live").onclick = ()=>navigate(false);
$("leave").onclick = async ()=>{
  example.pause();
  stopCamera();
  clearClip();
  epoch++;
  clearTimeout(timer);
  sessionStorage.removeItem("token");
  await api("disconnect",{}).catch(()=>{});
  location.reload();
};
window.addEventListener("offline",()=>freeze("网络已断开。"));
window.addEventListener("hashchange",()=>location.reload());
if (window.initStudio) window.initStudio();
else connect();
const info = document.querySelector(".info button");
info.onclick = () => { $("tooltip").hidden = false; info.focus(); };
info.onmouseenter = info.onfocus = () => { $("tooltip").hidden = false; };
info.onkeydown = e => { if (e.key === "Escape") $("tooltip").hidden = true; };
