import http.client
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest

from fakes.camera import FakeCamera

ENDED = (OSError, AssertionError, KeyError, http.client.HTTPException)
JPEGS = [b"\xff\xd8" + bytes([i]) * (500 + i) + b"\xff\xd9" for i in range(5)]


def read_part(stream):
    headers = {}
    line = stream.readline()
    while line.strip() in (b"", b"--frame"):
        assert line, "the stream ended"
        line = stream.readline()
    while line.strip():
        name, _, value = line.decode().partition(":")
        headers[name.strip().lower()] = value.strip()
        line = stream.readline()
    return headers, stream.read(int(headers["content-length"]))


def open_stream(camera, timeout=2):
    return urllib.request.urlopen(camera.stream_url, timeout=timeout)


def wait_for(check, seconds=2.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


def test_stream_sends_every_picture_whole_with_number_and_clock():
    with FakeCamera(JPEGS, fps=50) as camera, open_stream(camera) as stream:
        parts = [read_part(stream) for _ in range(12)]
    numbers = [int(h["x-image-number"]) for h, _ in parts]
    clocks = [int(h["x-captured-ms"]) for h, _ in parts]
    assert all(a < b for a, b in zip(numbers, numbers[1:], strict=False))
    assert all(a <= b for a, b in zip(clocks, clocks[1:], strict=False))
    assert {h["content-type"] for h, _ in parts} == {"image/jpeg"}
    assert [body for _, body in parts] == [JPEGS[(n - 1) % 5] for n in numbers]


def test_pictures_come_at_the_asked_rate():
    with FakeCamera(JPEGS, fps=10) as camera, open_stream(camera) as stream:
        read_part(stream)
        began = time.monotonic()
        for _ in range(10):
            read_part(stream)
        assert 0.8 < time.monotonic() - began < 1.8


def test_old_camera_code_sends_no_numbers():
    with FakeCamera(JPEGS, numbered=False) as camera, open_stream(camera) as stream:
        headers, body = read_part(stream)
    assert body in JPEGS
    assert not [name for name in headers if name.startswith("x-")]


def test_only_one_reader_has_the_stream():
    with FakeCamera(JPEGS, fps=50) as camera:
        got = threading.Event()

        def second():
            try:
                with open_stream(camera, timeout=5) as stream:
                    read_part(stream)
                    got.set()
            except OSError:
                pass

        with open_stream(camera) as first:
            read_part(first)
            threading.Thread(target=second, daemon=True).start()
            for _ in range(25):
                read_part(first)
            assert not got.is_set()
        assert got.wait(3), "the second reader never got its turn"


def test_latest_gives_only_a_picture_already_sent_on_the_stream():
    with FakeCamera(JPEGS, fps=50) as camera, open_stream(camera) as stream:
        for _ in range(10):
            read_part(stream)
            with urllib.request.urlopen(camera.latest_url, timeout=2) as reply:
                number, body = int(reply.headers["X-Image-Number"]), reply.read()
                assert reply.headers["Content-Type"] == "image/jpeg"
                assert int(reply.headers["X-Captured-Ms"]) >= 0
            assert wait_for(lambda n=number, b=body: (n, b) in camera.sent)


def test_latest_does_not_run_ahead_of_the_stream():
    with FakeCamera(JPEGS, fps=50) as camera:
        with open_stream(camera) as stream:
            for _ in range(5):
                read_part(stream)
        time.sleep(0.5)
        with urllib.request.urlopen(camera.latest_url, timeout=2) as reply:
            number, body = int(reply.headers["X-Image-Number"]), reply.read()
        assert (number, body) in camera.sent
        assert number < 20


def test_latest_gives_the_newest_picture_when_nobody_streams():
    with FakeCamera(JPEGS, fps=50) as camera:
        time.sleep(2.3)
        with urllib.request.urlopen(camera.latest_url, timeout=2) as reply:
            first = int(reply.headers["X-Image-Number"])
        time.sleep(0.2)
        with urllib.request.urlopen(camera.latest_url, timeout=2) as reply:
            assert int(reply.headers["X-Image-Number"]) > first
        assert first > 50


def test_latest_has_nothing_right_after_the_start():
    with FakeCamera(JPEGS, fps=50) as camera, pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(camera.latest_url, timeout=2)
    assert error.value.code == 503


def test_pause_stops_new_pictures_and_resume_goes_on():
    with FakeCamera(JPEGS, fps=50) as camera, open_stream(camera) as stream:
        read_part(stream)
        camera.pause()
        time.sleep(0.2)
        count = len(camera.sent)
        time.sleep(0.3)
        assert len(camera.sent) == count
        last = camera.sent[-1][0]
        camera.resume()
        numbers = [int(read_part(stream)[0]["x-image-number"]) for _ in range(30)]
        assert numbers[-1] > last, "the open stream did not go on"


def test_dropped_stream_can_be_opened_again():
    with FakeCamera(JPEGS, fps=50) as camera:
        with open_stream(camera) as stream:
            before = int(read_part(stream)[0]["x-image-number"])
            camera.drop_connections()
            with pytest.raises(ENDED):
                for _ in range(100):
                    read_part(stream)
        with open_stream(camera) as stream:
            assert int(read_part(stream)[0]["x-image-number"]) > before


def test_restart_counts_from_one_again():
    with FakeCamera(JPEGS, fps=50) as camera:
        with open_stream(camera) as stream:
            for _ in range(60):
                read_part(stream)
            camera.restart()
            with pytest.raises(ENDED):
                for _ in range(100):
                    read_part(stream)
        with open_stream(camera) as stream:
            again = int(read_part(stream)[0]["x-image-number"])
        assert again < 30


def test_exit_stops_every_thread():
    before = threading.active_count()
    with FakeCamera(JPEGS) as camera, open_stream(camera) as stream:
        read_part(stream)
    assert wait_for(lambda: threading.active_count() <= before)


def test_stream_is_chunked_like_the_real_camera():
    with FakeCamera(JPEGS) as camera:
        port = int(camera.stream_url.split(":")[2].split("/")[0])
        with socket.create_connection(("127.0.0.1", port), timeout=2) as raw:
            raw.sendall(b"GET /stream HTTP/1.1\r\nHost: camera\r\n\r\n")
            data = b""
            while len(data) < 4000:
                data += raw.recv(4096)
    head, _, body = data.partition(b"\r\n\r\n")
    assert head.startswith(b"HTTP/1.1 200")
    assert b"transfer-encoding: chunked" in head.lower()
    size, _, rest = body.partition(b"\r\n")
    part_head = rest[: int(size, 16)]
    assert b"X-Image-Number" in part_head and part_head.endswith(b"\r\n\r\n")
    size, _, rest = rest[int(size, 16) + 2 :].partition(b"\r\n")
    assert rest[: int(size, 16)] in JPEGS
