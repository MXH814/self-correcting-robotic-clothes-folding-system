// The attended line has one initiating page, one garment and one lease at a
// time. A refresh can observe the workcell, but cannot start a fresh garment.
window.initStudio = function () {
  const entry = $("enter"), intro = $("lineIntro"), bar = $("lineBar");
  const drain = $("drain"), resume = $("resumeLine"), off = $("stopStudio");
  const arrival = Object.assign(document.createElement("canvas"), {
    id:"arrival", width:640, height:480, hidden:true
  });
  arrival.setAttribute("aria-label","本件上衣从上游进入双臂工位");
  $("cover").after(arrival);
  const handoff = node("div","");
  handoff.id = "handoff";
  handoff.hidden = true;
  const heading = node("strong",""), note = node("p","");
  const lastItem = node("p","");
  lastItem.className = "lastItem";
  handoff.append(heading,note,lastItem);
  $("inspector").append(handoff);
  let info, ticket, attached = false, sending = false, draining = false;
  let checkTimer, nextTimer, arrivalTimer, incoming = 0, queued = false;
  let advancing = false, alongside = false, hold = false, problem = "";
  const number = n => "第 "+String(n).padStart(2,"0")+" 件";
  const queue = node("div","");
  queue.id = "queue";
  queue.setAttribute("role","img");
  const waiting = node("span","");
  $("cameraState").before(queue);
  // A read-only indication of the physical upstream rack. A removed item
  // advances the index but never contributes to the delivery counter.
  function showCount(line) {
    const remaining = line.total-line.piece;
    setText("lineCount", "第 "+line.piece+" / "+line.total+" 件 · 已送出 "+line.sent+" 件");
    if (queue.dataset.piece === String(line.piece)) return;
    queue.dataset.piece = String(line.piece);
    queue.setAttribute("aria-label","上游排队 "+remaining+" 件");
    waiting.textContent = remaining ? "待进料 "+remaining+" 件" : "上游已空";
    queue.replaceChildren(waiting);
    for (let i=line.piece+1; i<=line.total; i++) {
      queue.append(node("i",""));
    }
  }
  const shown = () => !document.hidden && !$("landing").open && mode === "live";
  const auto = window.autoFold = {
    armed:false, sent:false, dockOnly:false, firstFrame:"",
    ready(v) {
      return this.armed && !this.sent && shown() && attached && !busy && !pending &&
        whole(v) && permitted(v,"START") && previewReady(v) && cameraSession.frame === "0" &&
        $("cameraError").hidden && $("camera").width === 640 && $("camera").height === 480 &&
        performance.now()-lastOK < 1500;
    },
    schedule(v) {
      if (queued || !this.ready(v)) return;
      const camera = cameraSession;
      queued = true;
      requestAnimationFrame(()=>requestAnimationFrame(()=>{
        queued = false;
        if (camera === cameraSession && this.ready(view)) act("START");
      }));
    },
    hint() {
      if (!this.armed) return "当前仅查看，页面不会自动启动折叠。";
      if (this.sent) return busy || pending ? "正在核对启动条件。" : "尚未启动，请核对设备状态。";
      return "衣物到位并停稳后，双臂自动开始折叠。";
    }
  };
  $("prep").remove();
  $("START").remove();
  history.replaceState(null,"","/");
  $("console").hidden = false;
  $("landing").classList.add("returned");
  document.body.classList.add("starting");
  $("homeSource").textContent = "本机仿真";
  entry.disabled = true;

  async function request(path, data) {
    const options = {signal:AbortSignal.timeout(5000),cache:"no-store"};
    if (data) Object.assign(options,{
      method:"POST",headers:{"Content-Type":"application/json", ...(token ? {Authorization:"Bearer "+token} : {})},
      body:JSON.stringify({nonce:info.nonce,version:info.version,...data})
    });
    const res = await fetch("/studio"+path,options);
    if (!res.ok) throw new Error(String(res.status));
    return res.json();
  }

  function cancelNext() {
    clearTimeout(nextTimer);
    nextTimer = null;
  }
  function canAdvance(v) {
    return attached && !sending && !draining && !hold && !busy && !pending && shown() &&
      auto.armed && auto.sent && v?.line?.feeding && v.line.operator && v.line.available &&
      !v.line.finished && v.line.piece < v.line.total &&
      v.transfer === "DELIVERED" && v.state === "COMPLETED" && v.result?.quality === "PASS" &&
      v.stop === "CONFIRMED" && !v.pending_stop && !v.review_pending &&
      cameraMatches(v) && !!cameraSession.frame && $("cameraError").hidden &&
      performance.now()-lastOK < 1500;
  }
  function lineState(v) {
    if (!attached || !v?.line) return;
    const line = v.line;
    const passive = !auto.armed || !line.operator;
    const final = line.available && terminal(v);
    const ready = line.available && v.state === "READY" && (passive || auto.sent && !busy && !pending);
    const stopped = hold || !line.feeding;
    const watch = mode === "history" || mode === "offline";
    const halted = final && (stopped || passive || line.held);
    const done = v.transfer === "DELIVERED";
    showCount(line);
    bar.hidden = false;
    drain.hidden = stopped || passive || ready || watch || line.piece === line.total;
    drain.disabled = sending || draining;
    off.hidden = watch || !(halted || ready || line.finished);
    resume.hidden = off.hidden || line.finished;
    resume.disabled = off.disabled = busy || !!pending || sending || draining;
    setText("resumeLine",ready ? "启动折叠" : line.held ? "移出本件并继续" : "继续进料");
    const infoText = mode === "offline" ? "连接中断" : watch ? "回看中" :
      line.held ? (v.state === "TERMINATED" ? "已终止" : "异常停线") :
      line.finished ? "本批结束" : halted || ready ? "已停线" : passive ? "仅查看" :
      stopped ? "本件后停线" : done && !shown() ? "等待返回工位" :
      done ? "准备下一件" : v.transfer === "OUTFEED" ? (line.piece < line.total ? "进出料同步输送" : "正在出料") :
      v.state === "PAUSED" ? "已暂停" : line.piece === line.total ? "最后一件" : "连续运行";
    setText("lineStatus",problem || infoText);
    $("lineStatus").dataset.hold = String(!!(line.held || problem));
    if (!canAdvance(v)) return cancelNext();
    if (!nextTimer) {
      const id = v.task_id;
      nextTimer = setTimeout(()=>{
        nextTimer = null;
        if (canAdvance(view) && view.task_id === id)
          command("/next",{task:id, frame:cameraSession.frame});
      },350);
    }
  }
  window.lineState = lineState;
  document.addEventListener("visibilitychange",()=>lineState(view));

  // Paint the simulator's atomic JPEGs while the new controller is starting.
  // Continue from the last displayed index on the authenticated camera,
  // never from a previous item's pixels or its dock confirmation.
  async function arrive(version) {
    if (version !== info?.version || attached || info.phase !== "resetting" || !ticket) return;
    if (!document.hidden) {
      try {
        const res = await fetch("/studio/arrival",{headers:{
          "X-Version":version,"X-Ticket":ticket,"X-Index":String(incoming)
        },cache:"no-store",signal:AbortSignal.timeout(1600)});
        if (res.status === 200 && res.headers.get("X-Version") === version &&
            res.headers.get("X-Frame") === "in"+incoming) {
          const picture = await createImageBitmap(await res.blob());
          try {
            if (attached || version !== info?.version || picture.width !== 640 || picture.height !== 480) return;
            const canvas = advancing ? $("camera") : arrival;
            canvas.getContext("2d").drawImage(picture,0,0);
            incoming++;
            if (advancing) {
              setText("cameraState",alongside ? "本件停靠" : "上游进料");
              setText("state",alongside ? "正在确认进料停稳" : "上游来料送入中");
              setText("hint",alongside ? "载板已到位，停稳后自动开始折叠。" : "上衣正在进入折叠工位。");
            } else {
              $("cover").hidden = true;
              arrival.hidden = false;
              $("cover").closest("figure").querySelector("figcaption span").textContent = "进料实况";
            }
          } finally { picture.close(); }
        }
      } catch { /* The regular camera can recover every frame after join. */ }
    }
    if (version === info?.version && !attached)
      arrivalTimer = setTimeout(()=>arrive(version),90);
  }

  function showStage() {
    const phase = {warming:"正在启动 Isaac 并装入 10 件上衣",resetting:alongside ? "正在核对停靠状态" :
      incoming ? "上游正在进料" : "正在接入载板",
      stopping:"正在关闭仿真",active:"正在连接工位"}[info.phase];
    entry.disabled = sending || !info.available || !!phase;
    intro.setAttribute("aria-busy",String(!!phase));
    setText("entryLabel",phase ? "请稍候" : "启动流水线");
    setText("studioStatus",info.message || (phase ? phase+" · "+info.elapsed+" 秒" :
      "本批结束后自动停线。也可提前点「本件后停线」。"));
    if (advancing || ticket) {
      showCount(info);
      bar.hidden = false;
      off.hidden = resume.hidden = true;
      drain.hidden = !ticket || hold || !info.feeding || info.piece === info.total;
      drain.disabled = draining;
      const status = alongside ? "进料停靠" : incoming ? "正在进料" : "等待来料";
      setText("lineStatus",hold || !info.feeding ? "本件后停线" : status);
      heading.textContent = number(info.piece)+" · "+status;
      note.textContent = (phase || "")+" · "+info.elapsed+" 秒";
    }
    if (info.phase === "resetting" && ticket && !arrivalTimer) {
      intro.querySelector("li").classList.add("current");
      arrivalTimer = setTimeout(()=>arrive(info.version),0);
    }
  }
  function resetDisplay() {
    cancelNext();
    clearTimeout(timer);
    clearTimeout(cameraSession?.timer);
    clearTimeout(arrivalTimer);
    arrivalTimer = null;
    // Leave the clearly labelled last frame on screen only until the first
    // real frame of the new tray arrives. It cannot satisfy the start gate.
    epoch++;
    mode = "transition";
    attached = false;
    cameraSession = null;
    auto.armed = auto.sent = false;
    auto.firstFrame = "";
    incoming = 0;
    cursor = lastBeat = lastOK = 0;
    pending = beforeTermination = view = undefined;
    events = [];
    clearClip();
    if ($("landing").open && intro.hidden) {
      restorePanel();
      $("landing").close();
    }
    for (const id of ["home","leave","live","past","inspect"]) $(id).disabled = true;
    for (const el of $("actions").children) el.disabled = true;
    for (const id of ["diagnostic","receipt","banner","cameraStop","cameraFrame","cameraTask"]) setText(id,"");
    $("cameraError").hidden = $("safety").hidden = true;
    $("outcomeDetails").open = false;
    token = undefined;
    sessionStorage.removeItem("token");
  }
  function landing() {
    advancing = alongside = false;
    resetDisplay();
    stopCamera();
    ticket = null;
    bar.hidden = $("tabs").hidden = $("leave").hidden = handoff.hidden = true;
    entry.disabled = false;
    $("cover").hidden = intro.hidden = false;
    $("homeResult").hidden = true;
    arrival.hidden = true;
    intro.querySelector("li").classList.remove("current");
    $("cover").closest("figure").querySelector("figcaption span").textContent = "仿真示意图";
    document.body.classList.remove("changing");
    document.body.classList.add("starting");
    $("landing").classList.add("returned");
    setText("homeSource","本机仿真");
    if (!$("landing").open) $("landing").show();
  }
  async function join() {
    const session = await request("/join",{ticket});
    if (info.version !== session.version) return;
    clearTimeout(arrivalTimer);
    attached = true;
    ticket = null;
    auto.armed = session.armed === true;
    auto.dockOnly = info.dock_only === true;
    auto.sent = false;
    auto.firstFrame = incoming ? "in"+(incoming-1) : "";
    if (incoming && !advancing) $("camera").getContext("2d").drawImage(arrival,0,0);
    if (session.token) sessionStorage.token = token = session.token;
    sessionStorage.role = session.role;
    document.body.classList.remove("starting","changing");
    intro.hidden = handoff.hidden = true;
    entry.disabled = false;
    $("landing").close();
    $("cover").hidden = false;
    arrival.hidden = true;
    $("cover").closest("figure").querySelector("figcaption span").textContent = "仿真示意图";
    $("home").disabled = $("live").disabled = $("leave").disabled = false;
    advancing = false;
    await connect();
  }
  async function update() {
    clearTimeout(checkTimer);
    try {
      const next = await request("");
      if (sending || attached) return;
      if (info && info.version !== next.version) landing();
      info = next;
      if (info.phase === "active") return await join();
      if (info.phase === "error" || info.phase === "idle" && advancing) landing();
      showStage();
    } catch {
      const message = "暂时无法连接工位，正在重试…";
      setText("studioStatus",message);
      note.textContent = message;
      entry.disabled = true;
    }
    if (!attached) checkTimer = setTimeout(update,info?.phase === "resetting" ? 300 : 950);
  }

  async function command(path, data={}) {
    if (sending || draining || busy || pending || !info) return;
    sending = true;
    problem = "";
    cancelNext();
    clearTimeout(checkTimer);
    entry.disabled = drain.disabled = resume.disabled = off.disabled = true;
    try {
      const next = await request(path,data);
      hold = false;
      if (next.armed && next.version === info.version) {
        auto.armed = true;
        auto.sent = false;
        if ($("landing").open) navigate(false);
        // A previously unclaimed, stationary item needs a fresh authenticated
        // preview. Do not replay the infeed if it was already seen.
        const displayed = previewReady(view);
        const last = arriving() ? cameraSession.frame : "";
        clearTimeout(cameraSession?.timer);
        cameraSession = null;
        auto.firstFrame = displayed && next.arrivals ? "in"+(next.arrivals-1) : last;
        syncCamera(true);
        lineState(view);
        return;
      }
      advancing = attached && path !== "/off";
      const delivered = view?.transfer === "DELIVERED";
      alongside = advancing && delivered;
      if (advancing) {
        lastItem.textContent = number(view.line.piece)+(delivered ?
          " 已合格送出，录像可在作业记录中回看。" : " 已单独移出，未计入送出数量。");
      }
      if (path === "/off") landing();
      else resetDisplay();
      info = next;
      ticket = next.ticket;
      if (advancing) {
        handoff.hidden = false;
        document.body.classList.add("changing");
        $("cameraState").dataset.live = "false";
        setText("cameraState","上一件末帧");
        setText("state",delivered ? "上一件已送至包装工位" : "上一件已移出");
        setText("hint",delivered ? "下一件已随载板进入工位，正在核对停靠状态。" : "正在准备下一件。");
      }
      showStage();
    } catch {
      if (attached) {
        // Never retry an ambiguous handoff on a timer.
        hold = true;
        const status = await request("").catch(()=>null);
        problem = status?.message || "进料已暂停";
        lineState(view);
      } else {
        setText("studioStatus","未能启动，正在核对工位状态。");
      }
    } finally {
      sending = false;
      if (attached) { entry.disabled = false; lineState(view); }
      else checkTimer = setTimeout(update,250);
    }
  }
  drain.onclick = async ()=>{
    if (hold || draining || sending) return;
    cancelNext();
    draining = drain.disabled = true;
    hold = true;
    try {
      const next = await request("/drain",{ticket});
      if (info.version === next.version) info.feeding = false;
    } catch {
      problem = "本页已停止进料";
    } finally {
      draining = false;
      if (attached) lineState(view);
      else showStage();
    }
  };
  resume.onclick = ()=>command("/resume",{task:view?.task_id,remove:!!view?.line?.held});
  off.onclick = ()=>command("/off");
  document.querySelector("#landing form").addEventListener("submit",event=>{
    if (attached) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (info?.available && !entry.disabled) command("/start");
  },true);
  $("leave").addEventListener("click",()=>{ hold = true; cancelNext(); });
  update();
};
