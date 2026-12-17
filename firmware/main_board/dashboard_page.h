#pragma once

#include "config.h"

const char DASHBOARD_HTML[] PROGMEM = R"ROVERHTML(
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Rover | Control Centre</title>
<style>
:root{
 --bg:#050b14;--panel:#0b1626;--panel2:#0e1d31;--ink:#e8f7ff;--muted:#8ca9bd;
 --line:#173650;--cyan:#00e5ff;--blue:#398cff;--green:#00e0a4;--red:#ff476f;
 --glow:0 0 24px rgba(0,229,255,.12);--radius:14px
}
*{box-sizing:border-box}
html{background:var(--bg);scroll-behavior:smooth}
body{margin:0;background:radial-gradient(ellipse at 15% 0%,#102b45 0%,transparent 42%),radial-gradient(ellipse at 90% 20%,#10203b 0%,transparent 35%),var(--bg);color:var(--ink);font-family:"Orbitron","Eurostile","Trebuchet MS",Arial,sans-serif;min-height:100vh}
button{font:inherit;cursor:pointer;border:0}
.wrap{max-width:1440px;margin:auto;padding:24px}
.top{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid var(--line);padding:8px 0 20px}
.brand{font-size:19px;font-weight:900;letter-spacing:4px;color:#fff;text-shadow:0 0 18px rgba(0,229,255,.35)}
.brand small{font-size:10px;font-weight:600;color:var(--cyan);letter-spacing:3px;margin-left:10px}
.topright{font-size:11px;color:var(--muted);letter-spacing:2px}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--green);margin-right:8px;box-shadow:0 0 12px var(--green)}
.eyebrow{font-size:10px;color:var(--cyan);font-weight:800;letter-spacing:3px;text-transform:uppercase}
h1{font-size:clamp(32px,5vw,58px);letter-spacing:1px;line-height:1.12;margin:15px 0;color:#f2fbff;text-shadow:0 0 25px rgba(0,229,255,.13)}
h2{font-size:21px;letter-spacing:1px;margin:8px 0;color:#f0faff}
p{color:var(--muted);line-height:1.7;font-family:"Trebuchet MS",Arial,sans-serif}
.welcome{padding:54px 0 34px}
.welcome p{max-width:720px;font-size:14px}
.cards{display:grid;grid-template-columns:1fr 1fr;gap:20px}
.mode{position:relative;overflow:hidden;background:linear-gradient(145deg,rgba(14,29,49,.98),rgba(7,17,30,.98));border:1px solid var(--line);border-radius:var(--radius);padding:30px;min-height:255px;display:flex;flex-direction:column;justify-content:space-between;box-shadow:var(--glow)}
.mode:before{content:"";position:absolute;inset:0 auto 0 0;width:3px;background:var(--cyan);box-shadow:0 0 18px var(--cyan)}
.mode:nth-child(2):before{background:var(--green);box-shadow:0 0 18px var(--green)}
.mode .num{font-size:10px;color:var(--cyan);letter-spacing:2.5px;font-weight:800}
.mode p{max-width:460px;font-size:13px}
.btn{background:linear-gradient(100deg,#087da5,#1458a8);color:#fff;padding:15px 19px;font-weight:800;letter-spacing:1.2px;border:1px solid rgba(0,229,255,.45);border-radius:8px;box-shadow:0 0 18px rgba(0,170,255,.16);transition:.18s}
.btn:hover{filter:brightness(1.22);transform:translateY(-1px);box-shadow:0 0 24px rgba(0,229,255,.28)}
.btn.green{background:linear-gradient(100deg,#087c70,#087caa);border-color:rgba(0,224,164,.5)}
.btn.red{background:linear-gradient(100deg,#9e244c,#681e50);border-color:rgba(255,71,111,.55)}
.btn.light{background:#142b40;color:var(--ink)}
.btn:disabled{opacity:.45}
.footer{border-top:1px solid var(--line);margin-top:30px;padding-top:17px;color:#66849a;font-size:9px;letter-spacing:2.5px}
.page{display:none}.page.active{display:block}
.head{display:flex;justify-content:space-between;align-items:center;margin:22px 0}
.back{background:none;color:var(--cyan);font-weight:800;letter-spacing:1px;padding:8px 0}
.pill{background:rgba(0,229,255,.08);color:var(--cyan);border:1px solid rgba(0,229,255,.25);border-radius:30px;padding:9px 13px;font-size:9px;font-weight:800;letter-spacing:1.5px}
.layout{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(300px,.8fr);gap:18px}
.panel{background:linear-gradient(145deg,rgba(12,26,44,.98),rgba(7,16,29,.98));border:1px solid var(--line);border-radius:var(--radius);margin-bottom:17px;overflow:hidden;box-shadow:var(--glow)}
.panelhead{padding:16px 19px;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;gap:12px;font-size:10px;font-weight:800;letter-spacing:1.6px;color:#cceeff}
.panelhead span{color:var(--cyan)}
.panelbody{padding:18px}
.video{background:#02070d;aspect-ratio:4/3;display:flex;align-items:center;justify-content:center;position:relative;overflow:hidden;border:1px solid #17344a}
.video img{width:100%;height:100%;object-fit:contain}
.video .tag{position:absolute;top:12px;left:12px;background:rgba(0,12,24,.88);border:1px solid #1d5c78;color:var(--cyan);padding:8px 10px;font-size:9px;letter-spacing:1.5px}
.placeholder{color:#86a5b9;text-align:center;padding:25px;font-size:12px}
.placeholder b{display:block;color:#e8f7ff;margin-bottom:8px;letter-spacing:1px}
.drivegrid{display:grid;grid-template-columns:repeat(3,1fr);gap:9px;max-width:330px;margin:8px auto 22px}
.key{height:68px;background:#10263b;border:1px solid #24506c;border-radius:9px;color:#c9efff;font-size:25px;font-weight:bold;touch-action:none;user-select:none}
.key:active,.key.down{background:#087b91;color:white;box-shadow:0 0 20px rgba(0,229,255,.25)}
.key.stop{font-size:11px;color:#ff7895;background:#32182a;border-color:#79334e}
.blank{visibility:hidden}
.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:9px}
.stat{background:#0b1d30;border:1px solid #183b55;border-radius:8px;padding:13px}
.stat span{display:block;color:#83a4ba;font-size:9px;letter-spacing:1.2px;text-transform:uppercase}
.stat b{font-size:22px;display:block;margin-top:7px;color:#eafaff}
.range{width:100%;accent-color:var(--cyan)}
.hint{font-size:11px}
.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:17px}
.metric{background:#0b1b2d;border:1px solid var(--line);border-radius:9px;padding:14px}
.metric span{font-size:9px;color:#86a6bb;letter-spacing:1.2px}
.metric b{display:block;font-size:21px;margin-top:7px;color:var(--cyan)}
.decision{font-size:28px;font-weight:900;color:var(--green);letter-spacing:1px}
.barrow{display:grid;grid-template-columns:60px 1fr 45px;gap:8px;align-items:center;margin:14px 0;font-size:10px;color:#91adbf}
.bar{height:8px;background:#10263a;border-radius:10px;overflow:hidden}
.bar i{display:block;height:100%;background:linear-gradient(90deg,#087eaa,var(--cyan));width:0;box-shadow:0 0 12px var(--cyan)}
.log{background:#030a12;color:#b9d5e4;padding:13px;height:165px;overflow:auto;font:11px/1.8 Consolas,monospace;border:1px solid #17344a;border-radius:7px}
.log div{border-bottom:1px solid #163044;padding:3px}
.log b{color:var(--green)}
.flow{font-size:10px;font-weight:bold;letter-spacing:1px;color:#84a7bd;line-height:2}
.on{color:var(--green)}
@media(max-width:850px){.layout{grid-template-columns:1fr}.metrics{grid-template-columns:repeat(2,1fr)}}
@media(max-width:600px){.wrap{padding:14px}.cards{grid-template-columns:1fr}.head{align-items:flex-start;gap:12px;flex-direction:column}.video{min-height:210px}.brand{font-size:16px}}
</style>
</head>
<body>
<div id="notice" style="position:fixed;z-index:9999;top:18px;right:18px;max-width:360px;padding:13px 17px;background:#123448;border:1px solid #00e5ff;border-radius:9px;color:#e8f7ff;font:700 12px Arial;letter-spacing:.4px;display:none;box-shadow:0 8px 28px #0009"></div>
<div class="wrap">
<header class="top"><div class="brand">ROVER <small>CONTROL SYSTEM</small></div><div class="topright"><span class="dot"></span>SYSTEM TIME &nbsp; <span id="clock">--:--:--</span></div></header>

<section id="home" class="page active">
 <div class="welcome"><div class="eyebrow">COMMAND CENTRE 01</div><h1>Welcome Lakkasani Venkata<br>Rajasekhara Reddy.</h1><p>Your rover control station. Drive by hand, or watch what the rover's own math model would do. The laptop drives the rover.</p></div>
 <div class="cards">
  <article class="mode"><div><div class="num">MODE 01  |  DIRECT CONTROL</div><h2>Manual operation</h2><p>Drive using responsive hold-to-move controls while watching the ESP32-CAM pictures. Works when the laptop program is closed.</p></div><button class="btn" onclick="manualPage()">OPEN MANUAL CONSOLE &nbsp; ↗</button></article>
  <article class="mode"><div><div class="num">MODE 02  |  MATH MODEL IN SHADOW</div><h2>Autonomous operation</h2><p>The main ESP32 analyses camera frames and scores three corridors. Its decisions are shown and sent to the laptop. The laptop drives.</p></div><button class="btn green" onclick="autoPage()">OPEN AUTONOMOUS CONSOLE &nbsp; ↗</button></article>
 </div><div class="footer">ROVER DIGITAL TWIN · MAIN ESP32 HOSTED INTERFACE</div>
</section>

<section id="manual" class="page">
 <div class="head"><div><button class="back" onclick="homePage()">← COMMAND CENTRE</button><div class="eyebrow">MODE 01  |  DIRECT CONTROL</div><h2>Manual driving console</h2></div><div class="pill" id="mStatus">CHECKING LINK</div></div>
 <div class="layout">
  <div class="panel"><div class="panelhead">LIVE CAMERA  •  ESP32-CAM <span id="camStatus">WAITING</span></div><div class="video"><span class="tag">CAM 01 · LIVE</span><img id="manualCam" style="display:none"><div class="placeholder" id="manualPlaceholder"><b>Camera picture unavailable</b>Check the ESP32-CAM connection and power.</div></div><div class="panelbody"><div class="stats"><div class="stat"><span>Left motor</span><b id="mLeft">0</b></div><div class="stat"><span>Right motor</span><b id="mRight">0</b></div><div class="stat"><span>Speed</span><b id="mSpeed">125</b></div></div></div></div>
  <div>
   <div class="panel"><div class="panelhead">DIRECTION CONTROL <span>HOLD TO DRIVE</span></div><div class="panelbody"><div class="drivegrid">
    <button class="key blank">·</button><button class="key" data-dir="F">↑</button><button class="key blank">·</button>
    <button class="key" data-dir="L">←</button><button class="key stop" data-dir="S">STOP</button><button class="key" data-dir="R">→</button>
    <button class="key blank">·</button><button class="key" data-dir="B">↓</button><button class="key blank">·</button>
   </div><div class="eyebrow">Motor power <b id="speedLabel">125 OF 255</b></div><input class="range" id="speed" type="range" min="65" max="190" value="125"><p class="hint">Hold a direction. Releasing stops the motors. Firmware also has a command timeout.</p></div></div>
   <div class="panel"><div class="panelhead">ROVER CONNECTION <span>ESP32</span></div><div class="panelbody"><div class="flow" id="mFlow">BROWSER → MAIN ESP32 → TB6612FNG → MOTORS</div><p class="hint" id="mMessage">Checking rover API…</p></div></div>
  </div>
 </div>
</section>

<section id="auto" class="page">
 <div class="head"><div><button class="back" onclick="leaveAuto()">← COMMAND CENTRE</button><div class="eyebrow">MODE 02  |  THE LAPTOP DRIVES</div><h2>Autonomous operations</h2></div><div class="pill" id="aStatus">CONNECTING</div></div>
 <div class="metrics"><div class="metric"><span>VISION ENGINE</span><b id="engine">OFF</b></div><div class="metric"><span>FRAMES</span><b id="frames">0</b></div><div class="metric"><span>PROCESSING FPS</span><b id="fps">0</b></div><div class="metric"><span>STEERING</span><b id="steer">0</b></div></div>
 <div class="layout">
  <div class="panel"><div class="panelhead">CAMERA FRAME ANALYSIS <span id="previewStatus">NO FRAMES</span></div><div class="video" id="autoVideo"><span class="tag">LIVE CAMERA · BOTTOM 25% ROI</span><img id="processed" style="display:none"><div class="placeholder" id="autoPlaceholder"><b>Connecting to camera preview…</b>The live frame will appear automatically.</div><div id="roiOverlay" style="display:none;position:absolute;left:0;right:0;bottom:0;height:25%;border-top:2px solid #00e5ff;pointer-events:none"><div style="position:absolute;left:33.333%;top:0;bottom:0;border-left:2px solid #00e5ff"></div><div style="position:absolute;left:66.666%;top:0;bottom:0;border-left:2px solid #00e5ff"></div><span style="position:absolute;left:5%;top:6px;background:#031321d9;padding:4px 7px;color:#00e5ff;font-size:10px">LEFT</span><span style="position:absolute;left:42%;top:6px;background:#031321d9;padding:4px 7px;color:#00e5ff;font-size:10px">CENTRE</span><span style="position:absolute;right:5%;top:6px;background:#031321d9;padding:4px 7px;color:#00e5ff;font-size:10px">RIGHT</span></div></div><div class="panelbody"><div class="flow" id="flow">CAMERA → MAIN ESP32 VISION → CORRIDOR DECISION → LAPTOP</div></div></div>
  <div>
   <div class="panel"><div class="panelhead">LIVE VISION DECISION <span>IMAGE ANALYSIS</span></div><div class="panelbody"><div class="eyebrow">Selected direction</div><div class="decision" id="decision">WAITING</div><p class="hint">Decision confidence: <b id="confidence">0%</b></p><p class="hint">Corridor free-space confidence (0–100%)</p>
    <div class="barrow">LEFT <div class="bar"><i id="lb"></i></div><b id="ls">0.000</b></div><div class="barrow">CENTRE <div class="bar"><i id="cb"></i></div><b id="cs">0.000</b></div><div class="barrow">RIGHT <div class="bar"><i id="rb"></i></div><b id="rs">0.000</b></div>
   </div></div>
   <div class="panel"><div class="panelhead">PROPOSED MOTOR POWER <span>NOT CARRIED OUT</span></div><div class="panelbody"><div class="stats"><div class="stat"><span>Left</span><b id="aLeft">0</b></div><div class="stat"><span>Right</span><b id="aRight">0</b></div><div class="stat"><span>Steering</span><b id="aSteer">0</b></div></div></div></div>
   <div class="panel"><div class="panelhead">STOP THE ROVER <span>MAIN ESP32</span></div><div class="panelbody"><button class="btn red" style="width:100%" onclick="stopAuto()">EMERGENCY STOP</button><p class="hint" id="aMessage">Connecting to the math model…</p></div></div>
   <div class="panel"><div class="panelhead">SYSTEM EVENT LOG <span>LIVE</span></div><div class="log" id="log"><div><b>BOOT</b> Dashboard initialised.</div></div></div>
  </div>
 </div>
</section>
</div>

<script>
const CAMERA_LATEST=")ROVERHTML" CAMERA_LATEST_URL R"ROVERHTML(";
const CAMERA_EVERY_MS=330,REPEAT_MS=100;
const el=(id)=>document.getElementById(id);
let speed=125,repeat=null,poll=null,lastDecision="";
const show=(id)=>{document.querySelectorAll(".page").forEach(x=>x.classList.remove("active"));el(id).classList.add("active")};

let cameraTimer=null;
const stopCamera=()=>{clearTimeout(cameraTimer)};
const startCamera=(page,image,placeholder,onPicture,onError)=>{
 stopCamera();
 const im=el(image),ph=el(placeholder);
 const ask=()=>{if(el(page).classList.contains("active"))im.src=CAMERA_LATEST+"?t="+Date.now()};
 im.onload=()=>{im.style.display="block";ph.style.display="none";onPicture();cameraTimer=setTimeout(ask,CAMERA_EVERY_MS)};
 im.onerror=()=>{im.style.display="none";ph.style.display="block";onError();cameraTimer=setTimeout(ask,1000)};
 ask()
};

const leavePage=()=>{
 if(repeat)releaseDrive();
 stopCamera();clearInterval(poll);show("home")
};
window.homePage=leavePage;
window.leaveAuto=leavePage;

window.manualPage=()=>{
 show("manual");
 startCamera("manual","manualCam","manualPlaceholder",
  ()=>{el("camStatus").textContent="LIVE"},
  ()=>{el("camStatus").textContent="NO SIGNAL"});
 checkRover()
};

const checkRover=async()=>{
 try{
  let r=await fetch("/api/status");if(!r.ok)throw Error();
  let d=await r.json();
  el("mStatus").textContent="ROVER ONLINE";
  el("mLeft").textContent=d.left;
  el("mRight").textContent=d.right;
  el("mSpeed").textContent=d.speed;
  el("mMessage").textContent="Main ESP32 API connected."
 }catch(e){
  el("mStatus").textContent="LINK ERROR";
  el("mMessage").textContent="Could not read rover status."
 }
};

const notify=(msg)=>{
 const n=el("notice");n.textContent=msg;n.style.display="block";
 clearTimeout(notify.timer);notify.timer=setTimeout(()=>n.style.display="none",3500)
};

// One request at a time. New input replaces a waiting command. STOP goes out at once, and again after a request that was on its way.
let desiredDirection="release",commandBusy=false,stopAgain=false,commandSequence=0;
const requestMove=async(direction)=>{
 const r=await fetch("/move?d="+direction+"&v="+speed+"&n="+(++commandSequence),{cache:"no-store",keepalive:true});
 if(!r.ok)throw Error("HTTP "+r.status);
 return (await r.json()).ok
};
const sendLatestCommand=async()=>{
 if(commandBusy)return;
 commandBusy=true;
 const direction=desiredDirection;
 let refused=false;
 try{
  refused=!await requestMove(direction);
  if(refused){
   endHold();if(!stopAgain)desiredDirection="release";
   notify("REFUSED: STOP was just pressed, or the laptop has the motors. Press the button again. If that does not help, close the laptop program.")
  }
 }catch(e){
  notify("ROVER LINK DELAY / ERROR. Check direct ROVER_CONTROL Wi-Fi.")
 }finally{
  commandBusy=false;
  if(stopAgain||(!refused&&desiredDirection!==direction)){stopAgain=false;sendLatestCommand()}
 }
};
const endHold=()=>{clearInterval(repeat);repeat=null};
const releaseDrive=()=>{endHold();desiredDirection="release";sendLatestCommand()};
const pressStop=()=>{
 endHold();desiredDirection="S";stopAgain=commandBusy;
 requestMove("S").catch(()=>notify("STOP was not confirmed. Press it again."))
};

document.querySelectorAll("[data-dir]").forEach(b=>{
 let d=b.dataset.dir;
 const down=e=>{
  e.preventDefault();
  if(d==="S"){pressStop();return}
  endHold();
  desiredDirection=d;sendLatestCommand();b.classList.add("down");
  repeat=setInterval(()=>{if(desiredDirection===d)sendLatestCommand()},REPEAT_MS);
  if(b.setPointerCapture&&e.pointerId!==undefined){try{b.setPointerCapture(e.pointerId)}catch(_){}}
 };
 const up=()=>{
  b.classList.remove("down");
  if(d!=="S"&&desiredDirection===d)releaseDrive()
 };
 b.addEventListener("pointerdown",down);
 b.addEventListener("pointerup",up);
 b.addEventListener("pointerleave",up);
 b.addEventListener("pointercancel",up);
});

el("speed").addEventListener("input",e=>{
 speed=+e.target.value;
 el("speedLabel").textContent=speed+" OF 255";
});

const log=(tag,msg)=>{
 let x=document.createElement("div");
 x.innerHTML="<b>"+new Date().toLocaleTimeString()+" "+tag+"</b> "+msg;
 let l=el("log");l.prepend(x);
 while(l.children.length>35)l.lastChild.remove()
};

window.autoPage=()=>{
 show("auto");
 log("UI","Math model page opened.");
 startCamera("auto","processed","autoPlaceholder",
  ()=>{el("roiOverlay").style.display="block";el("previewStatus").textContent="LIVE FRAME"},
  ()=>{el("roiOverlay").style.display="none";el("previewStatus").textContent="NO SIGNAL"});
 clearInterval(poll);poll=setInterval(refresh,250);refresh()
};

window.stopAuto=async()=>{
 try{
  const r=await fetch("/auto/stop",{method:"POST"});if(!r.ok)throw Error();
  log("STOP","The rover was told to stop.")
 }catch(e){notify("STOP was not confirmed. Press it again.");log("ERROR","STOP was not confirmed. Press it again.")}
};

const bar=(id,label,v)=>{
 const percent=Math.round(Math.min(1,Math.max(0,v))*100)+"%";
 el(id).style.width=percent;el(label).textContent=percent
};

const refresh=async()=>{
 try{
  let r=await fetch("/auto/status",{cache:"no-store"});if(!r.ok)throw Error();
  let d=await r.json();
  el("aStatus").textContent=d.error?"CAMERA PROBLEM":"SHADOW · IMAGE "+d.image;
  el("engine").textContent=d.error?"WAITING":"RUNNING";
  el("frames").textContent=d.frames;
  el("fps").textContent=d.fps;
  el("steer").textContent=d.steering;
  el("decision").textContent=d.decision;
  el("confidence").textContent=Math.round(d.confidence*100)+"%";
  bar("lb","ls",d.left_score);bar("cb","cs",d.center_score);bar("rb","rs",d.right_score);
  el("aLeft").textContent=d.left_pwm;
  el("aRight").textContent=d.right_pwm;
  el("aSteer").textContent=d.steering;
  el("flow").className="flow "+(d.error?"":"on");
  el("aMessage").textContent=d.error||"The laptop drives. These decisions are only shown and sent to the laptop.";
  if(d.decision!==lastDecision)log("VISION",d.decision);
  lastDecision=d.decision
 }catch(e){
  el("aStatus").textContent="ROVER OFFLINE";
  el("engine").textContent="OFFLINE";
  el("aMessage").textContent="Cannot read the math model."
 }
};

const releaseKeys=()=>{if(repeat)releaseDrive()};
window.addEventListener("blur",releaseKeys);
window.addEventListener("beforeunload",releaseKeys);
setInterval(()=>el("clock").textContent=new Date().toLocaleTimeString(),1000);
</script>
</body>
</html>
)ROVERHTML";
