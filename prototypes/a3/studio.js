// Loaded only by the local, multi-scene workstation gateway.
window.initStudio = function () {
  const picker = $("scenePicker"), toggle = $("sceneToggle");
  const choices = [...picker.querySelectorAll("input")], entry = $("enter");
  const current = () => choices.find(el => el.checked).value;
  const status = $("sceneStatus");
  let info, attached = false, sending = false, checkTimer;
  const stay = sessionStorage.pickScene;
  const selected = JSON.parse(sessionStorage.getItem("pendingDock") || "null");
  sessionStorage.removeItem("pendingDock");
  // A selection arms exactly one scene, never a refresh, spectator or replay.
  $("prep").remove();
  $("START").remove();
  document.querySelector('[data-step="shirt"] span').textContent = "进料停靠";
  let queued = false;
  window.autoFold = {
    armed:false, sent:false,
    ready(v) {
      return this.armed && !this.sent && mode === "live" && !document.hidden &&
        !$("landing").open && !busy && !pending && whole(v) && permitted(v,"START") &&
        previewReady(v) && cameraSession.frame === "0" && $("cameraError").hidden &&
        $("camera").width === 640 && $("camera").height === 480 &&
        performance.now()-lastOK < 1500;
    },
    schedule(v) {
      if (queued || !this.ready(v)) return;
      const camera = cameraSession;
      queued = true;
      // Present the decoded dock frame before dispatch, and check the live
      // permission again in case the operator left or the camera changed.
      requestAnimationFrame(()=>requestAnimationFrame(()=>{
        queued = false;
        if (camera === cameraSession && this.ready(view)) act("START");
      }));
    },
    hint() {
      if (!this.armed) return "本页未启动作业。如需折叠，请在右上角重新准备本场。";
      if (this.sent) return busy || pending ? "正在核对启动条件。" : "未能启动，请在右上角重新准备本场。";
      return "衣物到位并确认停稳后，双臂将自动开始折叠。";
    }
  };
  sessionStorage.removeItem("pickScene");
  history.replaceState(null,"","/");
  $("console").hidden = picker.hidden = false;
  $("landing").classList.add("returned");
  document.body.classList.add("choosing");
  $("homeSource").textContent = "本机仿真";
  entry.disabled = true;

  async function request(path, data) {
    const options = data ? {
      method:"POST",
      headers:{"Content-Type":"application/json", ...(token ? {Authorization:"Bearer "+token} : {})},
      body:JSON.stringify({nonce:info.nonce,version:info.version,...data})
    } : {};
    const res = await fetch("/studio"+path,options);
    if (!res.ok) throw new Error(String(res.status));
    return res.json();
  }
  function controls(enabled) {
    for (const el of choices) el.disabled = !enabled;
    if (!attached) entry.disabled = !enabled;
    $("applyScene").disabled = $("stopStudio").disabled = !enabled;
  }
  function describe() {
    const active = info.phase === "active";
    if (!attached) $("homeSource").textContent = info.warm ? "仿真已连接" : "本机仿真";
    const repeat = active && info.current === current();
    const phase = {warming:"正在启动 Isaac Sim",resetting:"正在准备衣物和机械臂",stopping:"正在关闭仿真"}[info.phase];
    $("entryLabel").textContent = phase ? "请稍候" : active ? (repeat ? "重新准备本场" : "切换到 "+current()) : "进料并自动折叠";
    $("applyScene").textContent = repeat ? "重新准备本场" : "切换到 "+current();
    $("stopStudio").hidden = !active;
    $("returnScene").hidden = attached || !active;
    controls(!sending && info.available);
    picker.setAttribute("aria-busy",String(!!phase));
    if (phase) status.textContent = phase+" · "+info.elapsed+" 秒";
    else if (info.message) status.textContent = info.message;
    else if (!info.available) status.textContent = "请等待本场作业结束、设备停稳并完成出料后再切换。";
    else if (active) status.textContent = "当前为 "+info.current+" 场。切换后将自动折叠下一件，请先下载所需录像。";
    else status.textContent = "首次进入需要预热 Isaac Sim。切换场景会沿用已启动的仿真环境。";
  }
  async function join() {
    const ticket = selected?.version === info.version ? selected.ticket : null;
    const session = await request("/join",{ticket});
    window.autoFold.armed = session.armed === true;
    if (session.token) sessionStorage.token = token = session.token;
    sessionStorage.role = session.role;
    attached = true;
    document.body.classList.remove("choosing");
    picker.hidden = true;
    picker.setAttribute("aria-busy","false");
    toggle.parentNode.append(picker);
    toggle.hidden = $("applyScene").hidden = false;
    toggle.querySelector("span").textContent = "场景 "+session.scene;
    entry.disabled = false;
    $("landing").close();
    await connect();
  }
  async function update() {
    clearTimeout(checkTimer);
    try {
      const next = await request("");
      if (sending) return;
      if (attached && info.version !== next.version) {
        status.textContent = "本场已结束或已在其他页面切换，请刷新页面。";
        controls(false);
        return;
      }
      if (!info || info.version !== next.version) {
        for (const el of choices) el.checked = el.value === (next.current || "A");
      }
      info = next;
      if (!attached && info.phase === "active" && stay !== info.version) {
        await join();
        return;
      }
      describe();
    } catch {
      status.textContent = "暂时无法连接本机工位，正在重试…";
      controls(false);
    }
    if (!picker.hidden) checkTimer = setTimeout(update,1000);
  }
  async function select(name) {
    if (!info?.available || sending) return;
    sending = true;
    clearTimeout(checkTimer);
    controls(false);
    try {
      const next = await request(name === "off" ? "/off" : "/select",{case:name});
      if (next.ticket) sessionStorage.setItem("pendingDock",JSON.stringify({version:next.version,ticket:next.ticket}));
      sessionStorage.removeItem("token");
      // Drop the previous task, frames, replay and pending intents together.
      // The address and the Isaac process remain unchanged.
      location.replace("/");
    } catch {
      sending = false;
      status.textContent = "场景暂时不可切换，正在更新工位状态。";
      checkTimer = setTimeout(update,1000);
    }
  }
  picker.onchange = () => { if (info) describe(); };
  document.querySelector("#landing form").addEventListener("submit",event => {
    if (attached) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    select(current());
  },true);
  $("applyScene").onclick = () => select(current());
  $("stopStudio").onclick = () => select("off");
  $("returnScene").onclick = () => location.reload();
  $("leave").addEventListener("click",() => { sessionStorage.pickScene = info.version; });
  function menu(open) {
    picker.hidden = !open;
    toggle.setAttribute("aria-expanded",String(open));
    clearTimeout(checkTimer);
    if (open) {
      controls(false);
      status.textContent = "正在核对工位状态…";
      update();
    }
  }
  toggle.onclick = () => menu(picker.hidden);
  document.addEventListener("click",e => {
    if (attached && !picker.hidden && !picker.contains(e.target) && !toggle.contains(e.target)) menu(false);
  });
  document.addEventListener("keydown",e => {
    if (attached && !picker.hidden && e.key === "Escape") { menu(false); toggle.focus(); }
  });
  window.sceneState = v => {
    if (mode === "live" && attached) {
      // Replay stops polling live status. After a confirmed termination the menu
      // can open immediately, but its actions still wait for server availability.
      const ended = v.state === "TERMINATED" && v.stop === "CONFIRMED" && !v.pending_stop;
      const locked = busy || !!pending || (!ended && !v.studio_switchable);
      toggle.disabled = locked;
      toggle.title = locked ? "本场作业结束并停稳后可切换" : "切换场景";
      if (locked && !picker.hidden) menu(false);
    }
  };
  update();
};
