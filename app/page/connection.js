import { openSocket, RETRY_MS } from "./socket.js";

const TAKEN_OVER = 4001;
const STATE_SILENCE_MS = 1000;

export function connect({ onOpen, onState, onRefused, onLost }) {
  let socket;
  let connected = false;
  let takenOver = false;
  let stopWaits = false;
  let silence;

  const isConnected = () => connected && socket.readyState === WebSocket.OPEN;

  function send(message) {
    if (isConnected()) {
      socket.send(JSON.stringify(message));
    }
  }

  function stop() {
    if (isConnected()) {
      send({ type: "stop" });
      return;
    }
    stopWaits = true;
    if (takenOver) {
      open();
    }
  }

  function watchSilence() {
    clearTimeout(silence);
    silence = setTimeout(() => {
      socket.onopen = socket.onmessage = socket.onclose = null;
      socket.close();
      lost();
    }, STATE_SILENCE_MS);
  }

  function lost(code) {
    clearTimeout(silence);
    connected = false;
    takenOver = code === TAKEN_OVER;
    onLost(takenOver);
    if (!takenOver) {
      setTimeout(open, RETRY_MS);
    } else if (stopWaits) {
      open();
    }
  }

  function open() {
    takenOver = false;
    socket = openSocket("/ws");
    watchSilence();
    socket.onopen = () => {
      connected = true;
      if (stopWaits) {
        stopWaits = false;
        stop();
      }
      onOpen();
    };
    socket.onmessage = ({ data }) => {
      const message = JSON.parse(data);
      if (message.type === "state") {
        watchSilence();
        onState(message);
      } else if (message.type === "refused") {
        onRefused(message.reason);
      }
    };
    socket.onclose = ({ code }) => lost(code);
  }

  open();
  return { isConnected, send, stop };
}
