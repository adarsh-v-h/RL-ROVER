import dataclasses
import math
import random

import numpy as np
import pytest

from app.settings import load_settings
from app.steering import Steering

SETTINGS = load_settings()
STILL = dataclasses.replace(SETTINGS, turn_speed=0)
NOTHING = np.zeros((0, 2))
TICK = 1 / 12
EDGE = math.radians(SETTINGS.camera_view_deg / 2)


def wall(distance, left=-3.0, right=3.0):
    """Points of a wall straight across, from `left` to `right`, as far as the camera sees them."""
    side = distance * math.tan(EDGE)
    ys = np.linspace(max(left, -side), min(right, side), 30)
    return np.stack([np.full(30, distance), ys], 1)


def drive(points, count=30, steering=None, start=100.0):
    steering = steering or Steering(SETTINGS)
    return [steering.decide(points, start + i * TICK) for i in range(count)]


def wheels(speed, angle):
    """The forward and the turning part that the rover link makes of a command."""
    inner = speed * (1 - 2 * abs(angle) / 90)
    turn = (speed - inner) / 2
    return (speed + inner) / 2, math.copysign(turn, angle)


def test_open_floor_is_full_speed_straight_ahead():
    speed, angle, blocked = drive(NOTHING)[-1]
    assert speed == pytest.approx(SETTINGS.auto_max_speed)
    assert angle == pytest.approx(0, abs=0.01)
    assert blocked is False


def test_speed_falls_without_steps_as_a_wall_comes_nearer():
    speeds = []
    for distance in np.arange(2.0, 0.51, -0.05):
        speed, angle, blocked = Steering(SETTINGS).decide(wall(distance), 100.0)
        assert not blocked
        speeds.append(wheels(speed, angle)[0])
    assert speeds[0] == pytest.approx(SETTINGS.auto_max_speed, abs=0.5)
    assert speeds[-1] < 12
    steps = [a - b for a, b in zip(speeds, speeds[1:], strict=False)]
    assert all(-0.01 <= step < 3 for step in steps)


@pytest.mark.parametrize(("left", "right", "sign"), [(-3, 0.0, 1), (0.0, 3, -1)])
def test_turns_to_the_open_side(left, right, sign):
    answers = drive(wall(0.9, left, right), 8)
    assert all(not blocked for _, _, blocked in answers)
    assert all(angle * sign > 0 for _, angle, _ in answers)


def test_the_wheels_turn_gradually():
    steering = Steering(SETTINGS)
    turns = [0.0]
    for points in (NOTHING, wall(0.9, -3, 0.0)):
        for _i in range(12):
            speed, angle, _ = steering.decide(points, 100 + len(turns) * TICK)
            turns.append(wheels(speed, angle)[1])
    steps = [abs(b - a) for a, b in zip(turns, turns[1:], strict=False)]
    assert max(turns) > 3
    assert max(steps) <= SETTINGS.turn_speed * 0.36


def test_a_gap_must_be_wide_enough_for_the_rover():
    def posts(half):
        return np.array([[0.45, -half], [0.45, half]])

    assert drive(posts(0.19), 1)[0][2] is True
    assert drive(posts(0.25), 5)[-1] == (pytest.approx(SETTINGS.auto_max_speed), pytest.approx(0), False)


def test_blocked_turns_slowly_on_the_spot():
    for speed, angle, blocked in drive(wall(0.4), 30):
        assert (speed, abs(angle), blocked) == (SETTINGS.turn_speed, 90, True)


def test_blocked_keeps_one_side():
    steering = Steering(SETTINGS)
    angles = set()
    for i in range(20):
        points = wall(0.4) if i % 2 else np.concatenate([wall(0.4), [[0.3, 0.05 * (-1) ** (i // 2)]]])
        angles.add(steering.decide(points, 100 + i * TICK)[1])
    assert len(angles) == 1


def test_blocked_turns_to_the_more_open_side():
    right_is_nearer = np.concatenate([wall(0.45), [[0.1, 0.2]]])
    left_is_nearer = right_is_nearer * [1, -1]
    assert drive(right_is_nearer, 1)[0] == (SETTINGS.turn_speed, -90, True)
    assert drive(left_is_nearer, 1)[0] == (SETTINGS.turn_speed, 90, True)


def test_a_floor_that_does_not_fit_is_blocked():
    steering = Steering(SETTINGS)
    drive(NOTHING, 12, steering)
    assert steering.decide(None, 101.0) == (SETTINGS.turn_speed, 90, True)
    assert steering.decide(NOTHING, 101.0 + TICK)[2] is False


def test_drives_on_only_with_enough_room_ahead():
    steering = Steering(SETTINGS)
    steering.decide(None, 100.0)
    assert steering.decide(wall(0.8), 100.1)[2] is True
    steering = Steering(SETTINGS)
    steering.decide(None, 100.0)
    assert steering.decide(wall(1.0), 100.1)[2] is False


def test_remembered_things_come_nearer_while_driving():
    steering = Steering(SETTINGS)
    drive(NOTHING, 12, steering)
    forward = wheels(*steering.decide(wall(1.2), 101.0)[:2])[0]
    open_m = 1.2
    assert forward == pytest.approx(SETTINGS.auto_max_speed * (open_m - 0.35) / 1.15)
    for i in range(1, 7):
        open_m -= forward / 100 * SETTINGS.full_speed_m_s * TICK
        speed, angle, blocked = steering.decide(NOTHING, 101.0 + i * TICK)
        forward = wheels(speed, angle)[0]
        assert not blocked and angle == pytest.approx(0, abs=1e-6)
        assert forward == pytest.approx(SETTINGS.auto_max_speed * (open_m - 0.35) / 1.15, rel=1e-6)


@pytest.mark.parametrize("ahead", [0.0, 0.15])
def test_remembered_things_turn_with_the_rover(ahead):
    settings = dataclasses.replace(SETTINGS, camera_ahead_m=ahead)
    turned = math.radians(settings.turn_speed / 100 * settings.full_turn_deg_s * 0.9)
    far = 1.0 + ahead
    seen = np.array([[0.35, 0.05], [math.cos(turned) * far - ahead, math.sin(turned) * far]])
    steering = Steering(settings)
    assert steering.decide(seen, 100.0) == (settings.turn_speed, 90, True)
    speed, angle, blocked = steering.decide(NOTHING, 100.9)
    assert blocked is False
    assert 15 < wheels(speed, angle)[0] < 30


def test_remembers_for_two_seconds():
    steering = Steering(STILL)
    assert steering.decide(wall(0.4), 100.0)[2] is True
    assert steering.decide(NOTHING, 100.9)[2] is True
    assert steering.decide(NOTHING, 101.8)[2] is True
    assert steering.decide(NOTHING, 102.7)[2] is False


def test_reset_and_a_long_gap_forget_everything():
    for forget in ("reset", "gap", "back"):
        steering = Steering(STILL)
        drive(wall(0.4), 5, steering)
        at = {"reset": 100.5, "gap": 101.6, "back": 90.0}[forget]
        if forget == "reset":
            steering.reset()
        speed, angle, blocked = steering.decide(NOTHING, at)
        assert (speed, angle, blocked) == (pytest.approx(SETTINGS.auto_max_speed), pytest.approx(0), False)
    steering = Steering(STILL)
    drive(wall(0.4), 5, steering)
    assert steering.decide(NOTHING, 100.5)[2] is True


def test_things_behind_the_camera_do_not_count():
    answer = Steering(SETTINGS).decide(np.array([[-0.1, 0.0]]), 100.0)
    assert answer == (pytest.approx(SETTINGS.auto_max_speed), pytest.approx(0), False)


def test_never_stands_still_without_saying_that_it_is_blocked():
    rng = np.random.default_rng(8)
    walls = [((0.3, 1.0), (-0.15, 0.3))]
    walls += [(rng.uniform(0.25, 1.2, 2), rng.uniform(-0.5, 0.5, 2)) for _ in range(60)]
    for xs, ys in walls:
        slanted = np.stack([np.linspace(*xs, 60), np.linspace(*ys, 60)], 1)
        answers = drive(slanted, 40)
        assert all(blocked or speed > 0 for speed, _, blocked in answers[12:]), (xs, ys)


@pytest.mark.parametrize("auto_max_speed", [0, 10, 20])
def test_a_low_auto_speed_is_kept(auto_max_speed):
    settings = dataclasses.replace(SETTINGS, auto_max_speed=auto_max_speed)
    for points in (NOTHING, wall(0.9, -3, 0.0), wall(0.4), None):
        for speed, angle, _ in drive(points, 12, Steering(settings)):
            assert 0 <= speed <= auto_max_speed + 1e-6
            assert -90 <= angle <= 90


def test_never_backwards_never_too_fast():
    rng = np.random.default_rng(5)
    steering = Steering(SETTINGS)
    for i in range(600):
        count = int(rng.integers(0, 30))
        points = np.stack([rng.uniform(0.05, 3, count), rng.uniform(-1.5, 1.5, count)], 1)
        speed, angle, blocked = steering.decide(points if i % 17 else None, 100 + i * TICK)
        assert 0 <= speed <= SETTINGS.auto_max_speed + 1e-6
        assert -90 <= angle <= 90
        assert wheels(speed, angle)[0] >= -1e-6
        assert not blocked or (speed, abs(angle)) == (SETTINGS.turn_speed, 90)


class Room:
    """A 6 x 6 m room with round obstacles, seen and driven like the real rover: late and not exact."""

    def __init__(self, seed):
        rng = self.rng = random.Random(seed)
        things = [(rng.uniform(0.5, 5.5), rng.uniform(0.5, 5.5), rng.uniform(0.08, 0.3)) for _ in range(9)]
        self.things = [t for t in things if math.dist(t[:2], (3, 3)) > 0.8]
        self.x = self.y = 3.0
        self.heading = rng.uniform(0, 2 * math.pi)
        self.real_speed = SETTINGS.full_speed_m_s * rng.gauss(1, 0.12)
        self.real_turn = math.radians(SETTINGS.full_turn_deg_s) * rng.gauss(1, 0.12)
        self.waiting = [(0, 0)] * 3
        self.metres = 0.0

    def ray(self, angle):
        dx, dy = math.cos(angle), math.sin(angle)
        hits = [(6 - self.x) / dx if dx > 0 else -self.x / dx] if abs(dx) > 1e-9 else []
        hits += [(6 - self.y) / dy if dy > 0 else -self.y / dy] if abs(dy) > 1e-9 else []
        for ox, oy, radius in self.things:
            along = (ox - self.x) * dx + (oy - self.y) * dy
            side = along**2 - (ox - self.x) ** 2 - (oy - self.y) ** 2 + radius**2
            if along > 0 and side > 0:
                hits.append(along - math.sqrt(side))
        return min(hits)

    def see(self):
        wrong = self.rng.gauss(1, 0.08)
        points = []
        for i in range(40):
            angle = math.atan((2 * (i + 0.5) / 40 - 1) * math.tan(EDGE))
            seen = self.ray(self.heading + angle) * wrong * self.rng.gauss(1, 0.04)
            if seen * math.cos(angle) < 3:
                points.append((seen * math.cos(angle), seen * math.sin(angle)))
        return np.array(points).reshape(-1, 2)

    def move(self, speed, angle):
        self.waiting.append(wheels(speed, angle))
        forward, turn = self.waiting.pop(0)
        for _ in range(4):
            self.heading += turn / 100 * self.real_turn * TICK / 4
            step = forward / 100 * self.real_speed * TICK / 4
            self.x += step * math.cos(self.heading)
            self.y += step * math.sin(self.heading)
            self.metres += step
            if not 0.12 < self.x < 5.88 or not 0.12 < self.y < 5.88:
                return False
            if any(math.dist((self.x, self.y), t[:2]) < t[2] + 0.12 for t in self.things):
                return False
        return True


def test_drives_around_in_rooms_without_hitting_things():
    crashed, metres = 0, 0.0
    for seed in range(40):
        room, steering = Room(seed), Steering(SETTINGS)
        for i in range(30 * 12):
            speed, angle, _ = steering.decide(room.see(), 100 + i * TICK)
            if not room.move(speed, angle):
                crashed += 1
                break
        metres += room.metres
    assert crashed <= 3
    assert metres / 40 > 2
