import json
import queue
import socket
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlsplit

from websockets.exceptions import ConnectionClosed
from websockets.sync.server import ServerConnection, serve

from fakes.server import HOST, Connections, Handler, HttpServer, shutdown_socket

HOLD_S = 0.5
WATCH_S = 0.01
POWER = range(-255, 256)


def _dumps(message: dict) -> str:
    return json.dumps(message, separators=(",", ":"))


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _parse_command(raw) -> tuple[int, bool, int, int] | None:
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    seq, stop, left, right = (data.get(key) for key in ("seq", "stop", "left", "right"))
    if _is_int(seq) and isinstance(stop, bool) and _is_int(left) and _is_int(right):
        if left in POWER and right in POWER:
            return seq, stop, left, right
    return None


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


@dataclass
class _Link:
    conn: ServerConnection
    outbox: queue.Queue = field(default_factory=queue.Queue)


class _Handler(Handler):
    def do_GET(self) -> None:
        url = urlsplit(self.path)
        if url.path != "/api/drive":
            self.send_error(404)
            return
        query = parse_qs(url.query)
        try:
            left, right = (int(query[key][0]) for key in ("l", "r"))
        except (KeyError, ValueError):
            self.send_error(400)
            return
        if left not in POWER or right not in POWER:
            self.send_error(400)
            return
        answer = self.server.owner.http_drive(left, right)
        self._answer(answer)

    def do_POST(self) -> None:
        if self.path != "/auto/stop":
            self.send_error(404)
            return
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self._answer(self.server.owner.http_auto_stop())

    def _answer(self, answer: dict | None) -> None:
        if answer is not None:
            self.reply(200, _dumps(answer).encode())
            return
        closing = self.server.connections.closing
        while not closing.wait(0.05) and not self.peer_closed():
            pass


class FakeRover:
    def __init__(self, timeout_ms=300, websocket=True, *, http_port=0, ws_port=0) -> None:
        self._timeout_s = timeout_ms / 1000
        self._timeout_ms = timeout_ms
        self._lock = threading.Lock()
        self._connections = Connections()
        self._http = HttpServer(http_port, _Handler, self, self._connections)
        self._ws = None
        if websocket:
            sock = socket.create_server((HOST, ws_port))
            self._ws_port = sock.getsockname()[1]
            self._ws = serve(self._on_connect, sock=sock, compression=None, ping_interval=None)
            self._ws.handler = self._tracked(self._ws.handler)
            self._ws_thread = threading.Thread(target=self._ws.serve_forever)
        else:
            self._ws_port = ws_port or _free_port()
        self._watcher = threading.Thread(target=self._watch)
        self._motors = (0, 0, "start")
        self._last_valid = time.monotonic()
        self._hold_until = 0.0
        self._silent = False
        self._refusing = False
        self._link: _Link | None = None
        self.received: list[tuple[float, int, int, bool]] = []

    @property
    def http_url(self) -> str:
        return f"http://{HOST}:{self._http.port}"

    @property
    def ws_url(self) -> str:
        return f"ws://{HOST}:{self._ws_port}/"

    @property
    def motors(self) -> tuple[int, int, str]:
        return self._motors

    def __enter__(self) -> "FakeRover":
        self._last_valid = time.monotonic()
        self._http.start()
        if self._ws is not None:
            self._ws_thread.start()
        self._watcher.start()
        return self

    def __exit__(self, *exc) -> None:
        self._connections.close()
        self._watcher.join()
        self._http.stop()
        if self._ws is not None:
            self._ws.shutdown(close_connections=False)
            self._ws_thread.join()

    def go_silent(self) -> None:
        with self._lock:
            self._silent = True

    def speak(self) -> None:
        with self._lock:
            self._silent = False

    def refuse(self, on: bool) -> None:
        with self._lock:
            self._refusing = on

    def drop_connections(self) -> None:
        with self._lock:
            link = self._link
        if link is not None:
            shutdown_socket(link.conn.socket)

    def dashboard_stop(self) -> None:
        with self._lock:
            self._hold_until = time.monotonic() + HOLD_S
            self._motors = (0, 0, "dashboard")
            self._send({"type": "motors", "seq": None, "left": 0, "right": 0, "by": "dashboard"})

    def send_shadow(self, image, decision, scores, confidence) -> None:
        message = {
            "type": "shadow",
            "image": image,
            "decision": decision,
            "scores": list(scores),
            "confidence": confidence,
        }
        with self._lock:
            self._send(message)

    def http_drive(self, left: int, right: int) -> dict | None:
        with self._lock:
            if self._silent:
                return None
            refusing = self._refusing
            motors = self._accept(left, right, False, refusing)
        if refusing:
            return {"ok": False}
        return {"ok": True, "left": motors[0], "right": motors[1]}

    def http_auto_stop(self) -> dict | None:
        with self._lock:
            if self._silent:
                return None
            self._refusing = False
        return {"ok": True}

    def _accept(self, left: int, right: int, stop: bool, refuse: bool = False) -> tuple[int, int, str]:
        now = time.monotonic()
        self.received.append((now, left, right, stop))
        self._last_valid = now
        if now < self._hold_until:
            self._motors = (0, 0, "dashboard")
        elif stop or refuse:
            self._motors = (0, 0, "laptop")
        else:
            self._motors = (left, right, "laptop")
        return self._motors

    def _send(self, message: dict) -> None:
        if not self._silent and self._link is not None:
            self._link.outbox.put(_dumps(message))

    def _watch(self) -> None:
        while not self._connections.closing.wait(WATCH_S):
            with self._lock:
                running = self._motors[:2] != (0, 0)
                if running and time.monotonic() - self._last_valid >= self._timeout_s:
                    self._motors = (0, 0, "timeout")
                    self._send({"type": "motors", "seq": None, "left": 0, "right": 0, "by": "timeout"})

    def _tracked(self, handler):
        def run(sock, address):
            self._connections.track(sock)
            try:
                handler(sock, address)
            finally:
                self._connections.release(sock)

        return run

    def _on_connect(self, conn: ServerConnection) -> None:
        link = _Link(conn)
        with self._lock:
            old, self._link = self._link, link
            self._send({"type": "hello", "timeout_ms": self._timeout_ms})
        if old is not None:
            shutdown_socket(old.conn.socket)
        writer = threading.Thread(target=self._write, args=(link,))
        writer.start()
        try:
            for raw in conn:
                self._on_message(link, raw)
        except ConnectionClosed:
            pass
        finally:
            with self._lock:
                if self._link is link:
                    self._link = None
            shutdown_socket(conn.socket)
            link.outbox.put(None)
            writer.join()

    def _write(self, link: _Link) -> None:
        while (message := link.outbox.get()) is not None:
            try:
                link.conn.send(message)
            except ConnectionClosed:
                return

    def _on_message(self, link: _Link, raw) -> None:
        command = _parse_command(raw)
        if command is None:
            return
        seq, stop, left, right = command
        with self._lock:
            if self._silent:
                return
            left, right, by = self._accept(left, right, stop)
            link.outbox.put(_dumps({"type": "motors", "seq": seq, "left": left, "right": right, "by": by}))
