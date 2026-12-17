// Play local files from beginning to end in an offline Edge context.
const {chromium} = require("playwright")
const {createHash} = require("node:crypto")
const fs = require("node:fs"), path = require("node:path")
const {pathToFileURL} = require("node:url")
const [dir, output, mode] = process.argv.slice(2)
const folder = path.resolve(__dirname,"../../docs/assignment-3/evidence/zhang")
async function verify() {
  const files = JSON.parse(fs.readFileSync(path.join(folder,"handoff-1216.json"),"utf8")).files
  if (mode && mode !== "--software") throw Error("Unknown playback mode")
  const args = mode ? ["--disable-accelerated-video-decode", "--disable-gpu"] : []
  const browser = await chromium.launch({channel:"msedge",headless:true,args})
  try {
    const context = await browser.newContext({offline:true})
    const page = await context.newPage()
    const rows=[]
    for(const [file, expected] of Object.entries(files).filter(([k])=>k.endsWith(".mp4"))) {
      const video = path.resolve(dir,path.basename(file))
      const sha256 = createHash("sha256").update(fs.readFileSync(video)).digest("hex")
      if (sha256 !== expected.sha256) throw Error("Video changed")
      await page.goto(pathToFileURL(video).href)
      const result = await page.evaluate(async()=>{
        const previous=document.querySelector("video")
        previous.pause()
        const v=document.createElement("video")
        previous.replaceWith(v)
        v.muted=true
        v.src=location.href
        await new Promise((resolve,reject)=>{
          v.onended=resolve
          v.onerror=()=>reject(Error("decode error"))
          setTimeout(()=>reject(Error("playback timeout")),45000)
          v.play().catch(reject)
        })
        const q=v.getVideoPlaybackQuality()
        return {offline:!navigator.onLine,ended:v.ended,width:v.videoWidth,height:v.videoHeight,
          seconds:v.currentTime,total:q.totalVideoFrames,dropped:q.droppedVideoFrames}
      })
      if (!result.offline || !result.ended || !result.total) throw Error("incomplete playback")
      rows.push({file:path.basename(file),sha256, ...result})
    }
    if (rows.length!==2) throw Error("incomplete inventory")
    const report={edge:browser.version(),headless:true,muted:true,mode:mode?"software":"default",rows}
    fs.writeFileSync(output,JSON.stringify(report,null,2)+"\n",{flag:"wx"})
    console.log(report)
  }finally{await browser.close()}
}
verify().catch(e=>{console.error(e); process.exitCode=1})
