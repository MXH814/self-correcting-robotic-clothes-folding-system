"use strict";
function setupScenePicker() {
  const tools = document.getElementById("studioControls").content;
  const entry = document.getElementById("enter");
  entry.disabled = true;
  entry.form.id = "chooser";
  document.getElementById("homeSource").replaceWith(tools.querySelector(".homeTools"));
  entry.form.after(tools.getElementById("busyLine"),tools.getElementById("readiness"));
  document.getElementById("landing").classList.add("returned");
  document.body.classList.add("picker");
  const $ = id => document.getElementById(id);
  const chooser = $("chooser"), enter = $("enter"), field = $("sceneList");
  const source = $("homeSource"), hint = $("readiness"), preview = $("preview");
  const menu = $("homeMenu"), more = $("moreOptions");
  let status, seen = false, sending = false, offline = false, notice = "";
  let timer, requestSeq = 0;

  function set(el, value) {
    if (el.textContent !== value) el.textContent = value;
  }
  function selected() {
    return field.querySelector("input:checked").value;
  }
  function select(k) {
    if (!Object.hasOwn(studio.names, k)) return;
    for (const radio of field.elements) {
      if (radio.value === k) radio.checked = true;
    }
  }
  function fromHash() {
    return /^#[ABC]$/.test(location.hash) ? location.hash.slice(1) : null;
  }
  function loading() {
    return ["warming", "resetting", "stopping"].includes(status?.phase);
  }
  function showMenu(open) {
    more.setAttribute("aria-expanded", String(open));
    menu.hidden = !open;
    if (open) menu.scrollTop = 0;
  }
  function closeMenu() {
    showMenu(false);
    more.focus({preventScroll:true});
  }

  function paint() {
    const s = status, k = selected();
    more.title = "选择场景与更多选项，当前选择 " + studio.label(k);
    const active = !offline && s?.phase === "active";
    const locked = active && !s.available;
    const waiting = sending || (!offline && loading());
    const available = !!s && !offline && !waiting && (s.phase !== "error" || s.available);
    const ready = active && s.state === "READY";
    field.disabled = !available || locked;
    enter.disabled = !available;
    chooser.setAttribute("aria-busy", String(waiting));
    $("busyLine").hidden = !waiting;
    $("returnTo").hidden = !active || waiting || (ready && s.current === k);
    $("release").hidden = !active || waiting || locked;
    if (active) {
      set($("returnTo"), ready || locked ? "返回 " + s.current + " 场" : "查看上次任务 · " + s.current + " 场");
      set($("release"), s.linked ? "结束演示并关闭 Isaac" : "结束仿真");
    }
    preview.hidden = !s?.recordings?.includes(k);
    const path = "/" + k + ".webm";
    if (preview.getAttribute("href") !== path) preview.setAttribute("href", path);
    set(preview, "看 " + k + " 场实录");

    let badge = s?.warm ? "实时仿真 · 整件折叠" : "Isaac 仿真 · 整件折叠";
    let action = "进入叠衣", note = "", kind = "ready";
    if (offline || !s) {
      badge = "工作站未连接";
      note = "正在重新连接工作站，可从右上角菜单查看实录。";
      kind = "error";
    } else if (waiting) {
      const ending = s.phase === "stopping";
      const warming = s.phase === "warming";
      const following = s.version === sessionStorage.nextRun;
      badge = ending ? "正在结束仿真" : warming ? "Isaac 预热中" : "准备场景中";
      action = ending ? "结束中…" : warming ? "预热中…" : "准备中…";
      note = ending ? "正在释放工作站资源。" : warming ? "首次预热约需 1 分钟。" : "正在复位双臂和上衣。";
      if (!ending && following) note += "就绪后将进入 " + k + " 场。";
      kind = "waiting";
    } else if (s.phase === "error") {
      badge = "工作站需要重试";
      note = s.message || "请重新进入场景。";
      action = "重新进入";
      kind = "error";
    } else if (locked) {
      badge = s.current + " 场 · 任务进行中";
      action = "返回任务";
      note = "任务结束并确认停稳后可以切换场景。";
    }
    if (notice) {
      kind = "error";
      note = notice;
    }
    source.dataset.state = kind;
    hint.dataset.error = String(kind === "error");
    set(source, badge);
    set($("entryLabel"), action);
    set(hint, note);
    enter.title = locked ? "返回当前任务" : active && !ready ?
      "进入 " + studio.label(k) + "，如需上次录像请先从右上角菜单打开上次任务" :
      "进入 " + studio.label(k);
  }

  async function refresh() {
    clearTimeout(timer);
    const seq = ++requestSeq;
    try {
      const s = await studio.request();
      if (seq !== requestSeq) return;
      const changed = status?.version !== s.version;
      status = s;
      offline = false;
      if (loading() || (s.phase === "active" && !s.available)) select(s.current);
      else if (!seen) select(fromHash() || s.current || sessionStorage.lastChoice || "A");
      else if (changed && !fromHash() && s.current) select(s.current);
      seen = true;
      if (s.phase === "active" && s.version === sessionStorage.nextRun) {
        sessionStorage.removeItem("nextRun");
        location.replace("/task");
        return;
      }
    } catch {
      if (seq !== requestSeq) return;
      offline = true;
    }
    paint();
    timer = setTimeout(refresh, loading() ? 650 : 2300);
  }

  async function switchTo(name) {
    if (!status || sending || offline || loading()) return;
    showMenu(false);
    if (name !== "off" && status.phase === "active" &&
        (!status.available || (status.state === "READY" && name === status.current))) {
      location.replace("/task");
      return;
    }
    clearTimeout(timer);
    requestSeq++;
    sending = true;
    notice = "";
    paint();
    try {
      const off = name === "off";
      status = await studio.request(off ? "/off" : "/select", status, off ? {} : {case:name});
      if (off) sessionStorage.removeItem("nextRun");
      else {
        sessionStorage.lastChoice = name;
        sessionStorage.nextRun = status.version;
      }
      sessionStorage.removeItem("token");
      sessionStorage.removeItem("role");
    } catch (error) {
      notice = error.status === 409 ? "场景状态已变化，请核对当前任务。" : "连接未确认，请稍后重试。";
    } finally {
      sending = false;
      refresh();
    }
  }

  $("backToIntro").onclick = () => scrollHome($("landing"), enter.disabled ? more : enter);
  more.onclick = () => showMenu(menu.hidden);
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !menu.hidden) {
      closeMenu();
    }
  });
  function dismiss(event) {
    if (!menu.hidden && !event.target.closest(".utility")) showMenu(false);
  }
  document.addEventListener("pointerdown", dismiss);
  document.addEventListener("focusin", dismiss);
  preview.onclick = () => showMenu(false);
  // Arrow keys move through the native radio group without closing the menu.
  field.onclick = event => {
    if (event.detail && event.target.matches("input:enabled")) closeMenu();
  };
  field.onkeydown = event => {
    if ((event.key === "Enter" || event.key === " ") && event.target.matches("input:enabled")) {
      event.preventDefault();
      event.target.click();
      closeMenu();
    }
  };
  field.onchange = () => {
    if (location.hash) history.replaceState(null, "", "/");
    notice = "";
    paint();
  };
  chooser.onsubmit = event => {
    event.preventDefault();
    switchTo(selected());
  };
  $("release").onclick = () => switchTo("off");
  window.addEventListener("hashchange", () => {
    if (!field.disabled && fromHash()) {
      select(fromHash());
      notice = "";
      paint();
    }
  });
  window.addEventListener("pageshow", event => { if (event.persisted) refresh(); });
  refresh();
}
