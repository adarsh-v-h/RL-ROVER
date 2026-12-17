import math
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace

from app.settings import Settings
from app.types import Command, Decision, Drop, Lost, Mode, ModelAnswer, Sent

ROVER_SILENCE_S = 0.3
ROUNDING_S = 1e-5
STOP = Command(0, 0, True)
DROP_STOPS = ("rover_silent", "image_too_old", "repeated_drops")


def _over(seconds: float, limit_s: float) -> bool:
    return seconds > limit_s + ROUNDING_S


def _cut(value: float, low: float, high: float) -> float:
    return max(low, min(high, value)) if math.isfinite(value) else 0


@dataclass(frozen=True)
class State:
    mode: Mode
    reason: str
    video_ok: bool
    rover_ok: bool
    speed: float = 0


@dataclass
class _Problem:
    reason: str
    begins_s: float
    since: float = 0.0

    def is_on(self, now: float) -> bool:
        return _over(now - self.since, self.begins_s)


class _Problems:
    """The problems of the mode that is active, in the order in which they decide."""

    def __init__(self, settings: Settings) -> None:
        self._restart_limit_s = settings.restart_limit_s
        self._window_s = settings.drop_window_s
        self.page = _Problem("page_silent", settings.page_silence_s)
        self.rover = _Problem("rover_silent", ROVER_SILENCE_S)
        self.image = _Problem("image_too_old", settings.max_image_age_s)
        self._watched: list[_Problem] = []
        self._ended: list[tuple[float, float]] = []

    def restart(self, mode: Mode, now: float) -> None:
        self._watched = [self.page, self.rover]
        if mode == "auto":
            self._watched.append(self.image)
        for problem in self._watched:
            problem.since = now
        self._ended = []

    def good(self, problem: _Problem, since: float, ended_at: float, now: float) -> None:
        if since <= problem.since:
            return
        if problem.is_on(now):
            self._ended = [span for span in self._ended if span[1] > now - self._window_s]
            self._ended.append((problem.since, ended_at))
        problem.since = since

    def stop_watching_image(self, now: float) -> None:
        self.good(self.image, now, now, now)
        self._watched.remove(self.image)

    def reason(self, now: float) -> str | None:
        return next((p.reason for p in self._watched if p.is_on(now)), None)

    def too_long(self, now: float) -> list[tuple[float, str]]:
        return [
            (p.since + max(p.begins_s, self._restart_limit_s), p.reason)
            for p in self._watched
            if p.is_on(now) and _over(now - p.since, self._restart_limit_s)
        ]

    def too_many(self, now: float) -> bool:
        spans = self._ended + [(p.since, now) for p in self._watched if p.is_on(now)]
        total, counted_to = 0.0, now - self._window_s
        for start, end in sorted(spans):
            total += max(0.0, end - max(start, counted_to))
            counted_to = max(counted_to, end)
        return _over(total, self._restart_limit_s)


@dataclass
class _Signal:
    name: Lost
    limit_s: float
    last_good: float | None = None

    def is_lost(self, now: float) -> bool:
        return self.last_good is not None and _over(now - self.last_good, self.limit_s)

    def is_ok(self, now: float) -> bool:
        return self.last_good is not None and not self.is_lost(now)


class _Drops:
    """Lost video and lost commands since the program started, in every mode."""

    def __init__(self, settings: Settings) -> None:
        self.video = _Signal("video", settings.max_image_age_s)
        self.commands = _Signal("commands", ROVER_SILENCE_S)
        self.open: Drop | None = None
        self._opened_at = 0.0

    def watch(self, now: float) -> None:
        lost = [signal for signal in (self.video, self.commands) if signal.is_lost(now)]
        if lost and self.open is None:
            first = min(lost, key=lambda signal: signal.last_good + signal.limit_s)
            self.open = Drop(first.last_good, first.name, "continued")
            self._opened_at = first.last_good + first.limit_s
        if any(signal.name != self.open.lost for signal in lost):
            self.open = replace(self.open, lost="both")

    def mode_stopped(self, at: float) -> None:
        if self.open is not None and at >= self._opened_at:
            self.open = replace(self.open, action="stopped")

    def good(self, signal: _Signal, at: float, now: float) -> Drop | None:
        if signal.last_good is None or at > signal.last_good:
            signal.last_good = at
        if self.open is None or self.video.is_lost(now) or self.commands.is_lost(now):
            return None
        ended, self.open = replace(self.open, ended_at=at), None
        return ended


class Controller:
    def __init__(
        self,
        settings: Settings,
        on_drop: Callable[[Drop], None],
        now: Callable[[], float] = time.time,
    ) -> None:
        self._settings = settings
        self._on_drop = on_drop
        self._now = now
        self._lock = threading.Lock()
        self._problems = _Problems(settings)
        self._drops = _Drops(settings)
        self._mode: Mode = "stopped"
        self._stop_reason = "program_start"
        self._chosen_at = 0.0
        self._person = STOP
        self._presses: int | None = None
        self._key_pressed = False
        self._answer: ModelAnswer | None = None
        self._blocked_since: float | None = None
        self._rover_timeout_ms: int | None = None
        self._decided_at = 0.0
        self._closed = False

    def press_stop(self) -> None:
        with self._lock:
            self._stop("stop_pressed", self._catch_up())

    def choose_mode(self, mode: str) -> str | None:
        if mode not in ("manual", "auto"):
            raise ValueError(f"mode: expected manual or auto, got {mode!r}")
        with self._lock:
            now = self._catch_up()
            if mode == self._mode:
                return None
            refusal = self._auto_refusal(now) if mode == "auto" else None
            if refusal is None:
                self._start(mode, now)
            return refusal

    def person(self, speed: float, angle: float, presses: int) -> None:
        with self._lock:
            now = self._catch_up()
            self._problems.good(self._problems.page, now, now, now)
            self._person = Command(_cut(speed, -100, 100), _cut(angle, -90, 90), False)
            before, self._presses = self._presses, presses
            if before is None or presses == before:
                return
            self._key_pressed = presses > before
            if self._key_pressed and self._mode == "auto":
                self._take_over(now)

    def image(self, received_at: float) -> None:
        with self._lock:
            now = self._catch_up()
            ended = self._drops.good(self._drops.video, received_at, now)
        self._report(ended)

    def model(self, answer: ModelAnswer) -> None:
        with self._lock:
            now = self._catch_up()
            if self._mode != "auto" or answer.image_received_at <= self._chosen_at:
                return
            self._problems.good(self._problems.image, answer.image_received_at, answer.answered_at, now)
            self._answer = answer
            if not answer.blocked:
                self._blocked_since = None
            elif self._blocked_since is None:
                self._blocked_since = answer.answered_at

    def sent(self, sent: Sent) -> None:
        ended = None
        with self._lock:
            now = self._catch_up()
            if sent.result == "accepted":
                self._problems.good(self._problems.rover, sent.replied_at, sent.replied_at, now)
                ended = self._drops.good(self._drops.commands, sent.replied_at, now)
            elif sent.result == "refused" and sent.sent_at > self._chosen_at:
                self._stop("rover_refused", now)
        self._report(ended)

    def rover_moved(self, by: str) -> None:
        with self._lock:
            now = self._catch_up()
            if by == "dashboard":
                self._stop("dashboard_stop", now)

    def rover_timeout(self, ms: int | None) -> None:
        with self._lock:
            now = self._catch_up()
            self._rover_timeout_ms = ms
            if self._mode == "auto" and self._rover_timeout_is_long():
                self._stop("rover_timeout_long", now)

    def decide(self) -> Decision:
        with self._lock:
            now = self._catch_up()
            silent_s = now - max(self._decided_at, self._chosen_at)
            if _over(silent_s, self._settings.restart_limit_s):
                self._stop("program_silent", now)
            self._decided_at = now
            return self._decision(now)

    def state(self) -> State:
        with self._lock:
            now = self._catch_up()
            decision = self._decision(now)
            return State(
                decision.mode,
                decision.reason,
                video_ok=self._drops.video.is_ok(now),
                rover_ok=self._drops.commands.is_ok(now),
                speed=decision.command.speed,
            )

    def close(self) -> None:
        with self._lock:
            self._catch_up()
            unfinished = self._drops.open
        self._report(unfinished)
        self._closed = True

    def _report(self, drop: Drop | None) -> None:
        if drop is not None and not self._closed:
            self._on_drop(drop)

    def _catch_up(self) -> float:
        """Applies what time alone has changed. Every call does this first, so rare calls miss nothing."""
        now = self._now()
        self._drops.watch(now)
        if self._mode != "stopped":
            self._stop_if_over_limit(now)
        return now

    def _stop_if_over_limit(self, now: float) -> None:
        over = self._problems.too_long(now)
        blocked_limit_s = self._settings.blocked_limit_s
        if self._blocked_since is not None and _over(now - self._blocked_since, blocked_limit_s):
            over.append((self._blocked_since + blocked_limit_s, "blocked"))
        if over:
            at, reason = min(over, key=lambda stop: stop[0])
            self._stop(reason, at)
        elif self._problems.too_many(now):
            self._stop("repeated_drops", now)

    def _stop(self, reason: str, at: float) -> None:
        if self._mode == "stopped" and reason != "stop_pressed":
            return
        self._mode = "stopped"
        self._stop_reason = reason
        if reason in DROP_STOPS:
            self._drops.mode_stopped(at)

    def _auto_refusal(self, now: float) -> str | None:
        if self._rover_timeout_ms is None:
            return "rover_timeout_unknown"
        if self._rover_timeout_is_long():
            return "rover_timeout_long"
        return None if self._drops.video.is_ok(now) else "no_video"

    def _rover_timeout_is_long(self) -> bool:
        ms = self._rover_timeout_ms
        return ms is not None and ms > self._settings.max_rover_timeout_ms

    def _start(self, mode: Mode, now: float) -> None:
        self._mode = mode
        self._chosen_at = now
        self._key_pressed = False
        self._forget_answers()
        self._problems.restart(mode, now)

    def _take_over(self, now: float) -> None:
        self._mode = "manual"
        self._forget_answers()
        self._problems.stop_watching_image(now)

    def _forget_answers(self) -> None:
        self._answer = None
        self._blocked_since = None

    def _decision(self, now: float) -> Decision:
        if self._mode == "stopped":
            by = "person" if self._stop_reason == "stop_pressed" else "controller"
            return Decision(STOP, "stopped", by, self._stop_reason)
        reason = self._problems.reason(now) or self._waiting_for()
        if reason is not None:
            return Decision(STOP, self._mode, "controller", reason)
        if self._mode == "manual":
            return Decision(self._person, "manual", "person", "normal")
        speed = _cut(self._answer.speed, 0, self._settings.auto_max_speed)
        command = Command(speed, _cut(self._answer.angle, -90, 90), False)
        return Decision(command, "auto", "model", "normal", self._answer.image_number)

    def _waiting_for(self) -> str | None:
        if self._mode == "manual":
            return None if self._key_pressed else "waiting_for_key"
        return "waiting_for_model" if self._answer is None else None
