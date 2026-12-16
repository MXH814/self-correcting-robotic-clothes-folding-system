"""Build the internal offline discussion page with its actual trace, figures and checks."""
import argparse
import base64
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def read(name):
    return json.loads((ROOT / (name+".json")).read_text(encoding="utf-8"))


def build():
    evidence = {k: read(k) for k in (
        "p1", "p1-before", "p1-after", "p1-stale", "p2-conflict", "p2-replay",
        "verification", "regression-rc", "joint-rc", "workstation", "p4-pilots", "p4-diagnostic", "t18", "t18-polling-paired", "t18-cold", "t18-overlap-1", "t18-overlap-2",
        "t18-overlap-3", "t18-rms", "t17-formal-gap")}
    figures = {k: "data:image/svg+xml;base64," + base64.b64encode(
        (ROOT / (k + ".svg")).read_text(encoding="utf-8").encode("utf-8")).decode("ascii")
               for k in ("logical", "sequence", "deployment", "technology")}
    data = json.dumps(dict(e=evidence, figures=figures), ensure_ascii=False, separators=(",", ":"))
    return PAGE.replace("<!--EMBED-->", data.replace("<", "\\u003c"))


PAGE = r'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light"><link rel="icon" href="data:,">
<title>衣袖滑落之后 · Assignment 3 任务核心与联调证据</title>
<style>
:root{--ink:#182c33;--mute:#455c63;--green:#07584e;--paper:#f6f6f1;--pale:#e5f1eb;--rust:#994018;--line:#c6d0c9}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:18px/1.65 "Times New Roman",SimSun,"宋体",serif}
button,code,pre{font:inherit}
header,main,footer{width:min(1160px,92vw);margin:auto}
header{padding:24px 0 15px;border-bottom:1px solid var(--ink)}
header>div,.row,.metric,nav,.modes,.tabs{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
header>div{color:var(--green);font-size:16px;letter-spacing:.05em}
h1,h2,h3,p{margin:0}h1,h2{text-wrap:balance}p{text-wrap:pretty}
h1{font-size:clamp(32px,4.4vw,58px);line-height:1.2;letter-spacing:-.025em;margin:15px 0 8px}
h2{font-size:clamp(24px,2.8vw,35px);line-height:1.3;margin-bottom:8px}
h3{font-size:23px;line-height:1.4;margin-bottom:10px}
.lede{color:var(--mute);max-width:970px}
nav{justify-content:flex-start;gap:26px;padding-top:5px;border-bottom:1px solid var(--line)}
button{cursor:pointer;color:var(--green);font-weight:bold;background:none;border:0;padding:8px 14px}
button:focus-visible,a:focus-visible,summary:focus-visible{outline:3px solid #b56524;outline-offset:4px}
nav button{border-bottom:4px solid transparent;padding:11px 1px 10px;color:var(--mute)}
nav button[aria-pressed=true]{border-color:var(--green);color:var(--green)}
.modes,.tabs{justify-content:flex-start;margin:16px 0;gap:8px}
.modes button,.tabs button{border:1px solid #809b94;font-size:17px;background:#fff}
.modes button[aria-pressed=true],.tabs button[aria-pressed=true]{background:var(--green);color:#fff;border-color:var(--green)}
button:hover{box-shadow:inset 0 -3px #cb903c}
section{padding:24px 0 16px}
.content{display:grid;grid-template-columns:1.04fr 1fr;gap:20px;align-items:start}
article,aside,.feature{min-width:0;padding:22px 24px;background:white;border:1px solid var(--line)}
aside{background:var(--pale);border-color:#aac4b8}
.feature{border-top:4px solid var(--green)}
.metric{align-items:baseline;border-bottom:1px solid #bacdc6;padding:2px 0 11px;margin-bottom:14px}
.metric b{font-size:39px;line-height:1.2;color:var(--green)}
.metric span,.sub,.micro{font-size:16px;color:var(--mute)}
.accent{color:var(--rust);font-weight:bold}
code,pre{font-variant-numeric:tabular-nums;overflow-wrap:anywhere;white-space:pre-wrap}
code{font-size:17px}
pre{font-size:16px;background:#fff;padding:10px 15px;border-left:3px solid var(--green);margin:10px 0}
small{font-size:15px}
.sub{margin-top:8px}
a,summary{color:var(--green);text-underline-offset:4px}
summary{cursor:pointer;font-weight:bold}
details{margin-top:15px}
figure{margin:0;background:white;border:1px solid var(--line)}
figure img{display:block;width:100%;height:auto}
table{width:100%;border-collapse:collapse;text-align:left;font-size:17px;margin-top:8px}
th,td{padding:7px 10px;border-bottom:1px solid var(--line);vertical-align:top;overflow-wrap:anywhere}
th{color:var(--green);font-weight:bold}
td:first-child{font-variant-numeric:tabular-nums}
.nums td:first-child{white-space:nowrap;width:100px}
.topline{margin-bottom:17px}
.pair{padding:12px 0 18px;border-bottom:1px solid var(--line)}
.track{background:#ebefef;position:relative;height:14px;margin:12px 0}
.track i{position:absolute;left:0;top:0;bottom:0;background:var(--green)}
.track i.alarm{background:var(--rust)}
.track:after{content:"";position:absolute;left:83.3333%;top:-5px;height:24px;width:2px;background:#141e22}
.note{font-size:16px;padding:12px 0;border-top:1px solid var(--line);margin-top:16px}
.mono{font-variant-numeric:tabular-nums}
footer{border-top:1px solid var(--ink);padding:13px 0 32px;color:var(--mute);font-size:16px}
li{margin-bottom:6px}
[hidden]{display:none!important}
@media(max-width:800px){.content{grid-template-columns:1fr}body{font-size:17px}nav{gap:6px 18px}nav button{font-size:16px}
header{padding-top:15px}header>div{font-size:14px}article,aside,.feature{padding:16px}th,td{padding:6px 5px;font-size:15px}.modes button,.tabs button{font-size:16px;padding:7px 10px}
.metric b{font-size:29px}.tabs{gap:6px}h3{font-size:21px}.wide{overflow:auto}.wide table{min-width:580px}}
@media(max-width:540px){#handoff pre{font-size:15px;padding:9px;overflow-x:auto;white-space:pre;overflow-wrap:normal}.modes,nav{display:grid;grid-template-columns:1fr 1fr;gap:8px}nav button{text-align:left}h3{text-wrap:balance}}
@media print{body{background:white;color:black}nav,.tabs,.modes,footer{display:none}section[hidden]{display:block!important}section{break-inside:avoid;break-before:page}section:first-of-type{break-before:auto}}
.legend,.strow{display:flex;gap:10px;align-items:center;font-size:16px;font-variant-numeric:tabular-nums}
.legend{color:var(--green);margin:14px 0 4px;justify-content:space-between;font-weight:bold}
.strow{padding:6px 0}.strow span:last-child{width:70px;text-align:right}
 .stoptrack{position:relative;flex:1;height:5px;background:#cadad7;border-radius:4px}
 .stoptrack i{position:absolute;width:12px;height:12px;border:2px solid var(--green);background:white;border-radius:50%;top:50%;transform:translate(-50%,-50%)}
 .stoptrack .measured{background:var(--green)}.content>*{min-width:0}
@media(max-width:540px){nav button:last-child{grid-column:span 2}.metric b{overflow-wrap:anywhere}.wide{max-width:100%}}
</style>
</head>
<body>
<header>
<div><strong>同济大学　/　系统分析与设计　/　第三组</strong><span>ASSIGNMENT 3　 ·　马祥珲　 ·　2026.12.16</span></div>
<h1>衣袖滑落之后，何时可以继续？</h1>
<p class="lede">当告警超过一秒，控制器要重新核对哪些证据？切换四种情形，再比较两个检测器对同一帧的判断。</p>
</header>
<main>
<nav aria-label="阅读路径">
<button data-page="decision" aria-pressed="true">01　授权与暂停</button>
<button data-page="method" aria-pressed="false">02　替换检测器</button>
<button data-page="design" aria-pressed="false">03　系统架构</button>
<button data-page="results" aria-pressed="false">04　整件与停稳</button>
<button data-page="handoff" aria-pressed="false">05　验收与交接</button>
</nav>
<section id="decision">
<div class="content">
<article class="feature">
<h2>两次观测相隔 3.078 秒</h2>
<p>历史 B 的第 87、92 号事件之间，仿真仅推进 <b>0.250 秒</b>。最初的图像已超过 1 秒时效。将这段时间差放入软件替身，切换后续证据。</p>
<div class="modes" aria-label="选择观测情形">
<button data-mode="0" aria-pressed="true">异常持续</button><button data-mode="1" aria-pressed="false">异常消失</button>
<button data-mode="2" aria-pressed="false">重送旧图</button><button data-mode="3" aria-pressed="false">用户暂停</button>
</div>
<div id="result" aria-live="polite"></div>
<p class="sub">只读重放已生成的控制记录。切换情形不会操作设备。</p>
</article>
<aside>
<h3>从第一次告警开始计时</h3>
<table class="nums"><thead><tr><th>实际秒</th><th>事件</th><th>代次</th></tr></thead><tbody id="times"></tbody></table>
<details><summary>核对任务与授权编号</summary><div id="identity"></div></details>
</aside>
</div>
<article style="margin-top:18px">
<h3>一次真实的写入故障改变了授权顺序</h3>
<p>已经落盘的恢复授权即将发送时，把 SQLite 设为只读。初版先向替身发送动作，才发现记录失败。修复后，核心先提交发送准备记录，再复核权限和图像时效。</p>
<table><thead><tr><th>版本</th><th>已计尝试</th><th>错误派发</th><th>停止证明</th></tr></thead><tbody id="bug"></tbody></table>
<p class="sub">在 102 次本地文件事务中，新增检查的中位数约 2.20 毫秒，P95 约 3.21 毫秒。停止请求成功发出，仍无停稳证明。</p>
<details><summary>展开 10 类授权反例</summary><div class="wide"><table><thead><tr><th>场景</th><th>预期</th><th>只看接受记录</th><th>完整核心</th><th>判断依据</th></tr></thead><tbody id="p1"></tbody></table></div><p class="sub">只看接受记录的一列来自无发送能力的计数器。三次多计不能解释成现场事故率。</p></details>
</article>
</section>
<section id="method" hidden>
<div class="topline"><h2>两条 RGB 轨迹，只有一次分歧</h2><p>两条旧轨迹共 958 条输入。810 条处于方法未支持的阶段，148 条可评分，去掉 20 条预热后有 128 条完整判定。两种方法都在 B 的 7.033334 仿真秒首次告警。</p></div>
<div class="content">
<article class="feature">
<h3>第 989 帧　·　左袖持有阶段</h3>
<div id="bars"></div>
<p class="sub">条长按各自分数除以各自阈值计算，竖线表示 1 倍阈值。两种原始分数单位不同，都不能解释为重抓成功概率。</p>
</article>
<aside><h3>怎样解释冲突？</h3><p>RGB 图像来自 11.483334 仿真秒。关联的第 690 物理步在 11.500001 秒由仿真内部材料点给出 <b>HELD</b>。两者有不同的观测编号。</p>
<p class="note">用同一组原始帧 977、980、983、986、989 做五帧复算。距离法触发保守求助，原方法仍在累积正常证据。<b>两个分支都没有在这五帧内派发动作。</b></p>
<p class="sub">这个案例证明换方法会改变系统决定。哪种判断更准，仍需独立盲判。</p></aside>
</div>
<article style="margin-top:18px"><h3>比较时固定了什么</h3><p>同一冻结编码器、同一阶段和五帧历史、同一授权规则。距离法用一条正常轨迹拟合左右袖各自的均值，再用另四条校准阈值。A/B 没有参与调参。</p>
<div class="wide"><table><thead><tr><th>试次</th><th>方法</th><th>可评分</th><th>主告警</th><th>前检告警</th><th>评分 P95 毫秒</th></tr></thead><tbody id="p2"></tbody></table></div>
<p class="sub">时延仅统计已有特征上的计算。七条轨迹都来自同一件上衣，不能推出未见衣物上的准确率。</p></article>
</section>
<section id="design" hidden>
<h2>哪些决定必须留在控制器里？</h2>
<p>实线是已运行的软件路径。虚线标注尚未接通的实时仿真路径。图源可重新生成，课堂讲解时优先指明谁决定、谁执行、谁提供证据。</p>
<div class="tabs" aria-label="切换架构图"><button data-img="logical" aria-pressed="true">逻辑结构</button><button data-img="sequence" aria-pressed="false">授权时序</button><button data-img="deployment" aria-pressed="false">部署位置</button><button data-img="technology" aria-pressed="false">技术架构</button></div>
<figure><img id="diagram" alt="当前架构图"></figure>
</section>
<section id="results" hidden>
<div class="topline"><h2>少求助三次，衣服就叠好了吗？</h2>
<p>同一件上衣、三个种子。每个条件下，两种策略从同一初始网格出发。先看左袖提前开手的试次，再切换接触模型。</p></div>
<div class="content">
<article class="feature">
<h3>整件先导　每组 3 次</h3>
<div class="tabs" aria-label="选择独立批次"><button data-batch="direct" aria-pressed="true">直接接触</button><button data-batch="pad" aria-pressed="false">简化接触垫</button></div>
<div class="wide"><table><thead><tr><th>条件</th><th>恢复</th><th>求助</th><th>走完</th><th>预检通过</th><th>实际秒¹</th></tr></thead><tbody id="pilot"></tbody></table></div>
<p class="sub">¹ 每组实际用时中位数，含重置和采集。地标预检使用仿真材料点。</p>
<div id="pair-summary" aria-live="polite"></div>
<p class="note" id="pilot-finding"></p>
<p class="sub">时差先按同种子相减再取中位数。两批还改了材料与轨迹，不能作单因素比较。重抓后持有仍未确认，未测人工等待，整件质量待个人判读。</p>
<h3 style="margin-top:20px">真实使用反馈</h3>
<p>U01 首次试用，错过短暂回执，借助截图后能解释应等待。U02 曾用过本版，在窄屏下发现漏勾准备项的提示不明确。页面现已区分启动确认、接管和归还事件。</p>
<p class="sub">两份反馈都发生在本次改版之前。需新增首次用户，并让原参与者复测。100 次自动交互只衡量响应时间。</p>
</article>
<aside><h3>回执到了，为什么还要等？</h3>
<p>在另一项固定手势实验中，控制器和 Isaac 分属两个进程。每条横线表示一次停止，起点为接受停止，右端为 1 秒。</p>
<div class="legend"><span>○ 回执</span><span>● 确认停稳</span></div>
<div id="stop-bars"></div>
<p id="stop-caption" class="note"></p><p class="sub">8 次测量均已清队列并检查 68 路速度。独立停车没有经过网页，也不能用来补全整件试次的停稳证明。</p>
</aside></div>
</section>
<section id="handoff" hidden>
<div class="topline"><h2>网页已接通软件执行端，在线仿真仍待验证</h2>
<p>独立副本组合了胡知鱼的网关、马祥珲的核心和张茗博的执行适配器。下表记录 Edge 的一轮软件操作，按任务核对数据库结果。</p></div>
<div class="content">
<article class="feature">
<h3>本机通过了什么</h3>
<div id="tests"></div>
<p class="sub">主线完整回归含 120 项核心测试。Python 3.9、3.12、3.13 的同一套核心测试只计一次。</p>
<h3 style="margin-top:20px">浏览器与软件执行端</h3>
<table><thead><tr><th>操作</th><th>任务结果</th><th>停稳</th><th>完成动作</th></tr></thead><tbody id="joint"></tbody></table>
<p class="sub" id="interruption"></p>
<h3 style="margin-top:20px">策略计时</h3>
<table><thead><tr><th>调度</th><th>决策</th><th>不可用</th><th>P95 毫秒</th></tr></thead><tbody id="latency"></tbody></table>
<p class="sub">每轮 6 次不可用均含连续 3 次超时。原线程最晚超过 2 秒约 11.93 毫秒才发现。评分改用独立进程，1.90 秒起中止已过期计算，给退出确认留出 100 毫秒。</p>
<p class="note" id="exits"></p>
<p class="sub">最后一行单列实际距离法。14 张历史图像的特征重复用于计时，292 次中滑窗预热 164 次，剩余 128 次含失败。未计入相机和在线编码。不能用这组数据判断算法更快或设备已停稳。</p>
</article>
<aside><h3>左袖提前开手后，重抓值得等吗？</h3>
<p id="compare"></p>
<p class="note">两组停在不同步骤，计时包含重置。三次复检中，几何参考均判持有，可观测通道均给出未知。整件质量和用户等待时间仍缺独立证据。</p>
<h3 style="margin-top:20px">各阶段证据数量</h3>
<div id="remaining"></div>
<ol><li>胡复核调整权限与首次使用者能否读懂停稳和接管状态。</li>
<li>张补完整任务内的在线仿真记录与失联保护。</li>
<li>马已复算两批原件，待个人判读后合并质量列。</li></ol>
<p class="sub">分母为零的格子保留空值。先导和正式盲测使用不同的计划与结果文件。</p>
<h3 class="note" style="font-size:22px;margin-bottom:0">从仓库根目录检查</h3>
<pre>python -m a3.run
python -m unittest discover -s tests/a3_core -v
python docs/assignment-3/evidence/ma/verify.py</pre>
<p>需要私有 RGB 原件的实验、接线字段、18 项验收和英文报告见仓库 <code>docs/assignment-3/evidence/ma/</code>。</p><p class="sub">从干净的仓库导出副本运行。禁用第三方包后，六个场景和 120 项核心测试全部通过，B 的 98 条事件可重新读取。</p></aside></div>
</section>
</main>
<footer>组内核验材料　 ·　复测版本 <span id="version"></span>　 ·　离线可读　 ·　<a href="https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/tree/main/docs/assignment-3/evidence/ma" target="_blank" rel="noopener">打开 GitHub 交接目录</a></footer>
<script id="facts" type="application/json"><!--EMBED--></script>
<script>
const $=id=>document.getElementById(id), data=JSON.parse($('facts').textContent), e=data.e;
function tag(name,value,cls) {
 const el=document.createElement(name);
 if(value!==undefined)el.textContent=value;
 if(cls)el.className=cls;
 return el;
}
function row(id,values){const tr=tag('tr');values.forEach(t=>tr.append(tag('td',t)));$(id).append(tr)}
function metric(id,label,value){const box=tag('div',undefined,'metric');box.append(tag('span',label),tag('b',value));$(id).append(box)}
function options(type,draw){
 const all=Array.from(document.querySelectorAll('[data-'+type+']'));
 const show=b=>{all.forEach(it=>it.setAttribute('aria-pressed',String(b===it)));draw(b.dataset[type],b.textContent)};
 all.forEach(b=>b.addEventListener('click',()=>show(b)));show(all[0])
}
options('page',key=>{document.querySelectorAll('main>section').forEach(el=>el.hidden=el.id!==key)});
options('img',(key,name)=>{$('diagram').alt=name;$('diagram').src=data.figures[key]});
const branches=[
 ['送出一次恢复','新帧仍异常。先前的停稳证明已过期，再次停稳并复测后，只允许一条有时限的恢复命令。'],
 ['待协助','新帧未复现异常，原告警不足以支持继续重抓。保留原因，等待人工核实。'],
 ['待协助','两次取帧超时后又收到过期画面。连续三次不可用，停止自主决策。'],
 ['已暂停','暂停请求先于同轮的迟到观测生效。当前任务仍保留，恢复执行需要明确继续。']
];
options('mode',key=>{
 const i=Number(key),r=e['p1-stale'].challenges[i],v=r.events;
 $('result').replaceChildren();$('times').replaceChildren();
 metric('result',branches[i][0],r.dispatched+' 次派发');
 $('result').append(tag('p',branches[i][1]),tag('p',r.reason,'sub'));
 const t0=v.find(x=>x.event==='OBSERVATION').wall_monotonic_s;
 const named={FINDING:'异常分数判定',REST_CONFIRMED:'停稳证明有效',PREFLIGHT_RENEWAL:'旧停稳证明过期',
 UNUSABLE:'本轮证据不可用',ORDER_ACCEPTED:'提交授权并扣次',ORDER_SENT:'发送一次恢复'};
 for(const x of v){
  let label=named[x.event];
  if(x.event==='FINDING') label=x.status==='ANOMALY'?'确认图像告警':'复测未再告警';
  if(x.event==='HALT_REQUESTED'&&x.reason!=='RECOVERY_PREFLIGHT')label=['请求新停稳证明','撤权并求助','撤权并求助','暂停并撤权'][i];
  if(x.event==='UNUSABLE')label=x.reason==='ACQUISITION_TIMEOUT'?'取帧超时':'图像超过时限';
  if(label)row('times',[(x.wall_monotonic_s-t0).toFixed(3),label,'G'+x.control_generation])
 }
 const o=v.find(x=>x.event==='ORDER_SENT');
 $('identity').replaceChildren(tag('pre','任务  '+r.task_id+'\n原决定  '+v.find(x=>x.event==='FINDING').decision_id+'\n恢复命令  '+(o?o.order.command_id:'无')+'\n计次  '+r.attempts));
});
for(const name of ['before','after']){
 const r=e['p1-'+name];row('bug',[r.revision.slice(0,7),r.attempts,r.dispatches,'未确认'])
}
const labels=['重复启动','同键异载荷','接受后暂停','终止后迟到','旧代停稳','仍有运动','队列未清','仅收到回执','断线重连','授权后写保护'];
e.p1.cases.forEach((c,i)=>row('p1',[labels[i],c.expected,c.acceptance_only,c.guarded,c.check]));
const names=['冻结 RND-OE','同阶段距离法'];
e['p2-conflict'].results.forEach((r,i)=>{
 const box=tag('div',undefined,'pair'),title=tag('div',undefined,'row'),bar=tag('div',undefined,'track');
 title.append(tag('b',names[i]),tag('b',i?'告警 · 待协助':'正常 · 继续观察',i?'accent':''));
 const strip=tag('i');strip.style.width=(100*r.score/r.threshold/1.2)+'%';if(i)strip.className='alarm';bar.append(strip);
 box.append(title,bar,tag('div','分数 '+r.score.toFixed(6)+'　阈值 '+r.threshold.toFixed(6)+'　'+(r.score/r.threshold>1?'高于':'低于')+'阈值 '+Math.abs(100*(r.score/r.threshold-1)).toFixed(2)+'%','mono'));
 $('bars').append(box);
});
Object.values(e['p2-replay'].results).forEach((s,i)=>Object.values(s.by_method).forEach((d,j)=>
 row('p2',[i?'B':'A',names[j],d.supported,d.counts.ANOMALY||0,d.counts.refresh_ANOMALY||0,d.scoring_only.p95_ms])));
const ver=e.verification;
$('version').textContent=e['regression-rc'].revision.slice(0,7);
metric('tests','全仓库自动测试',e['regression-rc'].full_suite_windows_python39+' 项通过');
metric('tests','60 组操作序列',ver.exploration.ticks.toLocaleString('en-US')+' 步');
const joint=e['joint-rc'], sleeve=e['p4-diagnostic'];
const captions=['A 暂停后终止','B 自动重抓','C 仅有回执','D 再次接管'];
joint.cases.forEach((c,i)=>row('joint',[captions[i],{COMPLETED:'完成',FAILED:'失败',TERMINATED:'终止'}[c.state],c.stop==='CONFIRMED'?'已确认':'未证实',c.finished]));
$('interruption').textContent=joint.transport.length+' 种排队中断情形，新增派发 '+joint.transport.reduce((a,t)=>a+t.new_dispatches,0)+' 次。启动与继续共 '+joint.timing.reduce((a,t)=>a+t.completed,0)+' 个时点通过。C 保持锁定，D 计入人工介入。';
const left=sleeve.cells.left_release;
$('compare').textContent='12 次局部试验中有 6 次提前开手。关闭恢复的 3 次立即求助，中位耗时 '+left.none.medians_s.wall_duration_s.toFixed(2)+' 秒。固定重抓的 3 次进入复检，中位耗时 '+left.fixed.medians_s.wall_duration_s.toFixed(2)+' 秒，相差 '+sleeve.release_wall_median_gap_s.toFixed(2)+' 秒。';
const namesTime=['固定轮询','事件唤醒','进程冷启动','预载 1','预载 2','预载 3','预载距离法'];
const timed=['t18-polling-paired','t18','t18-cold','t18-overlap-1','t18-overlap-2','t18-overlap-3','t18-rms'];
timed.forEach((k,i)=>{const t=e[k];row('latency',[namesTime[i],t.non_warmup||t.decisions,t.unusable,(t.non_warmup_timing||t.decision_timing).p95_ms.toFixed(2)])});
const exits=timed.slice(2).flatMap(k=>e[k].worker_exit_ms);
$('exits').textContent='五组进程试验中，'+exits.filter(x=>x!==null&&x<=2000).length+' / '+exits.length+' 次超时在两秒内确认退出。最晚 '+(Math.max(...exits)/1000).toFixed(3)+' 秒。故障任务零动作。';
const pilots=e['p4-pilots'].models;
options('batch',key=>{
 const study=pilots[key], impact=study.paired_fixed_minus_none.left_release;
 $('pilot').replaceChildren();$('pair-summary').replaceChildren();
 study.cells.forEach(c=>row('pilot',[c.condition==='normal'?'正常':'提前开手',c.method==='fixed'?'固定':'关闭',c.help,c.completed,(c.screen.PASS||0)+' / 3',c.medians_s.wall_s.toFixed(2)]));
 metric('pair-summary','开手组求助，关闭 → 固定',study.cells[2].help+' → '+study.cells[3].help);
 metric('pair-summary','同种子配对耗时差','+'+impact.median_paired_wall_delta_s.toFixed(2)+' 秒');
 $('pilot-finding').textContent=key==='direct'?'三次重抓后都走完整个脚本，却没有一件通过地标预检。自动继续可能掩盖质量问题。':'三次重抓后均通过地标预检。九个通过样本中，最差袖端误差距上限仅约 0.00223 倍衣宽。';
});
const lab=e.workstation.stop_lab;
lab.elapsed_ms.forEach((ms,i)=>{
 const entry=tag('div',undefined,'strow'), track=tag('div',undefined,'stoptrack');
 const ack=tag('i'), stop=tag('i',undefined,'measured');
 ack.style.left=(lab.ack_ms[i]/10)+'%'; stop.style.left=(ms/10)+'%';
 track.append(ack,stop);entry.append(tag('span',String(i+1)),track,tag('span',ms.toFixed(1)+' ms'));
 entry.setAttribute('aria-label','试次 '+(i+1)+' 回执 '+lab.ack_ms[i]+' 毫秒，停稳 '+ms+' 毫秒');
 $('stop-bars').append(entry);
});
$('stop-caption').textContent='回执最迟 '+Math.max(...lab.ack_ms).toFixed(1)+' 毫秒到达，确认停稳的中位用时为 '+lab.median_ms.toFixed(1)+' 毫秒。在此之前接管保持锁定。';
metric('remaining','直接接触先导',pilots.direct.trials.length+' / 12');
metric('remaining','接触垫先导',pilots.pad.trials.length+' / 12');
metric('remaining','独立人工质量判读',(pilots.pad.reviews_received+pilots.direct.reviews_received)+' / 24');
metric('remaining','T17 正式盲测',e['t17-formal-gap'].submitted_runs+' / '+e['t17-formal-gap'].planned);
</script>
</body>
</html>'''


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with args.out.open("x", encoding="utf-8", newline="\n") as f:
        f.write(build())
