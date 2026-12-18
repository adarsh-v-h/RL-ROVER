import time
from collections.abc import Callable


def _seconds() -> Callable[[], float]:
    for name in ("CLOCK_BOOTTIME", "CLOCK_MONOTONIC"):
        if hasattr(time, name):
            clock = getattr(time, name)
            return lambda: time.clock_gettime(clock)
    return time.monotonic


def steady_clock() -> Callable[[], float]:
    seconds = _seconds()
    start = time.time() - seconds()
    return lambda: start + seconds()
