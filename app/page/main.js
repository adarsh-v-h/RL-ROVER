import { connect } from "./connection.js";
import { AT_REST, commandFor, drive } from "./driving.js";
import { listenToKeys } from "./keys.js";
import * as screen from "./screen.js";
import { showVideo } from "./video.js";

const STEP_MS = 50;

let motion = AT_REST;
let lastStepAt = performance.now();
let mode = "stopped";
let modelSpeed = 0;
let autoChosen = false;

const connection = connect({
  onOpen: screen.showConnected,
  onState(state) {
    mode = state.mode;
    modelSpeed = state.speed;
    if (mode === "auto") {
      autoChosen = false;
    }
    screen.showState(state);
  },
  onRefused(reason) {
    autoChosen = false;
    screen.showMessage(reason);
  },
  onLost(takenOver) {
    modelSpeed = 0;
    if (takenOver) {
      mode = "stopped";
      autoChosen = false;
    }
    letGo();
    screen.showOffline(takenOver);
  },
});

const keys = listenToKeys({
  isConnected: connection.isConnected,
  onStop: stop,
  onModifier: letGo,
});

function sendDrive() {
  const held = keys.held();
  const command = commandFor(motion, held);
  connection.send({ type: "drive", ...command, presses: keys.presses() });
  screen.showDriving(mode === "auto" ? modelSpeed : command.speed, held);
}

function step() {
  const now = performance.now();
  motion = drive(motion, keys.held(), (now - lastStepAt) / 1000);
  lastStepAt = now;
  sendDrive();
}

function letGo() {
  keys.release();
  motion = AT_REST;
  sendDrive();
}

function stop() {
  autoChosen = false;
  connection.stop();
  letGo();
}

function choose(chosen) {
  letGo();
  connection.send({ type: "mode", mode: chosen });
  autoChosen = chosen === "auto" && connection.isConnected();
  screen.clearMessage();
}

function leave() {
  if (mode === "auto" || autoChosen) {
    stop();
  } else {
    letGo();
  }
}

document.getElementById("manual").addEventListener("click", () => choose("manual"));
document.getElementById("auto").addEventListener("click", () => choose("auto"));
document.getElementById("stop").addEventListener("click", stop);
addEventListener("blur", leave);
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    leave();
  }
});
addEventListener("contextmenu", (event) => {
  event.preventDefault();
  letGo();
});

showVideo(document.getElementById("video"));
setInterval(step, STEP_MS);
