import contextlib
import http.client
import json
import os
import threading
import time
import urllib.error
import urllib.request

import pytest
import uvicorn
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import connect

from app.controller import State
from app.types import Image
from app.web import create_app


class FakeController:
    def __init__(self):
        self.persons, self.stops, self.modes = [], 0, []
        self.refuse = None
        self.now = State("stopped", "program_start", False, False)

    def person(self, speed, angle, presses):
        self.persons.append((speed, angle, presses))

    def press_stop(self):
        self.stops += 1

    def choose_mode(self, mode):
        self.modes.append(mode)
        return self.refuse

    def state(self):
        return self.now


class Site:
    def __init__(self):
        self.controller = FakeController()
        self.image = None
        self.warning = None
        app = create_app(self.controller, lambda: self.image, lambda: self.warning)
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        assert wait_for(lambda: self.server.started, 10)
        self.port = self.server.servers[0].sockets[0].getsockname()[1]
        self.host = f"127.0.0.1:{self.port}"
        return self

    def __exit__(self, *_):
        self.server.should_exit = True
        self.server.force_exit = True
        self.thread.join(5)

    def ws(self, path="/ws", origin="", **options):
        return connect(f"ws://{self.host}{path}", origin=origin or f"http://{self.host}", **options)


def wait_for(check, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


def read(link, kind, timeout=2.0):
    end = time.monotonic() + timeout
    while True:
        message = json.loads(link.recv(timeout=max(0.01, end - time.monotonic())))
        if message["type"] == kind:
            return message


@pytest.fixture
def site():
    with Site() as running:
        yield running


def test_the_page_is_served(site):
    with urllib.request.urlopen(f"http://{site.host}/", timeout=3) as reply:
        assert reply.status == 200 and "text/html" in reply.headers["Content-Type"]
        text = reply.read().decode()
    assert "https://" not in text.replace("https://github.com", "") and "//cdn" not in text


def test_commands_reach_the_controller(site):
    with site.ws() as link:
        link.send(json.dumps({"type": "drive", "speed": 40.5, "angle": -12, "presses": 3}))
        link.send(json.dumps({"type": "mode", "mode": "manual"}))
        link.send(json.dumps({"type": "stop"}))
        assert wait_for(lambda: site.controller.stops == 1)
    assert site.controller.persons == [(40.5, -12, 3)]
    assert site.controller.modes == ["manual"]


def test_state_comes_at_once_and_ten_times_a_second(site):
    site.controller.now = State("auto", "image_too_old", False, True)
    site.warning = "disk_full"
    with site.ws() as link:
        began = time.monotonic()
        assert read(link, "state") == {
            "type": "state",
            "mode": "auto",
            "reason": "image_too_old",
            "video_ok": False,
            "rover_ok": True,
            "warning": "disk_full",
            "speed": 0,
        }
        assert time.monotonic() - began < 0.5
        for _ in range(10):
            read(link, "state")
        assert 0.7 < time.monotonic() - began < 2.0
        site.controller.now = State("stopped", "stop_pressed", True, True)
        assert wait_for(lambda: read(link, "state")["reason"] == "stop_pressed")


def test_a_refused_mode_is_told_with_its_reason(site):
    site.controller.refuse = "no_video"
    with site.ws() as link:
        link.send(json.dumps({"type": "mode", "mode": "auto"}))
        assert read(link, "refused") == {"type": "refused", "reason": "no_video"}


@pytest.mark.parametrize(
    "message",
    [
        "no json",
        "[]",
        "null",
        "{}",
        '{"type":"fly"}',
        '{"type":"mode","mode":"stopped"}',
        '{"type":"mode","mode":"fly"}',
        '{"type":"mode"}',
        '{"type":"mode","mode":["auto"]}',
        '{"type":"drive","speed":1,"angle":1}',
        '{"type":"drive","speed":"1","angle":1,"presses":1}',
        '{"type":"drive","speed":true,"angle":1,"presses":1}',
        '{"type":"drive","speed":NaN,"angle":1,"presses":1}',
        '{"type":"drive","speed":1,"angle":Infinity,"presses":1}',
        '{"type":"drive","speed":1,"angle":1,"presses":-1}',
        '{"type":"drive","speed":1,"angle":1,"presses":1.5}',
        '{"type":"drive","speed":null,"angle":1,"presses":1}',
        '{"type":"drive","speed":1,"angle":1,"presses":true}',
        '{"type":"drive","speed":1,"angle":true,"presses":1}',
        '{"type":"drive","speed":1e999,"angle":1,"presses":1}',
        pytest.param('{"type":"drive","speed":1' + "0" * 400 + ',"angle":1,"presses":1}', id="huge"),
        b"\xff\xfe",
    ],
)
def test_wrong_messages_are_ignored(site, message):
    with site.ws() as link:
        link.send(message)
        link.send(json.dumps({"type": "drive", "speed": 5, "angle": 6, "presses": 7}))
        assert wait_for(lambda: site.controller.persons)
        assert read(link, "state")
    assert site.controller.persons == [(5, 6, 7)]
    assert site.controller.modes == [] and site.controller.stops == 0


@pytest.mark.parametrize("path", ["/ws", "/video"])
@pytest.mark.parametrize(
    "origin", [None, "http://evil.example", "https://127.0.0.1", "null", "http://127.0.0.1:1"]
)
def test_other_pages_cannot_drive_or_watch(site, path, origin):
    with site.ws() as driver:
        read(driver, "state")
        with pytest.raises(InvalidStatus) as error:
            connect(f"ws://{site.host}{path}", origin=origin)
        assert error.value.response.status_code == 403
        driver.send(json.dumps({"type": "drive", "speed": 1, "angle": 2, "presses": 3}))
        assert wait_for(lambda: site.controller.persons == [(1, 2, 3)])


def handshake(site, path, host, origin):
    link = http.client.HTTPConnection("127.0.0.1", site.port, timeout=3)
    headers = {
        "Host": host,
        "Origin": origin,
        "Upgrade": "websocket",
        "Connection": "Upgrade",
        "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ==",
        "Sec-WebSocket-Version": "13",
    }
    link.request("GET", path, headers=headers)
    status = link.getresponse().status
    link.close()
    return status


@pytest.mark.parametrize("path", ["/ws", "/video"])
@pytest.mark.parametrize("name", ["evil.example", "127.0.0.1.evil.example", "localhost.evil.example"])
def test_another_name_cannot_open_a_websocket(site, path, name):
    host = f"{name}:{site.port}"
    assert handshake(site, path, host, f"http://{host}") == 403


def test_localhost_and_its_own_origin_open_a_websocket(site):
    host = f"localhost:{site.port}"
    assert handshake(site, "/ws", host, f"http://{host}") == 101
    assert handshake(site, "/ws", site.host, f"http://{host}") == 403
    assert handshake(site, "/ws", site.host, f"http://{site.host}.evil.example") == 403


def test_another_name_for_this_laptop_is_refused(site):
    request = urllib.request.Request(f"http://{site.host}/", headers={"Host": f"evil.example:{site.port}"})
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request, timeout=3)
    assert error.value.code == 403


def test_localhost_is_fine(site):
    host = f"localhost:{site.port}"
    request = urllib.request.Request(f"http://{site.host}/", headers={"Host": host})
    assert urllib.request.urlopen(request, timeout=3).status == 200


def test_a_new_page_takes_over(site):
    with site.ws() as old:
        read(old, "state")
        with site.ws() as new:
            read(new, "state")
            with contextlib.suppress(ConnectionClosed):
                for _ in range(20):
                    old.send(json.dumps({"type": "drive", "speed": 99, "angle": 0, "presses": 9}))
                    old.send(json.dumps({"type": "mode", "mode": "auto"}))
                    old.recv(timeout=0.5)
            assert wait_for(lambda: old.close_code == 4001)
            new.send(json.dumps({"type": "drive", "speed": 1, "angle": 2, "presses": 3}))
            assert wait_for(lambda: site.controller.persons)
            assert site.controller.persons == [(1, 2, 3)] and site.controller.modes == []
            read(new, "state")


def test_a_page_that_goes_away_presses_nothing(site):
    with site.ws() as link:
        read(link, "state")
    time.sleep(0.3)
    assert (site.controller.stops, site.controller.modes, site.controller.persons) == (0, [], [])


def test_video_gives_each_image_once_and_the_newest_to_a_slow_reader(site):
    with site.ws("/video") as link:
        with pytest.raises(TimeoutError):
            link.recv(timeout=0.2)
        for number in range(1, 6):
            site.image = Image(number, 0.0, b"\xff\xd8 %d" % number)
            assert link.recv(timeout=1) == site.image.jpeg
        with pytest.raises(TimeoutError):
            link.recv(timeout=0.2)


def test_a_slow_reader_gets_the_newest_image(site):
    with site.ws("/video", max_queue=1, max_size=None) as link:
        noise = os.urandom(3_000_000)
        for number in range(1, 41):
            site.image = Image(number, 0.0, noise + bytes([number]))
            time.sleep(0.03)
        time.sleep(0.3)
        numbers = []
        while not numbers or numbers[-1] != 40:
            numbers.append(link.recv(timeout=2)[-1])
    assert numbers == sorted(set(numbers))
    assert len(numbers) < 30, "a slow reader must miss images"


def test_two_windows_can_watch(site):
    site.image = Image(1, 0.0, b"\xff\xd8 one")
    with site.ws("/video") as one, site.ws("/video") as two:
        assert one.recv(timeout=1) == two.recv(timeout=1) == site.image.jpeg
