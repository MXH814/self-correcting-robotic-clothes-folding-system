"use strict";
// Only the loopback studio serves this script. The regular gateway keeps its
// own login, preparation checkbox and landing-page behavior.
window.foldStudio = (() => {
  const names = {A:"正常折叠", B:"滑脱重抓", C:"输入缺失"};
  const label = k => k+" · "+names[k];
  const byId = id => document.getElementById(id);
  let scene;

  async function request(path="", state, extra={}) {
    const opts = {cache:"no-store", signal:AbortSignal.timeout(9000)};
    if (state) {
      opts.method = "POST";
      opts.headers = {"Content-Type":"application/json"};
      if (path==="/join" && sessionStorage.token) opts.headers.Authorization = "Bearer "+sessionStorage.token;
      opts.body = JSON.stringify({nonce:state.nonce,version:state.version,...extra});
    }
    const res = await fetch("/studio"+path,opts);
    const obj = await res.json();
    if (!res.ok) throw Object.assign(new Error(obj.reason_code),{status:res.status});
    return obj;
  }

  function guidance(v) {
    if (v.reason_code==="PREPARATION_REQUIRED") return "仿真准备检查未通过。请返回场景选择页，重新进入。";
    if (v.state !== "READY" || v.reason_code) return "";
    if (scene==="C") return "本场将模拟抓持信号缺失。等待双臂确认停稳后，点击「终止任务」查看结果。";
    if (scene==="B") return "左袖将在抓取时滑脱。观察机械臂如何重新抓稳，再折入右袖、对折下摆。";
    return "";
  }

  function paint(v, awaitingUpdate, camera) {
    const canSwitch = v.studio_switchable === true && !awaitingUpdate && !v.pending_stop &&
      v.stop === "CONFIRMED" && (v.state === "READY" || terminal(v) && !measuring(v));
    byId("chooseScene").disabled = byId("home").disabled = !canSwitch;
    byId("chooseScene").title = canSwitch ? "选择 A、B、C 或重跑当前场景" : "任务结束并确认停稳后可切换";
    if (v.review_pending) {
      byId("past").disabled = byId("inspect").disabled = true;
      byId("outcomeDetails").hidden = byId("results").hidden = true;
      setText("hint", v.fold_sampling ? "双臂已停稳，正在测量整件质量。" : "双臂已停稳，正在等待整件检查结果。");
    }
    if (v.state !== "READY") byId("START").hidden = true;
    else {
      setText("state","准备就绪");
      if (!camera?.frame || !byId("cameraError").hidden) {
        byId("START").disabled = true;
        setText("startText","等待仿真画面…");
      }
    }
    if (terminal(v) && camera) byId("inspect").classList.add("primary");
  }

  function disconnected(message) {
    byId("home").disabled = byId("chooseScene").disabled = false;
    byId("chooseScene").title = "重新连接当前场景";
    const note = message+" 请点「切换场景」重新连接，再核对当前任务。";
    if (byId("console").hidden) {
      byId("login").hidden = false;
      byId("login").querySelector("p").textContent = note;
    } else setText("banner",note);
  }

  function syncSize() {
    const panel = byId("control"), expand = byId("expandCamera");
    const on = document.fullscreenElement === panel || panel.classList.contains("enlarged");
    expand.setAttribute("aria-pressed", String(on));
    expand.title = on ? "还原仿真画面" : "放大仿真画面";
    expand.setAttribute("aria-label",expand.title);
    expand.querySelector("path").setAttribute("d",on ?
      "M3 9h6V3m6 0v6h6M3 15h6v6m6 0v-6h6" :
      "M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6");
  }
  function restoreCamera() {
    const panel = byId("control");
    if (document.fullscreenElement === panel) document.exitFullscreen().catch(()=>{});
    if (panel.classList.contains("enlarged")) {
      panel.classList.remove("enlarged");
      syncSize();
    }
  }

  async function openTask() {
    const tools = byId("studioControls").content, panel = byId("control");
    byId("landing").open = false;
    document.body.classList.add("taskPage");
    byId("identity").after(tools.getElementById("chooseScene"));
    byId("cameraPanel").prepend(tools.getElementById("expandCamera"));
    byId("home").onclick = byId("chooseScene").onclick = ()=>location.assign("/");
    byId("expandCamera").onclick = async ()=>{
      if (document.fullscreenElement) return document.exitFullscreen();
      if (!panel.classList.contains("enlarged") && document.fullscreenEnabled) {
        try { await panel.requestFullscreen(); return; } catch {}
      }
      panel.classList.toggle("enlarged");
      syncSize();
    };
    document.addEventListener("fullscreenchange",syncSize);
    document.addEventListener("keydown",e=>{
      if(e.key==="Escape" && panel.classList.contains("enlarged")) restoreCamera();
    });
    window.addEventListener("pageshow",e=>{ if(e.persisted) location.reload(); });
    const state = await request();
    if (state.phase !== "active") return location.replace("/");
    const session = await request("/join",state);
    scene = sessionStorage.lastChoice = session.scene;
    sessionStorage.removeItem("nextRun");
    byId("identity").textContent = label(scene);
    document.title = "叠好 · "+label(scene);
    return session;
  }
  return {request, label, names, guidance, paint, disconnected, restoreCamera, openTask};
})();
