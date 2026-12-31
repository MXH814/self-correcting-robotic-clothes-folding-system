"use strict";
// Add whole-garment measurements to the live and read-only views only.
const whole = v => v?.source === "simulation" && v.task_scope === "whole_garment";
const foldStages = {LEFT:"左袖",RIGHT:"右袖",FINISH:"下摆对折"};
function assessed(v) {
  return ["PASS","FAIL"].includes(v.result?.quality);
}
function measuring(v) {
  return whole(v) && !!v.task_id && v.state === "COMPLETED" && v.stop === "CONFIRMED" &&
    !v.pending_stop && !assessed(v) && v.result?.quality_reason === "NO_REVIEW" &&
    (v.review_pending === true || v.transfer === "INSPECTING" || v.fold_sampling === true);
}

function graspHelp(v,before) {
  if (v.state === "WAITING_ASSISTANCE") return graspReasons[v.reason_code] || "";
  if (v.state !== "TERMINATED" || !v.result?.help_requested || !v.task_id) return "";
  // A reopened task may have no preceding event in the current page.
  if (v.help_reason) return graspReasons[v.help_reason] || "";
  if (before?.task_id !== v.task_id || before.state !== "WAITING_ASSISTANCE") return "";
  // Older records did not distinguish the three causes. Do not guess which one occurred.
  if (whole(v) && before.reason_code === "MODEL_OR_CALIBRATION_UNAVAILABLE") return "当时无法确认抓持状态";
  return graspReasons[before.reason_code] || "";
}

const measurementNames = {mean:"平均偏差",peak:"最大偏差",sleeve:"袖口偏差",step:"相邻帧位移",span:"全段位移",
  physics:"物理异常",order:"动作顺序",iou:"轮廓重合度",centroid:"中心偏差"};
const failures = v => v.fold_metrics?.reasons.map(k=>measurementNames[k] || "其他测量项").join("、");
function missingQuality(v) {
  return /^(REFERENCE_|PROFILE_)/.test(v.result.quality_reason) ?
    "动作前的测量基准不完整或不一致" : "未取得完整的停稳后测量";
}

// Offline measurements only. Limits correspond to tools/simulation/a3/fold_rubric.py.
// The service's saved reasons and grade remain authoritative.
const limits = {mean:.08,peak:.16,sleeve:.08,step:.01,span:.02};
function excess(value,limit) {
  // Limits are exact whole basis points. Compare against the next basis point
  // before subtraction so 0.0101 - 0.01 cannot fall just below the cutoff.
  const cutoff = (Math.round(limit*10000)+1)/10000;
  return (value < cutoff ? "不足 0.01" : Number(((value-limit)*100).toFixed(2)))+" 个百分点";
}
let lastPlot;
function paintMeasurements(v) {
  const m = whole(v) && terminal(v) && assessed(v) && v.fold_metrics;
  $("measurePlot").hidden = !m;
  if (!m || JSON.stringify(m) === lastPlot) return;
  lastPlot = JSON.stringify(m);
  const ratios = Object.keys(limits).map(key=>m.worst[key]/limits[key]);
  const range = Math.max(1.25,...ratios);
  $("bars").replaceChildren(...Object.entries(limits).map(([key,limit],i)=>{
    const row = node("div","");
    const track = node("div","");
    track.className = "track";
    track.setAttribute("aria-hidden","true");
    track.style.setProperty("--value",ratios[i]/range*100+"%");
    track.style.setProperty("--limit",100/range+"%");
    const failed = m.reasons.includes(key);
    row.dataset.fail = String(failed);
    row.append(node("span",measurementNames[key]),track,
      node("span",(100*m.worst[key]).toFixed(2)+"%"),
      node("span",(100*limit)+"%"),
      node("span",failed ? excess(m.worst[key],limit) : "—"));
    return row;
  }));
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
    $(id === "foldReplay" ? "reviewDetails" : "outcomeDetails").append(panel);
  }
  const m = assessed(v) && v.fold_metrics;
  if (id === "foldReplay") {
    $("original").textContent = localTime(recording.events[0]?.utc)+" · 整件折叠仿真";
  }
  panel.hidden = false;
  // Keep the measurement disclosure and keyboard focus stable across polling.
  const key = m && JSON.stringify([v.task_id,m]);
  if (key && panel.measurementKey === key) return;
  panel.measurementKey = key;
  panel.replaceChildren();
  if (!m && assessed(v)) {
    panel.append(node("p","测量明细暂不可用。"));
    return;
  }
  if (!m) {
    const prior = id === "foldReplay" ? priorEvent(v,recording.events) : beforeTermination;
    const help = graspHelp(v,prior);
    const note = id === "foldSummary" && measuring(v)
      ? (v.fold_sampling ? "已停稳，正在采集 2 秒仿真数据。" : "已停稳，正在等待测量结果。")
      : help ? help+"。整件质量未评估。"
      : missingQuality(v)+"，整件质量未评估。";
    panel.append(node("p",note));
    return;
  }
  const pct = n=>(n*100).toFixed(2)+"%";

  const rows = [["轮廓重合度",pct(m.iou)],["中心偏差",pct(m.centroid_error_w0)],["下摆两角前后差",m.hem_skew_mm.toFixed(1)+" mm"],
    ["地标平均偏差",pct(m.worst.mean)],["地标最大偏差",pct(m.worst.peak)],["袖口偏差",pct(m.worst.sleeve)],
    ["相邻帧位移",pct(m.worst.step)],["全段位移",pct(m.worst.span)],["布层高度差",m.thickness_mm.toFixed(1)+" mm"]];
  const title = node("h3","整件测量 · 停稳后 25 次采样");
  panel.append(title);
  if (m.reasons.length) {
    const details = m.reasons.map(key=>{
      if (!Object.hasOwn(limits,key)) return measurementNames[key] || "其他测量项";
      const limit = limits[key], measured = m.worst[key];
      return measurementNames[key]+" "+pct(measured)+"，上限 "+(100*limit)+"%，超出 "+excess(measured,limit);
    });
    const desc = node("p","未通过项目　"+details.join("。"));
    desc.dataset.fail = "true";
    panel.append(desc);
  }
  const list = node("dl","");
  list.className = "grid";
  for (const [label,val] of rows) {
    const pair = node("div","");
    pair.append(node("dt",label),node("dd",val));
    list.append(pair);
  }
  const criteria = node("details","");
  criteria.append(node("summary","测量方法与标准"),
    node("p","平均偏差反映肩部、领口、袖口和下摆等测量点离目标位置有多远。相邻帧位移看连续两次采样间的最大移动，全段位移看任意两次采样间的最大移动，用于判断衣物是否还在滑动。"),
    node("p","轮廓与中心取停稳前最后 1 秒，地标取停稳后 2 秒内的最差值。偏差与位移按初始衣宽折算。布层高度差取第 95 与第 5 百分位之差。布层高度差和下摆两角前后差不参与判定。"),
    node("p","轮廓重合度至少 85%，中心偏差不超过 5%。地标平均、最大、袖口偏差上限分别为 8%、16%、8%，相邻帧和全段位移上限为 1%、2%。"));
  panel.append(list,criteria);
}

function readyForPacking(v) {
  return whole(v) && v.state === "COMPLETED" && v.result?.quality === "PASS" &&
    v.stop === "CONFIRMED" && !v.pending_stop && (!v.transfer || v.transfer === "DELIVERED");
}

function foldGuidance(v) {
  if (!whole(v)) return "";
  const help = graspHelp(v,beforeTermination);
  if (terminal(v) && help) return help+"。整件质量未评估。";
  if (v.state === "WAITING_ASSISTANCE") {
    const why = help ? help+"。" : reasons[v.reason_code] || "无法确认下一步动作。";
    return why+(v.stop === "CONFIRMED" && v.allowed.includes("TERMINATE") ?
      (v.line ? "请终止当前作业，检查本件后再继续进料。" : "整件仿真不支持人工调整，请终止作业并重新准备场景。") : "");
  }
  if (v.state !== "COMPLETED") return "";
  if (measuring(v)) return "请等待测量结果。";
  if (!assessed(v)) return missingQuality(v)+"，请交人工复核。";
  const missing = v.fold_metrics ? "" : "测量明细暂不可用。";
  if (v.result.quality === "FAIL") {
    const items = failures(v);
    return (items ? "未通过项目："+items+"。" : missing)+"请交人工复核。";
  }
  return (readyForPacking(v) ? "请将本件交给包装工序。" : "请等待停稳确认。")+missing;
}

// The controller exposes a stage, not a completion percentage. Keep the
// current node distinct from a finished step, especially after a stop.
function paintFold(v) {
  const steps = $("foldSteps").children;
  const completed = v.state === "COMPLETED";
  const ready = v.state === "READY" || v.validation_origin === "START";
  const diagnostic = sleeveOnly(v);
  steps[2].hidden = steps[3].hidden = diagnostic;
  steps[4].hidden = !whole(v);
  const stage = ["LEFT","RIGHT","FINISH"].indexOf(v.stage);
  const checking = !ready && !completed && beforeFirstFold(v);
  const first = steps[0].querySelector("span");
  const label = checking ? "核对抓持信号" : window.autoFold ? "进料停靠" : "来料确认";
  if (first.textContent !== label) first.textContent = label;
  const index = ready || checking ? 0 : completed ? 4 : stage < 0 ? -1 : stage+1;
  const paused = awaitingRest(v) || ["FAILED","TERMINATED","PAUSED","WAITING_ASSISTANCE","ASSISTING"].includes(v.state);
  for (let n=0;n<steps.length;n++) {
    const el = steps[n];
    const current = n === index && (!terminal(v) || measuring(v));
    const done = (n < index && !el.hidden) || (n === 4 && whole(v) && completed && assessed(v));
    el.setAttribute("aria-current",current ? "step" : "false");
    el.dataset.status = current ? (paused ? "hold" : "current") :
      done ? (n === 4 && v.result.quality === "FAIL" ? "fail" : "done") :
      n === index && paused ? "hold" : "pending";
  }
  foldResults("foldSummary",v);
  if (measuring(v)) $("past").disabled = $("inspect").disabled = true;
}
