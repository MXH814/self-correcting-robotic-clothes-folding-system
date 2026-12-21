"use strict";
const $ = id => document.getElementById(id);
// Only the optional local Isaac gateway supplies this extension.
const studio = window.foldStudio;
const states = {READY:"平铺一件上衣", VALIDATING:"正在检查", RUNNING:"正在折叠", RECOVERING:"正在重新抓取衣袖",
  PAUSED:"任务已暂停", WAITING_ASSISTANCE:"等待帮助", ASSISTING:"你已接管", COMPLETED:"折叠步骤已完成",
  FAILED:"未能完成折叠", TERMINATED:"任务已终止"};
const stops = {CONFIRMED:"已确认停稳", STOPPING:"已收到停止请求，正在确认停稳", NOT_REQUESTED:"未要求停下",
  REQUEST_ACCEPTED:"已请求停止", UNCONFIRMED:"尚未确认停稳"};
const rights = {NONE:"暂未接管", MANUAL:"由你控制", AUTO:"设备自动控制"};
const stages = {LEFT:"左袖",RIGHT:"右袖",FINISH:"收尾"};
const graspReasons = {
  ORIGINAL_CUFF_UNCONFIRMED:"无法确认夹住的是原袖口，已暂停后续动作",
  MATERIAL_TRACKING_UNAVAILABLE:"缺少追踪衣料位置所需的材料点，已暂停后续动作",
  GRASP_SENSOR_UNAVAILABLE:"缺少抓持检测输入，已暂停后续动作",
  GRASP_EVIDENCE_INVALID:"无法识别抓持检测结果，已暂停后续动作"
};
const reasons = {
  PREPARATION_REQUIRED:"准备检查未通过。请确认衣物和台面，仍无法开始时请刷新页面。",
  REST_TIMEOUT:"等待停稳超时。请勿触碰衣物，请联系维护人员。",
  DISPATCH_EXPIRED:"设备未能及时开始动作。请重新准备衣物。",
  INSIDE_WORKSPACE_REQUIRED:"衣物超出台面范围。请重新接管，调整后再交还。",
  RETURN_CHECK_FAILED:"交还检查未通过。请重新接管并检查衣物位置。",
  MODEL_OR_CALIBRATION_UNAVAILABLE:"暂时无法判断衣物位置，已请求帮助。",
  CONFLICT_OR_HOLD_UNCONFIRMED:"无法确认衣袖是否夹稳，已请求帮助。",
  SLEEVE_ONLY:"整件上衣还没折完。请终止本次任务。",
  RECHECK_REQUIRED:"正在复查衣袖的位置。", RECOVERY_ACCEPTED:"设备准备重新抓取衣袖。",
  EXECUTING_RECOVERY:"设备正在自行处理，请勿触碰衣物。", HOLD_CHECK_PENDING:"正在检查衣袖是否夹稳。",
  LOCAL_HOLD_ONLY:"衣袖已重新夹稳，整件的折叠效果还需检查。",
  LOG_WRITE_FAILED:"无法保存记录，操作已锁定。请联系维护人员。",
  UI_DISCONNECTED:"连接已中断。请在详情中核对任务号。",
  OLD_GENERATION:"控制权已变化，请查看最新状态。",
  BIND_NOT_PERMITTED:"暂时无法连接。请核对任务号，确认原页面已断开。",
  ACTION_NOT_ALLOWED:"当前无法执行这一步。", TASK_NOT_VISIBLE:"找不到这次叠衣记录，请核对任务号。",
  NOT_CONTROLLER:"当前页面无法控制设备。", DEVICE_BUSY:"设备正在使用中，请稍后再试。",
  ADAPTER_DISCONNECTED:"设备连接中断，无法确认是否已停稳。",
  CANCELLED:"检查已取消。", REST_PENDING:"正在确认设备是否停稳。",
  IDEMPOTENCY_CONFLICT:"这次操作未重复提交，请核对任务记录。",
  TIME_EXHAUSTED:"本次操作已超时。", BUDGET_EXHAUSTED:"已达到本次任务的使用上限。",
  THREE_UNUSABLE:"多次未能看清衣物的位置。", STALE_OBSERVATION:"无法获取最新的衣物位置。",
  ADAPTER_REJECTED:"设备未能执行这一步。", ACQUISITION_TIMEOUT:"等待衣物位置更新超时。"
};
const names = {
  HALT_REQUESTED:"已要求设备停下", HALT_ACK:"设备已收到停止请求", REST_CONFIRMED:"设备已停稳",
  VALIDATION_ACCEPTED:"检查通过", VALIDATION_REJECTED:"检查未通过", VALIDATION_STARTED:"开始检查",
  INTENT_ACCEPTED:"已收到操作请求", ORDER_ACCEPTED:"设备已接受动作", DISPATCH_PREPARED:"准备发送动作",
  ORDER_SENT:"已通知设备执行动作", SEGMENT_FINISHED:"本步动作结束", RECOVERY_VERIFIED:"已复查衣袖是否夹稳",
  OBSERVATION:"已更新衣物位置", FINDING:"已检查衣物状态", SCORE_FINISHED:"已评估调整方式", DECISION_STARTED:"正在判断如何调整",
  REST_TIMEOUT:"等待停稳超时", OLD_GENERATION:"已忽略过期的反馈", UI_REBOUND:"已重新连接任务", UI_SESSION_LOST:"控制页面已断开",
  EVALUATION:"已补充折叠效果", REST_REJECTED:"未能确认停稳", UNUSABLE:"暂时无法判断衣物位置",
  VALIDATION_CANCELLED:"已取消检查", RECOVERY_CLEARED:"已结束本次纠正"
};
const sources = {synthetic:"软件模拟",simulation:"实时仿真",replay:"历史回放"};
const accepted = {TAKE_CONTROL:"你已接管", ADJUST:"已收到调整请求", ASK_HELP:"已请求帮助",
  PAUSE:"已收到暂停请求", TERMINATE:"已收到终止请求", CANCEL_START:"已取消启动检查"};
function eventLabel(e) {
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
const awaitingRest = v => ["REQUEST_ACCEPTED","STOPPING","UNCONFIRMED"].includes(v?.stop);
const value = x => x === true ? "是" : x === false ? "否" : x ?? "待确认";
const node = (tag,text) => Object.assign(document.createElement(tag),{textContent:text});
let token = sessionStorage.token, view, cursor = 0, events = [], pending, busy = false;
let beforeTermination;
let mode = "login", epoch = 0, lastBeat = 0, lastOK = 0, timer, recording, uncheckedStart;

async function api(path, data, extra={}) {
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
  setText("toggleExample",examplePaused ? "播放示例" : "暂停示例");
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
  if (visible) setText("exampleLabel",terminal(v) ? "示例录像 · 与本次任务无关" : "仿真示例录像");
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
function stopCamera(keepSize=false) {
  if (!keepSize) studio?.restoreCamera();
  clearTimeout(cameraSession?.timer);
  cameraSession = null;
  $("camera").getContext("2d").clearRect(0,0,$("camera").width,$("camera").height);
  $("cameraPanel").hidden = true;
  $("cameraStop").hidden = $("cameraInfo").hidden = true;
  $("control").classList.remove("withCamera");
}

function syncCamera(enabled) {
  if (!enabled) {
    if (cameraSession) stopCamera();
    return;
  }
  const task = view.task_id || "preview";
  if (cameraSession?.task === task) return;
  stopCamera(true);  // Keep the preview zoom when it becomes the live task.
  $("cameraPanel").hidden = false;
  $("cameraInfo").hidden = false;
  $("control").classList.add("withCamera");
  $("cameraTask").textContent = view.task_id ? task : "准备画面";
  $("cameraFrame").textContent = "";
  $("cameraState").textContent = "等待画面";
  $("cameraState").dataset.live = "false";
  $("cameraError").hidden = true;
  cameraSession = {task, frame:"", updated:0};
  readCamera(cameraSession);
}

async function readCamera(session) {
  try {
    const result = await api("camera/latest",undefined,{"X-Frame":session.frame});
    if (session !== cameraSession) return;
    if (result && result.headers.get("X-Task") === session.task) {
      const image = await createImageBitmap(result.blob);
      try {
        if (session !== cameraSession) return;
        const canvas = $("camera");
        canvas.getContext("2d").drawImage(image,0,0,canvas.width,canvas.height);
      } finally { image.close(); }
      session.frame = result.headers.get("X-Frame");
      session.updated = performance.now();
      $("cameraFrame").textContent = session.task === "preview" ? "640 × 480" : "采集帧 "+session.frame;
    }
    const waiting = ["PAUSED","WAITING_ASSISTANCE","ASSISTING"].includes(view.state);
    const label = !session.frame ? "等待画面" : terminal(view) ? "最后画面" :
      !view.task_id ? "准备画面" : waiting ? "画面已暂停" :
      performance.now()-session.updated > 1000 ? "画面暂未更新" : "实时";
    setText("cameraState",label);
    $("cameraState").dataset.live = String(label === "实时");
    $("cameraError").hidden = true;
  } catch {
    if (session !== cameraSession) return;
    setText("cameraState","相机连接中断");
    $("cameraState").dataset.live = "false";
    $("cameraError").textContent = "正在重新连接。请根据设备状态确认是否停稳。";
    $("cameraError").hidden = false;
  }
  if (session === cameraSession && !(terminal(view) && session.frame && $("cameraError").hidden))
    session.timer = setTimeout(()=>readCamera(session),live(view) ? 75 : 350);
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
  $("clipNote").textContent = "正在准备录像…";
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
    $("clipNote").textContent = e.status === 409 ? "任务或停止检查尚未结束，请稍后重试。" :
      e.status === 404 ? "本次任务没有可用录像。" : "暂时无法播放录像，请稍后重试。";
    $("retryClip").hidden = false;
  }
}

// Keep selectable task numbers and expanded details stable during polling.
const previousFields = new Map();
function fields(id,rows) {
  const key = JSON.stringify(rows);
  if (previousFields.get(id) === key) return;
  previousFields.set(id,key);
  $(id).replaceChildren(...rows.map(([name,val])=>{
    const pair = node("div","");
    pair.append(node("dt",name),node("dd",value(val)));
    return pair;
  }));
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
  if (cause === "REST_TIMEOUT") return "等待设备停稳超时，未能确认设备已停稳";
  if (cause === "PROCESS_INTERRUPTED") return "运行中断，叠衣未完成";
  if (cause === "ADAPTER_DISCONNECTED") return "折叠时设备连接中断";
  if (r.outcome === "FAILED") return ({
    TIME_EXHAUSTED:"折叠超时", BUDGET_EXHAUSTED:"已达到本次任务的使用上限",
    LOG_WRITE_FAILED:"未能保存叠衣记录", EXECUTION_UNCERTAIN:"未能确认设备动作是否完成"
  })[cause] || "折叠未完成，具体原因见叠衣过程";
  if (r.outcome !== "TERMINATED") return "";
  // Only attribute termination to the final help request if it was not resolved.
  const previous = priorEvent(record.view,record.events);
  const grasp = graspHelp(record.view,previous);
  if (grasp) return grasp;
  if (previous?.state !== "WAITING_ASSISTANCE") return "";
  if (previous.reason_code === "MODEL_OR_CALIBRATION_UNAVAILABLE") return "当时无法判断衣物位置，任务在等待帮助时结束";
  if (previous.reason_code === "SLEEVE_ONLY") return "本次只折了左袖，整件上衣还没折完";
  return "";
}

function results(id,r,record=null) {
  const recovery = {HELD:"已重新夹稳",UNCONFIRMED:"未证实已夹稳",CHECK_PENDING:"等待复检"};
  // Completion describes the sequence, not the quality of the fold.
  const notes = [];
  const reason = record && replayReason(r,record);
  if (reason) notes.push(reason);
  if (r.quality === "PASS") notes.push("折叠效果合格");
  if (r.quality === "FAIL") notes.push("折叠效果不合格");
  const recovered = recoverySummary(r.local_recovery,r.quality);
  if (recovered) notes.push(recovered);
  if (r.manual) notes.push("中途有人接管");
  else if (r.help_requested && !reason) notes.push("中途请求过帮助");
  else if (r.autonomous_success === true) notes.push("设备独立完成");
  setText(id === "summary" ? "resultNote" : "recordNote",notes.join(" · "));
  const task = record?.view ?? view;
  const autonomous = task.source === "simulation" && task.evaluation_eligible === false &&
    r.autonomous_success == null ? "本次不评价" : r.autonomous_success;
  fields(id,[["叠衣结果",states[r.outcome] || "尚未结束"],["折叠效果",quality[r.quality] || "待确认"],
    ["重新抓取结果",recovery[r.local_recovery] ?? "暂无结论"],["是否请求帮助",r.help_requested],
    ["是否有人接管",r.manual],["是否自主叠好",autonomous]]);
}

const adjustmentId = "realign";
function canAdjust(v) {
  return v.allowed.includes("ADJUST") && Array.isArray(v.adjustments) &&
    v.adjustments.includes(adjustmentId);
}

function sleeveOnly(v) {
  return v.source === "simulation" && v.task_scope === "left_sleeve";
}

function guidance(v) {
  const scenarioHint = studio?.guidance(v);
  if (scenarioHint !== undefined) return scenarioHint;
  const foldHint = foldGuidance(v);
  if (foldHint) return foldHint;
  const reason = reasons[v.reason_code] || "";
  if (v.reason_code === "ADAPTER_DISCONNECTED" && v.stop === "CONFIRMED")
    return "设备重连后已重新确认停稳，本次叠衣已结束。";
  if (v.stop === "UNCONFIRMED")
    return v.reason_code === "REST_TIMEOUT" ? reason : "无法确认设备是否停稳。请勿触碰衣物，请联系维护人员。";
  if (["REQUEST_ACCEPTED","STOPPING"].includes(v.stop)) {
    if (v.validation_origin === "START") return "已收到启动请求，检查通过后会自动开始。请勿触碰衣物。";
    if (v.validation_origin === "RETURN") return "已交还控制，仍在确认停稳。请勿触碰衣物。";
    if (cameraSession) {
      const help = graspHelp(v);
      return (help ? help+"。" : "")+"停稳前请勿触碰衣物。";
    }
    return (v.stop === "STOPPING" ? "设备已收到停止请求。" : "已请求停止。")+"还未确认停稳，请勿触碰衣物。";
  }
  if (terminal(v) && v.reason_code === "LOCAL_HOLD_ONLY" && v.result?.local_recovery === "HELD") return "";
  const grasp = graspHelp(v,beforeTermination);
  if (grasp) return grasp+"。"+(v.state === "WAITING_ASSISTANCE" ? "请在确认停稳后终止本轮。" : "");
  if (terminal(v)) return reason || (v.state === "FAILED" ? "请查看最近进展，核对停止原因。" : "");
  if (!v.allowed.length && live(v)) return "当前只能查看。请先在详情中核对任务号，确认原页面已断开。";
  if (v.validation_origin === "RETURN") return "你已交还控制。检查通过前请勿碰衣物。";
  if (sleeveOnly(v) && v.state === "PAUSED")
    return v.reason_code === "SLEEVE_ONLY" ? reason : v.allowed.includes("RESUME") ?
      "本次只能折左袖，无法手动调整衣物。" : "无法继续时，请终止任务后重新准备。";
  if (cameraSession && v.state === "RUNNING") {
    if (reason) return reason;
    return (stages[v.stage] ? "正在处理"+stages[v.stage]+"，" : "")+"请等待，勿触碰衣物。";
  }
  if (v.state === "ASSISTING") {
    if (canAdjust(v)) return "调整完成后，请将双手移出台面，再交还控制。";
    if (v.allowed.includes("RETURN")) return "当前无法调整衣物，可以交还控制。";
    if (v.allowed.includes("ADJUST")) return "当前设备无法调整衣物。";
    return "正在处理调整，请等待。";
  }
  if (v.state === "WAITING_ASSISTANCE") {
    if (sleeveOnly(v) && v.reason_code === "SLEEVE_ONLY") return reason;
    if (sleeveOnly(v) && v.reason_code === "MODEL_OR_CALIBRATION_UNAVAILABLE")
      return "暂时无法判断衣物位置。请勿触碰衣物，请终止本次任务。";
    if (!v.allowed.includes("TAKE_CONTROL")) return "暂时无法接管，请勿调整衣物。";
    if (["RETURN_CHECK_FAILED","INSIDE_WORKSPACE_REQUIRED"].includes(v.reason_code)) return reason;
    return (v.reason_code === "CONFLICT_OR_HOLD_UNCONFIRMED" ? "无法确认衣袖是否夹稳。" : "")+"请先接管，再调整衣物。";
  }
  if (v.state === "READY") return reason || (sleeveOnly(v) ? "本次只测试左袖，不会折完整件上衣。" : "");
  return reason || ({
    VALIDATING:"", RUNNING:sleeveOnly(v) ? "动作进行中，请勿触碰衣物。" : "需要整理衣物时，请先暂停。",
    RECOVERING:"设备正在自行处理，请勿触碰衣物。",
    PAUSED:v.allowed.includes("ASK_HELP") ? "如需调整衣物，请先请求帮助，再接管。" : ""
  }[v.state] ?? "正在获取最新状态。");
}

function setText(id,text) {
  if ($(id).textContent !== text) $(id).textContent = text;
}

function present(v) {
  const done = terminal(v), ready = v.state === "READY";
  const waiting = awaitingRest(v);
  const warn = waiting || ["WAITING_ASSISTANCE","FAILED"].includes(v.state);
  const active = ["RUNNING","RECOVERING"].includes(v.state);
  const mark = warn ? "caution" : active || v.state === "VALIDATING" ? "working" :
    v.state === "PAUSED" ? "hold" : "idle";
  $("device").dataset.mark = mark;
  $("control").dataset.mark = mark;
  const showingExample = showExample(v);
  $("control").classList.toggle("withCamera",!!cameraSession || showingExample);
  $("device").hidden = done || !!cameraSession || showingExample;
  $("safety").hidden = done || !!cameraSession;
  // A stop confirmation can belong to the last checkpoint of a running task.
  const inMotion = active || v.state === "VALIDATING" ||
    (v.state === "ASSISTING" && !v.allowed.includes("RETURN") && !canAdjust(v));
  $("cameraStop").hidden = !cameraSession || (!waiting && (inMotion || v.stop !== "CONFIRMED"));
  if (cameraSession) {
    setText("cameraStop",$("cameraStop").hidden ? "" :
      v.stop === "CONFIRMED" ? "设备已停稳" : stops[v.stop]);
    $("cameraStop").dataset.warn = String(waiting);
  }

  const source = whole(v) ? "实时仿真 · 整件折叠" : sleeveOnly(v) ? "实时仿真 · 仅左袖" : sources[v.source];
  setText("source",source);
  setText("homeSource",source);
  $("context").textContent = v.source === "synthetic" ? "模拟操作，不会启动真实设备。" :
    sleeveOnly(v) ? "只支持左袖动作，无法人工调整。" :
    whole(v) ? "本次在虚拟环境中折叠一件平铺的上衣。真实衣物的抓取效果还没有验证。" : "正在使用仿真设备。";

  const sleeveDone = sleeveOnly(v) && v.state === "WAITING_ASSISTANCE" && v.reason_code === "SLEEVE_ONLY";
  setText("state",sleeveDone ? "左袖动作已结束" : states[v.state] || "正在获取状态");
  $("state").parentElement.dataset.warn = String(warn);
  $("motion").textContent = inMotion && !waiting ? (active ? stages[v.stage] || "折叠中" : "处理中") :
    ready && v.stop === "CONFIRMED" ? "设备已停稳" : stops[v.stop] || "状态待确认";
  $("controlBy").textContent = ready ? "" :
    v.state === "ASSISTING" && !v.allowed.includes("RETURN") && !v.allowed.includes("ADJUST") ?
      "暂时无法操作" : v.authority === "NONE" ? "" : rights[v.authority] || "控制权待确认";

  $("outcomeDetails").hidden = !done;
  if (!done) $("outcomeDetails").open = false;
  $("inspect").hidden = !done;
  $("inspect").classList.toggle("primary",done && !!cameraSession && !v.allowed.includes("START"));
  $("consequence").hidden = !v.allowed.includes("TERMINATE");
  setText("prepLabel",done ? "下一件上衣已展开，没有打结，台面无杂物" : "上衣已展开，没有打结，台面无杂物");
  $("activity").hidden = !events.length;
  setText("startText",done ? "再叠一件" : "开始折叠");
  setText("takeText",["RETURN_CHECK_FAILED","INSIDE_WORKSPACE_REQUIRED"].includes(v.reason_code) ? "重新接管" : "由我接管");
}

function paint() {
  if (!view) return;
  const v = view, ready = (v.state === "READY" || terminal(v)) && v.allowed.includes("START");
  // PREPARATION_REQUIRED also covers a profile mismatch. Only blame the checkbox
  // when this tab submitted an unchecked START and the matching request failed.
  const missing = ready && v.reason_code === "PREPARATION_REQUIRED" && uncheckedStart &&
    v.request_id === uncheckedStart;
  const showError = !!missing && !$("prepared").checked;
  $("prepError").hidden = !showError;
  $("prepared").setAttribute("aria-invalid",String(showError));
  setText("hint",missing ? (showError ? "准备检查未通过。" : "已勾选，可以重新开始。") : guidance(v));
  $("prep").hidden = !!studio || !ready;
  $("results").hidden = !terminal(v);
  if (terminal(v)) results("summary",v.result);
  present(v);
  const previousRest = v.stop === "CONFIRMED" && ["RUNNING","RECOVERING","VALIDATING"].includes(v.state);
  fields("facts",[[previousRest ? "上次停稳检查" : "停止状态",stops[v.stop]],["控制方式",rights[v.authority] || "待确认"],["折叠阶段",stages[v.stage] ?? "未开始"],
    ["重新抓取",(v.attempts ?? "—")+" 次"+(v.remaining ? "，剩余 "+v.remaining.attempts+" 次" : "")],
    ["模拟剩余时间",v.remaining ? v.remaining.active_sim_s.toFixed(1)+" 秒" : "待确认"]]);
  const metadata = [
    ["任务号",v.task_id || "未创建"],["请求号",v.request_id],
    ["控制代次",v.control_generation],["事件序号",v.sequence_no],
    ["阶段代码",v.stage],["接口版本",v.schema_version],["配置版本",v.profile_version],
    ["状态代码",v.reason_code],["评估代码",v.result?.quality_reason],
    ["求助原因",v.help_reason],["关联观察号",v.help_observation_id],
    ["设备配置",["固定桌面 · 双臂 · 单件上衣",v.evidence_mode === "geometry_diagnostic" ? "几何诊断" : "",
     whole(v) ? "已知网格 · 仿真接触垫" : v.evaluation_eligible ? "" : "本次仅供演示"].filter(Boolean).join(" · ")]
  ];
  const awaitingUpdate = busy || !!pending;
  $("home").disabled = awaitingUpdate && !live(v);
  if ($("landing").open && $("landing").classList.contains("returned")) updateHome();
  $("inspect").disabled = !terminal(v) || awaitingUpdate;
  $("past").disabled = live(v) || awaitingUpdate;
  for (const b of $("actions").children) {
    const bind = b.id === "bind" && !v.allowed.length && ["PAUSED","WAITING_ASSISTANCE"].includes(v.state);
    const offered = v.allowed.includes(b.id);
    const allowed = b.id === "ADJUST" ? canAdjust(v) : offered;
    b.hidden = !(bind || offered || (b.id === "TAKE_CONTROL" && v.state === "WAITING_ASSISTANCE" && !sleeveOnly(v) && !whole(v)));
    b.disabled = mode !== "live" || (!allowed && !bind) || (b.id !== "TERMINATE" && awaitingUpdate);
  }
  studio?.paint(v,awaitingUpdate,cameraSession);
  paintFold(v);
  $("events").replaceChildren(...events.slice(-5).reverse().map(e=>{
    const li = node("li","");
    li.append(node("time",new Date(e.utc).toLocaleTimeString("zh-CN")),node("span",eventLabel(e)));
    return li;
  }));
  if (events.length) metadata.push(["事件编号",events.slice(-5).map(e=>e.sequence_no).join("、")]);
  fields("ids",metadata.filter(([,val])=>val != null && val !== ""));
}

function priorEvent(v,history) {
  return history.findLast(e=>e.task_id === v.task_id && e.state !== "TERMINATED");
}

function accept(packet) {
  const v = packet.view;
  if (v.schema_version !== "folding-a3/1" || !["synthetic","simulation"].includes(v.source)
      || !Array.isArray(v.allowed) || !Object.hasOwn(states,v.state)) throw new Error("INVALID_VIEW");
  if (!packet.reset && (packet.cursor < cursor || (v.task_id && v.task_id === view?.task_id &&
      (v.sequence_no < view.sequence_no || v.control_generation < view.control_generation)))) return false;
  if (packet.reset || v.task_id !== view?.task_id) {
    events = [];
    beforeTermination = undefined;
  }
  if (packet.reset) cursor = 0;
  const seen = new Set(events.map(e=>e.event_cursor));
  for (const event of packet.events) {
    if (v.task_id && event.task_id === v.task_id && event.event_cursor > cursor && !seen.has(event.event_cursor)) {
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
      "未收到确认，请先查看任务记录。操作没有重复发送。";
    pending = null;
  }
  return true;
}

function freeze(message) {
  stopCamera();
  clearClip();
  mode = "offline";
  $("examplePanel").hidden = true;
  $("safety").hidden = false;
  example.pause();
  $("home").disabled = true;
  $("landing").close();
  epoch++;
  clearTimeout(timer);
  $("device").dataset.mark = "caution";
  $("motion").textContent = "设备状态未知";
  $("controlBy").textContent = "操作已锁定";
  setText("state","连接已断开");
  setText("hint","");
  $("banner").textContent = message+" 操作已冻结，请勿触碰衣物。用启动窗口中的完整链接重连后，请先核对任务。";
  $("past").disabled = $("inspect").disabled = $("live").disabled = $("leave").disabled = true;
  for (const button of $("actions").children) button.disabled = true;
  sessionStorage.removeItem("token");
  if (token) api("disconnect",{}).catch(()=>{});
  studio?.disconnected(message);
}

async function poll() {
  const stamp = epoch;
  if (mode !== "live") return;
  try {
    const packet = await api("snapshot?after="+cursor);
    if (stamp !== epoch) return;
    if (!accept(packet)) throw new Error("STALE_VIEW");
    syncCamera(packet.camera && view.source === "simulation");
    lastOK = performance.now();
    $("sync").textContent = "上次更新 "+new Date().toLocaleTimeString("zh-CN");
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
  if (mode !== "live" || $(action).disabled || $(action).hidden) return;
  if (action === "ADJUST" && !canAdjust(view)) return;
  if (performance.now()-lastOK > 1500) return freeze("设备状态未及时更新。");
  const id = crypto.randomUUID(), initial = ["START","CANCEL_START"].includes(action);
  const start = {profile_version:view.profile_version};
  if (!studio) start.prepared = $("prepared").checked;
  const payload = {START:start,
    ADJUST:{adjustment_id:adjustmentId},CANCEL_START:{request_id:view.request_id}}[action] || {};
  const data = {request_id:id,idempotency_key:id,action,payload,task_id:initial?null:view.task_id,
    control_generation:initial?null:view.control_generation};
  const stamp = ++epoch;
  clearTimeout(timer);
  if (!studio && action === "START") uncheckedStart = payload.prepared ? null : id;
  busy = true;
  pending = {id,start:performance.now()};
  paint();
  try {
    $("diagnostic").textContent = "";
    const receipt = action === "bind" ? await api("bind",{task_id:view.task_id}) : await api("intents",data);
    if (stamp !== epoch) return;
    if (action === "bind") {
      pending = null;
      $("receipt").textContent = receipt.ok ? "已重新连接原任务。" : "无法重新连接，请核对任务号。";
    } else {
      if (receipt.original) $("diagnostic").textContent = "上次处理结果 · "+receipt.original.disposition;
      if (action === "START") $("prepared").checked = false;
      $("receipt").textContent = receipt.original ? "这一步已提交过，没有重复执行。" : "正在等待设备确认。";
    }
  } catch (e) {
    if (stamp !== epoch) return;
    pending = null;
    if (!e.status || e.status === 401 || e.status >= 500) return freeze("未收到操作结果。");
    $("diagnostic").textContent = "最近一次操作提示 · "+e.message;
    $("receipt").textContent = reasons[e.message] || "操作未执行，请查看当前任务状态。";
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
  const date = node("span","");
  date.className = "date";
  const source = item.sleeve_only ? "仅左袖" : whole(item) ? "整件折叠仿真" : sources[item.source];
  date.append(time,node("small",[source,duration(item.duration_s)].filter(Boolean).join(" · ")));
  const result = node("span",outcomeNames[item.outcome] || "未知");
  result.className = "outcome";
  const notes = [];
  if (["PASS","FAIL"].includes(item.quality) || (whole(item) && item.quality === "NOT_ASSESSED"))
    notes.push("折叠效果"+quality[item.quality]);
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
  button.append(date,result,assistance,arrow);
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
    $("emptyTitle").textContent = outcome ? "没有符合条件的记录" : "还没有叠衣记录";
    if (append && rows.length) rows[0].firstChild.focus({preventScroll:true});
  } catch(e) {
    if (stamp !== epoch) return;
    $("notice").classList.remove("loading");
    const legacy = e.status === 404 && e.message === "NOT_FOUND";
    $("notice").textContent = legacy ? "此服务仅支持按任务号查询。" :
      e.status === 401 ? "连接已失效，请重新打开完整链接。" : "暂时无法读取叠衣记录。";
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
    $("recordTitle").textContent = states[data.result.outcome] || "叠衣记录";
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
  stopCamera();
  clearClip();
  clearTimeout(timer);
  epoch++;
  mode = history ? "history" : "live";
  setText("banner",history && awaitingRest(view) ? "离开当前任务时还未确认停稳。请勿触碰衣物，请返回当前任务查看。" : "");
  if (history) example.pause();
  $("control").hidden = history;
  $("history").hidden = !history;
  $("past").setAttribute("aria-current",history);
  $("live").setAttribute("aria-current",!history);
  if (history) {
    $("source").textContent = "只读回放";
    $("context").textContent = "回放期间不会向设备发送操作或维持控制连接。";
    $("sync").textContent = "";
    $("historyList").hidden = inspect;
    $("record").hidden = true;
    $("task").value = "";
    listLoaded = false;
    window.scrollTo(0,0);
    if (inspect && view?.task_id) lookup(view.task_id);
    else loadList();
  } else {
    $("video").pause();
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
      $("identity").textContent = "家庭用户";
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
  const active = (mode === "live" && live(view)) || awaitingRest(view);
  if (active && $("homeTask").hidden) {
    $("homeTask").append(focusPanel);
    window.scrollTo(0,0);
  }
  if (!active && !$("homeTask").hidden) document.querySelector(".work").prepend(focusPanel);
  $("homeTask").hidden = !active;
  $("landing").setAttribute("aria-labelledby",active ? "state" : "landingTitle");
  const label = mode === "history" ? "返回叠衣记录" : active ? "返回当前任务" : "进入叠衣";
  setText("entryLabel",label);
}

function scrollHome(destination,focus) {
  focus.focus({preventScroll:true});
  destination.scrollIntoView({behavior:matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth"});
}
$("showGuide").onclick = ()=>scrollHome($("placement"),$("placement"));
$("backToIntro").onclick = ()=>scrollHome($("landing"),$("enter"));
// Servers started before the wide cover was added still serve the original photo.
function useSquareCover() {
  $("cover").onerror = null;
  $("cover").classList.add("square");
  $("cover").src = "/shirt.png";
}
$("cover").onerror = useSquareCover;
if ($("cover").complete && !$("cover").naturalWidth) useSquareCover();
$("home").onclick = ()=>{
  example.pause();
  $("video").pause();
  $("taskVideo").pause();
  $("landing").classList.add("returned");
  updateHome();
  $("landing").show();
  window.scrollTo(0,0);
  $("enter").focus({preventScroll:true});
};
function restorePanel() {
  $("landing").classList.remove("returned");
  if (!$("homeTask").hidden) document.querySelector(".work").prepend(focusPanel);
  $("homeTask").hidden = true;
}
document.querySelector("#landing form").onsubmit = restorePanel;
$("landing").onclose = ()=>{
  if ($("landing").open) return;
  restorePanel();
  updateExamplePlayback();
  window.scrollTo(0,0);
  $("home").focus({preventScroll:true});
};

$("past").onclick = ()=>switchTab(true);
$("inspect").onclick = ()=>switchTab(true,true);
$("live").onclick = ()=>{ if (mode === "history") switchTab(false); };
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
if (!studio) {
  window.addEventListener("hashchange",()=>location.reload());
  connect();
} else if (location.pathname === "/task") {
  studio.openTask().then(session=>{
    if (!session) return;
    sessionStorage.token = token = session.token || token;
    sessionStorage.role = session.role;
    $("console").hidden = $("tabs").hidden = false;
    switchTab(false);
  }).catch(()=>studio.disconnected("无法连接当前场景。"));
} else {
  setupScenePicker();
}
const info = document.querySelector(".info button");
info.onclick = () => { $("tooltip").hidden = false; info.focus(); };
info.onmouseenter = info.onfocus = () => { $("tooltip").hidden = false; };
info.onkeydown = e => { if (e.key === "Escape") $("tooltip").hidden = true; };
