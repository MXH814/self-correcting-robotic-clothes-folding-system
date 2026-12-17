// Regression driver for the actual household page. No direct access to Engine or device.
const {chromium} = require("playwright")
const fs = require("node:fs"), path = require("node:path")
const [scenario, dir] = process.argv.slice(2)
const joint = scenario.startsWith("joint-")
const name = joint ? scenario.slice(6) : scenario
if (!(joint ? ["A","C","B"] : ["A","C","B","pause","deadline","timeout","interrupt","disconnect"]).includes(name))
  throw Error("Unknown scenario")
const url = fs.readFileSync(0, "utf8")
const audit = {name, intents: [], views: []}
async function run() {
  const browser = await chromium.launch({channel:"msedge", headless:!joint})
  if (joint) audit.driver = "observer"
  audit.edge = browser.version()
  const page = await browser.newPage()
  const deadline = Date.now()+300000
  const remaining = () => joint ? Math.max(1, deadline-Date.now()) : 14000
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
    await page.goto(url)
    await wait(v=>v.allowed.includes("START"))
    if (!joint) {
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
    } else {
      await wait(v=>v.state === "WAITING_ASSISTANCE" && v.stop === "CONFIRMED")
      if (!joint) await page.click("#TERMINATE")
      await wait(v=>v.state === "TERMINATED" && v.stop === "CONFIRMED")
    }
    const current = audit.views.at(-1)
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
    if (joint) {
      if (audit.intents.map(i=>i.action).join(",") !== "START,TERMINATE") throw Error("Unexpected intent")
      if (!audit.views.some(v=>v.state === "WAITING_ASSISTANCE" && v.stop === "CONFIRMED" &&
          v.reason_code === (name === "C" ? "MODEL_OR_CALIBRATION_UNAVAILABLE" : "SLEEVE_ONLY")) ||
          current.attempts !== (name === "B" ? 1 : 0)) throw Error("Unexpected joint result")
      // The operator returns to the live tab after checking the read-only record.
      await page.waitForSelector("#control:visible", {timeout:remaining()})
      audit.replay.returned = true
    }
  } finally {
    audit.last = await page.evaluate("typeof view !== 'undefined' && view").catch(()=>null)
    fs.writeFileSync(path.join(dir, "browser.json"), JSON.stringify(audit,null,2))
    await browser.close()
  }
}
run().catch(e => { console.error(e.message.split("#")[0]); process.exitCode=1 })
