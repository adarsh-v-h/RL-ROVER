/*
  MAIN ESP32 ROVER + EMBEDDED DASHBOARD
  Board: ESP32 Dev Module
  Driver: TB6612FNG
  Arduino-ESP32 core: 3.x

  Wi-Fi AP:
    SSID: ROVER_CONTROL
    Password: rover12345
    Main ESP32: 192.168.4.1
    ESP32-CAM:  192.168.4.50

  ESP32 sends JPEG + proposed action to laptop; laptop returns final motor JSON.
  No ultrasonic sensors.
*/

#include <WiFi.h>
#include <WiFiClient.h>
#include <WebServer.h>
#include <JPEGDEC.h>
#include <ArduinoJson.h>
#include <math.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>
#include <freertos/queue.h>
#include <string.h>

#define PWMA 25
#define AIN1 26
#define AIN2 27
#define BIN1 14
#define BIN2 32
#define PWMB 33
#define STBY 23

const char* AP_SSID = "ROVER_CONTROL";
const char* AP_PASSWORD = "rover12345";
const char* CAMERA_STREAM_URL = "http://192.168.4.50/stream";

// Laptop must be connected to ROVER_CONTROL with this static IPv4 address.
const IPAddress LAPTOP_IP(192, 168, 4, 2);
const uint16_t LAPTOP_PORT = 5000;
const char* LAPTOP_VISION_PATH = "/vision";
const char* LAPTOP_EVENT_PATH = "/motor-event";
const uint32_t LAPTOP_HTTP_TIMEOUT_MS = 1800;

WebServer server(80);
// Forward declarations
void drive(int left, int right);
void stopMotors();
void setMotorCommand(int left, int right, const char* source, uint32_t seq);
bool sendFrameToLaptop(uint8_t* frame, size_t length, uint32_t seq, uint32_t generation);

int motorLeft = 0;
int motorRight = 0;
int maxSpeed = 170;

unsigned long lastCommandMs = 0;
const unsigned long DEADMAN_MS = 1500;

// ---------------- DASHBOARD ----------------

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
 <div class="welcome"><div class="eyebrow">COMMAND CENTRE 01</div><h1>Welcome Lakkasani Venkata<br>Rajasekhara Reddy.</h1><p>Your rover control station. Select manual driving or local camera-based autonomous navigation. Viewer devices receive frames through the main ESP32.</p></div>
 <div class="cards">
  <article class="mode"><div><div class="num">MODE 01  |  DIRECT CONTROL</div><h2>Manual operation</h2><p>Drive using responsive hold-to-move controls while watching the live ESP32-CAM feed.</p></div><button class="btn" onclick="manualPage()">OPEN MANUAL CONSOLE &nbsp; ↗</button></article>
  <article class="mode"><div><div class="num">MODE 02  |  AUTONOMOUS CONTROL</div><h2>Autonomous operation</h2><p>The main ESP32 analyses camera frames, scores three corridors and steers through the clearest path. Other devices can view proxied frames.</p></div><button class="btn green" onclick="autoPage()">OPEN AUTONOMOUS CONSOLE &nbsp; ↗</button></article>
 </div><div class="footer">ROVER DIGITAL TWIN · MAIN ESP32 HOSTED INTERFACE</div>
</section>

<section id="manual" class="page">
 <div class="head"><div><button class="back" onclick="homePage()">← COMMAND CENTRE</button><div class="eyebrow">MODE 01  |  DIRECT CONTROL</div><h2>Manual driving console</h2></div><div class="pill" id="mStatus">CHECKING LINK</div></div>
 <div class="layout">
  <div class="panel"><div class="panelhead">LIVE CAMERA  •  ESP32-CAM <span id="camStatus">WAITING</span></div><div class="video"><span class="tag">CAM 01 · LIVE</span><img id="manualCam" style="display:none"><div class="placeholder" id="manualPlaceholder"><b>Camera stream unavailable</b>Check the ESP32-CAM connection and power.</div></div><div class="panelbody"><div class="stats"><div class="stat"><span>Left motor</span><b id="mLeft">0</b></div><div class="stat"><span>Right motor</span><b id="mRight">0</b></div><div class="stat"><span>Speed</span><b id="mSpeed">125</b></div></div></div></div>
  <div>
   <div class="panel"><div class="panelhead">DIRECTION CONTROL <span>HOLD TO DRIVE</span></div><div class="panelbody"><div class="drivegrid">
    <button class="key blank">·</button><button class="key" data-dir="F">↑</button><button class="key blank">·</button>
    <button class="key" data-dir="L">←</button><button class="key stop" data-dir="S">STOP</button><button class="key" data-dir="R">→</button>
    <button class="key blank">·</button><button class="key" data-dir="B">↓</button><button class="key blank">·</button>
   </div><div class="eyebrow">Motor power <b id="speedLabel">125 OF 255</b></div><input class="range" id="speed" type="range" min="65" max="190" value="125"><p class="hint">Hold a direction. Releasing sends STOP. Firmware also has a command timeout.</p></div></div>
   <div class="panel"><div class="panelhead">ROVER CONNECTION <span>ESP32</span></div><div class="panelbody"><div class="flow" id="mFlow">BROWSER → MAIN ESP32 → TB6612FNG → MOTORS</div><p class="hint" id="mMessage">Checking rover API…</p></div></div>
  </div>
 </div>
</section>

<section id="auto" class="page">
 <div class="head"><div><button class="back" onclick="leaveAuto()">← COMMAND CENTRE</button><div class="eyebrow">MODE 02  |  VISION AUTONOMY</div><h2>Autonomous operations</h2></div><div class="pill" id="aStatus">LOCAL VISION IDLE</div></div>
 <div class="metrics"><div class="metric"><span>VISION ENGINE</span><b id="engine">OFF</b></div><div class="metric"><span>FRAMES</span><b id="frames">0</b></div><div class="metric"><span>PROCESSING FPS</span><b id="fps">0</b></div><div class="metric"><span>STEERING</span><b id="steer">0</b></div></div>
 <div class="layout">
  <div class="panel"><div class="panelhead">CAMERA FRAME ANALYSIS <span id="previewStatus">NO FRAMES</span></div><div class="video" id="autoVideo"><span class="tag">LIVE CAMERA · BOTTOM 25% ROI</span><img id="processed" style="display:none"><div class="placeholder" id="autoPlaceholder"><b>Connecting to camera preview…</b>The live frame will appear automatically.</div><div id="roiOverlay" style="display:none;position:absolute;left:0;right:0;bottom:0;height:25%;border-top:2px solid #00e5ff;pointer-events:none"><div style="position:absolute;left:33.333%;top:0;bottom:0;border-left:2px solid #00e5ff"></div><div style="position:absolute;left:66.666%;top:0;bottom:0;border-left:2px solid #00e5ff"></div><span style="position:absolute;left:5%;top:6px;background:#031321d9;padding:4px 7px;color:#00e5ff;font-size:10px">LEFT</span><span style="position:absolute;left:42%;top:6px;background:#031321d9;padding:4px 7px;color:#00e5ff;font-size:10px">CENTRE</span><span style="position:absolute;right:5%;top:6px;background:#031321d9;padding:4px 7px;color:#00e5ff;font-size:10px">RIGHT</span></div></div><div class="panelbody"><div class="flow" id="flow">CAMERA → MAIN ESP32 VISION → CORRIDOR DECISION → MOTORS</div></div></div>
  <div>
   <div class="panel"><div class="panelhead">LIVE VISION DECISION <span>IMAGE ANALYSIS</span></div><div class="panelbody"><div class="eyebrow">Selected direction</div><div class="decision" id="decision">WAITING</div><p class="hint">Decision confidence: <b id="confidence">0%</b></p><p class="hint">Corridor free-space confidence (0–100%)</p>
    <div class="barrow">LEFT <div class="bar"><i id="lb"></i></div><b id="ls">0.000</b></div><div class="barrow">CENTRE <div class="bar"><i id="cb"></i></div><b id="cs">0.000</b></div><div class="barrow">RIGHT <div class="bar"><i id="rb"></i></div><b id="rs">0.000</b></div>
   </div></div>
   <div class="panel"><div class="panelhead">MOTOR COMMAND <span>PWM VALUE</span></div><div class="panelbody"><div class="stats"><div class="stat"><span>Left</span><b id="aLeft">0</b></div><div class="stat"><span>Right</span><b id="aRight">0</b></div><div class="stat"><span>Steering</span><b id="aSteer">0</b></div></div></div></div>
   <div class="panel"><div class="panelhead">ENGINE CONTROLS <span>LOCAL ESP32</span></div><div class="panelbody"><button class="btn green" style="width:100%" onclick="startAuto()">ANALYSE &amp; START</button><button class="btn red" style="width:100%;margin-top:8px" onclick="stopAuto()">EMERGENCY STOP</button><p class="hint" id="aMessage">Local vision engine is stopped.</p></div></div>
   <div class="panel"><div class="panelhead">SYSTEM EVENT LOG <span>LIVE</span></div><div class="log" id="log"><div><b>BOOT</b> Dashboard initialised.</div></div></div>
  </div>
 </div>
</section>
</div>

<script>
const CAMERA="http://192.168.4.50/stream";
let speed=125,repeat=null,poll=null,wasRunning=false;
const show=(id)=>{document.querySelectorAll(".page").forEach(x=>x.classList.remove("active"));document.getElementById(id).classList.add("active")};
window.homePage=()=>{stopDrive();show("home")};

let manualCamResumeTimer=null;
const pauseManualCamera=()=>{
 if(manualCamResumeTimer){clearTimeout(manualCamResumeTimer);manualCamResumeTimer=null}
 const im=document.getElementById("manualCam");
 if(im)im.removeAttribute("src");
 const st=document.getElementById("camStatus");
 if(st)st.textContent="CONTROL PRIORITY";
};
const resumeManualCamera=()=>{
 if(manualCamResumeTimer)clearTimeout(manualCamResumeTimer);
 manualCamResumeTimer=setTimeout(()=>{
  if(!document.getElementById("manual").classList.contains("active"))return;
  const im=document.getElementById("manualCam");
  if(im && !im.getAttribute("src"))im.src=CAMERA+"?x="+Date.now();
 },450);
};

window.manualPage=()=>{
 stopAuto();show("manual");
 const im=document.getElementById("manualCam"),ph=document.getElementById("manualPlaceholder");
 im.onload=()=>{im.style.display="block";ph.style.display="none";document.getElementById("camStatus").textContent="STREAMING"};
 im.onerror=()=>{im.style.display="none";ph.style.display="block";document.getElementById("camStatus").textContent="NO SIGNAL"};
 im.src=CAMERA+"?x="+Date.now();checkRover()
};

const checkRover=async()=>{
 try{
  let r=await fetch("/api/status");if(!r.ok)throw Error();
  let d=await r.json();
  document.getElementById("mStatus").textContent="ROVER ONLINE";
  document.getElementById("mLeft").textContent=d.left;
  document.getElementById("mRight").textContent=d.right;
  document.getElementById("mSpeed").textContent=d.speed;
  document.getElementById("mMessage").textContent="Main ESP32 API connected."
 }catch(e){
  document.getElementById("mStatus").textContent="LINK ERROR";
  document.getElementById("mMessage").textContent="Could not read rover status."
 }
};

const notify=(msg)=>{
 const n=document.getElementById("notice");n.textContent=msg;n.style.display="block";
 clearTimeout(notify.timer);notify.timer=setTimeout(()=>n.style.display="none",3500)
};

// Single in-flight HTTP request. New input replaces stale pending commands.
let desiredDirection="S",commandBusy=false,commandTimer=null,commandSequence=0;
const sendLatestCommand=async()=>{
 if(commandBusy)return;
 commandBusy=true;
 const direction=desiredDirection;
 const seq=++commandSequence;
 try{
  const r=await fetch("/move?d="+direction+"&v="+speed+"&n="+seq,{
   method:"GET",cache:"no-store",keepalive:true,credentials:"same-origin"
  });
  if(!r.ok)throw Error("HTTP "+r.status);
  const j=await r.json();
  if(j.manual_override)notify("MANUAL OVERRIDE: autonomous mode stopped. Manual control active.")
 }catch(e){
  notify("ROVER LINK DELAY / ERROR. Check direct ROVER_CONTROL Wi-Fi.")
 }finally{
  commandBusy=false;
  if(desiredDirection!==direction)sendLatestCommand()
 }
};
const command=(d)=>{
 if(!document.getElementById("manual").classList.contains("active"))return;
 desiredDirection=d;sendLatestCommand()
};
const stopDrive=()=>{
 if(repeat){clearInterval(repeat);repeat=null}
 desiredDirection="S";sendLatestCommand()
};

document.querySelectorAll("[data-dir]").forEach(b=>{
 let d=b.dataset.dir;
 const down=e=>{
  e.preventDefault();
  if(d==="S"){stopDrive();resumeManualCamera();return}
  if(repeat)clearInterval(repeat);
  pauseManualCamera();desiredDirection=d;sendLatestCommand();b.classList.add("down");
  repeat=setInterval(()=>{if(desiredDirection===d)sendLatestCommand()},350);
  if(b.setPointerCapture&&e.pointerId!==undefined){try{b.setPointerCapture(e.pointerId)}catch(_){}}
 };
 const up=()=>{
  b.classList.remove("down");
  if(d!=="S"&&desiredDirection===d)stopDrive();
  resumeManualCamera()
 };
 b.addEventListener("pointerdown",down);
 b.addEventListener("pointerup",up);
 b.addEventListener("pointerleave",up);
 b.addEventListener("pointercancel",up);
});

document.getElementById("speed").addEventListener("input",e=>{
 speed=+e.target.value;
 document.getElementById("speedLabel").textContent=speed+" OF 255";
});

const log=(tag,msg)=>{
 let x=document.createElement("div");
 x.innerHTML="<b>"+new Date().toLocaleTimeString()+" "+tag+"</b> "+msg;
 let l=document.getElementById("log");l.prepend(x);
 while(l.children.length>35)l.lastChild.remove()
};

let framePoll=null;
window.autoPage=()=>{
 if(repeat){clearInterval(repeat);repeat=null}
 desiredDirection="S";
 // Stop manual motor movement before switching to autonomous console.
 fetch("/move?d=S&v=0",{cache:"no-store"}).catch(()=>{});
 document.getElementById("manualCam").removeAttribute("src");
 show("auto");
 log("UI","Autonomous console opened; requesting live camera preview.");
 const im=document.getElementById("processed"),ph=document.getElementById("autoPlaceholder"),roi=document.getElementById("roiOverlay");
 im.onload=()=>{im.style.display="block";ph.style.display="none";roi.style.display="block";document.getElementById("previewStatus").textContent="LIVE FRAME"};
 im.onerror=()=>{document.getElementById("previewStatus").textContent="RETRYING SNAPSHOT"};
 fetch("/preview/start",{method:"POST"}).catch(()=>{});
 if(framePoll)clearInterval(framePoll);
 const updateFrame=()=>{if(document.getElementById("auto").classList.contains("active"))im.src="/frame.jpg?t="+Date.now()};
 updateFrame();framePoll=setInterval(updateFrame,350);startPoll()
};

window.leaveAuto=()=>{
 stopAuto();fetch("/preview/stop",{method:"POST"}).catch(()=>{});
 if(poll)clearInterval(poll);poll=null;
 if(framePoll)clearInterval(framePoll);framePoll=null;
 document.getElementById("processed").removeAttribute("src");show("home")
};

window.startAuto=async()=>{
 try{
  document.getElementById("aMessage").textContent="Starting camera analysis…";
  let r=await fetch("/auto/start",{method:"POST"});if(!r.ok)throw Error("HTTP "+r.status);
  log("VISION","Analysis started. Inspecting the bottom 25% of each fresh frame.");
  document.getElementById("aMessage").textContent="Analysing live frames. Corridor confidence updates after each frame."
 }catch(e){
  document.getElementById("aMessage").textContent="Could not start local vision.";
  log("ERROR","Local vision start failed.")
 }
};

window.stopAuto=async()=>{
 try{
  await fetch("/auto/stop",{method:"POST"});
  log("STOP","Autonomy stopped; motors commanded to stop.")
 }catch(e){log("ERROR","Local stop endpoint unavailable.")}
};

const bar=(id,v)=>{
 document.getElementById(id).style.width=Math.min(100,Math.max(0,v*100))+"%"
};

const refresh=async()=>{
 try{
  let r=await fetch("/auto/status",{cache:"no-store"});if(!r.ok)throw Error();
  let d=await r.json();
  document.getElementById("aStatus").textContent=(d.status||"unknown").toUpperCase();
  document.getElementById("engine").textContent=d.running?"RUNNING":(d.error?"ERROR":"OFF");
  document.getElementById("frames").textContent=d.frames||0;
  document.getElementById("fps").textContent=d.fps||0;
  document.getElementById("steer").textContent=d.steering||0;
  document.getElementById("decision").textContent=d.decision||"WAITING";
  document.getElementById("confidence").textContent=Math.round((d.confidence||0)*100)+"%";
  document.getElementById("ls").textContent=Math.round((d.left_score||0)*100)+"%";
  document.getElementById("cs").textContent=Math.round((d.center_score||0)*100)+"%";
  document.getElementById("rs").textContent=Math.round((d.right_score||0)*100)+"%";
  bar("lb",d.left_score||0);bar("cb",d.center_score||0);bar("rb",d.right_score||0);
  document.getElementById("aLeft").textContent=d.left_pwm||0;
  document.getElementById("aRight").textContent=d.right_pwm||0;
  document.getElementById("aSteer").textContent=d.steering||0;
  document.getElementById("flow").className="flow "+(d.running?"on":"");
  document.getElementById("aMessage").textContent=d.error||
   (d.decision==="MANUAL OVERRIDE"?"Manual control has taken ownership. Press ANALYSE & START to re-arm autonomy.":
   (d.decision==="ANALYSING"?"Analysing bottom 25%: LEFT / CENTRE / RIGHT…":
   (d.running?(d.decision==="UNCERTAIN - STOPPED"?"Low visual confidence: rover stopped. Waiting for a consistent safe corridor.":
   (d.decision==="VERIFYING PATH"?"Verifying the selected corridor across consecutive frames.":
   "Autonomy active: analysing fresh frames continuously until stopped or manually overridden.")):
   "Camera preview active. Press ANALYSE & START once.")));
  if(d.running&&!wasRunning)log("VISION","Local frame analysis and steering active.");
  if(!d.running&&wasRunning)log("VISION","Vision loop stopped.");
  wasRunning=!!d.running
 }catch(e){
  document.getElementById("aStatus").textContent="LOCAL VISION OFFLINE";
  document.getElementById("engine").textContent="OFFLINE";
  document.getElementById("aMessage").textContent="Cannot read local vision status."
 }
};

const startPoll=()=>{
 if(poll)clearInterval(poll);
 poll=setInterval(refresh,250);refresh()
};
window.addEventListener("blur",stopDrive);
window.addEventListener("beforeunload",stopDrive);
setInterval(()=>document.getElementById("clock").textContent=new Date().toLocaleTimeString(),1000);
</script>
</body>
</html>
)ROVERHTML";

// ---------------- LOCAL CAMERA VISION ----------------

static const size_t JPEG_BUFFER_SIZE = 24576;
static uint8_t jpegBuffer[JPEG_BUFFER_SIZE];
static uint8_t publishedJpegBuffer[JPEG_BUFFER_SIZE];

static size_t jpegLength = 0;
static size_t latestJpegLength = 0;

static SemaphoreHandle_t frameMutex = nullptr;
static uint32_t lastPublishMs = 0;
static volatile uint32_t lastVisionFrameMs = 0;
static volatile bool previewRequested = false;

JPEGDEC jpeg;

volatile bool autoRunning = false;
volatile bool autoBusy = false;
volatile uint32_t autoStopGeneration = 0;

volatile int autoLeftPWM = 0;
volatile int autoRightPWM = 0;
volatile int autoSteering = 0;

volatile float leftFreeScore = 0.0f;
volatile float centerFreeScore = 0.0f;
volatile float rightFreeScore = 0.0f;
volatile float decisionConfidence = 0.0f;

volatile uint32_t frameCount = 0;
volatile uint32_t lastFrameCount = 0;
volatile uint32_t lastFpsUpdate = 0;
volatile uint16_t currentFps = 0;

String autoDecision = "WAITING";
String autoError = "";

struct MotorEvent {
  uint32_t seq;
  int16_t left;
  int16_t right;
  char by[12];
};
static QueueHandle_t motorEventQueue = nullptr;
static volatile uint32_t visionSequence = 0;
static volatile uint32_t motorEventSequence = 0;

static uint32_t corridorEdges[3] = {0,0,0};
static uint32_t corridorSamples[3] = {0,0,0};
static uint32_t corridorPixels[3] = {0,0,0};
static uint32_t corridorHist[3][8] = {{0}};
static uint32_t cellEdges[3][4] = {{0}};
static uint32_t cellSamples[3][4] = {{0}};

static uint8_t blockedStreak = 0;
static int8_t previousCandidate = -1;

static const float MIN_CORRIDOR_FREE_SCORE = 0.30f;
static const int EDGE_THRESHOLD = 24;
static const uint32_t ANALYSIS_INTERVAL_MS = 100;
static uint32_t lastAnalysisMs = 0;

// RGB565 to 8-bit luminance.
static inline uint8_t pixelLuma(uint16_t c) {
  const uint8_t r = ((c >> 11) & 0x1F) * 255 / 31;
  const uint8_t g = ((c >> 5) & 0x3F) * 255 / 63;
  const uint8_t b = (c & 0x1F) * 255 / 31;
  return (uint8_t)((77U*r + 150U*g + 29U*b) >> 8);
}

// JPEGDEC callback. Only the bottom 25% of the frame is analysed.
int JPEGDraw(JPEGDRAW *pDraw) {
  uint16_t *pixels = pDraw->pPixels;
  const int imageW = jpeg.getWidth();
  const int imageH = jpeg.getHeight();

  if (imageW <= 0 || imageH <= 0) return 1;

  const int roiTop = (imageH * 3) / 4;

  for (int yy = 0; yy < pDraw->iHeight; yy++) {
    const int y = pDraw->y + yy;
    if (y < roiTop || y >= imageH) continue;

    for (int xx = 0; xx < pDraw->iWidth; xx++) {
      const int x = pDraw->x + xx;
      if (x < 0 || x >= imageW) continue;

      const int region = min(2, (x * 3) / imageW);
      const int cell = min(3, ((y - roiTop) * 4) / max(1, imageH - roiTop));
      const int idx = yy * pDraw->iWidth + xx;

      const uint8_t cur = pixelLuma(pixels[idx]);

      corridorPixels[region]++;
      corridorHist[region][cur >> 5]++;

      if (xx > 0) {
        const int diff = abs((int)cur - (int)pixelLuma(pixels[idx - 1]));
        corridorSamples[region]++;
        cellSamples[region][cell]++;
        if (diff >= EDGE_THRESHOLD) {
          corridorEdges[region]++;
          cellEdges[region][cell]++;
        }
      }

      if (yy > 0) {
        const int diff = abs((int)cur - (int)pixelLuma(pixels[idx - pDraw->iWidth]));
        corridorSamples[region]++;
        cellSamples[region][cell]++;
        if (diff >= EDGE_THRESHOLD) {
          corridorEdges[region]++;
          cellEdges[region][cell]++;
        }
      }
    }
  }
  return 1;
}

void resetCorridorStats() {
  for (int i = 0; i < 3; i++) {
    corridorEdges[i] = 0;
    corridorSamples[i] = 0;
    corridorPixels[i] = 0;

    for (int b = 0; b < 8; b++) corridorHist[i][b] = 0;

    for (int c = 0; c < 4; c++) {
      cellEdges[i][c] = 0;
      cellSamples[i][c] = 0;
    }
  }
}

bool analyseJpegFrame(uint8_t *data, size_t length) {
  const uint32_t generationAtStart = autoStopGeneration;

  resetCorridorStats();

  if (!jpeg.openRAM(data, (int)length, JPEGDraw)) return false;

  const int w = jpeg.getWidth();
  const int h = jpeg.getHeight();

  if (w <= 0 || h <= 0) {
    jpeg.close();
    return false;
  }

  autoDecision = "ANALYSING";

  const bool ok = jpeg.decode(0, 0, 0);
  jpeg.close();

  if (!ok) return false;

  float freeScore[3] = {0,0,0};
  float entropy[3] = {0,0,0};
  float edgeDensity[3] = {0,0,0};
  float spatialPenalty[3] = {0,0,0};

  for (int i = 0; i < 3; i++) {
    if (corridorSamples[i]) {
      edgeDensity[i] = (float)corridorEdges[i] / corridorSamples[i];
    }

    if (corridorPixels[i]) {
      for (int bin = 0; bin < 8; bin++) {
        if (!corridorHist[i][bin]) continue;

        const float p = (float)corridorHist[i][bin] / corridorPixels[i];
        entropy[i] -= p * logf(p);
      }
      entropy[i] /= 2.07944f;
    }

    float weighted = 0;
    float weights = 0;

    for (int c = 0; c < 4; c++) {
      if (!cellSamples[i][c]) continue;

      const float e = (float)cellEdges[i][c] / cellSamples[i][c];
      const float wt = (float)(c + 1);

      weighted += e * wt;
      weights += wt;
    }

    if (weights > 0) spatialPenalty[i] = weighted / weights;

    const float edgeTerm = constrain(edgeDensity[i] / 0.28f, 0.0f, 1.0f);
    const float nearTerm = constrain(spatialPenalty[i] / 0.28f, 0.0f, 1.0f);
    const float textureTerm = constrain(entropy[i], 0.0f, 1.0f);

    const float congestion =
      0.40f * edgeTerm +
      0.40f * nearTerm +
      0.20f * textureTerm;

    freeScore[i] = 1.0f - congestion;

    if (corridorPixels[i] < 80 || corridorSamples[i] < 80) {
      freeScore[i] = 0.0f;
    }
  }

  // Preserve the rover's existing reversed physical orientation.
  // Image LEFT maps to physical RIGHT.
  const float physicalFree[3] = {
    freeScore[2],
    freeScore[1],
    freeScore[0]
  };

  leftFreeScore = physicalFree[0];
  centerFreeScore = physicalFree[1];
  rightFreeScore = physicalFree[2];

  // Prefer centre when scores are tied.
  int best = 1;

  if (physicalFree[0] > physicalFree[best]) best = 0;
  if (physicalFree[2] > physicalFree[best]) best = 2;

  int second =
    (best == 0) ? (physicalFree[1] > physicalFree[2] ? 1 : 2) :
    (best == 1) ? (physicalFree[0] > physicalFree[2] ? 0 : 2) :
                  (physicalFree[0] > physicalFree[1] ? 0 : 1);

  decisionConfidence = constrain(
    (physicalFree[best] - physicalFree[second]) /
    max(0.08f, physicalFree[best]),
    0.0f, 1.0f
  );

  const bool allPoor =
    physicalFree[0] < MIN_CORRIDOR_FREE_SCORE &&
    physicalFree[1] < MIN_CORRIDOR_FREE_SCORE &&
    physicalFree[2] < MIN_CORRIDOR_FREE_SCORE;

  if (allPoor) {
    if (blockedStreak < 3) blockedStreak++;
  } else {
    blockedStreak = 0;
  }

  const int base = constrain(maxSpeed, 80, 170);

  if (blockedStreak >= 2) {
    autoDecision = "ALL CORRIDORS CROWDED";
    autoSteering = 0;
    autoLeftPWM = autoRightPWM = 0;
    previousCandidate = -1;
  }
  else if (physicalFree[best] < MIN_CORRIDOR_FREE_SCORE) {
    autoDecision = "NO SAFE VISUAL PATH";
    autoSteering = 0;
    autoLeftPWM = autoRightPWM = 0;
    previousCandidate = -1;
  }
  else {
    int8_t candidate = (best == 0) ? 0 : (best == 2) ? 2 : 1;

    const float advantage = physicalFree[best] - physicalFree[second];

    // Avoid rapid left-right oscillation when scores are almost equal.
    if (candidate != previousCandidate &&
        advantage < 0.045f &&
        previousCandidate >= 0 &&
        physicalFree[(int)previousCandidate] >= MIN_CORRIDOR_FREE_SCORE) {
      candidate = previousCandidate;
    }

    previousCandidate = candidate;

    if (candidate == 0) {
      autoDecision = "LEFT";
      autoSteering = -1;
      autoLeftPWM = -(int)(base * 0.45f);
      autoRightPWM = -base;
    }
    else if (candidate == 2) {
      autoDecision = "RIGHT";
      autoSteering = 1;
      autoLeftPWM = -base;
      autoRightPWM = -(int)(base * 0.45f);
    }
    else {
      autoDecision = "CENTRE";
      autoSteering = 0;
      autoLeftPWM = -base;
      autoRightPWM = -base;
    }
  }

  // Prevent a frame already being processed from restarting motors after STOP.
  if (!autoRunning || generationAtStart != autoStopGeneration) {
    autoLeftPWM = autoRightPWM = 0;
    autoSteering = 0;
    return true;
  }

  return true;
}

// ---------------- LAPTOP VISION + MOTOR EVENT LINK ----------------

static bool readHttpResponse(WiFiClient& client, int& statusCode, String& body) {
  client.setTimeout(LAPTOP_HTTP_TIMEOUT_MS);
  String status = client.readStringUntil('\n');
  status.trim();
  int firstSpace = status.indexOf(' ');
  statusCode = firstSpace >= 0 ? status.substring(firstSpace + 1).toInt() : 0;
  int contentLength = -1;
  bool chunked = false;
  while (client.connected()) {
    String h = client.readStringUntil('\n');
    if (h == "\r" || h.length() == 0) break;
    h.trim();
    String lower = h; lower.toLowerCase();
    if (lower.startsWith("content-length:")) contentLength = lower.substring(15).toInt();
    if (lower.indexOf("transfer-encoding:") >= 0 && lower.indexOf("chunked") >= 0) chunked = true;
  }
  body = "";
  if (chunked) {
    // Chunked response support, including the terminating zero chunk.
    while (client.connected()) {
      String line = client.readStringUntil('\n'); line.trim();
      if (!line.length()) continue;
      int n = (int)strtol(line.c_str(), nullptr, 16);
      if (n <= 0) { client.readStringUntil('\n'); break; }
      while (n > 0) {
        while (!client.available() && client.connected()) vTaskDelay(pdMS_TO_TICKS(1));
        if (!client.available()) return false;
        body += (char)client.read(); n--;
      }
      client.readStringUntil('\n');
    }
  } else if (contentLength >= 0) {
    while ((int)body.length() < contentLength) {
      while (!client.available() && client.connected()) vTaskDelay(pdMS_TO_TICKS(1));
      if (!client.available()) return false;
      body += (char)client.read();
    }
  } else {
    uint32_t started = millis();
    while (client.connected() || client.available()) {
      while (client.available()) body += (char)client.read();
      if (millis() - started > LAPTOP_HTTP_TIMEOUT_MS) break;
      vTaskDelay(pdMS_TO_TICKS(1));
    }
  }
  return statusCode >= 200 && statusCode < 300;
}

static bool postJsonToLaptop(const char* path, const String& json) {
  WiFiClient c;
  c.setTimeout(LAPTOP_HTTP_TIMEOUT_MS);
  if (!c.connect(LAPTOP_IP, LAPTOP_PORT)) return false;
  c.printf("POST %s HTTP/1.1\r\n", path);
  c.printf("Host: %s:%u\r\n", "192.168.4.2", LAPTOP_PORT);
  c.print("Content-Type: application/json\r\nConnection: close\r\n");
  c.printf("Content-Length: %u\r\n\r\n", (unsigned)json.length());
  c.print(json);
  int status = 0; String response;
  bool ok = readHttpResponse(c, status, response);
  c.stop();
  return ok;
}

static void motorEventTask(void* parameter) {
  MotorEvent ev;
  for (;;) {
    if (motorEventQueue && xQueueReceive(motorEventQueue, &ev, portMAX_DELAY) == pdTRUE) {
      StaticJsonDocument<160> doc;
      doc["seq"] = ev.seq;
      doc["left"] = ev.left;
      doc["right"] = ev.right;
      doc["by"] = ev.by;
      String payload; serializeJson(doc, payload);
      if (!postJsonToLaptop(LAPTOP_EVENT_PATH, payload)) {
        Serial.println("Motor event delivery failed; laptop event endpoint unavailable.");
      }
    }
  }
}

bool sendFrameToLaptop(uint8_t* frame, size_t length, uint32_t seq, uint32_t generation) {
  if (!frame || length < 4 || length > JPEG_BUFFER_SIZE) return false;

  // The local math model proposes a direction. The laptop returns the final PWM command.
  StaticJsonDocument<256> meta;
  meta["seq"] = seq;
  meta["proposed_action"] = autoDecision;
  meta["proposed_left"] = (int)autoLeftPWM;
  meta["proposed_right"] = (int)autoRightPWM;
  meta["left_score"] = (float)leftFreeScore;
  meta["center_score"] = (float)centerFreeScore;
  meta["right_score"] = (float)rightFreeScore;
  meta["confidence"] = (float)decisionConfidence;
  String metadata; serializeJson(meta, metadata);

  const String boundary = "----ROVERBOUNDARY7MA4YWxkTrZu0gW";
  String part1 = "--" + boundary + "\r\nContent-Disposition: form-data; name=\\"metadata\\"\r\nContent-Type: application/json\r\n\r\n" + metadata + "\r\n";
  String part2 = "--" + boundary + "\r\nContent-Disposition: form-data; name=\\"frame\\"; filename=\\"frame.jpg\\"\r\nContent-Type: image/jpeg\r\n\r\n";
  String ending = "\r\n--" + boundary + "--\r\n";
  const size_t totalLength = part1.length() + part2.length() + length + ending.length();

  WiFiClient c;
  c.setTimeout(LAPTOP_HTTP_TIMEOUT_MS);
  if (!c.connect(LAPTOP_IP, LAPTOP_PORT)) return false;
  c.printf("POST %s HTTP/1.1\r\n", LAPTOP_VISION_PATH);
  c.printf("Host: 192.168.4.2:%u\r\n", LAPTOP_PORT);
  c.printf("Content-Type: multipart/form-data; boundary=%s\r\n", boundary.c_str());
  c.printf("Content-Length: %u\r\nConnection: close\r\n\r\n", (unsigned)totalLength);
  c.print(part1); c.print(part2);
  size_t sent = 0;
  while (sent < length) {
    size_t chunk = min((size_t)1024, length - sent);
    size_t written = c.write(frame + sent, chunk);
    if (written == 0) { c.stop(); return false; }
    sent += written;
    taskYIELD();
  }
  c.print(ending);

  int status = 0; String response;
  bool httpOK = readHttpResponse(c, status, response);
  c.stop();

  // A manual override or STOP while waiting for the laptop always wins.
  if (!autoRunning || generation != autoStopGeneration) return true;
  if (!httpOK) return false;

  StaticJsonDocument<256> reply;
  DeserializationError err = deserializeJson(reply, response);
  if (err || !reply.containsKey("seq") || !reply.containsKey("stop") ||
      !reply.containsKey("left") || !reply.containsKey("right")) return false;
  if ((uint32_t)reply["seq"].as<uint32_t>() != seq) return false;

  const bool stop = reply["stop"].as<bool>();
  const int left = reply["left"].as<int>();
  const int right = reply["right"].as<int>();
  if (left < -255 || left > 255 || right < -255 || right > 255) return false;

  if (stop) {
    autoLeftPWM = autoRightPWM = 0;
    setMotorCommand(0, 0, "laptop", seq);
    autoDecision = "LAPTOP STOP";
  } else {
    autoLeftPWM = left; autoRightPWM = right;
    setMotorCommand(left, right, "laptop", seq);
  }
  return true;
}

// ---------------- CAMERA SNAPSHOT SERVER ----------------

void handleLatestFrame() {
  if (!frameMutex ||
      xSemaphoreTake(frameMutex, pdMS_TO_TICKS(1200)) != pdTRUE) {
    server.send(503, "text/plain", "Snapshot busy; retry");
    return;
  }

  const size_t n = latestJpegLength;

  if (!n) {
    xSemaphoreGive(frameMutex);
    server.send(503, "text/plain", "Waiting for first camera frame");
    return;
  }

  server.sendHeader("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0");
  server.sendHeader("Pragma", "no-cache");
  server.sendHeader("Access-Control-Allow-Origin", "*");
  server.setContentLength(n);
  server.send(200, "image/jpeg", "");
  server.sendContent((const char*)publishedJpegBuffer, n);

  xSemaphoreGive(frameMutex);
}

void sendJson(String body) {
  server.sendHeader("Access-Control-Allow-Origin", "*");
  server.sendHeader("Cache-Control", "no-store");
  server.send(200, "application/json", body);
}

void handlePreviewStart() {
  previewRequested = true;
  sendJson("{\"ok\":true,\"preview\":true}");
}

void handlePreviewStop() {
  previewRequested = false;
  if (!autoRunning) setMotorCommand(0, 0, "dashboard", ++motorEventSequence);
  sendJson("{\"ok\":true,\"preview\":false}");
}

// ---------------- CAMERA STREAM + VISION TASK ----------------

void visionTask(void *parameter) {
  for (;;) {
    if (!autoRunning && !previewRequested) {
      vTaskDelay(pdMS_TO_TICKS(80));
      continue;
    }

    autoBusy = true;

    WiFiClient client;
    client.setTimeout(1500);

    if (!client.connect(IPAddress(192,168,4,50), 80)) {
      autoError = "TCP connection to ESP32-CAM failed. Check 192.168.4.50 and Wi-Fi.";

      if (autoRunning) {
        autoDecision = "CAMERA OFFLINE";
        setMotorCommand(0, 0, "timeout", ++motorEventSequence);
      }

      client.stop();
      autoBusy = false;
      vTaskDelay(pdMS_TO_TICKS(350));
      continue;
    }

    client.print(
      "GET /stream HTTP/1.1\r\n"
      "Host: 192.168.4.50\r\n"
      "Connection: keep-alive\r\n\r\n"
    );

    String statusLine = client.readStringUntil('\n');
    statusLine.trim();

    if (statusLine.indexOf("200") < 0) {
      autoError = "ESP32-CAM returned: " + statusLine;

      if (autoRunning) {
        autoDecision = "CAMERA ERROR";
        setMotorCommand(0, 0, "timeout", ++motorEventSequence);
      }

      client.stop();
      autoBusy = false;
      vTaskDelay(pdMS_TO_TICKS(350));
      continue;
    }

    while (client.connected()) {
      String header = client.readStringUntil('\n');
      if (header == "\r" || header.length() == 0) break;
    }

    bool inFrame = false;
    uint8_t previous = 0;
    jpegLength = 0;

    uint32_t streamStart = millis();
    lastAnalysisMs = 0;

    while ((autoRunning || previewRequested) &&
           client.connected() &&
           millis() - streamStart < 60000) {

      if (!client.available()) {
        vTaskDelay(pdMS_TO_TICKS(1));
        continue;
      }

      const int value = client.read();
      if (value < 0) continue;

      const uint8_t b = (uint8_t)value;

      if (!inFrame) {
        if (previous == 0xFF && b == 0xD8) {
          inFrame = true;
          jpegLength = 0;
          jpegBuffer[jpegLength++] = 0xFF;
          jpegBuffer[jpegLength++] = 0xD8;
        }
      }
      else {
        if (jpegLength < JPEG_BUFFER_SIZE) {
          jpegBuffer[jpegLength++] = b;
        }
        else {
          // Drop oversized JPEG and resynchronise at the next frame.
          inFrame = false;
          jpegLength = 0;
        }

        if (previous == 0xFF && b == 0xD9 && inFrame) {
          const uint32_t now = millis();

          // Publish a stable JPEG snapshot for dashboard viewers.
          if (now - lastPublishMs >= 100) {
            if (frameMutex &&
                xSemaphoreTake(frameMutex, pdMS_TO_TICKS(80)) == pdTRUE) {

              memcpy(publishedJpegBuffer, jpegBuffer, jpegLength);
              latestJpegLength = jpegLength;
              lastPublishMs = now;

              xSemaphoreGive(frameMutex);
            }
          }

          // Analyse a fresh frame at up to approximately 10 frames/second.
          if (autoRunning &&
              (lastAnalysisMs == 0 ||
               now - lastAnalysisMs >= ANALYSIS_INTERVAL_MS)) {

            lastAnalysisMs = now;

            if (analyseJpegFrame(jpegBuffer, jpegLength)) {
              frameCount++;
              autoError = "";
              lastVisionFrameMs = millis();
              const uint32_t frameSeq = ++visionSequence;
              const uint32_t generation = autoStopGeneration;
              if (!sendFrameToLaptop(jpegBuffer, jpegLength, frameSeq, generation)) {
                if (autoRunning && generation == autoStopGeneration) {
                  autoDecision = "LAPTOP RESPONSE ERROR - STOPPED";
                  autoLeftPWM = autoRightPWM = 0;
                  setMotorCommand(0, 0, "laptop", frameSeq);
                  autoError = "Laptop endpoint failed, returned invalid JSON, or returned a mismatched seq. Motors stopped.";
                }
              }

              if (now - lastFpsUpdate >= 1000) {
                currentFps = (uint16_t)(frameCount - lastFrameCount);
                lastFrameCount = frameCount;
                lastFpsUpdate = now;
              }
            }
            else {
              autoError = "JPEG decode failed; check ESP32-CAM JPEG stream and QVGA size.";
              autoDecision = "FRAME ERROR";
              setMotorCommand(0, 0, "timeout", ++motorEventSequence);
            }
          }

          inFrame = false;
          jpegLength = 0;
        }
      }

      previous = b;
      taskYIELD();
    }

    client.stop();

    if (autoRunning || previewRequested) {
      if (autoRunning) {
        autoError = "Camera stream reconnecting…";
        autoDecision = "RECONNECTING";
      }
      vTaskDelay(pdMS_TO_TICKS(150));
    }

    autoBusy = false;
  }
}

// ---------------- AUTONOMOUS ENDPOINTS ----------------

void handleAutoStart() {
  autoError = "";
  autoDecision = "CONNECTING";

  frameCount = 0;
  currentFps = 0;
  lastFrameCount = 0;
  lastFpsUpdate = millis();
  lastAnalysisMs = 0;

  autoLeftPWM = autoRightPWM = 0;
  autoSteering = 0;
  setMotorCommand(0, 0, "auto", ++motorEventSequence);

  lastVisionFrameMs = millis();
  blockedStreak = 0;
  previousCandidate = -1;

  previewRequested = true;
  autoRunning = true;

  sendJson("{\"ok\":true,\"running\":true}");
}

void handleAutoStop() {
  autoStopGeneration++;
  autoRunning = false;

  autoDecision = "STOPPED";
  autoSteering = 0;
  autoLeftPWM = autoRightPWM = 0;

  setMotorCommand(0, 0, "dashboard", ++motorEventSequence);

  sendJson("{\"ok\":true,\"running\":false}");
}

void handleAutoStatus() {
  String status = autoRunning ? "running" :
                  (previewRequested ? "preview" : "stopped");

  String json =
    "{\"running\":" + String(autoRunning ? "true" : "false") +
    ",\"status\":\"" + status +
    "\",\"frames\":" + String(frameCount) +
    ",\"fps\":" + String(currentFps) +
    ",\"steering\":" + String(autoSteering) +
    ",\"decision\":\"" + autoDecision +
    "\",\"confidence\":" + String(decisionConfidence, 3) +
    ",\"left_score\":" + String(leftFreeScore, 3) +
    ",\"center_score\":" + String(centerFreeScore, 3) +
    ",\"right_score\":" + String(rightFreeScore, 3) +
    ",\"left_pwm\":" + String(autoLeftPWM) +
    ",\"right_pwm\":" + String(autoRightPWM) +
    ",\"viewers\":" + String(WiFi.softAPgetStationNum()) +
    ",\"error\":\"" + autoError + "\"}";

  sendJson(json);
}

// ---------------- MOTOR CONTROL ----------------

void motorWrite(int pwmPin, int in1, int in2, int value) {
  value = constrain(value, -255, 255);

  if (value > 0) {
    digitalWrite(in1, HIGH);
    digitalWrite(in2, LOW);
    ledcWrite(pwmPin, value);
  }
  else if (value < 0) {
    digitalWrite(in1, LOW);
    digitalWrite(in2, HIGH);
    ledcWrite(pwmPin, -value);
  }
  else {
    ledcWrite(pwmPin, 0);
    digitalWrite(in1, LOW);
    digitalWrite(in2, LOW);
  }
}

void drive(int left, int right) {
  motorLeft = constrain(left, -255, 255);
  motorRight = constrain(right, -255, 255);

  motorWrite(PWMA, AIN1, AIN2, motorLeft);
  motorWrite(PWMB, BIN1, BIN2, motorRight);

  lastCommandMs = millis();
}

void setMotorCommand(int left, int right, const char* source, uint32_t seq) {
  drive(left, right);
  if (motorEventQueue) {
    MotorEvent ev{};
    ev.seq = seq ? seq : ++motorEventSequence;
    ev.left = motorLeft;
    ev.right = motorRight;
    strncpy(ev.by, source ? source : "unknown", sizeof(ev.by) - 1);
    // If the queue is full, discard the oldest event so the newest motor state is recorded.
    if (xQueueSend(motorEventQueue, &ev, 0) != pdTRUE) {
      MotorEvent discarded;
      xQueueReceive(motorEventQueue, &discarded, 0);
      xQueueSend(motorEventQueue, &ev, 0);
    }
  }
}

void stopMotors() {
  motorLeft = motorRight = 0;

  ledcWrite(PWMA, 0);
  ledcWrite(PWMB, 0);

  digitalWrite(AIN1, LOW);
  digitalWrite(AIN2, LOW);
  digitalWrite(BIN1, LOW);
  digitalWrite(BIN2, LOW);
}

// ---------------- MANUAL API ----------------

void handleMove() {
  const bool manualOverride = autoRunning;

  if (manualOverride) {
    autoStopGeneration++;
    autoRunning = false;
    autoDecision = "MANUAL OVERRIDE";
    autoSteering = 0;
    autoLeftPWM = autoRightPWM = 0;
    setMotorCommand(0, 0, "dashboard", ++motorEventSequence);
  }

  const String d = server.arg("d");
  const int v = server.hasArg("v")
    ? constrain(server.arg("v").toInt(), 0, 255)
    : maxSpeed;

  // Preserve the existing reversed motor orientation.
  if (d == "F") setMotorCommand(-v, -v, "dashboard", ++motorEventSequence);
  else if (d == "B") setMotorCommand(v, v, "dashboard", ++motorEventSequence);
  else if (d == "L") setMotorCommand(v, -(int)(v * 0.55f), "dashboard", ++motorEventSequence);
  else if (d == "R") setMotorCommand(-(int)(v * 0.55f), v, "dashboard", ++motorEventSequence);
  else setMotorCommand(0, 0, "dashboard", ++motorEventSequence);

  server.sendHeader("Cache-Control", "no-store");
  server.sendHeader("Connection", "keep-alive");

  server.send(
    200,
    "application/json",
    manualOverride
      ? "{\"ok\":true,\"manual_override\":true}"
      : "{\"ok\":true,\"manual_override\":false}"
  );
}

void handleDrive() {
  const bool manualOverride = autoRunning;

  if (manualOverride) {
    autoStopGeneration++;
    autoRunning = false;
    autoDecision = "MANUAL OVERRIDE";
    autoSteering = 0;
    autoLeftPWM = autoRightPWM = 0;
    setMotorCommand(0, 0, "dashboard", ++motorEventSequence);
  }

  const int l = server.hasArg("l") ? server.arg("l").toInt() : 0;
  const int r = server.hasArg("r") ? server.arg("r").toInt() : 0;

  setMotorCommand(l, r, "dashboard", ++motorEventSequence);

  sendJson(
    "{\"ok\":true,\"left\":" + String(motorLeft) +
    ",\"right\":" + String(motorRight) +
    ",\"manual_override\":" +
    String(manualOverride ? "true" : "false") + "}"
  );
}

void handleSpeed() {
  if (server.hasArg("v")) {
    maxSpeed = constrain(server.arg("v").toInt(), 0, 255);
  }

  sendJson("{\"ok\":true,\"speed\":" + String(maxSpeed) + "}");
}

void handleStatus() {
  sendJson(
    "{\"left\":" + String(motorLeft) +
    ",\"right\":" + String(motorRight) +
    ",\"speed\":" + String(maxSpeed) +
    ",\"clients\":" + String(WiFi.softAPgetStationNum()) +
    ",\"uptime_ms\":" + String(millis()) + "}"
  );
}

// ---------------- SETUP ----------------

void setup() {
  Serial.begin(115200);

  frameMutex = xSemaphoreCreateMutex();
  motorEventQueue = xQueueCreate(24, sizeof(MotorEvent));
  if (!motorEventQueue) Serial.println("ERROR: motor event queue allocation failed");
  if (!frameMutex) {
    Serial.println("ERROR: frame mutex allocation failed");
  }

  pinMode(AIN1, OUTPUT);
  pinMode(AIN2, OUTPUT);
  pinMode(BIN1, OUTPUT);
  pinMode(BIN2, OUTPUT);
  pinMode(STBY, OUTPUT);

  if (!ledcAttach(PWMA, 1000, 8) ||
      !ledcAttach(PWMB, 1000, 8)) {
    Serial.println("PWM setup failed");
  }

  digitalWrite(STBY, HIGH);
  stopMotors();

  WiFi.mode(WIFI_AP);
  WiFi.setSleep(false);
  WiFi.setTxPower(WIFI_POWER_19_5dBm);

  WiFi.softAPConfig(
    IPAddress(192,168,4,1),
    IPAddress(192,168,4,1),
    IPAddress(255,255,255,0)
  );

  WiFi.softAP(AP_SSID, AP_PASSWORD, 6, false, 4);

  server.on("/", HTTP_GET, []() {
    server.sendHeader("Cache-Control", "no-store");
    server.send_P(200, "text/html", DASHBOARD_HTML);
  });

  server.on("/move", HTTP_GET, handleMove);
  server.on("/api/drive", HTTP_GET, handleDrive);
  server.on("/speed", HTTP_GET, handleSpeed);
  server.on("/api/status", HTTP_GET, handleStatus);

  server.on("/auto/start", HTTP_POST, handleAutoStart);
  server.on("/auto/stop", HTTP_POST, handleAutoStop);
  server.on("/auto/status", HTTP_GET, handleAutoStatus);

  server.on("/preview/start", HTTP_POST, handlePreviewStart);
  server.on("/preview/stop", HTTP_POST, handlePreviewStop);

  server.on("/frame.jpg", HTTP_GET, handleLatestFrame);

  server.onNotFound([]() {
    server.send(404, "text/plain", "Not found");
  });

  server.begin();

  xTaskCreatePinnedToCore(
    motorEventTask,
    "motorEventTask",
    4096,
    nullptr,
    1,
    nullptr,
    0
  );

  xTaskCreatePinnedToCore(
    visionTask,
    "visionTask",
    10000,
    nullptr,
    1,
    nullptr,
    0
  );

  Serial.println();
  Serial.println("ROVER DASHBOARD READY");
  Serial.println("Wi-Fi: ROVER_CONTROL / rover12345");
  Serial.println("Dashboard: http://192.168.4.1");
  Serial.println("ESP32-CAM: http://192.168.4.50/stream");
  Serial.println("Laptop vision endpoint: http://192.168.4.2:5000/vision");
  Serial.println("Laptop motor events: http://192.168.4.2:5000/motor-event");
  Serial.println("Autonomous decisions: laptop response JSON");
  Serial.println("ROI: bottom 25%, split into LEFT / CENTRE / RIGHT");
  Serial.println("Analysis target: up to 10 fresh frames per second");
  Serial.println("JPEG buffer limit: 24 KB");
}

// ---------------- MAIN LOOP ----------------

void loop() {
  server.handleClient();

  const uint32_t now = millis();

  // Manual-drive timeout.
  if (!autoRunning &&
      (motorLeft != 0 || motorRight != 0) &&
      now - lastCommandMs > DEADMAN_MS) {
    setMotorCommand(0, 0, "timeout", ++motorEventSequence);
  }

  // Stop if the camera stops delivering fresh analysed frames.
  // Autonomy remains armed and reconnects when the stream returns.
  if (autoRunning &&
      (motorLeft != 0 || motorRight != 0) &&
      now - lastVisionFrameMs > 2500) {

    setMotorCommand(0, 0, "timeout", ++motorEventSequence);
    autoLeftPWM = autoRightPWM = 0;
    autoDecision = "WAITING FOR CAMERA";
  }
}
