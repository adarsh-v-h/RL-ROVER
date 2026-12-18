import { NO_CONNECTION, REFUSALS, statusText, TAKEN_OVER, WARNINGS } from "./texts.js";

const MESSAGE_MS = 5000;

const element = (id) => document.getElementById(id);

function setText(id, text) {
  if (element(id).textContent !== text) {
    element(id).textContent = text;
  }
}

const show = (id, visible) => element(id).toggleAttribute("hidden", !visible);

function showNotice(id, text) {
  setText(id, text ?? "");
  show(id, Boolean(text));
}

function showSignal(id, name, ok, state) {
  element(id).dataset.ok = ok;
  setText(id, `${name}: ${state}`);
}

let messageTimer;

export function showMessage(reason) {
  clearTimeout(messageTimer);
  showNotice("message", REFUSALS[reason]);
  messageTimer = setTimeout(clearMessage, MESSAGE_MS);
}

export function clearMessage() {
  clearTimeout(messageTimer);
  showNotice("message", null);
}

export function showState(state) {
  setText("status", statusText(state.mode, state.reason));
  for (const mode of ["manual", "auto"]) {
    element(mode).setAttribute("aria-pressed", state.mode === mode);
  }
  showSignal("camera", "Camera", state.video_ok, state.video_ok ? "connected" : "no video");
  showSignal("rover", "Rover", state.rover_ok, state.rover_ok ? "connected" : "no answer");
  show("no-video", !state.video_ok);
  showNotice("warning", WARNINGS[state.warning]);
}

export function showConnected() {
  showNotice("offline", null);
}

export function showOffline(takenOver) {
  showNotice("offline", takenOver ? TAKEN_OVER : NO_CONNECTION);
  showSignal("camera", "Camera", false, "unknown");
  showSignal("rover", "Rover", false, "unknown");
}

export function showDriving(speed, held) {
  const wholeSpeed = Math.round(speed);
  element("speed").setAttribute("aria-valuenow", wholeSpeed);
  element("speed").style.setProperty("--speed", speed / 100);
  setText("speed-number", String(wholeSpeed));
  for (const direction of ["up", "down", "left", "right"]) {
    show(`arrow-${direction}`, held[direction]);
  }
}
