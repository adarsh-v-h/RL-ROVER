import { applySmoothSteer } from "./steering.js";

const MAX_SPEED = 100;
const SPEED_UP_PER_S = MAX_SPEED / 1.5;
const BRAKE_PER_S = MAX_SPEED / 0.3;
const MAX_STEP_S = 0.1;
const CURVE_ANGLE = 40;
const SPOT_ANGLE = 90;
const SPOT_SPEED = 30;

export const AT_REST = { speed: 0, steering: 0 };

function approach(value, target, change) {
  return value < target ? Math.min(value + change, target) : Math.max(value - change, target);
}

function nextSpeed(speed, direction, dt) {
  const brakes = speed * direction <= 0;
  const brakeTime = brakes ? Math.min(dt, Math.abs(speed) / BRAKE_PER_S) : 0;
  const afterBraking = brakes ? approach(speed, 0, BRAKE_PER_S * dt) : speed;
  return approach(afterBraking, direction * MAX_SPEED, SPEED_UP_PER_S * (dt - brakeTime));
}

export function drive({ speed, steering }, held, seconds) {
  const dt = Math.min(seconds, MAX_STEP_S);
  return {
    speed: nextSpeed(speed, held.up - held.down, dt),
    steering: applySmoothSteer(steering, held.right - held.left, dt),
  };
}

export function commandFor({ speed, steering }, held) {
  const drives = held.up || held.down || Math.abs(speed) >= SPOT_SPEED;
  if (!drives && held.left !== held.right) {
    return {
      speed: SPOT_SPEED * Math.abs(steering),
      angle: SPOT_ANGLE * Math.sign(steering),
    };
  }
  return { speed, angle: speed === 0 ? 0 : CURVE_ANGLE * steering };
}
