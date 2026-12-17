import threading
import time

import numpy as np
import pytest
from app.model import Model

from app.settings import load_settings
from app.types import Image

SETTINGS = load_settings()
H, W = 120, 160


def floor(box=None):
    rows = (np.arange(H) + 0.5) / H
    bottom, line = 1 / SETTINGS.floor_bottom_m, 1 / SETTINGS.floor_line_m
    near = np.repeat(np.maximum(line + (bottom - line) * (rows - 0.75) / 0.25, 0.1)[:, None], W, 1)
    if box == "left":
        near[:, : W // 2] = np.maximum(near[:, : W // 2], 1 / 0.9)
    elif box == "right":
        near[:, W // 2 :] = np.maximum(near[:, W // 2 :], 1 / 0.9)
    return near.astype(np.float32)


class FakeDepth:
    def __init__(self):
        self.seen, self.pictures = [], {}
        self.go = threading.Event()
        self.go.set()
        self.busy = threading.Event()

    def look(self, jpeg):
        self.seen.append(jpeg)
        self.busy.set()
        self.go.wait(10)
        self.busy.clear()
        answer = self.pictures.get(jpeg, floor())
        if isinstance(answer, Exception):
            raise answer
        return answer


class Run:
    def __init__(self, on_answer=None):
        self.depth = FakeDepth()
        self.answers = []
        self.time = 1000.0
        self.model = Model(SETTINGS, on_answer or self.answers.append, self.depth, now=lambda: self.time)
        self.model.start()

    def image(self, number, at=None):
        at = 1000.0 + number / 12 if at is None else at
        self.model.image(Image(number, at, b"%d" % number))

    def answer(self, number, at=None):
        count = len(self.answers)
        self.image(number, at)
        assert wait_for(lambda: len(self.answers) > count), "no answer"
        return self.answers[-1]


def wait_for(check, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.002)
    return False


@pytest.fixture
def run():
    running = Run()
    yield running
    running.depth.go.set()
    running.model.stop()


def test_rests_until_it_is_switched_on(run):
    run.image(1)
    time.sleep(0.1)
    assert run.depth.seen == [] and run.answers == []
    run.model.active(True)
    time.sleep(0.1)
    assert run.depth.seen == [], "an image from before must not be used"
    assert run.answer(2).image_number == 2


def test_an_answer_has_everything(run):
    run.model.active(True)
    run.time = 1000.75
    answer = run.answer(3, at=1000.5)
    assert (answer.image_number, answer.image_received_at, answer.answered_at) == (3, 1000.5, 1000.75)
    assert answer.speed == pytest.approx(SETTINGS.auto_max_speed)
    assert answer.angle == pytest.approx(0, abs=0.01)
    assert answer.blocked is False
    assert 0 <= answer.took_ms < 1000


def test_took_ms_is_the_working_time(run):
    run.model.active(True)
    run.depth.go.clear()
    run.image(1)
    assert run.depth.busy.wait(2)
    time.sleep(0.2)
    run.depth.go.set()
    assert wait_for(lambda: run.answers)
    assert 190 < run.answers[0].took_ms < 900


@pytest.mark.parametrize(("box", "sign"), [("left", 1), ("right", -1)])
def test_steers_away_from_the_side_that_is_closed(run, box, sign):
    run.depth.pictures = {b"%d" % n: floor(box) for n in range(1, 10)}
    run.model.active(True)
    for number in range(1, 6):
        answer = run.answer(number)
    assert answer.angle * sign > 1 and not answer.blocked


def test_no_floor_is_blocked(run):
    run.depth.pictures[b"1"] = np.ones((H, W), np.float32)
    run.model.active(True)
    answer = run.answer(1)
    assert (answer.speed, answer.angle, answer.blocked) == (SETTINGS.turn_speed, 90, True)


def test_only_the_newest_image_waits(run):
    run.model.active(True)
    run.depth.go.clear()
    run.image(1)
    assert run.depth.busy.wait(2)
    began = time.monotonic()
    for number in (2, 3, 4):
        run.image(number)
    assert time.monotonic() - began < 0.05
    run.depth.go.set()
    assert wait_for(lambda: len(run.answers) == 2)
    time.sleep(0.1)
    assert [a.image_number for a in run.answers] == [1, 4]


def test_switched_off_while_it_works_gives_no_answer(run):
    run.model.active(True)
    run.depth.go.clear()
    run.image(1)
    assert run.depth.busy.wait(2)
    run.image(2)
    run.model.active(False)
    run.model.active(True)
    run.depth.go.set()
    time.sleep(0.2)
    assert run.answers == [], "answers from before must not come after it was switched off"
    assert run.answer(3).image_number == 3


def test_switching_on_forgets_what_it_saw(run):
    run.depth.pictures[b"1"] = np.ones((H, W), np.float32)
    run.model.active(True)
    assert run.answer(1, at=1000.1).blocked
    run.model.active(False)
    run.model.active(True)
    run.depth.pictures[b"2"] = floor()
    near_wall = np.maximum(floor(), 1 / 0.85).astype(np.float32)
    run.depth.pictures[b"3"] = near_wall
    assert run.answer(3, at=1000.2).blocked is False, "still blocked from before"


def test_switching_on_twice_changes_nothing(run):
    run.depth.pictures[b"1"] = np.ones((H, W), np.float32)
    run.depth.pictures[b"2"] = np.maximum(floor(), 1 / 0.85).astype(np.float32)
    run.model.active(True)
    assert run.answer(1, at=1000.1).blocked
    run.model.active(True)
    assert run.answer(2, at=1000.2).blocked is True, "it needs more room ahead before it goes on"


def test_a_broken_image_is_skipped(run):
    run.depth.pictures[b"1"] = ValueError("no image")
    run.depth.pictures[b"2"] = RuntimeError("something else")
    run.model.active(True)
    for number in (1, 2):
        run.image(number)
        assert wait_for(lambda n=number: len(run.depth.seen) == n)
        time.sleep(0.05)
    assert run.answers == []
    assert run.answer(3).image_number == 3


def test_an_error_in_the_listener_does_not_end_it():
    got = []

    def broken(answer):
        got.append(answer)
        raise RuntimeError("a listener failed")

    run = Run(broken)
    run.model.active(True)
    try:
        for number in (1, 2, 3):
            run.image(number)
            assert wait_for(lambda n=number: len(got) == n)
    finally:
        run.model.stop()


def test_stop_is_quick_while_the_model_hangs():
    run = Run()
    run.model.active(True)
    run.depth.go.clear()
    run.image(1)
    assert run.depth.busy.wait(2)
    began = time.monotonic()
    run.model.stop()
    assert time.monotonic() - began < 2.5
    run.depth.go.set()
    time.sleep(0.2)
    assert run.answers == []
    run.model.stop()


def test_stop_without_a_start_is_fine():
    Model(SETTINGS, lambda answer: None, FakeDepth()).stop()
