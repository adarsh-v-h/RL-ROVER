const DIRECTIONS = new Map([
  ["KeyW", "up"],
  ["ArrowUp", "up"],
  ["KeyS", "down"],
  ["ArrowDown", "down"],
  ["KeyA", "left"],
  ["ArrowLeft", "left"],
  ["KeyD", "right"],
  ["ArrowRight", "right"],
]);
const STOP_KEY = "Space";
const MODIFIERS = ["Meta", "Control", "Alt"];

const hasModifier = (event) =>
  MODIFIERS.some((name) => event.key === name || event.getModifierState(name));

export function listenToKeys({ isConnected, onStop, onModifier }) {
  const down = new Set();
  let presses = 0;

  addEventListener("keydown", (event) => {
    if (event.code === STOP_KEY) {
      event.preventDefault();
      onStop();
    } else if (hasModifier(event)) {
      onModifier();
    } else if (DIRECTIONS.has(event.code)) {
      event.preventDefault();
      if (!event.repeat && !down.has(event.code) && isConnected()) {
        down.add(event.code);
        presses += 1;
      }
    }
  });

  addEventListener("keyup", (event) => {
    if (event.code === STOP_KEY) {
      event.preventDefault();
    }
    down.delete(event.code);
  });

  return {
    held() {
      const directions = new Set([...down].map((code) => DIRECTIONS.get(code)));
      return {
        up: directions.has("up"),
        down: directions.has("down"),
        left: directions.has("left"),
        right: directions.has("right"),
      };
    },
    presses: () => presses,
    release: () => down.clear(),
  };
}
