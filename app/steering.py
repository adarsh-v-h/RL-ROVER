import math

import numpy as np

from app.settings import Settings

REMEMBERED_S = 2.0
LONGEST_GAP_S = 1.0
SIDE_DIRECTIONS = 20
FARTHEST_M = 3.0
BEHIND_M = 0.02
OPEN_ENOUGH_M = 0.5
OPEN_AGAIN_M = 0.9
COST_OF_ANGLE = 0.12
COST_OF_CHANGE = 0.15
PART_OF_THE_WAY = 0.35
STANDSTILL_M = 0.35
FULL_SPEED_AFTER_M = 1.15


class Steering:
    def __init__(self, settings: Settings) -> None:
        self._max_speed = settings.auto_max_speed
        self._turn_speed = min(settings.turn_speed, settings.auto_max_speed)
        self._full_speed_m_s = settings.full_speed_m_s
        self._full_turn_deg_s = settings.full_turn_deg_s
        self._camera_ahead_m = settings.camera_ahead_m
        self._half_path_m = settings.rover_width_m / 2 + settings.side_margin_m
        self._edge = settings.camera_view_deg / 2
        steps = np.arange(-SIDE_DIRECTIONS, SIDE_DIRECTIONS + 1)
        self._directions = self._edge * steps / SIDE_DIRECTIONS
        self._cos = np.cos(np.radians(self._directions))
        self._sin = np.sin(np.radians(self._directions))
        self.reset()

    def reset(self) -> None:
        self._at: float | None = None
        self._points = np.empty((0, 2))
        self._seen_at = np.empty(0)
        self._steering = 0.0
        self._blocked_side = 0
        self._forward = 0.0
        self._turn = 0.0

    def decide(self, points: np.ndarray | None, at: float) -> tuple[float, float, bool]:
        if self._at is not None and not 0 <= at - self._at <= LONGEST_GAP_S:
            self.reset()
        if self._at is not None:
            self._move(at - self._at)
        self._at = at
        self._remember(points, at)
        distances = self._open_distances()
        self._blocked_side = self._side_when_blocked(distances, points is not None)
        if self._blocked_side:
            self._steering = 0.0
            self._forward, self._turn = 0.0, float(self._blocked_side * self._turn_speed)
            return float(self._turn_speed), 90.0 * self._blocked_side, True
        self._steer(distances)
        speed = self._forward + abs(self._turn)
        angle = max(-90.0, min(90.0, 90 * self._turn / speed)) if speed else 0.0
        return speed, angle, False

    def _move(self, seconds: float) -> None:
        driven = self._forward / 100 * self._full_speed_m_s * seconds
        turned = math.radians(self._turn / 100 * self._full_turn_deg_s * seconds)
        x = self._points[:, 0] + self._camera_ahead_m - driven
        y = self._points[:, 1]
        ahead = x * math.cos(turned) + y * math.sin(turned) - self._camera_ahead_m
        right = y * math.cos(turned) - x * math.sin(turned)
        self._points = np.column_stack((ahead, right))

    def _remember(self, points: np.ndarray | None, at: float) -> None:
        recent = at - self._seen_at <= REMEMBERED_S
        self._points, self._seen_at = self._points[recent], self._seen_at[recent]
        if points is not None:
            self._points = np.concatenate((self._points, points))
            self._seen_at = np.concatenate((self._seen_at, np.full(len(points), at)))

    def _open_distances(self) -> np.ndarray:
        x, y = self._points[:, :1], self._points[:, 1:]
        along = x * self._cos + y * self._sin
        sideways = np.abs(y * self._cos - x * self._sin)
        in_the_way = (sideways < self._half_path_m) & (along >= -BEHIND_M)
        return np.where(in_the_way, along, FARTHEST_M).min(axis=0, initial=FARTHEST_M)

    def _side_when_blocked(self, distances: np.ndarray, floor_seen: bool) -> int:
        """-1 for left, 1 for right, 0 when the rover is not blocked."""
        if self._blocked_side:
            free = floor_seen and distances[SIDE_DIRECTIONS] > OPEN_AGAIN_M
            return 0 if free else self._blocked_side
        if floor_seen and distances.max() >= OPEN_ENOUGH_M:
            return 0
        left = distances[:SIDE_DIRECTIONS].mean()
        right = distances[SIDE_DIRECTIONS + 1 :].mean()
        return 1 if right > left or math.isclose(left, right) else -1

    def _steer(self, distances: np.ndarray) -> None:
        score = (
            distances / FARTHEST_M
            - COST_OF_ANGLE * np.abs(self._directions) / self._edge
            - COST_OF_CHANGE * np.abs(self._directions - self._steering) / self._edge
        )
        best = np.argmax(np.where(distances >= OPEN_ENOUGH_M, score, -np.inf))
        self._steering += PART_OF_THE_WAY * float(self._directions[best] - self._steering)
        self._turn = self._turn_speed * self._steering / self._edge
        distance = float(np.interp(self._steering, self._directions, distances))
        part = max(0.0, min(1.0, (distance - STANDSTILL_M) / FULL_SPEED_AFTER_M))
        self._forward = min(self._max_speed * part, self._max_speed - abs(self._turn))
