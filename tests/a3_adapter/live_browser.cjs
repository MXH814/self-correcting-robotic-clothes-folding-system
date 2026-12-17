// Regression driver for the actual household page. No direct access to Engine or device.
const {chromium} = require("playwright")
const fs = require("node:fs"), path = require("node:path")
const [name, dir] = process.argv.slice(2)
const url = fs.readFileSync(0, "utf8")
const audit = {name, intents: [], views: []}
async function run() {
  const browser = await chromium.launch({channel:"msedge", headless:true})
  audit.edge = browser.version()
  const page = await browser.newPage()
  page.setDefaultTimeout(14000)
  page.on("request", r => {
    if (r.url().endsWith("/intents")) audit.intents.push(r.postDataJSON())
  })
  async function wait(condition) {
    const until = Date.now()+14000
    while (Date.now()<until) {
      const v = await page.evaluate(() => typeof view !== "undefined" && view)
      if (v && condition(v)) {
        audit.views.push(v)
        return
      }
      await page.waitForTimeout(35)
    }
    throw Error("Missing page state " + condition.toString())
  }
  try {
    await page.goto(url)
    await wait(v=>v.allowed.includes("START"))
    await page.check("#prepared")
    await page.click("#START")
    await wait(v=>v.task_id)
    if (name === "pause") {
      await page.click("#PAUSE")
      await wait(v=>v.state === "PAUSED" && v.stop === "CONFIRMED")
      await page.reload()
      await wait(v=>v.allowed.includes("RESUME"))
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
      await page.click("#TERMINATE")
      await wait(v=>v.state === "TERMINATED" && v.stop === "CONFIRMED")
    }
    const current = audit.views.at(-1)
    await page.click("#inspect")
    await page.waitForSelector("#record:visible")
    const record = await page.evaluate("recording")
    if (record.view.task_id !== current.task_id || !record.read_only ||
        current.source !== "simulation" || record.view.source !== current.source ||
        audit.intents[0].request_id !== record.events[0].request_id) throw Error("REPLAY_IDENTITY")
    audit.replay = {task_id:record.view.task_id, read_only:record.read_only, count:record.events.length}
  } finally {
    audit.last = await page.evaluate("typeof view !== 'undefined' && view").catch(()=>null)
    fs.writeFileSync(path.join(dir, "browser.json"), JSON.stringify(audit,null,2))
    await browser.close()
  }
}
run().catch(e => { console.error(e.message.split("#")[0]); process.exitCode=1 })
