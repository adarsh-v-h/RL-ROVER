import { openSocket, RETRY_MS } from "./socket.js";

const TAKEN_OVER = 4001;

export function connect({ onOpen, onState, onRefused, onLost }) {
  let socket;
  let connected = false;
  let takenOver = false;
  let stopWaits = false;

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

  function open() {
    takenOver = false;
    socket = openSocket("/ws");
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
        onState(message);
      } else if (message.type === "refused") {
        onRefused(message.reason);
      }
    };
    socket.onclose = ({ code }) => {
      connected = false;
      takenOver = code === TAKEN_OVER;
      onLost(takenOver);
      if (!takenOver) {
        setTimeout(open, RETRY_MS);
      } else if (stopWaits) {
        open();
      }
    };
  }

  open();
  return { isConnected, send, stop };
}
