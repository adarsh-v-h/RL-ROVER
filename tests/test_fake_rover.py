import json
import threading
import time
import urllib.error
import urllib.request

import pytest
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

from fakes.rover import FakeRover


def wait_for(check, seconds=2.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.005)
    return False


def http(rover, path, method="GET"):
    request = urllib.request.Request(rover.http_url + path, method=method)
    with urllib.request.urlopen(request, timeout=2) as reply:
        return json.loads(reply.read())


def send(link, seq, left, right, stop=False):
    link.send(json.dumps({"seq": seq, "stop": stop, "left": left, "right": right}))


def read(link, timeout=1.0):
    return json.loads(link.recv(timeout=timeout))


def test_hello_comes_first_and_tells_the_timeout():
    with FakeRover(timeout_ms=450) as rover, connect(rover.ws_url) as link:
        assert read(link) == {"type": "hello", "timeout_ms": 450}


def test_a_command_sets_the_motors_and_is_answered_with_its_number():
    with FakeRover() as rover, connect(rover.ws_url) as link:
        assert rover.motors == (0, 0, "start")
        read(link)
        began = time.monotonic()
        send(link, 880, 102, 78)
        assert read(link) == {"type": "motors", "seq": 880, "left": 102, "right": 78, "by": "laptop"}
        assert rover.motors == (102, 78, "laptop")
        moment, left, right, stop = rover.received[-1]
        assert began <= moment <= time.monotonic()
        assert (left, right, stop) == (102, 78, False)


def test_stop_wins_over_the_motor_values_in_the_same_message():
    with FakeRover() as rover, connect(rover.ws_url) as link:
        read(link)
        send(link, 1, 102, 78, stop=True)
        reply = read(link)
        assert (reply["left"], reply["right"]) == (0, 0)
        assert rover.motors[:2] == (0, 0)


def test_motors_stop_by_themselves_when_commands_end():
    with FakeRover(timeout_ms=600) as rover, connect(rover.ws_url) as link:
        read(link)
        for seq in range(10):
            sent_at = time.monotonic()
            send(link, seq, 100, 100)
            read(link)
            time.sleep(0.05)
        assert rover.motors == (100, 100, "laptop")
        assert read(link) == {"type": "motors", "seq": None, "left": 0, "right": 0, "by": "timeout"}
        assert 0.58 < time.monotonic() - sent_at < 1.5
        assert rover.motors == (0, 0, "timeout")
        with pytest.raises(TimeoutError):
            read(link, timeout=0.5)


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        '{"seq":1,"stop":false,"left":100}',
        '{"seq":1,"stop":false,"left":256,"right":0}',
        '{"seq":1,"stop":false,"left":0,"right":-256}',
        '{"seq":1,"stop":false,"left":"100","right":100}',
    ],
)
def test_a_broken_command_is_ignored_and_the_link_lives(text):
    with FakeRover() as rover, connect(rover.ws_url) as link:
        read(link)
        link.send(text)
        send(link, 2, 70, 70)
        assert read(link)["seq"] == 2
        assert len(rover.received) == 1


def test_broken_commands_do_not_keep_the_motors_running():
    with FakeRover(timeout_ms=300) as rover, connect(rover.ws_url) as link:
        read(link)
        send(link, 1, 100, 100)
        for _ in range(12):
            link.send("not json")
            time.sleep(0.05)
        assert rover.motors == (0, 0, "timeout")


def test_dashboard_stop_is_reported_and_holds_for_half_a_second():
    with FakeRover() as rover, connect(rover.ws_url) as link:
        read(link)
        send(link, 1, 100, 100)
        read(link)
        began = time.monotonic()
        rover.dashboard_stop()
        assert read(link) == {"type": "motors", "seq": None, "left": 0, "right": 0, "by": "dashboard"}
        seq, moved = 1, None
        while time.monotonic() - began < 1.5 and moved is None:
            seq += 1
            send(link, seq, 100, 100)
            read(link)
            time.sleep(0.02)
            if rover.motors[0] == 100:
                moved = time.monotonic() - began
        assert moved is not None and 0.5 <= moved < 1.0


def test_silent_rover_neither_acts_nor_answers_but_its_timeout_still_stops_it():
    with FakeRover(timeout_ms=300) as rover, connect(rover.ws_url) as link:
        read(link)
        send(link, 1, 100, 100)
        read(link)
        rover.go_silent()
        send(link, 2, 50, 50)
        assert wait_for(lambda: rover.motors == (0, 0, "timeout"), 1.5)
        with pytest.raises(TimeoutError):
            read(link, timeout=0.3)
        with pytest.raises(OSError) as error:
            urllib.request.urlopen(rover.http_url + "/api/drive?l=90&r=90", timeout=0.3)
        assert not isinstance(error.value, urllib.error.HTTPError)
        assert rover.motors[:2] == (0, 0)
        assert len(rover.received) == 1
        rover.speak()
        send(link, 3, 60, 60)
        assert wait_for(lambda: rover.motors == (60, 60, "laptop"))


def test_dropped_link_can_connect_again():
    with FakeRover() as rover:
        with connect(rover.ws_url) as link:
            read(link)
            rover.drop_connections()
            with pytest.raises(ConnectionClosed):
                read(link)
        with connect(rover.ws_url) as link:
            assert read(link)["type"] == "hello"


def test_a_driving_command_during_the_hold_is_answered_with_the_real_motors():
    with FakeRover() as rover, connect(rover.ws_url) as link:
        read(link)
        rover.dashboard_stop()
        read(link)
        send(link, 9, 100, 100)
        assert read(link) == {"type": "motors", "seq": 9, "left": 0, "right": 0, "by": "dashboard"}


def test_a_new_laptop_replaces_the_old_one():
    with FakeRover() as rover, connect(rover.ws_url) as old:
        read(old)
        with connect(rover.ws_url) as new:
            assert read(new)["type"] == "hello"
            with pytest.raises(ConnectionClosed):
                read(old)
            send(new, 5, 80, 80)
            assert read(new)["seq"] == 5


def test_shadow_decision_has_the_agreed_shape():
    with FakeRover() as rover, connect(rover.ws_url) as link:
        read(link)
        rover.send_shadow(1842, "left", (0.6, 0.4, 0.3), 0.33)
        assert read(link) == {
            "type": "shadow",
            "image": 1842,
            "decision": "left",
            "scores": [0.6, 0.4, 0.3],
            "confidence": 0.33,
        }


def test_old_link_drives_over_http():
    with FakeRover() as rover:
        reply = http(rover, "/api/drive?l=102&r=-78")
        assert (reply["ok"], reply["left"], reply["right"]) == (True, 102, -78)
        assert rover.motors == (102, -78, "laptop")
        assert rover.received[-1][1:] == (102, -78, False)
        assert wait_for(lambda: rover.motors == (0, 0, "timeout"), 1.5)


def test_old_auto_mode_refuses_until_it_is_stopped():
    with FakeRover() as rover:
        http(rover, "/api/drive?l=100&r=100")
        rover.refuse(True)
        assert http(rover, "/api/drive?l=100&r=100")["ok"] is False
        assert rover.motors[:2] == (0, 0)
        assert http(rover, "/auto/stop", "POST")["ok"] is True
        assert http(rover, "/api/drive?l=100&r=100")["ok"] is True


def test_old_rover_has_no_websocket():
    with FakeRover(websocket=False) as rover:
        with pytest.raises(OSError):
            connect(rover.ws_url, open_timeout=1)
        assert http(rover, "/api/drive?l=0&r=0")["ok"] is True


def test_unknown_address_is_not_found():
    with FakeRover() as rover, pytest.raises(urllib.error.HTTPError) as error:
        http(rover, "/vision")
    assert error.value.code == 404


def test_exit_stops_every_thread():
    before = threading.active_count()
    with FakeRover() as rover, connect(rover.ws_url) as link:
        read(link)
    assert wait_for(lambda: threading.active_count() <= before)
