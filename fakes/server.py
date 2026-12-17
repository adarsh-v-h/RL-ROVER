import select
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"


def peer_closed(sock: socket.socket) -> bool:
    try:
        if not select.select([sock], [], [], 0)[0]:
            return False
        return sock.recv(1, socket.MSG_PEEK) == b""
    except (OSError, ValueError):
        return True


def shutdown_socket(sock: socket.socket) -> None:
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


class Connections:
    def __init__(self) -> None:
        self.closing = threading.Event()
        self._lock = threading.Lock()
        self._open: set[socket.socket] = set()

    def track(self, sock: socket.socket) -> None:
        with self._lock:
            self._open.add(sock)
            if self.closing.is_set():
                shutdown_socket(sock)

    def release(self, sock: socket.socket) -> None:
        with self._lock:
            self._open.discard(sock)

    def shutdown_all(self) -> None:
        with self._lock:
            for sock in self._open:
                shutdown_socket(sock)

    def close(self) -> None:
        self.closing.set()
        self.shutdown_all()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def setup(self) -> None:
        super().setup()
        self.server.connections.track(self.connection)

    def finish(self) -> None:
        try:
            super().finish()
        finally:
            self.server.connections.release(self.connection)

    def log_message(self, format, *args) -> None:
        pass

    def peer_closed(self) -> bool:
        return peer_closed(self.connection)

    def reply(
        self, status: int, body: bytes = b"", content_type: str = "application/json", headers=()
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)


class HttpServer(ThreadingHTTPServer):
    request_queue_size = 32

    def __init__(self, port: int, handler, owner, connections: Connections) -> None:
        super().__init__((HOST, port), handler)
        self.owner = owner
        self.connections = connections
        self._thread = threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.05})

    @property
    def port(self) -> int:
        return self.server_address[1]

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self.shutdown()
        self._thread.join()
        self.server_close()

    def handle_error(self, request, client_address) -> None:
        if not isinstance(sys.exception(), OSError):
            super().handle_error(request, client_address)
