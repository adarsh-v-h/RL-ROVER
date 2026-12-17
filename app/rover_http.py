import json
import threading
import time
from http.client import HTTPConnection, HTTPException
from urllib.parse import urlsplit

JOIN_TIMEOUT_S = 1.0


class HttpTransport:
    timeout_ms = None

    def __init__(self, settings, events) -> None:
        url = urlsplit(settings.rover_http_url)
        self._host, self._port = url.hostname, url.port or 80
        self._timeout = settings.reply_timeout_s
        self._events = events
        self._lock = threading.Lock()
        self._stops = 0
        self._threads: set[threading.Thread] = set()

    def start(self) -> None:
        self._spawn(self._auto_stop)

    def stop(self) -> None:
        deadline = time.monotonic() + JOIN_TIMEOUT_S
        with self._lock:
            threads = list(self._threads)
        for thread in threads:
            thread.join(max(0.0, deadline - time.monotonic()))

    def send(self, seq: int, stop: bool, left: int, right: int) -> bool:
        if stop:
            with self._lock:
                self._stops += 1
        self._spawn(self._drive, seq, stop, left, right, self._stops)
        return True

    def _spawn(self, target, *args) -> None:
        thread = threading.Thread(target=self._guarded, args=(target, *args), daemon=True)
        with self._lock:
            self._threads.add(thread)
        thread.start()

    def _guarded(self, target, *args) -> None:
        try:
            target(*args)
        finally:
            with self._lock:
                self._threads.discard(threading.current_thread())

    def _drive(self, seq: int, stop: bool, left: int, right: int, stops: int) -> None:
        answer = self._request("GET", f"/api/drive?l={left}&r={right}", None if stop else stops)
        if not isinstance(answer, dict) or not isinstance(answer.get("ok"), bool):
            return
        reply_left, reply_right = answer.get("left"), answer.get("right")
        self._events.reply(
            seq,
            answer["ok"],
            reply_left if isinstance(reply_left, int) else None,
            reply_right if isinstance(reply_right, int) else None,
        )
        if not answer["ok"]:
            self._auto_stop()

    def _auto_stop(self) -> None:
        self._request("POST", "/auto/stop", None)

    def _request(self, method: str, path: str, valid_stops: int | None):
        connection = HTTPConnection(self._host, self._port, timeout=self._timeout)
        try:
            connection.connect()
            with self._lock:
                if valid_stops is not None and valid_stops != self._stops:
                    return None
                connection.request(method, path, headers={"Connection": "close"})
            return json.loads(connection.getresponse().read())
        except (OSError, HTTPException, ValueError):
            return None
        finally:
            connection.close()
