// Regression driver for the actual household page. No direct access to Engine or device.
const {chromium} = require("playwright")
const {createHash} = require("node:crypto")
const fs = require("node:fs"), path = require("node:path")
const [scenario, dir] = process.argv.slice(2)
const joint = scenario.startsWith("joint-")
const folding = /^(joint-)?fold-/.test(scenario)
const name = scenario.replace(/^joint-/, "").replace(/^fold-/, "")
if (!(joint ? ["A","C","B"] : ["A","C","B","pause","deadline","timeout","interrupt","disconnect"]).includes(name))
  throw Error("Unknown scenario")
const url = fs.readFileSync(0, "utf8")
const audit = {name, intents: [], views: []}
const capture = process.env.A3_CAPTURE_TRIAL === "1" && ["A","C","B"].includes(name)
const digest = bytes => createHash("sha256").update(bytes).digest("hex")

// Observation only. Never click, play, seek or submit on the operator's behalf.
function observePage() {
  const now = () => Math.round(performance.now())
  const trace = window.trialTrace = {clicks:[],frames:[],player:[],details:[]}
  document.addEventListener("click",e=>{
    const id = e.target.closest("button,a")?.id
    if (id) trace.clicks.push([id,now()])
  },true)
  document.addEventListener("toggle",e=>{
    if (e.target.open && e.target.id) trace.details.push([e.target.id,now()])
  },true)
  document.addEventListener("DOMContentLoaded",()=>{
    trace.viewport = [innerWidth,innerHeight,devicePixelRatio]
    const player = document.getElementById("taskVideo")
    const frame = document.getElementById("cameraFrame")
    if (!player || !frame) return
    const mark = type => trace.player.push([type,now(),Math.round(player.currentTime*1000)])
    for (const type of ["canplay","playing","seeked","ended"]) player.addEventListener(type,()=>mark(type))
    document.addEventListener("fullscreenchange",()=>mark(document.fullscreenElement ? "full" : "exit"))
    new MutationObserver(()=>{
      if (!frame.textContent || typeof view==="undefined" || !view?.task_id) return
      const rect = document.getElementById("camera").getBoundingClientRect()
      const visible = document.visibilityState==="visible" && !document.getElementById("landing").open &&
        rect.width>0 && rect.top>=0 && rect.bottom<=innerHeight
      trace.frames.push([now(),frame.textContent,view.state,visible])
    }).observe(frame,{childList:true})
  })
}

async function verifyDownload(download) {
  const match = /^Isaac-([a-f0-9]{32})\.mp4$/.exec(download.suggestedFilename())
  if (!match) return null
  const saved = fs.readFileSync(await download.path())
  const original = fs.readFileSync(path.join(dir,"media",match[1],"replay.mp4"))
  if (!saved.length || !saved.equals(original)) return null
  return {task:match[1],bytes:saved.length,sha256:digest(saved)}
}

async function run() {
  const browser = await chromium.launch({channel:"msedge", headless:!joint})
  if (joint) audit.driver = "observer"
  audit.edge = browser.version()
  const viewport = {width:1366,height:768}
  const page = await browser.newPage({viewport,acceptDownloads:true,
    recordVideo:capture ? {dir:path.join(dir,"private-screen"),size:viewport} : undefined})
  await page.addInitScript(observePage)
  const downloads = []
  page.on("download", d=>{
    if (d.suggestedFilename().endsWith(".mp4")) downloads.push(verifyDownload(d).catch(()=>null))
  })
  const camera = audit.camera = {preview:false,tasks:[],video:null}
  page.on("response", response=>{
    if (response.status()!==200) return
    const route = new URL(response.url()).pathname
    const h = response.headers(), task = h["x-task"]
    if (route==="/api/v1/camera/latest") {
      if (task==="preview") camera.preview = true
      else if (!camera.tasks.includes(task)) camera.tasks.push(task)
    } else if (route.endsWith("/video")) {
      camera.video = {task,frames:Number(h["x-frames"]),motion:h["x-motion"]==="1"}
    }
  })
  const deadline = Date.now()+300000
  const remaining = () => joint || folding ? Math.max(1, deadline-Date.now()) : 14000
  page.setDefaultTimeout(remaining())
  page.on("request", r => {
    if (r.url().endsWith("/intents")) audit.intents.push(r.postDataJSON())
  })
  async function wait(condition) {
    const until = Date.now()+remaining()
    while (Date.now()<until) {
      const v = await page.evaluate(() => typeof view !== "undefined" && view)
      if (v && condition(v)) {
        audit.views.push(v)
        return
      }
      if (joint && (v?.state === "FAILED" || (v?.state === "TERMINATED" && v.stop === "CONFIRMED")))
        throw Error("Unexpected terminal state in joint run")
      await page.waitForTimeout(joint ? 100 : 35)
    }
    throw Error("Missing page state " + condition.toString())
  }
  try {
    // Install on each document, including the page opened after offline rebind.
    await page.addInitScript(()=>{
      window.renderedFrames = new Set()
      window.staleRestShown = false
      document.addEventListener("DOMContentLoaded",()=>{
        const frame = document.querySelector("#cameraFrame")
        if (!frame) return
        const stop = document.querySelector("#cameraStop")
        new MutationObserver(()=>{
          if (view?.task_scope !== "whole_garment" || view.stop !== "CONFIRMED" ||
              !["RUNNING","VALIDATING","RECOVERING"].includes(view.state)) return
          if ((!stop.hidden && stop.textContent.includes("停稳")) ||
              document.querySelector("#facts dt")?.textContent !== "上次停稳检查") window.staleRestShown = true
        }).observe(document.querySelector("#facts"),{childList:true,subtree:true})
        new MutationObserver(()=>{
          if (document.querySelector("#cameraState").dataset.live==="true")
            window.renderedFrames.add(frame.textContent)
        }).observe(frame, {childList:true})
      })
    })
    await page.goto(url)
    await wait(v=>v.allowed.includes("START"))
    if (!joint) {
      await page.click("#enter")
      if (audit.intents.length) throw Error("Unexpected intent on entry")
      await page.waitForFunction(()=>document.querySelector("#cameraFrame").textContent.length>0)
      if (name==="A") await page.locator("#control").screenshot({path:path.join(dir,"media","live.png")})
      await page.check("#prepared")
      await page.click("#START")
    }
    await wait(v=>v.task_id)
    if (name === "pause") {
      await page.click("#PAUSE")
      await wait(v=>v.state === "PAUSED" && v.stop === "CONFIRMED")
      await page.reload()
      await wait(v=>v.allowed.includes("RESUME"))
      // Drop the page's network long enough for the server to revoke this
      // session even if the browser's disconnect request could not get out.
      await page.context().setOffline(true)
      await page.waitForTimeout(5600)
      await page.context().setOffline(false)
      await page.goto("about:blank")
      await page.goto(url)
      await wait(v=>v.state==="PAUSED" && !v.allowed.length)
      if (await page.isVisible("#enter")) await page.click("#enter")
      await page.click("#bind")
      await wait(v=>v.state==="PAUSED" && v.allowed.includes("RESUME"))
      await page.click("#RESUME")
    }
    if (name === "interrupt") {
      await wait(v=>v.state === "RECOVERING" && v.attempts === 1)
      await page.click("#TERMINATE")
      await wait(v=>v.state === "TERMINATED" && v.stop === "CONFIRMED")
    } else if (name === "timeout") {
      await wait(v=>v.state === "FAILED" && v.stop === "UNCONFIRMED")
    } else if (name === "disconnect") {
      await wait(v=>v.state === "FAILED" && v.stop === "CONFIRMED")
    } else if (folding && !["C","deadline"].includes(name)) {
      await wait(v=>v.state === "COMPLETED" || v.state === "FAILED" || v.state === "WAITING_ASSISTANCE")
      const end = audit.views.at(-1)
      if (end.state !== "COMPLETED") {
        if (!joint && end.state==="WAITING_ASSISTANCE") {
          await wait(v=>v.stop==="CONFIRMED" || v.state==="FAILED")
          if (audit.views.at(-1).allowed.includes("TERMINATE")) {
            await page.click("#TERMINATE")
            await wait(v=>v.state==="TERMINATED" && v.stop==="CONFIRMED")
          }
        }
        throw Error("Incomplete whole garment "+end.reason_code)
      }
      await page.waitForFunction(()=>view.result.quality_reason!=="NO_REVIEW", null, {timeout:12000})
      await wait(v=>v.state==="COMPLETED" && v.stop==="CONFIRMED" && v.result.quality_reason!=="NO_REVIEW")
      if (!joint) await page.screenshot({path:path.join(dir,"media","completed.png"),fullPage:true})
    } else {
      await wait(v=>v.state === "WAITING_ASSISTANCE" && v.stop === "CONFIRMED")
      if (!joint) await page.click("#TERMINATE")
      await wait(v=>v.state === "TERMINATED" && v.stop === "CONFIRMED")
    }
    const current = audit.views.at(-1)
    const summary = await page.locator("#summary dd").allTextContents()
    audit.liveFrames = await page.evaluate(()=>window.renderedFrames?.size || 0)
    if (folding && !joint) {
      if (await page.evaluate(()=>window.staleRestShown)) throw Error("STALE_REST_DISPLAY")
      audit.measurements = await page.textContent("#foldSummary")
      if (current.state === "COMPLETED") {
        if (!current.fold_metrics || !audit.measurements.includes("25 次采样") ||
            !audit.measurements.includes((current.fold_metrics.iou*100).toFixed(2)+"%") ||
            (current.result.quality === "FAIL") !== audit.measurements.includes("未通过项目"))
          throw Error("INCOMPLETE_MEASUREMENTS")
      } else if (current.fold_metrics || !audit.measurements.includes("整件质量未评估")) {
        throw Error("UNSUPPORTED_GRADE")
      }
      if (name==="C" && !audit.measurements.includes("缺少抓持检测输入")) throw Error("MISSING_STOP_REASON")
    }
    if (name === "disconnect" && !(await page.textContent("#hint")).includes("重新确认停稳"))
      throw Error("Stale reconnect message")
    if (name === "interrupt" && !(await page.textContent("#summary")).includes("未证实"))
      throw Error("Pending recovery after termination")
    if (!joint) await page.click("#inspect")
    await page.waitForSelector("#record:visible", {timeout:remaining()})
    const record = await page.evaluate("recording")
    if (record.view.task_id !== current.task_id || !record.read_only ||
        current.source !== "simulation" || record.view.source !== current.source ||
        audit.intents[0].request_id !== record.events[0].request_id) throw Error("REPLAY_IDENTITY")
    audit.replay = {task_id:record.view.task_id, read_only:record.read_only, count:record.events.length}
    const scores = await page.locator("#scores dd").allTextContents()
    if (summary.length!==6 || scores.some((s,i)=>s!==summary[i]) || scores.length!==6)
      throw Error("RESULT_MISMATCH")
    audit.display = {summary,scores}
    if (folding) {
      if (record.result.quality !== current.result.quality ||
          record.result.local_recovery !== current.result.local_recovery ||
          record.result.autonomous_success === true ||
          (!joint && (await page.textContent("#foldReplay")) !== audit.measurements))
        throw Error("REPLAY_GRADE")
      audit.replay.quality = record.result.quality
    }
    if (!joint) {
      const before = audit.intents.length
      await page.waitForFunction(()=>document.querySelector("#taskVideo").readyState>=2)
      audit.video = await page.locator("#taskVideo").evaluate(async video=>{
        video.muted = true
        await video.play()
        return {width:video.videoWidth, height:video.videoHeight, duration:video.duration,
          download:document.querySelector("#saveVideo").download}
      })
      await page.waitForFunction(()=>document.querySelector("#taskVideo").currentTime>.2)
      await page.locator("#taskVideo").evaluate(video=>{ video.pause(); video.currentTime=video.duration/2 })
      await page.waitForFunction(()=>{
        const v = document.querySelector("#taskVideo")
        return !v.seeking && Math.abs(v.currentTime-v.duration/2)<.1
      })
      if (name==="A") {
        await page.locator("#taskClip").screenshot({path:path.join(dir,"media","player.png")})
        if (folding) {
          await page.setViewportSize({width:390,height:844})
          if (await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))
            throw Error("NARROW_MEASUREMENTS")
          await page.setViewportSize({width:1280,height:720})
        }
      }
      const received = page.waitForEvent("download")
      await page.click("#saveVideo")
      await received
      if (name==="C") {
        if (!(await page.textContent("#clipNote")).includes("静止画面")) throw Error("STATIC_CAPTURE")
        await page.setViewportSize({width:390,height:844})
        if (await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)) throw Error("NARROW_LAYOUT")
        await page.click("#backToList")
        await page.fill("#task","0".repeat(32))
        await page.press("#task","Enter")
        await page.waitForSelector("#notice:not(:empty)")
        if (await page.getAttribute("#taskVideo","src") || await page.getAttribute("#saveVideo","href"))
          throw Error("STALE_VIDEO")
      }
      if (audit.intents.length!==before || audit.video.download!=="Isaac-"+current.task_id+".mp4" ||
          audit.video.width!==640 || audit.video.height!==480 || !(audit.video.duration>=2) ||
          (["A","B","pause"].includes(name) && !(audit.liveFrames>2))) throw Error("TASK_VIDEO")
    }
    if (joint && folding) {
      if (audit.intents.map(i=>i.action).join(",") !== (name==="C" ? "START,TERMINATE" : "START") ||
          current.attempts !== (name==="B" ? 1 : 0)) throw Error("Unexpected fold intents")
      await page.waitForSelector("#control:visible", {timeout:remaining()})
      audit.replay.returned = true
    } else if (joint) {
      if (audit.intents.map(i=>i.action).join(",") !== "START,TERMINATE") throw Error("Unexpected intent")
      if (!audit.views.some(v=>v.state === "WAITING_ASSISTANCE" && v.stop === "CONFIRMED" &&
          v.reason_code === (name === "C" ? "MODEL_OR_CALIBRATION_UNAVAILABLE" : "SLEEVE_ONLY")) ||
          current.attempts !== (name === "B" ? 1 : 0)) throw Error("Unexpected joint result")
      // The operator returns to the live tab after checking the read-only record.
      await page.waitForSelector("#control:visible", {timeout:remaining()})
      audit.replay.returned = true
    }
    audit.downloads = await Promise.all(downloads)
    if (((!joint || capture) && !audit.downloads.length) ||
        audit.downloads.some(item=>item?.task!==current.task_id)) throw Error("WRONG_DOWNLOAD")
    if ((!joint || capture) && (!camera.preview || camera.tasks.length!==1 ||
        camera.tasks[0]!==current.task_id || camera.video?.task!==current.task_id ||
        !(camera.video.frames>0) || (name==="C" && camera.video.motion))) throw Error("MEDIA_IDENTITY")
  } finally {
    audit.last = await page.evaluate("typeof view !== 'undefined' && view").catch(()=>null)
    audit.trace = await page.evaluate("window.trialTrace").catch(()=>null)
    fs.writeFileSync(path.join(dir, "browser.json"), JSON.stringify(audit,null,2))
    await page.context().close()
    await browser.close()
  }
}
run().catch(e => { console.error(e.message.split("#")[0]); process.exitCode=1 })
