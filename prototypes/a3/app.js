"use strict";
const $ = id => document.getElementById(id);
const states = {READY:"准备折叠", VALIDATING:"正在检查", RUNNING:"正在折叠", RECOVERING:"正在尝试恢复",
  PAUSED:"任务已暂停", WAITING_ASSISTANCE:"等待协助", ASSISTING:"人工接管中", COMPLETED:"折叠流程已完成",
  FAILED:"任务失败", TERMINATED:"任务已终止"};
const stops = {CONFIRMED:"已确认停稳", STOPPING:"已收到回执，仍在确认", NOT_REQUESTED:"未请求停止",
  REQUEST_ACCEPTED:"已请求停止", UNCONFIRMED:"停稳未证实"};
const rights = {NONE:"无人控制", MANUAL:"人工", AUTO:"自动"};
const stages = {LEFT:"左袖",RIGHT:"右袖",FINISH:"收尾"};
const reasons = {
  PREPARATION_REQUIRED:"准备检查未通过。请重新确认衣物和台面。若已勾选仍无法启动，请刷新后重试。",
  REST_TIMEOUT:"停稳确认超时。所有调整已锁定，请联系维护人员检查设备。",
  DISPATCH_EXPIRED:"动作执行前授权或测量已过期。本次任务已停止派发，请重新准备场景。",
  INSIDE_WORKSPACE_REQUIRED:"归还失败，衣物超出工作区。请重新接管，调整后再归还。",
  RETURN_CHECK_FAILED:"归还检查失败，请重新接管并核对衣物位置。",
  MODEL_OR_CALIBRATION_UNAVAILABLE:"模型或标定不可用，系统已请求协助。",
  CONFLICT_OR_HOLD_UNCONFIRMED:"无法确认衣袖是否夹稳，系统已请求协助。",
  SLEEVE_ONLY:"左袖诊断动作已结束。整件尚未折完，请终止本次诊断。",
  RECHECK_REQUIRED:"检测到异常，正在复查当前状态。", RECOVERY_ACCEPTED:"恢复请求已获授权，等待执行。",
  EXECUTING_RECOVERY:"正在重新抓取，请等待复检。", HOLD_CHECK_PENDING:"正在检查衣袖是否重新夹稳。",
  LOCAL_HOLD_ONLY:"已重新夹稳，整件衣物仍需单独评估。", LOG_WRITE_FAILED:"记录失败，操作已锁定。",
  UI_DISCONNECTED:"原会话已断开，请核对任务号。", OLD_GENERATION:"控制权限已变化，请核对最新状态。",
  BIND_NOT_PERMITTED:"暂时无法绑定，请确认原会话已断开并核对任务号。",
  ACTION_NOT_ALLOWED:"当前不允许该操作。", TASK_NOT_VISIBLE:"未找到可查看的任务。",
  NOT_CONTROLLER:"本会话没有控制权。", DEVICE_BUSY:"设备正在使用中。",
  ADAPTER_DISCONNECTED:"设备失联，停止状态未知。", CANCELLED:"已取消检查。",
  REST_PENDING:"正在检查新的停稳证据。", IDEMPOTENCY_CONFLICT:"请求编号冲突，未重发操作。"
};
const names = {HALT_REQUESTED:"发出停止请求", HALT_ACK:"收到停止回执", REST_CONFIRMED:"已核实停稳",
  VALIDATION_ACCEPTED:"检查通过", VALIDATION_REJECTED:"检查未通过", VALIDATION_STARTED:"开始检查",
  INTENT_ACCEPTED:"接受操作", ORDER_ACCEPTED:"动作获授权", DISPATCH_PREPARED:"派发已登记",
  ORDER_SENT:"已发送动作", SEGMENT_FINISHED:"动作段结束", RECOVERY_VERIFIED:"已复核抓持",
  OBSERVATION:"收到观测", FINDING:"检测报告", SCORE_FINISHED:"评分完成", DECISION_STARTED:"开始判定",
  REST_TIMEOUT:"停稳超时", OLD_GENERATION:"忽略旧代反馈", UI_REBOUND:"已重新绑定", UI_SESSION_LOST:"会话失联",
  EVALUATION:"追加离线评价"};
const sources = {synthetic:"可控软件替身",simulation:"实时仿真",replay:"历史回放"};
const accepted = {TAKE_CONTROL:"已接管控制", ADJUST:"已接受衣物调整请求", ASK_HELP:"已请求协助",
  PAUSE:"已接受暂停请求", TERMINATE:"已接受终止请求", CANCEL_START:"已取消启动检查"};
function eventLabel(e) {
  if (e.event === "INTENT_ACCEPTED" && Object.hasOwn(accepted,e.action)) return accepted[e.action];
  if (e.action === "RETURN") {
    if (e.event === "VALIDATION_STARTED") return "已归还控制，正在检查";
    if (e.event === "VALIDATION_REJECTED") return "归还检查未通过";
    if (e.event === "VALIDATION_ACCEPTED") return "归还检查通过，恢复自动控制";
  }
  return names[e.event] || e.event;
}
const terminal = v => ["COMPLETED","TERMINATED","FAILED"].includes(v?.state);
const live = v => v && !terminal(v) && v.state !== "READY";
const value = x => x === true ? "是" : x === false ? "否" : x ?? "待验证";
const node = (tag,text) => Object.assign(document.createElement(tag),{textContent:text});
let token = sessionStorage.token, view, cursor = 0, events = [], pending, busy = false;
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

// Media reads are independent of the control poll. Never resend an intent or
// refresh the controller heartbeat on behalf of a viewer.
let cameraSession;
function stopCamera() {
  clearTimeout(cameraSession?.timer);
  cameraSession = null;
  $("camera").getContext("2d").clearRect(0,0,$("camera").width,$("camera").height);
  $("cameraPanel").hidden = true;
  $("cameraStop").hidden = $("replayAction").hidden = true;
  $("eventHead").append($("inspect"));
  $("inspect").classList.remove("primary");
  $("control").classList.remove("withCamera");
}

function syncCamera(enabled) {
  if (!enabled) {
    if (cameraSession) stopCamera();
    return;
  }
  const task = view.task_id || "preview";
  if (cameraSession?.task === task) return;
  stopCamera();
  $("cameraPanel").hidden = false;
  $("cameraStop").hidden = false;
  $("replayAction").append($("inspect"));
  $("inspect").classList.add("primary");
  $("control").classList.add("withCamera");
  $("cameraTask").textContent = view.task_id ? "任务 "+task.slice(0,8) : "工作区预览";
  $("cameraFrame").textContent = "";
  $("cameraState").textContent = "等待图像";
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
    const label = !session.frame ? "等待图像" : terminal(view) ? "末次采集" :
      !view.task_id ? "准备画面" : waiting ? "保留画面" :
      performance.now()-session.updated > 1000 ? "暂无新帧" : "实时";
    $("cameraState").textContent = label;
    $("cameraState").dataset.live = String(label === "实时");
    $("cameraError").hidden = true;
  } catch {
    if (session !== cameraSession) return;
    $("cameraState").textContent = "相机连接中断";
    $("cameraState").dataset.live = "false";
    $("cameraError").textContent = "正在重试，画面不能作为停稳依据";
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
  $("taskClip").hidden = player.hidden = $("saveVideo").hidden = $("retryClip").hidden = true;
}

async function loadClip(id,stamp) {
  clearClip();
  $("taskClip").hidden = false;
  $("clipNote").textContent = "正在生成本次任务录像…";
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
    $("clipNote").textContent = "任务 "+id.slice(0,8)+" · "+headers.get("X-Frames")+" 帧 · "+
      (headers.get("X-Motion") === "1" ? "按采集顺序以 10 帧/秒回放，省略等待，首尾停留。" :
        "仅有观测画面，未采集到运动帧。");
  } catch(e) {
    if (stamp !== epoch) return;
    $("clipNote").textContent = e.status === 409 ? "任务或停止检查尚未结束，请稍后重试。" :
      e.status === 404 ? "本次任务没有可用录像。" : "录像加载失败，请检查连接或本机编码器。";
    $("retryClip").hidden = false;
  }
}

function fields(id,rows) {
  $(id).replaceChildren(...rows.map(([name,val])=>{
    const pair = node("div","");
    pair.append(node("dt",name),node("dd",value(val)));
    return pair;
  }));
}

function results(id,r) {
  const quality = {PASS:"合格",FAIL:"不合格",NOT_ASSESSED:"未评估"};
  const recovery = {HELD:"重新夹稳",UNCONFIRMED:"未证实",CHECK_PENDING:"等待复检"};
  fields(id,[["流程结局",states[r.outcome] || "尚无结局"],["局部恢复",recovery[r.local_recovery] ?? r.local_recovery ?? "无结论"],
    ["曾求助",r.help_requested],["人工参与",r.manual],["整件质量",quality[r.quality] || "待验证"],["自主成功",r.autonomous_success]]);
}

const adjustmentId = "realign";
function canAdjust(v) {
  return v.allowed.includes("ADJUST") && Array.isArray(v.adjustments) &&
    v.adjustments.includes(adjustmentId);
}

function guidance(v) {
  const foldHint = foldGuidance(v);
  if (foldHint) return foldHint;
  const reason = reasons[v.reason_code] || "";
  if (v.reason_code === "ADAPTER_DISCONNECTED" && v.stop === "CONFIRMED")
    return "设备重连后已重新确认停稳。原任务已失败，未继续执行。";
  if (v.stop === "UNCONFIRMED") return reason || "停稳未证实。请联系维护人员，勿调整衣物。";
  if (v.validation_origin === "START" && ["REQUEST_ACCEPTED","STOPPING"].includes(v.stop))
    return "已收到启动请求，正在确认设备停稳。检查通过后会自动开始折叠，无需重复点击。";
  if (v.stop === "REQUEST_ACCEPTED" || v.stop === "STOPPING")
    return reason+" 仍在确认静止，暂不能接管或调整。";
  if (terminal(v)) return reason || "请分别查看流程、人工参与和整件质量。";
  if (!v.allowed.length && live(v)) return "当前只读。请核对任务号，原会话失联后需重新绑定。";
  if (v.source === "simulation" && v.method === "left-aperture/1" && v.state === "PAUSED")
    return "左袖诊断不支持人工调整。继续前将重新检查，动作中断后须终止并重新准备场景。";
  if (v.state === "ASSISTING" && !canAdjust(v)) {
    if (v.allowed.includes("RETURN")) return "当前设备未授权此操作，无法调整衣物位置。你可以归还控制权。";
    if (v.allowed.includes("ADJUST")) return "当前设备未授权此操作，无法调整衣物位置。";
    return "正在处理调整，请等待新状态。";
  }
  return reason || ({READY:"请先检查台面与衣物。折叠中如需介入，请先暂停。",
    VALIDATING:"检查通过后才会继续，请等待。",RUNNING:"系统正在执行任务。如需人工处理，请先暂停。",
    RECOVERING:"请等待系统复检。",PAUSED:"可继续折叠，或先请求协助再接管。",
    WAITING_ASSISTANCE:"请确认停稳与接管权限。接管后才可调整。",
    ASSISTING:"请调整衣物位置。归还后将立即撤销人工权限并重新检查。"}[v.state] || "请等待最新状态。");
}

function paint() {
  if (!view) return;
  const v = view, ready = v.state === "READY" || terminal(v) && v.allowed.includes("START");
  $("source").textContent = [sources[v.source],v.evidence_mode === "geometry_diagnostic" ? "几何诊断" : "",
    v.evaluation_eligible ? "" : "不计入正式验收"].filter(Boolean).join(" · ");
  $("step").textContent = terminal(v) ? "任务结果" : v.state === "READY" ? "准备检查" :
    ["ASSISTING","WAITING_ASSISTANCE"].includes(v.state) ? "人工协助" : "任务进度";
  $("state").textContent = states[v.state] || "未知状态";
  $("state").parentElement.dataset.warn = String(["FAILED","WAITING_ASSISTANCE"].includes(v.state));
  // PREPARATION_REQUIRED also covers a profile mismatch. Only blame the checkbox
  // when this tab submitted an unchecked START and the matching request failed.
  const missing = ready && v.reason_code === "PREPARATION_REQUIRED" && uncheckedStart &&
    v.request_id === uncheckedStart;
  const showError = !!missing && !$("prepared").checked;
  $("prepError").hidden = !showError;
  $("prepared").setAttribute("aria-invalid",String(showError));
  $("hint").textContent = missing ? (showError ? "准备检查未通过。请先确认下方准备项。" :
    "已勾选准备项，请点击“开始折叠”。") : guidance(v);
  $("prep").hidden = !ready;
  $("results").hidden = !terminal(v);
  if (terminal(v)) results("summary",v.result);
  fields("facts",[["停止状态",stops[v.stop]],["当前控制权",rights[v.authority]],["折叠阶段",stages[v.stage] ?? v.stage ?? "未开始"],
    ["已用 / 剩余恢复次数",(v.attempts ?? "—")+" / "+(v.remaining?.attempts ?? "—")],
    ["剩余仿真时间",v.remaining ? v.remaining.active_sim_s.toFixed(1)+" 秒" : "待验证"]]);
  $("ids").textContent = "任务 "+(v.task_id || "未创建")+" ｜ 请求 "+(v.request_id || "无")+" ｜ 代次 "+v.control_generation+
    " ｜ 序号 "+v.sequence_no+" ｜ "+v.schema_version+" ｜ "+(v.profile_version || "配置未知")+" ｜ "+(v.reason_code || "无异常码")+
    " ｜ "+(v.result?.quality_reason || "无质量说明");
  const awaitingUpdate = busy || !!pending;
  $("inspect").disabled = !terminal(v) || awaitingUpdate;
  if (cameraSession) {
    $("cameraStop").textContent = "设备状态 · "+stops[v.stop];
    $("cameraStop").dataset.warn = String(v.stop === "UNCONFIRMED");
    $("replayAction").hidden = !terminal(v);
  }
  $("past").disabled = live(v) || awaitingUpdate;
  for (const b of $("actions").children) {
    const bind = b.id === "bind" && !v.allowed.length && ["PAUSED","WAITING_ASSISTANCE"].includes(v.state);
    const offered = v.allowed.includes(b.id);
    const allowed = b.id === "ADJUST" ? canAdjust(v) : offered;
    b.hidden = !(bind || offered || (b.id === "TAKE_CONTROL" && v.state === "WAITING_ASSISTANCE"));
    b.disabled = mode !== "live" || (!allowed && !bind) || (b.id !== "TERMINATE" && awaitingUpdate);
  }
  paintFold(v);
  $("events").replaceChildren(...events.slice(-5).reverse().map(e=>{
    const li = node("li","");
    li.append(node("time",new Date(e.utc).toLocaleTimeString("zh-CN")),node("span","#"+e.sequence_no+"　"+eventLabel(e)));
    return li;
  }));
  if (!events.length) $("events").append(node("p","暂无事件。可按任务号查询历史记录。"));
}

function accept(packet) {
  const v = packet.view;
  if (v.schema_version !== "folding-a3/1" || !["synthetic","simulation"].includes(v.source)
      || !Array.isArray(v.allowed) || !Object.hasOwn(states,v.state)) throw new Error("INVALID_VIEW");
  if (!packet.reset && (packet.cursor < cursor || (v.task_id && v.task_id === view?.task_id &&
      (v.sequence_no < view.sequence_no || v.control_generation < view.control_generation)))) return false;
  if (packet.reset || v.task_id !== view?.task_id) events = [];
  if (packet.reset) cursor = 0;
  const seen = new Set(events.map(e=>e.event_cursor));
  for (const event of packet.events) {
    if (v.task_id && event.task_id === v.task_id && event.event_cursor > cursor && !seen.has(event.event_cursor)) {
      events.push(event);
      seen.add(event.event_cursor);
    }
  }
  events = events.sort((a,b)=>a.event_cursor-b.event_cursor).slice(-5);
  view = v;
  cursor = packet.cursor;
  if (pending && (v.request_id === pending.id || performance.now()-pending.start > 2500)) {
    $("receipt").textContent = v.request_id === pending.id ? "已同步请求 "+pending.id.slice(0,8) :
      "尚未确认处理结果，请核对任务记录。操作未自动重发。";
    pending = null;
  }
  return true;
}

function freeze(message) {
  stopCamera();
  clearClip();
  mode = "offline";
  epoch++;
  clearTimeout(timer);
  $("banner").textContent = message+" 操作已冻结。请用终端中的完整链接重新登录，核对任务后再绑定。";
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
    syncCamera(packet.camera && view.source === "simulation");
    lastOK = performance.now();
    $("sync").textContent = "末次同步 "+new Date().toLocaleTimeString("zh-CN");
    paint();
    if (live(view) && view.allowed.length && lastOK-lastBeat >= 950) {
      const beat = await api("heartbeat",{});
      if (stamp !== epoch) return;
      if (!beat.ok) throw new Error("SESSION_LOST");
      lastBeat = performance.now();
    }
    timer = setTimeout(poll,250);
  } catch {
    if (stamp === epoch) freeze("连接中断或快照无效。");
  }
}

async function act(action) {
  if (mode !== "live" || $(action).disabled || $(action).hidden) return;
  if (action === "ADJUST" && !canAdjust(view)) return;
  if (performance.now()-lastOK > 1500) return freeze("状态已过期。");
  const id = crypto.randomUUID(), initial = ["START","CANCEL_START"].includes(action);
  const payload = {START:{profile_version:view.profile_version,prepared:$("prepared").checked},
    ADJUST:{adjustment_id:adjustmentId},CANCEL_START:{request_id:view.request_id}}[action] || {};
  const data = {request_id:id,idempotency_key:id,action,payload,task_id:initial?null:view.task_id,
    control_generation:initial?null:view.control_generation};
  const stamp = ++epoch;
  clearTimeout(timer);
  if (action === "START") uncheckedStart = payload.prepared ? null : id;
  busy = true;
  pending = {id,start:performance.now()};
  paint();
  try {
    const receipt = action === "bind" ? await api("bind",{task_id:view.task_id}) : await api("intents",data);
    if (stamp !== epoch) return;
    if (action === "bind") {
      pending = null;
      $("receipt").textContent = receipt.ok ? "绑定成功，请明确选择下一步。" : "绑定失败。";
    } else {
      if (action === "START") $("prepared").checked = false;
      $("receipt").textContent = receipt.original ? "重复请求，原处置 "+receipt.original.disposition : "已提交，等待状态确认。";
    }
  } catch (e) {
    if (stamp !== epoch) return;
    pending = null;
    if (!e.status || e.status === 401 || e.status >= 500) return freeze("请求结果未知。");
    $("receipt").textContent = reasons[e.message] || "操作被拒绝，请核对状态。"+e.message;
  } finally {
    if (stamp === epoch) { busy = false; poll(); }
  }
}

function showFrame() {
  const i = Number($("seek").value), e = recording.events[i];
  $("jump").value = i;
  $("frame").textContent = e ? "#"+e.sequence_no+"　"+eventLabel(e)+"　"+states[e.state]+"　"+stops[e.stop] : "暂无事件";
  $("detail").textContent = e ? [e.utc,rights[e.authority],e.reason_code,e.request_id].filter(Boolean).join(" ｜ ") : "";
}

async function lookup() {
  const id = $("task").value.trim(), stamp = ++epoch;
  clearClip();
  $("archive").open = false;
  $("record").hidden = true;
  $("notice").textContent = "";
  try {
    const data = await api("tasks/"+encodeURIComponent(id)+"/record");
    if (stamp !== epoch) return;
    if (!data.read_only || data.source !== "replay" || data.view.task_id !== id) throw new Error();
    recording = data;
    $("original").textContent = "原始来源 · "+sources[data.view.source]+"　"+(data.result.quality_reason || "");
    results("scores",data.result);
    $("seek").max = Math.max(0,data.events.length-1);
    $("seek").value = 0;
    $("jump").replaceChildren(...data.events.map((e,i)=>new Option("#"+e.sequence_no+" "+eventLabel(e),i)));
    showFrame();
    $("record").hidden = false;
    foldResults("foldReplay",data.view);
    if (data.camera && data.view.source === "simulation") loadClip(id,stamp);
  } catch(e) {
    if (stamp === epoch) $("notice").textContent = reasons[e.message] || "无法读取该记录，请检查会话和任务号。";
  }
}

function switchTab(history) {
  stopCamera();
  clearClip();
  clearTimeout(timer);
  epoch++;
  mode = history ? "history" : "live";
  $("control").hidden = history;
  $("history").hidden = !history;
  $("past").setAttribute("aria-current",history);
  $("live").setAttribute("aria-current",!history);
  if (history) {
    $("source").textContent = "历史回放 · 只读";
    $("sync").textContent = "控制心跳已关闭";
    if (view?.task_id) { $("task").value = view.task_id; lookup(); }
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
  try { $("video").src = URL.createObjectURL(await api("archive/z3")); }
  catch { $("videoError").textContent = "无法载入历史录像，请检查仓库文件或会话。"; }
};
$("query").onsubmit = e=>{ e.preventDefault(); lookup(); };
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
  } catch { $("notice").textContent = "导出失败，请检查连接和权限。"; }
};
$("past").onclick = $("inspect").onclick = ()=>switchTab(true);
$("live").onclick = ()=>{ if (mode === "history") switchTab(false); };
$("leave").onclick = async ()=>{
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
connect();
