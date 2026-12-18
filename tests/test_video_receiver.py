import http.server
import threading
import time

import pytest

from app.video_receiver import VideoReceiver
from fakes.camera import FakeCamera

JPEGS = [b"\xff\xd8" + bytes([i]) * (500 + i) + b"\xff\xd9" for i in range(5)]


def wait_for(check, seconds=4.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.005)
    return False


@pytest.fixture
def receive():
    running = []

    def start(url, **options):
        images = []
        on_image = options.pop("on_image", images.append)
        receiver = VideoReceiver(url, on_image, **options)
        running.append(receiver)
        receiver.start()
        return images, receiver

    yield start
    for receiver in running:
        receiver.stop()


def test_every_picture_arrives_whole_and_in_order(receive):
    with FakeCamera(JPEGS, fps=50) as camera:
        images, _ = receive(camera.stream_url, now=lambda: 1234.5)
        assert wait_for(lambda: len(images) >= 30)
        got = images[:30]
        sent = dict(camera.sent)
    assert [i.number for i in got] == list(range(1, 31))
    assert [i.camera_number for i in got] == [n for n in sent if n >= got[0].camera_number][:30]
    assert all(sent[i.camera_number] == i.jpeg for i in got)
    assert all(i.received_at == 1234.5 and isinstance(i.captured_ms, int) for i in got)


def test_old_camera_code_without_numbers_works(receive):
    with FakeCamera(JPEGS, numbered=False) as camera:
        images, _ = receive(camera.stream_url)
        assert wait_for(lambda: len(images) >= 5)
    assert [i.number for i in images[:5]] == [1, 2, 3, 4, 5]
    assert all(i.camera_number is None and i.captured_ms is None for i in images)


def test_goes_on_after_the_connection_drops(receive):
    with FakeCamera(JPEGS, fps=50) as camera:
        images, _ = receive(camera.stream_url)
        assert wait_for(lambda: len(images) >= 5)
        camera.drop_connections()
        count = len(images)
        assert wait_for(lambda: len(images) >= count + 10)
    assert [i.number for i in images] == list(range(1, len(images) + 1))


def test_our_numbers_go_on_when_the_camera_starts_again(receive):
    with FakeCamera(JPEGS, fps=100) as camera:
        images, _ = receive(camera.stream_url)
        assert wait_for(lambda: len(images) >= 200, 10)
        camera.restart()

        def started_again():
            got = list(images)
            return any(b.camera_number < a.camera_number for a, b in zip(got, got[1:], strict=False))

        assert wait_for(started_again, 10)
    assert [i.number for i in images] == list(range(1, len(images) + 1))


def test_a_silent_camera_is_connected_again(receive):
    hold = threading.Event()
    server = scripted([part(JPEGS[0], number=1)], hold=hold)
    try:
        images, _ = receive(f"http://127.0.0.1:{server.server_port}/stream", silence_s=0.3)
        assert wait_for(lambda: server.connections >= 3)
        time.sleep(0.1)
        assert [i.number for i in images] == [1], "the same picture after a reconnect is a repeat"
    finally:
        hold.set()
        server.shutdown()
        server.server_close()


def test_finds_a_camera_that_starts_later(receive):
    with FakeCamera(JPEGS) as camera:
        url = camera.stream_url
    images, _ = receive(url)
    time.sleep(0.5)
    assert images == []
    port = int(url.split(":")[2].split("/")[0])
    server = scripted([part(JPEGS[0], number=1)], port=port)
    try:
        assert wait_for(lambda: len(images) >= 1)
    finally:
        server.shutdown()
        server.server_close()


def part(body, number=None, length=None):
    size = len(body) if length is None else length
    head = f"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: {size}\r\n"
    if number is not None:
        head += f"X-Image-Number: {number}\r\nX-Captured-Ms: {number * 40}\r\n"
    return head.encode() + b"\r\n" + body + b"\r\n"


def scripted(parts, port=0, hold=None):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.server.connections += 1
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace;boundary=frame")
            self.end_headers()
            for data in parts:
                self.wfile.write(data)
            if hold is not None:
                hold.wait(10)

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.connections = 0
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.mark.parametrize(
    "bad",
    [
        part(JPEGS[1], number=2, length=5000),
        part(JPEGS[1], number=2, length="many"),
        part(JPEGS[1], number=2, length=-5),
        part(b"\xff\xd8" + bytes(1_100_000) + b"\xff\xd9", number=2),
        part(JPEGS[1], number=2).replace(f"Content-Length: {len(JPEGS[1])}\r\n".encode(), b""),
    ],
    ids=["cut off", "length is not a number", "negative", "too large", "no length"],
)
def test_a_broken_picture_is_never_handed_out(receive, bad):
    server = scripted([part(JPEGS[0], number=1), bad])
    try:
        images, _ = receive(f"http://127.0.0.1:{server.server_port}/stream", silence_s=0.3)
        assert wait_for(lambda: len(images) >= 1)
        time.sleep(0.8)
    finally:
        server.shutdown()
        server.server_close()
    assert {i.jpeg for i in images} == {JPEGS[0]}


def test_a_repeated_picture_is_handed_out_once(receive):
    parts = [part(JPEGS[0], 1), part(JPEGS[0], 1), part(JPEGS[1], 2), part(JPEGS[4], 5)]
    server = scripted(parts)
    try:
        images, _ = receive(f"http://127.0.0.1:{server.server_port}/stream")
        assert wait_for(lambda: len(images) >= 3)
    finally:
        server.shutdown()
        server.server_close()
    assert [(i.number, i.camera_number) for i in images[:3]] == [(1, 1), (2, 2), (3, 5)]


def test_an_error_in_a_reader_does_not_end_the_video(receive):
    seen = []

    def on_image(image):
        seen.append(image.number)
        if len(seen) == 2:
            raise RuntimeError("a reader failed")

    with FakeCamera(JPEGS, fps=50) as camera:
        receive(camera.stream_url, on_image=on_image)
        assert wait_for(lambda: len(seen) >= 10)


def test_stop_is_quick_and_final(receive):
    with FakeCamera(JPEGS, fps=50) as camera:
        images, receiver = receive(camera.stream_url)
        assert wait_for(lambda: len(images) >= 3)
        camera.pause()
        began = time.monotonic()
        receiver.stop()
        assert time.monotonic() - began < 2.5
        camera.resume()
        count = len(images)
        time.sleep(0.3)
        assert len(images) == count


def test_stop_is_quick_without_a_camera(receive):
    with FakeCamera(JPEGS) as camera:
        url = camera.stream_url
    _, receiver = receive(url)
    time.sleep(0.3)
    began = time.monotonic()
    receiver.stop()
    assert time.monotonic() - began < 2.5


def test_does_not_hammer_a_camera_that_closes_at_once(receive):
    server = scripted([])
    try:
        receive(f"http://127.0.0.1:{server.server_port}/stream")
        time.sleep(1.5)
        assert 2 <= server.connections <= 9
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("size", [1, 7, 100, 1448, 100_000])
def test_chunks_may_be_cut_anywhere(receive, size):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace;boundary=frame")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            data = b"".join(part(body, number=n) for n, body in enumerate(JPEGS, 1))
            pieces = [data[i : i + size] for i in range(0, len(data), size)]
            self.wfile.write(b"".join(b"%X\r\n%s\r\n" % (len(p), p) for p in pieces) + b"0\r\n\r\n")

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        images, _ = receive(f"http://127.0.0.1:{server.server_port}/stream")
        assert wait_for(lambda: len(images) >= len(JPEGS))
        assert [i.jpeg for i in images[: len(JPEGS)]] == JPEGS
    finally:
        server.shutdown()
        server.server_close()
