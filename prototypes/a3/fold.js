"use strict";
// Add whole-garment measurements to the live and read-only views only.
const whole = v => v?.source === "simulation" && v.task_scope === "whole_garment";
const foldStages = {LEFT:"左袖",RIGHT:"右袖",FINISH:"下摆对折"};
function assessed(v) {
  return ["PASS","FAIL"].includes(v.result?.quality);
}
function measuring(v) {
  return whole(v) && !!v.task_id && v.state === "COMPLETED" && v.stop === "CONFIRMED" &&
    !v.pending_stop && v.fold_sampling === true && v.result.quality_reason === "NO_REVIEW" && !assessed(v);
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
  const m = assessed(v) && v.fold_metrics;
  if (id === "foldReplay") {
    $("original").textContent = localTime(recording.events[0]?.utc)+" · Isaac 整件折叠仿真 · " +
      (m ? "停稳后八点测量" : assessed(v) ? "已保存评价" : "整件质量未评估") + " · 仅供复核";
  }
  panel.replaceChildren();
  panel.hidden = false;
  if (!m && assessed(v)) {
    panel.append(node("p","整件质量"+quality[v.result.quality]+"。测量明细暂不可用。"));
    return;
  }
  if (!m) {
    const prior = id === "foldReplay" ? priorEvent(v,recording.events) : beforeTermination;
    const help = graspHelp(v,prior);
    const note = id === "foldSummary" && measuring(v) ? "已停稳，正在采集 2 秒仿真数据。"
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
  const desc = node("p",m.reasons.length ? "未通过项目　"+failures(v)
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
  if (!whole(v)) return "";
  const help = graspHelp(v,beforeTermination);
  if (terminal(v) && help) return help+"。整件质量未评估。";
  if (v.state === "WAITING_ASSISTANCE") {
    const why = help ? help+"。" : reasons[v.reason_code] || "无法确认下一步动作。";
    return why+(v.stop === "CONFIRMED" && v.allowed.includes("TERMINATE") ?
      "请终止作业，重新准备场景。" : "");
  }
  if (v.state !== "COMPLETED") return "";
  if (measuring(v)) return "请等待测量结果。";
  if (!assessed(v)) return missingQuality(v)+"。";
  const missing = v.fold_metrics ? "" : "测量明细暂不可用。";
  if (v.result.quality === "FAIL") {
    const items = failures(v);
    return (items ? "未通过项目："+items+"。" : missing)+"请交人工复核。";
  }
  return (v.stop === "CONFIRMED" && !v.pending_stop ? "可交接包装。" : "请等待停稳确认。")+missing;
}

function paintFold(v) {
  if ($("foldSteps")) $("foldSteps").hidden = !whole(v);
  if (!whole(v)) { foldResults("foldSummary",v); return; }
  if (!$("foldSteps")) {
    const steps = node("div","");
    steps.id = "foldSteps";
    steps.setAttribute("aria-label","整件折叠进度");
    for (const label of [...Object.values(foldStages),"质量检查"]) steps.append(node("span",label));
    $("feed").append(steps);
  }
  const index = v.state === "READY" ? -1 : v.state === "COMPLETED" ? 3 : Object.keys(foldStages).indexOf(v.stage);
  Array.from($("foldSteps").children).forEach((el,i)=>{
    const current = (i===index && !terminal(v)) || (i===3 && measuring(v));
    el.setAttribute("aria-current",current ? "step" : "false");
    el.dataset.done = String(i<index || (i===3 && assessed(v)));
  });
  foldResults("foldSummary",v);
  if (measuring(v)) $("past").disabled = $("inspect").disabled = true;
}
