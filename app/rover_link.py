import logging
import math
import threading
import time
from dataclasses import dataclass

from app.rover_http import HttpTransport
from app.rover_websocket import WebSocketTransport
from app.settings import Settings
from app.types import Command, Decision, Result, Sent, ShadowAnswer

log = logging.getLogger(__name__)

STOP_JOIN_S = 0.3


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _power(percent: float, settings: Settings) -> int:
    if percent == 0:
        return 0
    span = settings.max_power - settings.min_power
    power = round(settings.min_power + span * min(abs(percent), 100) / 100)
    return power if percent > 0 else -power


def to_power(command: Command, settings: Settings) -> tuple[int, int]:
    speed, angle = command.speed, command.angle
    if command.stop or not (_is_number(speed) and _is_number(angle)):
        return 0, 0
    speed = max(-100.0, min(100.0, speed))
    angle = max(-90.0, min(90.0, angle))
    inner = speed * (90 - 2 * abs(angle)) / 90
    left, right = (speed, inner) if angle >= 0 else (inner, speed)
    left, right = _power(left, settings), _power(right, settings)
    if settings.swap_sides:
        left, right = right, left
    return left * settings.forward_sign, right * settings.forward_sign


@dataclass
class _Open:
    decision: Decision
    sent_at: float
    started: float
    left: int
    right: int


class RoverLink:
    def __init__(self, settings: Settings, on_sent, on_shadow, on_motors, now=time.time) -> None:
        self._settings = settings
        self._on_sent = on_sent
        self._on_shadow = on_shadow
        self._on_motors = on_motors
        self._now = now
        self._lock = threading.Lock()
        self._settled = threading.Condition(self._lock)
        self._wake = threading.Event()
        self._closing = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._newest: Decision | None = None
        self._received = 0.0
        self._pending: dict[int, _Open] = {}
        self._seq = 0
        self._last_was_stop = False
        self._connected = False
        self._stopped = False
        transport = HttpTransport if settings.rover_protocol == "http" else WebSocketTransport
        self._transport = transport(settings, self)

    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def timeout_ms(self) -> int | None:
        return self._transport.timeout_ms

    def start(self) -> None:
        self._transport.start()
        self._thread.start()

    def send(self, decision: Decision) -> None:
        with self._lock:
            self._newest = decision
            self._received = time.monotonic()
            urgent = decision.command.stop and not self._last_was_stop
        if urgent:
            self._wake.set()

    def stop(self) -> None:
        with self._lock:
            if self._stopped:
                return
            self._stopped = True
            newest = self._newest
        self._closing.set()
        self._wake.set()
        if self._thread.ident is not None:
            self._thread.join(STOP_JOIN_S)
        if newest is not None:
            self._issue(self._stop_decision(newest, "link_stopped"))
            with self._settled:
                self._settled.wait_for(lambda: not self._pending, self._settings.reply_timeout_s)
        self._transport.stop()
        self.lost()

    def reply(self, seq: int, accepted: bool, left: int | None, right: int | None) -> None:
        with self._settled:
            entry = self._pending.get(seq)
            if entry is None or self._expired(entry):
                return
            del self._pending[seq]
            self._connected = True
            self._settled.notify_all()
        result = "accepted" if accepted else "refused"
        self._finish(entry, result, self._now(), left, right)

    def motors(self, left: int, right: int, by: str) -> None:
        settings = self._settings
        left, right = left * settings.forward_sign, right * settings.forward_sign
        if settings.swap_sides:
            left, right = right, left
        self._call(self._on_motors, left, right, by)

    def shadow(self, image, decision, scores, confidence) -> None:
        answer = ShadowAnswer(self._now(), decision, *scores, confidence, image)
        self._call(self._on_shadow, answer)

    def lost(self) -> None:
        with self._settled:
            lost = list(self._pending.values())
            self._pending.clear()
            self._connected = False
            self._settled.notify_all()
        for entry in lost:
            self._finish(entry, "no_reply")

    def _run(self) -> None:
        while not self._closing.is_set():
            self._wake.wait(self._settings.command_interval_s)
            self._wake.clear()
            if not self._closing.is_set():
                self._tick()

    def _tick(self) -> None:
        wanted = self._wanted()
        with self._settled:
            expired = [seq for seq, entry in self._pending.items() if self._expired(entry)]
            late = [self._pending.pop(seq) for seq in expired]
            if late:
                self._connected = False
            urgent = wanted is not None and wanted.command.stop
            free = not self._pending or (urgent and not self._stop_open())
        for entry in late:
            self._finish(entry, "no_reply")
        if wanted is not None and free:
            self._issue(wanted)

    def _stop_open(self) -> bool:
        return any(entry.decision.command.stop for entry in self._pending.values())

    def _expired(self, entry: _Open) -> bool:
        return time.monotonic() - entry.started >= self._settings.reply_timeout_s

    def _wanted(self) -> Decision | None:
        with self._lock:
            newest, received = self._newest, self._received
        if newest is None:
            return None
        if time.monotonic() - received > self._settings.decision_life_s:
            return self._stop_decision(newest, "program_silent")
        return newest

    @staticmethod
    def _stop_decision(newest: Decision, reason: str) -> Decision:
        return Decision(Command(0.0, 0.0, True), newest.mode, "controller", reason)

    def _issue(self, decision: Decision) -> None:
        left, right = to_power(decision.command, self._settings)
        entry = _Open(decision, self._now(), time.monotonic(), left, right)
        with self._lock:
            self._seq += 1
            seq = self._seq
            self._pending[seq] = entry
            self._last_was_stop = decision.command.stop
        if self._transport.send(seq, decision.command.stop, left, right):
            return
        with self._lock:
            gone = self._pending.pop(seq, None)
            self._connected = False
        if gone is not None:
            self._finish(gone, "no_reply")

    def _finish(self, entry: _Open, result: Result, replied_at=None, left=None, right=None) -> None:
        sent = Sent(entry.decision, entry.sent_at, entry.left, entry.right, result, replied_at, left, right)
        self._call(self._on_sent, sent)

    @staticmethod
    def _call(listener, *args) -> None:
        try:
            listener(*args)
        except Exception:
            log.exception("rover link listener failed")
