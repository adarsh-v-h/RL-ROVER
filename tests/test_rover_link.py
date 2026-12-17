import dataclasses
import json
import threading
import time

import pytest
from app.rover_link import RoverLink, to_power
from websockets.sync.server import serve

from app.settings import load_settings
from app.types import Command, Decision
from fakes.rover import FakeRover

SETTINGS = load_settings()
STOP = Decision(Command(0, 0, True), "stopped", "person", "stop_pressed")


def drive(speed=30, angle=30, mode="manual", by="person", image=None):
    return Decision(Command(speed, angle, False), mode, by, "normal", image)


def wait_for(check, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.005)
    return False


@pytest.mark.parametrize(
    ("speed", "angle", "stop", "power"),
    [
        (30, 30, False, (102, 78)),
        (30, -30, False, (78, 102)),
        (100, 0, False, (190, 190)),
        (-50, 0, False, (-128, -128)),
        (40, 90, False, (115, -115)),
        (40, -90, False, (-115, 115)),
        (30, 45, False, (102, 0)),
        (1, 0, False, (66, 66)),
        (0, 0, False, (0, 0)),
        (0, 60, False, (0, 0)),
        (80, 20, True, (0, 0)),
        (500, 0, False, (190, 190)),
        (40, 400, False, (115, -115)),
        (-30, 30, False, (-102, -78)),
        (float("nan"), 0, False, (0, 0)),
        (30, float("nan"), False, (0, 0)),
    ],
)
def test_speed_and_angle_become_motor_power(speed, angle, stop, power):
    got = to_power(Command(speed, angle, stop), SETTINGS)
    assert got == power
    assert all(type(side) is int for side in got)


def test_a_rover_with_reversed_wires_and_sides():
    reversed_rover = dataclasses.replace(SETTINGS, forward_sign=-1, swap_sides=True)
    assert to_power(Command(30, 30, False), reversed_rover) == (-78, -102)


def test_power_range_comes_from_the_settings():
    strong = dataclasses.replace(SETTINGS, min_power=100, max_power=200)
    assert to_power(Command(50, 0, False), strong) == (150, 150)


class Run:
    def __init__(self, rover, **changes):
        self.settings = dataclasses.replace(
            SETTINGS, rover_http_url=rover.http_url, rover_ws_url=rover.ws_url, **changes
        )
        self.sent, self.shadows, self.motors = [], [], []
        self.link = RoverLink(
            self.settings, self.sent.append, self.shadows.append, lambda *change: self.motors.append(change)
        )
        self.newest = None
        self.feeding = threading.Event()
        self.feeding.set()
        self.done = threading.Event()
        self.thread = threading.Thread(target=self.feed, daemon=True)

    def feed(self):
        while not self.done.wait(0.02):
            if self.newest is not None and self.feeding.is_set():
                self.link.send(self.newest)

    def __enter__(self):
        self.link.start()
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.done.set()
        self.thread.join()
        self.link.stop()

    def decide(self, decision):
        self.newest = decision
        self.link.send(decision)

    def results(self):
        return [s.result for s in self.sent]


BOTH = pytest.mark.parametrize("protocol", ["websocket", "http"])


@BOTH
def test_the_rover_gets_the_newest_command_again_and_again(protocol):
    with FakeRover() as rover, Run(rover, rover_protocol=protocol) as run:
        run.decide(drive())
        assert wait_for(lambda: rover.motors == (102, 78, "laptop"))
        start = len(rover.received)
        time.sleep(1.0)
        assert 14 <= len(rover.received) - start <= 24
        assert rover.motors == (102, 78, "laptop")
        assert run.link.connected


@BOTH
def test_every_command_is_reported_with_the_rovers_answer(protocol):
    with FakeRover() as rover, Run(rover, rover_protocol=protocol) as run:
        decision = drive(image=7)
        run.decide(decision)
        assert wait_for(lambda: run.results().count("accepted") >= 5)
        sent = [s for s in run.sent if s.result == "accepted"][0]
    assert sent.decision == decision
    assert (sent.left_power, sent.right_power) == (102, 78)
    assert (sent.reply_left, sent.reply_right) == (102, 78)
    assert sent.sent_at <= sent.replied_at <= sent.sent_at + 0.2


@BOTH
def test_stop_is_repeated_at_the_same_rate(protocol):
    with FakeRover() as rover, Run(rover, rover_protocol=protocol) as run:
        run.decide(STOP)
        assert wait_for(lambda: len(rover.received) >= 2)
        start = len(rover.received)
        time.sleep(1.0)
        assert 14 <= len(rover.received) - start <= 24
        assert {(left, right) for _, left, right, _ in rover.received} == {(0, 0)}


@BOTH
def test_stop_goes_out_at_once(protocol):
    delays = []
    with FakeRover() as rover, Run(rover, rover_protocol=protocol, command_interval_s=0.15) as run:
        for _ in range(5):
            run.decide(drive())
            assert wait_for(lambda: rover.motors[0] == 102)
            time.sleep(0.02)
            began = time.monotonic()
            run.decide(STOP)
            assert wait_for(lambda: rover.motors[:2] == (0, 0))
            delays.append(time.monotonic() - began)
    assert sorted(delays)[2] < 0.06


def test_nothing_is_sent_before_the_first_decision():
    with FakeRover() as rover, Run(rover) as run:
        assert wait_for(lambda: run.link.timeout_ms == 300)
        time.sleep(0.3)
        assert rover.received == [] and run.sent == []


@BOTH
def test_when_our_own_program_goes_silent_the_rover_is_stopped(protocol):
    with FakeRover(timeout_ms=5000) as rover, Run(rover, rover_protocol=protocol) as run:
        run.decide(drive(mode="auto", by="model", image=3))
        assert wait_for(lambda: rover.motors[0] == 102)
        run.feeding.clear()
        began = time.monotonic()
        assert wait_for(lambda: rover.motors[:2] == (0, 0))
        assert 0.1 < time.monotonic() - began < 0.5
        assert wait_for(lambda: run.sent[-1].decision.reason == "program_silent")
        last = run.sent[-1].decision
        assert (last.mode, last.decided_by, last.command.stop) == ("auto", "controller", True)
        run.feeding.set()
        assert wait_for(lambda: rover.motors[0] == 102)


@BOTH
def test_a_silent_rover_gives_no_reply_and_old_commands_are_not_queued(protocol):
    with FakeRover() as rover, Run(rover, rover_protocol=protocol) as run:
        run.decide(drive(speed=30, angle=0))
        assert wait_for(lambda: run.link.connected)
        rover.go_silent()
        assert wait_for(lambda: run.results()[-3:] == ["no_reply"] * 3)
        assert not run.link.connected
        assert run.sent[-1].replied_at is None and run.sent[-1].reply_left is None
        run.decide(drive(speed=100, angle=0))
        time.sleep(0.6)
        count = len(rover.received)
        rover.speak()
        assert wait_for(lambda: len(rover.received) >= count + 3)
        assert {left for _, left, _, _ in rover.received[count + 2 :]} == {190}
        assert wait_for(lambda: run.link.connected)


def test_connects_again_after_the_link_drops():
    with FakeRover() as rover, Run(rover) as run:
        run.decide(drive())
        assert wait_for(lambda: run.link.connected)
        rover.drop_connections()
        count = len(rover.received)
        assert wait_for(lambda: len(rover.received) > count + 3)
        assert run.link.timeout_ms == 300


@BOTH
def test_without_any_rover_each_command_gives_no_reply(protocol):
    with FakeRover() as rover:
        pass
    with Run(rover, rover_protocol=protocol) as run:
        run.decide(drive())
        assert wait_for(lambda: len(run.sent) >= 3)
        assert set(run.results()) == {"no_reply"}
        assert not run.link.connected and run.link.timeout_ms is None


def test_the_rovers_own_timeout_is_known():
    with FakeRover(timeout_ms=1500) as rover, Run(rover) as run:
        assert wait_for(lambda: run.link.timeout_ms == 1500)


def test_a_stop_on_the_dashboard_is_told_and_our_command_is_refused():
    with FakeRover() as rover, Run(rover) as run:
        run.decide(drive())
        assert wait_for(lambda: rover.motors[0] == 102)
        rover.dashboard_stop()
        assert wait_for(lambda: (0, 0, "dashboard") in run.motors)
        assert wait_for(lambda: "refused" in run.results())
        refused = next(s for s in run.sent if s.result == "refused")
        assert (refused.reply_left, refused.reply_right) == (0, 0)


def test_a_timeout_on_the_rover_is_told():
    with FakeRover(timeout_ms=60) as rover, Run(rover, command_interval_s=0.15) as run:
        run.decide(drive())
        assert wait_for(lambda: (0, 0, "timeout") in run.motors)


def test_old_auto_mode_is_ended_at_the_start():
    with FakeRover(websocket=False) as rover:
        rover.refuse(True)
        with Run(rover, rover_protocol="http") as run:
            run.decide(drive())
            assert wait_for(lambda: rover.motors[0] == 102)
            assert "refused" not in run.results()


def test_old_auto_mode_is_ended_after_a_refusal():
    with FakeRover(websocket=False) as rover, Run(rover, rover_protocol="http") as run:
        run.decide(drive())
        assert wait_for(lambda: rover.motors[0] == 102)
        rover.refuse(True)
        assert wait_for(lambda: "refused" in run.results())
        assert wait_for(lambda: rover.motors[0] == 102)


def test_shadow_decisions_are_handed_over():
    with FakeRover() as rover, Run(rover) as run:
        assert wait_for(lambda: run.link.timeout_ms == 300)
        rover.send_shadow(1842, "left", (0.6, 0.4, 0.3), 0.33)
        assert wait_for(lambda: run.shadows)
        got = run.shadows[0]
    assert (got.camera_number, got.decision, got.confidence) == (1842, "left", 0.33)
    assert (got.score_left, got.score_centre, got.score_right) == (0.6, 0.4, 0.3)
    assert abs(got.received_at - time.time()) < 5


@BOTH
def test_stop_of_the_link_stops_the_rover_quickly(protocol):
    with FakeRover(timeout_ms=5000) as rover:
        with Run(rover, rover_protocol=protocol) as run:
            run.decide(drive())
            assert wait_for(lambda: rover.motors[0] == 102)
            run.done.set()
            run.thread.join()
            began = time.monotonic()
            run.link.stop()
            assert time.monotonic() - began < 2.5
            assert wait_for(lambda: rover.motors[:2] == (0, 0), 0.5)
            count = len(rover.received)
            time.sleep(0.3)
            assert len(rover.received) == count


class ScriptedRover:
    """A WebSocket rover that does exactly what a test tells it."""

    def __init__(self, on_message):
        self.messages = []
        self.link = None

        def handle(link):
            self.link = link
            link.send(json.dumps({"type": "hello", "timeout_ms": 300}))
            for text in link:
                message = json.loads(text)
                self.messages.append((time.monotonic(), message))
                on_message(link, message)

        self.server = serve(handle, "127.0.0.1", 0)
        port = self.server.socket.getsockname()[1]
        self.ws_url, self.http_url = f"ws://127.0.0.1:{port}/", "http://127.0.0.1:9"

    def __enter__(self):
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()


def motors(seq, left, right, by="laptop"):
    return json.dumps({"type": "motors", "seq": seq, "left": left, "right": right, "by": by})


def test_a_stop_does_not_wait_for_the_answer_to_the_command_before():
    with ScriptedRover(lambda link, message: None) as rover, Run(rover) as run:
        run.decide(drive())
        assert wait_for(lambda: rover.messages)
        began = time.monotonic()
        run.decide(STOP)
        assert wait_for(lambda: any(m["stop"] for _, m in rover.messages))
        first = next(t for t, m in rover.messages if m["stop"])
        assert first - began < 0.1


def test_wrong_and_late_messages_are_ignored():
    def answer(link, message):
        for text in (
            "no json",
            "[]",
            "{}",
            '{"type":"motors"}',
            '{"type":"shadow","image":1}',
            '{"type":"new"}',
        ):
            link.send(text)
        link.send(motors(message["seq"] - 1, 1, 1))
        link.send(motors(message["seq"], message["left"], message["right"]))

    with ScriptedRover(answer) as rover, Run(rover) as run:
        run.decide(drive())
        assert wait_for(lambda: run.results().count("accepted") >= 5)
        assert {(s.reply_left, s.reply_right) for s in run.sent if s.result == "accepted"} == {(102, 78)}
        assert run.shadows == [] and run.motors == []


def test_moves_of_the_rover_are_told_in_our_own_directions():
    with (
        ScriptedRover(lambda link, message: None) as rover,
        Run(rover, forward_sign=-1, swap_sides=True) as run,
    ):
        assert wait_for(lambda: run.link.timeout_ms == 300)
        rover.link.send(motors(None, -78, -102, "dashboard"))
        assert wait_for(lambda: run.motors == [(102, 78, "dashboard")])


def test_an_error_in_a_listener_does_not_end_the_link():
    with FakeRover() as rover:
        settings = dataclasses.replace(SETTINGS, rover_http_url=rover.http_url, rover_ws_url=rover.ws_url)
        calls = []

        def broken(*values):
            calls.append(values)
            raise RuntimeError("a listener failed")

        link = RoverLink(settings, broken, broken, broken)
        link.start()
        try:
            for _ in range(40):
                link.send(drive())
                time.sleep(0.02)
            rover.send_shadow(1, "left", (0.1, 0.2, 0.3), 0.5)
            for _ in range(20):
                link.send(drive())
                time.sleep(0.02)
            assert rover.motors == (102, 78, "laptop")
            assert len(calls) > 10
        finally:
            link.stop()


def test_a_connection_without_any_answer_is_made_again():
    hellos = []
    with ScriptedRover(lambda link, message: hellos.append(link) if link not in hellos else None) as rover:
        with Run(rover) as run:
            run.decide(drive())
            assert wait_for(lambda: len(hellos) >= 3, 6)
            assert set(run.results()) == {"no_reply"}


def test_a_quiet_connection_without_commands_stays_open():
    with ScriptedRover(lambda link, message: None) as rover, Run(rover) as run:
        assert wait_for(lambda: run.link.timeout_ms == 300)
        first = rover.link
        time.sleep(2)
        assert rover.link is first and run.link.timeout_ms == 300


def test_answered_commands_keep_the_connection():
    def answer(link, message):
        link.send(motors(message["seq"], message["left"], message["right"]))

    with ScriptedRover(answer) as rover, Run(rover) as run:
        run.decide(drive())
        assert wait_for(lambda: rover.messages)
        first = rover.link
        time.sleep(2.5)
        assert rover.link is first
        assert set(run.results()) == {"accepted"}
