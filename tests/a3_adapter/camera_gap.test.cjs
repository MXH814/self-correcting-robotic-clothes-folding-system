// Regression for removing the camera interceptor with a pending upstream frame.
// Run: node --test tests/a3_adapter/camera_gap.test.cjs
const test = require("node:test")
const assert = require("node:assert/strict")
const {createServer} = require("node:http")
const {once} = require("node:events")
const {createHash} = require("node:crypto")
const {chromium} = require("playwright")
const {withCameraBlocked} = require("./live_browser.cjs")

test("an in-flight frame stays blocked until its only 204 is delivered", {timeout:20000}, async t=>{
  const server = createServer()
  const camera = "/api/v1/camera/latest"
  let release, started
  const received = new Promise(resolve=>{ started = resolve })
  const boundary = new Promise(resolve=>{ release = resolve })
  let frames = 0
  server.on("request", async (req,res)=>{
    if (req.url !== camera) return res.end("camera test")
    const seq = ++frames
    if (seq === 1) {
      started()
      await boundary
    }
    res.writeHead(200, {"x-task":"current", "x-frame":String(seq), "cache-control":"no-store"})
    res.end("frame "+seq)
  })
  t.after(()=>{
    release()
    server.close()
    server.closeAllConnections()
  })
  server.listen(0, "127.0.0.1")
  await once(server, "listening")
  const browser = await chromium.launch({channel:"msedge",headless:true})
  t.after(()=>browser.close())
  const page = await browser.newPage()
  await page.goto("http://127.0.0.1:"+server.address().port)
  const state = {dropped:[]}
  const read = ()=>page.evaluate(url=>fetch(url).then(async r=>[r.status,await r.text()]),camera)
  let first
  await withCameraBlocked(page, state, async ()=>{
    first = read()
    await received
    // Return while the server is still holding route.fetch().
    setTimeout(release, 100)
  })
  assert.deepEqual(state.dropped, [
    {task:"current",frame:1,sha256:createHash("sha256").update("frame 1").digest("hex")}
  ])
  assert.deepEqual(await first, [204,""])
  assert.deepEqual(await read(), [200,"frame 2"])
  assert.equal(frames, 2)
})
