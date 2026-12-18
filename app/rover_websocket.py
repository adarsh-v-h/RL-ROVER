import json
import math
import socket
import threading
import time
from typing import get_args

from websockets.exceptions import ConnectionClosed, WebSocketException
from websockets.sync.client import connect

from app.types import ShadowDecision

CONNECT_TIMEOUT_S = 1.0
RETRY_PAUSE_S = 0.2
CLOSE_TIMEOUT_S = 0.2
JOIN_TIMEOUT_S = 1.3
WATCH_S = 0.1
SILENCE_LIMIT_S = 1.0
SHADOW_DECISIONS = get_args(ShadowDecision)


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


class WebSocketTransport:
    def __init__(self, settings, events) -> None:
        self._url = settings.rover_ws_url
        self._events = events
        self._closing = threading.Event()
        self._ws = None
        self._silent_since: float | None = None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self.timeout_ms: int | None = None

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._closing.set()
        ws = self._ws
        if ws is not None:
            ws.close()
        if self._thread.ident is not None:
            self._thread.join(JOIN_TIMEOUT_S)

    def send(self, seq: int, stop: bool, left: int, right: int) -> bool:
        ws = self._ws
        if ws is None:
            return False
        if self._silent_since is None:
            self._silent_since = time.monotonic()
        message = {"seq": seq, "stop": stop, "left": left, "right": right}
        try:
            ws.send(json.dumps(message, separators=(",", ":")))
        except (ConnectionClosed, OSError):
            return False
        return True

    def _run(self) -> None:
        while not self._closing.is_set():
            try:
                with connect(
                    self._url,
                    open_timeout=CONNECT_TIMEOUT_S,
                    close_timeout=CLOSE_TIMEOUT_S,
                    compression=None,
                    ping_interval=None,
                    proxy=None,
                ) as ws:
                    self._read(ws)
            except (OSError, WebSocketException):
                pass
            self._closing.wait(RETRY_PAUSE_S)

    def _read(self, ws) -> None:
        self._ws = ws
        self._silent_since = None
        try:
            while not self._closing.is_set():
                try:
                    raw = ws.recv(timeout=WATCH_S)
                except TimeoutError:
                    if self._rover_silent():
                        self._drop(ws)
                        return
                    continue
                self._silent_since = None
                self._handle(raw)
        except ConnectionClosed:
            pass
        finally:
            self._ws = None
            self.timeout_ms = None
            self._events.lost()

    def _rover_silent(self) -> bool:
        since = self._silent_since
        return since is not None and time.monotonic() - since >= SILENCE_LIMIT_S

    @staticmethod
    def _drop(ws) -> None:
        try:
            ws.socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def _handle(self, raw) -> None:
        try:
            message = json.loads(raw)
        except ValueError:
            return
        if not isinstance(message, dict):
            return
        kind = message.get("type")
        if kind == "hello":
            if _is_int(message.get("timeout_ms")):
                self.timeout_ms = message["timeout_ms"]
        elif kind == "motors":
            self._handle_motors(message)
        elif kind == "shadow":
            self._handle_shadow(message)

    def _handle_motors(self, message: dict) -> None:
        seq, left, right = message.get("seq"), message.get("left"), message.get("right")
        by = message.get("by")
        if seq is None:
            if _is_int(left) and _is_int(right) and isinstance(by, str):
                self._events.motors(left, right, by)
        elif _is_int(seq):
            accepted = by == "laptop"
            self._events.reply(
                seq,
                accepted,
                left if _is_int(left) else None,
                right if _is_int(right) else None,
            )

    def _handle_shadow(self, message: dict) -> None:
        image, decision = message.get("image"), message.get("decision")
        scores, confidence = message.get("scores"), message.get("confidence")
        if (
            (image is None or _is_int(image))
            and decision in SHADOW_DECISIONS
            and isinstance(scores, list)
            and len(scores) == 3
            and all(_is_number(score) for score in scores)
            and _is_number(confidence)
        ):
            self._events.shadow(image, decision, scores, confidence)
