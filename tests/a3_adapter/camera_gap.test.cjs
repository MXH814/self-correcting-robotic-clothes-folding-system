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

test("a late preview cannot erase a submitted dock frame or leak it to another load", async t=>{
  const {readFileSync} = require("node:fs")
  const {resolve} = require("node:path")
  const ui = resolve(__dirname,"../../prototypes/a3")
  const browser = await chromium.launch({channel:"msedge",headless:true})
  t.after(()=>browser.close())
  const page = await browser.newPage()
  const markup = readFileSync(resolve(ui,"index.html"),"utf8").replace(/<script .+?<\/script>/g,"")
  await page.route("http://127.0.0.1/**", route=>route.request().isNavigationRequest()
    ? route.fulfill({contentType:"text/html",body:markup}) : route.abort())
  await page.goto("http://127.0.0.1/")
  await page.evaluate(()=>{ window.initStudio = ()=>{} })
  for (const name of ["fold.js","app.js"]) await page.addScriptTag({path:resolve(ui,name)})
  const result = await page.evaluate(async ()=>{
    const ctx = $("camera").getContext("2d")
    const alpha = ()=>ctx.getImageData(5,5,1,1).data[3]
    const docked = {task:"preview",scope:"whole_garment",profile:"test",piece:2,frame:"0"}
    view = {state:"READY",task_scope:docked.scope,profile_version:docked.profile,line:{piece:2}}
    window.autoFold = {sent:false}
    cameraSession = {...docked}
    let release
    api = async (_path,_body,_headers,onHeaders)=>new Promise(resolve=>{
      release = ()=>{
        const headers = new Headers({"X-Task":"next","X-Frame":"1"})
        onHeaders(headers)
        resolve({headers})
      }
    })
    $("cameraError").hidden = true
    ctx.fillRect(0,0,10,10)
    const pendingRead = readCamera(cameraSession)
    holdDockForStart()
    window.autoFold.sent = true
    release()
    await pendingRead
    const held = alpha()
    // No frame has arrived for this task. Only the pixels, not frame zero,
    // survive, so the new session cannot authorize or advance from them.
    api = async ()=>null
    view = {...view,state:"VALIDATING",task_id:"next"}
    syncCamera(true)
    await Promise.resolve()
    const validating = [alpha(),cameraSession.frame,previewReady(view),$("cameraState").textContent]
    stopCamera()
    cameraSession = {...docked,held:true}
    ctx.fillRect(0,0,10,10)
    view = {...view,task_id:"another",line:{piece:3}}
    syncCamera(true)
    const changed = alpha()
    stopCamera()
    return {held,validating,changed}
  })
  assert.deepEqual(result,{held:255,validating:[255,"",false,"准备画面"],changed:0})
})
