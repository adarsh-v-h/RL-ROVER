import logging
import threading
import time
from collections.abc import Callable

from app.metres import Floor
from app.settings import Settings
from app.steering import Steering
from app.types import Image, ModelAnswer

log = logging.getLogger(__name__)

STOP_JOIN_S = 1.5


class Model:
    """Locks are taken in the order `_handing_out`, `_changed`; `image()` takes only the second."""

    def __init__(
        self,
        settings: Settings,
        on_answer: Callable[[ModelAnswer], None],
        depth,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._on_answer = on_answer
        self._depth = depth
        self._now = now
        self._floor = Floor(settings)
        self._steering = Steering(settings)
        self._handing_out = threading.RLock()
        self._changed = threading.Condition()
        self._on = False
        self._period = 0
        self._waiting: Image | None = None
        self._stopped = False
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        if self._thread.ident is None:
            return
        with self._changed:
            self._stopped = True
            self._period += 1
            self._changed.notify_all()
        if self._thread is not threading.current_thread():
            self._thread.join(STOP_JOIN_S)

    def active(self, on: bool) -> None:
        with self._handing_out, self._changed:
            if on == self._on:
                return
            self._on = on
            self._period += 1
            self._waiting = None
            if on:
                self._steering.reset()

    def image(self, image: Image) -> None:
        with self._changed:
            if self._on:
                self._waiting = image
                self._changed.notify_all()

    def _run(self) -> None:
        while True:
            with self._changed:
                self._changed.wait_for(lambda: self._stopped or self._waiting is not None)
                if self._stopped:
                    return
                image, self._waiting = self._waiting, None
                period = self._period
            try:
                self._work(image, period)
            except Exception:
                log.exception("image %s gave no answer", image.number)

    def _work(self, image: Image, period: int) -> None:
        started = time.perf_counter()
        points = self._floor.points(self._depth.look(image.jpeg))
        with self._handing_out:
            if period != self._period:
                return
            speed, angle, blocked = self._steering.decide(points, image.received_at)
            took_ms = (time.perf_counter() - started) * 1000
            answer = ModelAnswer(image.number, image.received_at, self._now(), took_ms, speed, angle, blocked)
            try:
                self._on_answer(answer)
            except Exception:
                log.exception("model listener failed")
