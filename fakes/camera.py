import threading
import time
from dataclasses import dataclass

from fakes.server import Connections, Handler, HttpServer

IDLE_S = 2.0
POLL_S = 0.05


@dataclass(frozen=True)
class _Shot:
    number: int
    captured_ms: int
    jpeg: bytes
    epoch: int


class _StreamHandler(Handler):
    def do_GET(self) -> None:
        if self.path != "/stream":
            self.send_error(404)
            return
        self.server.owner.serve_stream(self)


class _LatestHandler(Handler):
    def do_GET(self) -> None:
        if self.path != "/latest":
            self.send_error(404)
            return
        self.server.owner.serve_latest(self)


class FakeCamera:
    def __init__(self, images, fps=25, numbered=True, *, stream_port=0, latest_port=0) -> None:
        self._images = list(images)
        self._period = 1 / fps
        self._numbered = numbered
        self._cond = threading.Condition()
        self._connections = Connections()
        self._stream = HttpServer(stream_port, _StreamHandler, self, self._connections)
        self._latest = HttpServer(latest_port, _LatestHandler, self, self._connections)
        self._clock = threading.Thread(target=self._run_clock)
        self._started = time.monotonic()
        self._epoch = 0
        self._number = 0
        self._shot: _Shot | None = None
        self._last_sent: _Shot | None = None
        self._last_sent_at: float | None = None
        self._paused = False
        self._reader: object | None = None
        self.sent: list[tuple[int, bytes]] = []

    @property
    def stream_url(self) -> str:
        return f"http://127.0.0.1:{self._stream.port}/stream"

    @property
    def latest_url(self) -> str:
        return f"http://127.0.0.1:{self._latest.port}/latest"

    def __enter__(self) -> "FakeCamera":
        self._started = time.monotonic()
        self._stream.start()
        self._latest.start()
        self._clock.start()
        return self

    def __exit__(self, *exc) -> None:
        self._connections.close()
        self._clock.join()
        self._stream.stop()
        self._latest.stop()

    def pause(self) -> None:
        with self._cond:
            self._paused = True

    def resume(self) -> None:
        with self._cond:
            self._paused = False

    def drop_connections(self) -> None:
        self._connections.shutdown_all()

    def restart(self) -> None:
        with self._cond:
            self._epoch += 1
            self._number = 0
            self._shot = None
            self._last_sent = None
            self._last_sent_at = None
            self._started = time.monotonic()
        self._connections.shutdown_all()

    def _run_clock(self) -> None:
        closing = self._connections.closing
        due = time.monotonic() + self._period
        while not closing.wait(max(0.0, due - time.monotonic())):
            self._take()
            due += self._period
            now = time.monotonic()
            if due < now:
                due = now + self._period

    def _take(self) -> None:
        with self._cond:
            if self._paused:
                return
            self._number += 1
            captured_ms = int((time.monotonic() - self._started) * 1000)
            jpeg = self._images[(self._number - 1) % len(self._images)]
            self._shot = _Shot(self._number, captured_ms, jpeg, self._epoch)
            self._cond.notify_all()

    def _headers(self, shot: _Shot) -> list[tuple[str, str]]:
        if not self._numbered:
            return []
        return [("X-Image-Number", str(shot.number)), ("X-Captured-Ms", str(shot.captured_ms))]

    def _take_turn(self, me: object, handler: Handler) -> bool:
        with self._cond:
            while self._reader is not None:
                if self._connections.closing.is_set():
                    return False
                self._cond.wait(POLL_S)
                if self._reader is not None and handler.peer_closed():
                    return False
            self._reader = me
            return True

    def _give_up_turn(self) -> None:
        with self._cond:
            self._reader = None
            self._cond.notify_all()

    def _next_shot(self, handler: Handler, last: int) -> _Shot | None:
        with self._cond:
            while not self._connections.closing.is_set():
                if self._shot is not None and self._shot.number != last:
                    return self._shot
                self._cond.wait(POLL_S)
                if handler.peer_closed():
                    return None
        return None

    def _mark_sent(self, shot: _Shot) -> None:
        with self._cond:
            if shot.epoch == self._epoch:
                self.sent.append((shot.number, shot.jpeg))
                self._last_sent = shot
                self._last_sent_at = time.monotonic()

    def serve_stream(self, handler: Handler) -> None:
        me = object()
        if not self._take_turn(me, handler):
            return
        try:
            handler.protocol_version = "HTTP/1.1"
            handler.close_connection = True
            handler.send_response(200)
            handler.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            handler.send_header("Transfer-Encoding", "chunked")
            handler.end_headers()
            with self._cond:
                last = self._number
            while (shot := self._next_shot(handler, last)) is not None:
                head = f"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: {len(shot.jpeg)}\r\n"
                head += "".join(f"{name}: {value}\r\n" for name, value in self._headers(shot))
                for chunk in (head.encode() + b"\r\n", shot.jpeg, b"\r\n"):
                    handler.wfile.write(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n")
                self._mark_sent(shot)
                last = shot.number
        finally:
            self._give_up_turn()

    def serve_latest(self, handler: Handler) -> None:
        with self._cond:
            since = self._last_sent_at if self._last_sent_at is not None else self._started
            idle = time.monotonic() - since >= IDLE_S
            shot = self._shot if idle else self._last_sent
        if shot is None:
            handler.reply(503)
        else:
            handler.reply(200, shot.jpeg, "image/jpeg", self._headers(shot))
