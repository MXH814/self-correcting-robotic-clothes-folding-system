"use strict";
// Add whole-garment measurements to the live and read-only views only.
const whole = v => v?.source === "simulation" && v.method === "pad-contact/1";
const foldStages = {LEFT:"左袖",RIGHT:"右袖",FINISH:"下摆对折"};
let checkingTask, checkingSince;
function measuring(v) {
  if (!whole(v) || v.state !== "COMPLETED" || v.result.quality_reason !== "NO_REVIEW") return false;
  if (checkingTask !== v.task_id) {
    checkingTask = v.task_id;
    checkingSince = performance.now();
  }
  return performance.now()-checkingSince < 10000;
}

function missingFoldInput(v,history) {
  if (v.state !== "TERMINATED" || !v.result.help_requested) return false;
  const before = history.findLast(e=>e.task_id === v.task_id && e.state !== "TERMINATED");
  return before?.state === "WAITING_ASSISTANCE" && before.reason_code === "MODEL_OR_CALIBRATION_UNAVAILABLE";
}

function foldResults(id,v) {
  let panel = $(id);
  if (!whole(v) || !terminal(v)) {
    if (panel) panel.hidden = true;
    return;
  }
  if (!panel) {
    panel = node("div","");
    panel.className = "measures";
    panel.id = id;
    $(id === "foldReplay" ? "scores" : "summary").after(panel);
  }
  const m = v.fold_metrics;
  if (id === "foldReplay") {
    $("original").textContent = "原始来源 · Isaac 整件折叠仿真 · " +
      (m ? "停稳后八点测量" : "无完整质量测量") + " · 仅供复核";
  }
  panel.replaceChildren();
  panel.hidden = false;
  if (!m || v.result.quality === "NOT_ASSESSED") {
    const history = id === "foldReplay" ? recording.events : events;
    const note = measuring(v) ? "已停稳，正在采集 2 秒仿真数据。"
      : missingFoldInput(v,history) ? "缺少抓持检测输入，系统已阻止动作。整件质量未评估。"
      : "未取得完整的停稳后测量，整件质量未评估。";
    panel.append(node("p",note));
    return;
  }
  const pct = n=>(n*100).toFixed(2)+"%";
  const labels = {mean:"平均偏差",peak:"最大偏差",sleeve:"袖口偏差",step:"相邻帧位移",span:"全段位移",
    physics:"物理异常",order:"动作顺序"};
  const rows = [["轮廓重合度",pct(m.iou)],["中心偏差",pct(m.centroid_error_w0)],["下摆两角前后差",m.hem_skew_mm.toFixed(1)+" mm"],
    ["地标平均偏差",pct(m.worst.mean)],["地标最大偏差",pct(m.worst.peak)],["袖口偏差",pct(m.worst.sleeve)],
    ["相邻帧位移",pct(m.worst.step)],["全段位移",pct(m.worst.span)],["布层高度差",m.thickness_mm.toFixed(1)+" mm"]];
  const title = node("h3","整件测量 · 停稳后 25 次采样");
  const desc = node("p",m.reasons.length ? "未通过项目　"+m.reasons.map(k=>labels[k]||k).join("、")
                                         : "八个地标的位置和稳定性均满足仿真标准。");
  desc.dataset.fail = String(m.reasons.length > 0);
  const list = node("dl","");
  list.className = "grid";
  for (const [label,val] of rows) {
    const pair = node("div","");
    pair.append(node("dt",label),node("dd",val));
    list.append(pair);
  }
  panel.append(title,desc,list,node("p","轮廓与中心取停稳前最后 1 秒，地标取停稳后 2 秒内的最差值。偏差与位移按初始衣宽折算。布层高度差取第 95 与第 5 百分位之差，与下摆两角前后差仅供参考。"),
    node("p","判定标准　轮廓重合度至少 85%，中心偏差不超过 5%。地标平均、最大、袖口偏差上限分别为 8%、16%、8%，相邻帧和全段位移上限为 1%、2%。"));
}

function foldGuidance(v) {
  if (!whole(v) || !["CONFIRMED","NOT_REQUESTED"].includes(v.stop) || v.reason_code === "ADAPTER_DISCONNECTED") return "";
  const reason = reasons[v.reason_code] || "";
  if (v.state === "READY") return reason || "机器人将依次折入左袖、右袖，再用双臂提起下摆对折。画面右侧是机器人的左臂。";
  if (!v.allowed.length && live(v)) return "";
  if (missingFoldInput(v,events)) return "缺少抓持检测输入，本次已停止。相机保留静态画面，整件质量未评估。";
  if (v.state === "RECOVERING") return (reason || "正在复查抓持状态。")+"请等待复检结果，勿触碰衣物。";
  if (v.state === "RUNNING") {
    const held = v.result?.local_recovery === "HELD" ? "衣袖已重新夹稳。" : "";
    return held+"正在处理"+(foldStages[v.stage] || "衣物")+"。结束后先核实轮廓和停稳，再检查整件质量。";
  }
  if (v.state === "COMPLETED") return measuring(v) ? "双臂已停稳，正在测量整件质量。"
    : "整件质量"+({PASS:"合格",FAIL:"不合格",NOT_ASSESSED:"未评估"}[v.result.quality] || "待核实")+"。可查看测量结果或回放本次录像。";
  if (v.state === "WAITING_ASSISTANCE") {
    const message = v.reason_code === "MODEL_OR_CALIBRATION_UNAVAILABLE"
      ? "缺少抓持检测输入，动作已禁止。" : reason || "无法确认下一步动作。";
    return message+"请在确认停稳后终止本轮，重新准备场景。";
  }
  if (v.state === "PAUSED") return "继续前将重新检查。动作中途被打断时，请终止并重新准备场景。";
  return "";
}

function paintFold(v) {
  if (!whole(v)) return;
  if (!$("foldSteps")) {
    const steps = node("div","");
    steps.id = "foldSteps";
    steps.setAttribute("aria-label","整件折叠进度");
    for (const label of [...Object.values(foldStages),"质量检查"]) steps.append(node("span",label));
    $("state").after(steps);
  }
  $("source").textContent = "实时仿真 · 整件折叠 · 仿真接触垫 · 不计入正式验收";
  // A stop check from before the next motion is not the device's current state.
  if (["RUNNING","RECOVERING","VALIDATING"].includes(v.state) && v.stop === "CONFIRMED") {
    $("facts").querySelector("dt").textContent = "上次停稳检查";
    if (!$("cameraStop").hidden) $("cameraStop").textContent = "设备可能动作，请勿触碰衣物。";
  }
  const index = v.state === "COMPLETED" ? 3 : Object.keys(foldStages).indexOf(v.stage);
  Array.from($("foldSteps").children).forEach((el,i)=>{
    const current = (i===index && !terminal(v)) || (i===3 && measuring(v));
    el.setAttribute("aria-current",current ? "step" : "false");
    el.dataset.done = String(i<index || (i===3 && !!v.fold_metrics));
  });
  foldResults("foldSummary",v);
  if (measuring(v)) $("past").disabled = $("inspect").disabled = true;
}
