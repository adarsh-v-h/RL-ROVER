import math

import numpy as np

from app.settings import Settings

LINE_HEIGHT = 0.75
FIT_ROWS = (0.72, 0.98)
FIT_COLUMNS = (0.2, 0.8)
FIT_STEPS = 100
MAX_FIT_ERROR = 0.05
NEAREST_M = 0.05
FARTHEST_M = 10.0
OBSTACLE_PART_OF_FLOOR = 0.8
OBSTACLE_LIMIT_M = 3.0
ABOVE_HORIZON = 0.12
LOWEST_ROW = 0.93
STRIPS = 40
STRIP_PERCENT = 3


def _middles(count: int) -> np.ndarray:
    return (np.arange(count) + 0.5) / count


def _between(places: np.ndarray, low: float, high: float) -> np.ndarray:
    return (places >= low) & (places <= high)


def _slope_of_error(scale: float, near: np.ndarray, inverse: np.ndarray) -> float:
    """How the least sum of absolute errors changes with the scale, when the shift is the best one."""
    order = np.argsort(inverse - scale * near)
    half = len(near) // 2
    return near[order[:half]].sum() - near[order[-half:]].sum()


def _fit(near: np.ndarray, inverse: np.ndarray) -> tuple[float, float] | None:
    """Scale and shift with the least sum of absolute errors, or None when the scale is not above 0."""
    if len(near) < 2 or np.ptp(near) == 0 or _slope_of_error(0.0, near, inverse) >= 0:
        return None
    low, high = 0.0, np.ptp(inverse) / np.ptp(near)
    while _slope_of_error(high, near, inverse) < 0:
        low, high = high, 2 * high
    for _ in range(FIT_STEPS):
        scale = (low + high) / 2
        if _slope_of_error(scale, near, inverse) < 0:
            low = scale
        else:
            high = scale
    return high, np.median(inverse - high * near)


class Floor:
    def __init__(self, settings: Settings) -> None:
        at_bottom, at_line = 1 / settings.floor_bottom_m, 1 / settings.floor_line_m
        self._at_bottom = at_bottom
        self._per_height = (at_bottom - at_line) / (1 - LINE_HEIGHT)
        self._horizon = 1 - at_bottom / self._per_height
        places = 2 * _middles(STRIPS) - 1
        self._sideways = places * math.tan(math.radians(settings.camera_view_deg) / 2)

    def points(self, near: np.ndarray) -> np.ndarray | None:
        if not np.isfinite(near).all():
            return None
        heights = _middles(near.shape[0])
        inverse_floor = self._at_bottom + self._per_height * (heights - 1)
        fitted = self._fit_floor(near, heights, inverse_floor)
        if fitted is None:
            return None
        scale, shift = fitted
        rows = _between(heights, self._horizon - ABOVE_HORIZON, LOWEST_ROW)
        inverse = scale * near[rows].astype(float) + shift
        distance = 1 / np.clip(inverse, 1 / FARTHEST_M, 1 / NEAREST_M)
        return self._obstacles(distance, inverse_floor[rows])

    def _fit_floor(self, near, heights, inverse_floor) -> tuple[float, float] | None:
        rows = _between(heights, *FIT_ROWS) & (inverse_floor > 0)
        columns = _between(_middles(near.shape[1]), *FIT_COLUMNS)
        if not rows.any() or not columns.any():
            return None
        seen = np.median(near[rows][:, columns].astype(float), axis=1)
        known = inverse_floor[rows]
        fitted = _fit(seen, known)
        if fitted is None:
            return None
        scale, shift = fitted
        error = np.median(np.abs(scale * seen + shift - known) / known)
        return fitted if error <= MAX_FIT_ERROR else None

    def _obstacles(self, distance: np.ndarray, inverse_floor: np.ndarray) -> np.ndarray:
        limit = np.full(len(inverse_floor), OBSTACLE_LIMIT_M)
        has_floor = inverse_floor > 0
        limit[has_floor] = OBSTACLE_PART_OF_FLOOR / inverse_floor[has_floor]
        distance = np.where(distance < limit[:, None], distance, np.inf)
        edges = np.arange(STRIPS + 1) * distance.shape[1] // STRIPS
        found = []
        for sideways, left, right in zip(self._sideways, edges[:-1], edges[1:], strict=True):
            strip = distance[:, left:right].ravel()
            if strip.size == 0 or 100 * np.isfinite(strip).sum() < STRIP_PERCENT * strip.size:
                continue
            place = STRIP_PERCENT * (strip.size - 1) // 100
            x = np.partition(strip, place)[place]
            if x < OBSTACLE_LIMIT_M:
                found.append((x, x * sideways))
        return np.array(found).reshape(-1, 2)
