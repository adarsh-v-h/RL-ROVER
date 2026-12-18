import http.client
import logging
import socket
import threading
import time
from collections.abc import Callable
from urllib.parse import urlsplit

from app.types import Image

log = logging.getLogger(__name__)

MAX_JPEG_BYTES = 1_000_000
MAX_LINE_BYTES = 1024
MAX_HEADER_LINES = 32
CONNECT_TIMEOUT_S = 1.0
RETRY_PAUSE_S = 0.2
JOIN_TIMEOUT_S = 2.0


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
            self._thread.join(JOIN_TIMEOUT_S)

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
            except (OSError, http.client.HTTPException, _BadStream, ValueError):
                pass
            self._stopped.wait(RETRY_PAUSE_S)

    def _read_stream(self) -> None:
        connection = http.client.HTTPConnection(self._host, self._port, timeout=CONNECT_TIMEOUT_S)
        try:
            connection.connect()
            sock = connection.sock
            with self._lock:
                if self._stopped.is_set():
                    return
                self._sock = sock
            connection.request("GET", self._path)
            response = connection.getresponse()
            if response.status != 200:
                raise _BadStream
            while True:
                self._read_image(response, sock)
        finally:
            with self._lock:
                self._sock = None
            connection.close()

    def _line(self, stream, sock: socket.socket, deadline: float) -> bytes:
        sock.settimeout(max(0.01, deadline - time.monotonic()))
        line = stream.readline(MAX_LINE_BYTES + 1)
        if not line.endswith(b"\n") or len(line) > MAX_LINE_BYTES:
            raise _BadStream
        return line.strip()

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
                log.exception("an image receiver failed")
