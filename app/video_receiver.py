import socket
import threading
import time
from collections.abc import Callable
from urllib.parse import urlsplit

from app.types import Image

MAX_JPEG_BYTES = 1_000_000
MAX_LINE_BYTES = 1024
MAX_HEADER_LINES = 32
CONNECT_TIMEOUT_S = 1.0
RETRY_PAUSE_S = 0.2


class _BadStream(Exception):
    pass


class VideoReceiver:
    def __init__(
        self,
        url: str,
        on_image: Callable[[Image], None],
        now: Callable[[], float] = time.time,
        silence_s: float = 1.0,
    ) -> None:
        parts = urlsplit(url)
        self._host = parts.hostname or ""
        self._port = parts.port or 80
        self._path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        self._on_image = on_image
        self._now = now
        self._silence_s = silence_s
        self._stopped = threading.Event()
        self._lock = threading.RLock()
        self._sock: socket.socket | None = None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._number = 0
        self._last_camera_number: int | None = None

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        with self._lock:
            self._stopped.set()
            if self._sock is not None:
                self._shutdown(self._sock)
        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(2.0)

    @staticmethod
    def _shutdown(sock: socket.socket) -> None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def _run(self) -> None:
        while not self._stopped.is_set():
            try:
                self._read_stream()
            except (OSError, _BadStream, ValueError):
                pass
            self._stopped.wait(RETRY_PAUSE_S)

    def _read_stream(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        with self._lock:
            if self._stopped.is_set():
                sock.close()
                return
            self._sock = sock
        try:
            sock.settimeout(CONNECT_TIMEOUT_S)
            sock.connect((self._host, self._port))
            request = f"GET {self._path} HTTP/1.1\r\nHost: {self._host}\r\nConnection: close\r\n\r\n"
            sock.sendall(request.encode())
            with sock.makefile("rb") as stream:
                self._expect_ok(stream, sock)
                while True:
                    self._read_image(stream, sock)
        finally:
            with self._lock:
                self._sock = None
            sock.close()

    def _line(self, stream, sock: socket.socket, deadline: float) -> bytes:
        sock.settimeout(max(0.01, deadline - time.monotonic()))
        line = stream.readline(MAX_LINE_BYTES + 1)
        if not line.endswith(b"\n") or len(line) > MAX_LINE_BYTES:
            raise _BadStream
        return line.strip()

    def _expect_ok(self, stream, sock: socket.socket) -> None:
        deadline = time.monotonic() + self._silence_s
        if b" 200" not in self._line(stream, sock, deadline)[:12]:
            raise _BadStream
        while self._line(stream, sock, deadline):
            pass

    def _read_image(self, stream, sock: socket.socket) -> None:
        deadline = time.monotonic() + self._silence_s
        headers: dict[bytes, bytes] = {}
        for _ in range(MAX_HEADER_LINES):
            line = self._line(stream, sock, deadline)
            if not line:
                if headers:
                    break
            elif b":" in line:
                name, _, value = line.partition(b":")
                headers[name.strip().lower()] = value.strip()
        else:
            raise _BadStream
        length = int(headers.get(b"content-length", b"0"))
        if not 0 < length <= MAX_JPEG_BYTES:
            raise _BadStream
        sock.settimeout(max(0.01, deadline - time.monotonic()))
        jpeg = stream.read(length)
        if len(jpeg) != length:
            raise _BadStream
        self._hand_out(jpeg, headers)

    @staticmethod
    def _number_of(value: bytes | None) -> int | None:
        try:
            return int(value) if value is not None else None
        except ValueError:
            return None

    def _hand_out(self, jpeg: bytes, headers: dict[bytes, bytes]) -> None:
        camera_number = self._number_of(headers.get(b"x-image-number"))
        captured_ms = self._number_of(headers.get(b"x-captured-ms"))
        with self._lock:
            if self._stopped.is_set():
                return
            repeat = camera_number is not None and camera_number == self._last_camera_number
            self._last_camera_number = camera_number
            if repeat:
                return
            self._number += 1
            image = Image(self._number, self._now(), jpeg, camera_number, captured_ms)
            try:
                self._on_image(image)
            except Exception:
                pass
