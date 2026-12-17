import dataclasses

import pytest

from app.controller import Controller
from app.settings import load_settings
from app.types import Command, Decision, ModelAnswer, Sent

SETTINGS = load_settings()
TICK = 0.05
STOP = Command(0, 0, True)


class World:
    """Everything around the controller, one step of 50 ms at a time."""

    def __init__(self, **changes):
        self.time = 1000.0
        self.drops = []
        self.settings = dataclasses.replace(SETTINGS, **changes)
        self.controller = Controller(self.settings, self.drops.append, now=lambda: self.time)
        self.page = self.rover = self.video = self.model = True
        self.speed, self.angle, self.presses = 0, 0, 0
        self.answer = (30, 0, False)
        self.number = 0
        self.last = self.controller.decide()
        self.controller.rover_timeout(300)

    def reply(self, result="accepted", decision=None):
        accepted = (self.time, 0, 0) if result != "no_reply" else (None, None, None)
        self.controller.sent(Sent(decision or self.last, self.time, 0, 0, result, *accepted))

    def step(self, seconds=TICK):
        for _ in range(round(seconds / TICK)):
            self.time = round(self.time + TICK, 3)
            if self.page:
                self.controller.person(self.speed, self.angle, self.presses)
            if self.video:
                self.number += 1
                self.controller.image(self.time)
                if self.model:
                    speed, angle, blocked = self.answer
                    self.controller.model(
                        ModelAnswer(self.number, self.time, self.time, 5, speed, angle, blocked)
                    )
            self.reply("accepted" if self.rover else "no_reply")
            self.last = self.controller.decide()
        return self.last

    def hold(self, speed, angle):
        self.speed, self.angle = speed, angle
        self.presses += 1

    def manual(self, speed=50, angle=10):
        self.step(0.5)
        assert self.controller.choose_mode("manual") is None
        self.hold(speed, angle)
        self.step(0.2)
        assert self.last == Decision(Command(speed, angle, False), "manual", "person", "normal")
        return self

    def auto(self):
        self.step(0.5)
        assert self.controller.choose_mode("auto") is None
        self.step(0.2)
        assert (self.last.mode, self.last.decided_by, self.last.reason) == ("auto", "model", "normal")
        return self

    def lose(self, what, seconds):
        setattr(self, what, False)
        self.step(seconds)
        setattr(self, what, True)
        return self.last

    def stopped_by(self, reason, who="controller"):
        return self.last == Decision(STOP, "stopped", who, reason)


def test_the_program_starts_stopped():
    world = World()
    assert world.stopped_by("program_start")
    world.hold(80, 0)
    world.step(1)
    assert world.stopped_by("program_start")


@pytest.mark.parametrize("mode", ["manual", "auto"])
def test_stop_always_wins_and_only_a_person_goes_on(mode):
    world = getattr(World(), mode)()
    world.controller.press_stop()
    assert world.controller.decide() == Decision(STOP, "stopped", "person", "stop_pressed")
    world.hold(80, 0)
    world.step(3)
    assert world.stopped_by("stop_pressed", "person")
    assert world.controller.choose_mode("manual") is None
    world.step()
    assert world.last.mode == "manual"


def test_a_key_that_was_already_held_does_not_start_the_rover():
    world = World()
    world.hold(80, 0)
    world.step(0.5)
    world.controller.choose_mode("manual")
    world.step(0.5)
    assert world.last == Decision(STOP, "manual", "controller", "waiting_for_key")
    world.presses += 1
    world.step()
    assert world.last.command == Command(80, 0, False)


def test_a_page_loaded_again_needs_a_new_key():
    world = World().manual()
    world.presses = 0
    world.step(0.2)
    assert world.last.reason == "waiting_for_key" and world.last.command.stop
    world.presses = 1
    world.step()
    assert world.last.command == Command(50, 10, False)


def test_no_key_in_manual_is_standing_still_and_not_a_stop():
    world = World().manual()
    world.speed = world.angle = 0
    world.step(3)
    assert world.last == Decision(Command(0, 0, False), "manual", "person", "normal")


def test_values_of_the_person_are_cut_to_their_limits():
    world = World().manual()
    world.speed, world.angle = -300, 200
    assert world.step().command == Command(-100, 90, False)


def test_auto_follows_the_model_within_its_limits():
    world = World().auto()
    world.answer = (95, -20, False)
    world.step()
    assert world.last == Decision(Command(40, -20, False), "auto", "model", "normal", world.number)
    world.answer = (-30, 120, False)
    assert world.step().command == Command(0, 90, False)


def test_a_drive_key_in_auto_gives_the_rover_to_the_person_at_once():
    world = World().auto()
    world.hold(-60, 0)
    world.step()
    assert world.last == Decision(Command(-60, 0, False), "manual", "person", "normal")
    world.speed = 0
    world.step(3)
    assert world.last.mode == "manual"


def test_a_held_key_from_before_does_not_leave_auto():
    world = World()
    world.hold(50, 0)
    world.auto()
    world.step(2)
    assert world.last.mode == "auto"


@pytest.mark.parametrize(
    ("timeout", "video", "why"),
    [
        (None, True, "rover_timeout_unknown"),
        (1500, True, "rover_timeout_long"),
        (300, False, "no_video"),
        (1500, False, "rover_timeout_long"),
    ],
)
def test_auto_is_refused_when_it_is_not_safe(timeout, video, why):
    world = World()
    world.video = video
    world.controller.rover_timeout(timeout)
    world.step(1)
    assert world.controller.choose_mode("auto") == why
    world.step()
    assert world.stopped_by("program_start")


def test_answers_from_before_auto_do_not_drive():
    world = World()
    world.step(0.5)
    world.model = False
    assert world.controller.choose_mode("auto") is None
    old = ModelAnswer(1, world.time - 0.1, world.time, 5, 40, 0, False)
    world.controller.model(old)
    world.step(0.1)
    assert world.last == Decision(STOP, "auto", "controller", "waiting_for_model")


@pytest.mark.parametrize(
    ("mode", "what", "reason", "begins"),
    [
        ("manual", "page", "page_silent", 0.3),
        ("auto", "page", "page_silent", 0.3),
        ("manual", "rover", "rover_silent", 0.3),
        ("auto", "rover", "rover_silent", 0.3),
        ("auto", "video", "image_too_old", 0.5),
        ("auto", "model", "image_too_old", 0.5),
    ],
)
def test_a_problem_stops_the_rover_short_or_for_good(mode, what, reason, begins):
    world = getattr(World(), mode)()
    driving = world.last.command

    world.lose(what, begins - 0.1)
    assert not world.last.command.stop, "stopped too early"
    world.step(6)

    world.lose(what, begins + 0.1)
    assert world.last == Decision(STOP, mode, "controller", reason)
    world.step()
    assert world.last.command == driving and world.last.mode == mode, "a short problem must end by itself"
    world.step(6)

    world.lose(what, 0.9)
    assert world.last.mode == mode, "gave up too early"
    world.step(6)

    world.lose(what, 1.1)
    assert world.stopped_by(reason)
    world.step(3)
    assert world.stopped_by(reason), "must not start again by itself"


def test_manual_drives_on_without_video():
    world = World().manual()
    world.video = False
    world.step(5)
    assert world.last.command == Command(50, 10, False)
    assert world.controller.state().video_ok is False


def test_many_short_drops_stop_the_rover():
    world = World().manual()
    for _ in range(2):
        world.lose("rover", 0.4)
        world.step(0.5)
    assert world.last.mode == "manual"
    world.lose("rover", 0.4)
    assert world.stopped_by("repeated_drops")


def test_short_drops_far_apart_are_fine():
    world = World().manual()
    for _ in range(6):
        world.lose("rover", 0.4)
        world.step(4)
    assert world.last.mode == "manual"


def test_two_problems_at_once_count_once():
    world = World().auto()
    world.page = False
    assert world.lose("rover", 0.6) == Decision(STOP, "auto", "controller", "page_silent")
    world.page = True
    world.step(0.5)
    assert world.last.mode == "auto"


def test_old_problems_are_forgotten_when_a_person_starts_again():
    world = World().manual()
    world.lose("rover", 1.1)
    assert world.stopped_by("rover_silent")
    world.controller.choose_mode("manual")
    world.presses += 1
    world.lose("rover", 0.5)
    world.step()
    assert world.last == Decision(Command(50, 10, False), "manual", "person", "normal")


def test_a_late_look_still_sees_a_long_problem():
    world = World().manual()
    world.time += 1.5
    world.controller.person(50, 10, world.presses)
    world.reply()
    assert world.controller.decide() == Decision(STOP, "stopped", "controller", "page_silent")


@pytest.mark.parametrize("mode", ["manual", "auto"])
def test_a_refused_command_stops_at_once(mode):
    world = getattr(World(), mode)()
    world.reply("refused")
    assert world.controller.decide() == Decision(STOP, "stopped", "controller", "rover_refused")


def test_a_refusal_from_before_the_mode_does_not_count():
    world = World().manual()
    old = Sent(world.last, world.time, 0, 0, "refused", world.time, 0, 0)
    world.controller.press_stop()
    world.step(0.2)
    world.controller.choose_mode("manual")
    world.controller.sent(old)
    assert world.controller.decide().mode == "manual"


def test_the_stop_on_the_rovers_dashboard_counts():
    world = World().auto()
    world.controller.rover_moved("timeout")
    assert world.controller.decide().mode == "auto"
    world.controller.rover_moved("dashboard")
    assert world.controller.decide() == Decision(STOP, "stopped", "controller", "dashboard_stop")


def test_auto_ends_when_the_rover_says_its_timeout_is_long():
    world = World().auto()
    world.controller.rover_timeout(None)
    assert world.controller.decide().mode == "auto"
    world.controller.rover_timeout(1500)
    assert world.controller.decide() == Decision(STOP, "stopped", "controller", "rover_timeout_long")


def test_auto_gives_up_when_every_side_stays_blocked():
    world = World().auto()
    world.answer = (20, 90, True)
    world.step(4.5)
    assert world.last.command == Command(20, 90, False)
    world.answer = (30, 0, False)
    world.step(0.1)
    world.answer = (20, 90, True)
    world.step(4.5)
    assert world.last.mode == "auto"
    world.step(0.7)
    assert world.stopped_by("blocked")


def test_a_short_drop_is_recorded_with_its_start_and_end():
    world = World().manual()
    good = world.time
    world.lose("rover", 0.5)
    assert world.drops == []
    world.step()
    (drop,) = world.drops
    assert (drop.started_at, drop.lost, drop.action) == (good, "commands", "continued")
    assert drop.ended_at == pytest.approx(good + 0.55)


def test_a_long_drop_of_everything_is_recorded_as_one():
    world = World().auto()
    good = world.time
    world.video = world.rover = False
    world.step(2)
    world.video = True
    world.step(0.5)
    assert world.drops == []
    world.rover = True
    world.step(0.1)
    (drop,) = world.drops
    assert (drop.started_at, drop.lost, drop.action) == (good, "both", "stopped")
    assert drop.ended_at == pytest.approx(good + 2.55)


def test_lost_video_in_manual_is_recorded_too():
    world = World().manual()
    world.lose("video", 2)
    world.step()
    assert [(d.lost, d.action) for d in world.drops] == [("video", "continued")]


def test_a_drop_that_never_ends_is_recorded_at_the_end():
    world = World().manual()
    world.rover = False
    world.step(3)
    world.controller.close()
    assert [(d.lost, d.action, d.ended_at) for d in world.drops] == [("commands", "stopped", None)]


def test_nothing_is_a_drop_before_the_first_contact():
    world = World()
    world.rover = world.video = False
    world.step(5)
    state = world.controller.state()
    assert (state.video_ok, state.rover_ok) == (False, False)
    world.rover = world.video = True
    world.step(1)
    world.controller.close()
    assert world.drops == []


def test_state_tells_the_page_what_is_going_on():
    world = World().manual()
    state = world.controller.state()
    assert (state.mode, state.reason, state.video_ok, state.rover_ok) == ("manual", "normal", True, True)
    world.rover = False
    world.step(2)
    state = world.controller.state()
    assert (state.mode, state.reason, state.rover_ok) == ("stopped", "rover_silent", False)


@pytest.mark.parametrize(
    ("mode", "what", "reason"),
    [
        ("manual", "page", "page_silent"),
        ("manual", "rover", "rover_silent"),
        ("auto", "rover", "rover_silent"),
        ("auto", "model", "image_too_old"),
    ],
)
def test_a_side_that_is_silent_from_the_choice_on_stops_the_rover(mode, what, reason):
    world = World()
    world.step(0.5)
    setattr(world, what, False)
    assert world.controller.choose_mode(mode) is None
    if mode == "manual":
        world.hold(50, 10)
    world.step(0.2)
    assert world.last.mode == mode
    world.step(1.0)
    assert world.stopped_by(reason)


def test_manual_chosen_in_auto_also_waits_for_a_new_key():
    world = World()
    world.hold(80, 0)
    world.auto()
    assert world.controller.choose_mode("manual") is None
    world.step(0.5)
    assert world.last == Decision(STOP, "manual", "controller", "waiting_for_key")


def test_choosing_the_active_mode_again_changes_nothing():
    world = World().manual()
    world.lose("rover", 0.9)
    world.step(0.5)
    assert world.controller.choose_mode("manual") is None
    assert world.step().command == Command(50, 10, False)
    world.lose("rover", 0.4)
    assert world.stopped_by("repeated_drops")


def test_auto_is_refused_when_the_video_has_stopped():
    world = World()
    world.step(1)
    world.lose("video", 0.6)
    assert world.controller.choose_mode("auto") == "no_video"


def test_a_refused_auto_leaves_manual_running():
    world = World().manual()
    world.controller.rover_timeout(None)
    assert world.controller.choose_mode("auto") == "rover_timeout_unknown"
    assert world.step() == Decision(Command(50, 10, False), "manual", "person", "normal")


def test_both_ends_of_the_limits():
    world = World().manual()
    world.speed, world.angle = 300, -200
    assert world.step().command == Command(100, -90, False)
    world = World().auto()
    world.answer = (10, -120, False)
    assert world.step().command == Command(10, -90, False)


def test_only_a_person_changes_a_stop():
    world = World().manual()
    world.controller.press_stop()
    world.step()
    world.reply("refused")
    world.controller.rover_moved("dashboard")
    world.controller.rover_timeout(1500)
    world.step()
    assert world.stopped_by("stop_pressed", "person")


def test_stop_also_counts_when_the_rover_is_already_stopped():
    world = World()
    world.controller.press_stop()
    assert world.controller.decide() == Decision(STOP, "stopped", "person", "stop_pressed")


def test_a_mode_that_does_not_exist_is_an_error():
    with pytest.raises(ValueError):
        World().controller.choose_mode("fly")


def test_manual_goes_on_with_a_long_rover_timeout():
    world = World().manual()
    world.controller.rover_timeout(1500)
    assert world.step().command == Command(50, 10, False)


def test_a_drop_while_stopped_is_recorded_too():
    world = World()
    world.step(1)
    world.lose("rover", 0.5)
    world.step()
    assert [(d.lost, d.action) for d in world.drops] == [("commands", "continued")]


def test_a_page_loaded_again_does_not_leave_auto():
    world = World()
    world.hold(50, 0)
    world.auto()
    world.presses = 0
    world.step(0.5)
    assert world.last.mode == "auto"
    world.presses = 1
    world.step()
    assert world.last.mode == "manual"


def test_the_first_message_of_a_page_is_not_a_key_press():
    world = World()
    world.page = False
    world.step(0.5)
    world.controller.choose_mode("manual")
    world.page = True
    world.hold(80, 0)
    world.step(0.2)
    assert world.last == Decision(STOP, "manual", "controller", "waiting_for_key")


def test_a_gap_that_is_no_problem_yet_is_not_counted():
    world = World().manual()
    for _ in range(2):
        world.lose("rover", 0.4)
        world.step(0.5)
    world.lose("rover", 0.2)
    assert world.last.mode == "manual"


def test_blocked_time_from_before_does_not_count():
    world = World().auto()
    world.answer = (20, 90, True)
    world.step(4)
    world.controller.press_stop()
    world.step(0.2)
    assert world.controller.choose_mode("auto") is None
    world.step(4)
    assert world.last.mode == "auto"


@pytest.mark.parametrize("broken", [float("nan"), float("inf"), float("-inf")])
def test_a_value_that_is_no_number_never_drives(broken):
    world = World().manual()
    world.speed = broken
    assert world.step().command == Command(0, 10, False)
    world.speed, world.angle = 20, broken
    assert world.step().command == Command(20, 0, False)
    world = World().auto()
    world.answer = (broken, broken, False)
    assert world.step().command == Command(0, 0, False)


def test_a_drop_that_is_over_before_anybody_looks_is_recorded():
    world = World()
    world.step(1)
    good = world.time
    world.time += 1.2
    world.reply()
    assert world.drops == []
    world.controller.image(world.time)
    (drop,) = world.drops
    assert (drop.started_at, drop.lost, drop.action) == (good, "both", "continued")
    assert drop.ended_at == pytest.approx(good + 1.2)


def test_silence_of_the_rover_counts_from_its_answer():
    world = World().manual()
    world.time += 0.25
    answered = world.time - 0.2
    world.controller.person(50, 10, world.presses)
    world.controller.sent(Sent(world.last, answered, 0, 0, "accepted", answered, 0, 0))
    assert world.controller.decide().reason == "normal"
    world.time += 0.15
    world.controller.person(50, 10, world.presses)
    assert world.controller.decide().reason == "rover_silent"


def test_the_age_of_an_image_counts_from_its_arrival():
    world = World().auto()
    world.model = False
    world.step(0.2)
    late = ModelAnswer(99, world.time - 0.2, world.time, 200, 30, 0, False)
    world.controller.model(late)
    assert world.step(0.25).reason == "normal"
    assert world.step(0.1).reason == "image_too_old"


def test_taking_over_from_auto_does_not_forget_the_problems():
    world = World().auto()
    world.lose("rover", 0.6)
    world.step(0.2)
    world.hold(50, 10)
    assert world.step().mode == "manual"
    world.lose("rover", 0.5)
    assert world.stopped_by("repeated_drops")


def test_a_problem_is_told_before_the_waiting():
    world = World()
    world.step(0.5)
    world.rover = False
    world.controller.choose_mode("manual")
    assert world.step(0.2).reason == "waiting_for_key"
    assert world.step(0.3).reason == "rover_silent"


def test_a_drop_during_which_the_person_stops_did_not_stop_the_rover():
    world = World().manual()
    world.rover = False
    world.step(0.5)
    world.controller.press_stop()
    world.rover = True
    world.step()
    assert [(d.lost, d.action) for d in world.drops] == [("commands", "continued")]


def test_the_drop_that_was_one_too_many_is_recorded_as_the_stop():
    world = World().manual()
    for _ in range(3):
        world.lose("rover", 0.4)
        world.step(0.4)
    assert [d.action for d in world.drops] == ["continued", "continued", "stopped"]


def test_old_answers_are_forgotten_when_auto_starts_again():
    world = World().auto()
    world.controller.press_stop()
    world.model = False
    world.step(0.1)
    assert world.controller.choose_mode("auto") is None
    assert world.step(0.1) == Decision(STOP, "auto", "controller", "waiting_for_model")


def test_the_listener_may_ask_the_controller():
    world = World()
    seen = []
    world.controller = Controller(
        world.settings, lambda drop: seen.append(world.controller.state()), now=lambda: world.time
    )
    world.step(1)
    world.lose("rover", 0.5)
    world.step()
    world.lose("video", 1)
    world.step()
    assert len(seen) == 2


def test_a_program_that_froze_does_not_drive_on():
    for start in ("manual", "auto"):
        world = getattr(World(), start)()
        for _ in range(22):
            world.time = round(world.time + TICK, 3)
            world.controller.person(world.speed, world.angle, world.presses)
            world.controller.image(world.time)
            world.controller.model(ModelAnswer(999, world.time, world.time, 5, 30, 0, False))
            world.reply()
        assert world.controller.decide() == Decision(STOP, "stopped", "controller", "program_silent")


def test_a_short_freeze_changes_nothing():
    world = World().auto()
    for _ in range(18):
        world.time = round(world.time + TICK, 3)
        world.controller.person(world.speed, world.angle, world.presses)
        world.controller.image(world.time)
        world.controller.model(ModelAnswer(999, world.time, world.time, 5, 30, 0, False))
        world.reply()
    assert world.controller.decide().mode == "auto"


def test_a_mode_chosen_after_a_freeze_starts_fresh():
    world = World()
    world.step(0.5)
    world.time += 5
    world.controller.image(world.time)
    world.reply()
    assert world.controller.choose_mode("manual") is None
    world.time += 0.1
    world.controller.person(0, 0, 0)
    assert world.controller.decide().mode == "manual"


def test_after_close_no_drop_is_reported():
    world = World()
    world.step(0.5)
    world.controller.close()
    world.time += 3
    world.controller.image(world.time)
    world.reply()
    world.controller.decide()
    world.controller.close()
    assert world.drops == []


def test_the_state_tells_the_speed_of_the_command():
    world = World()
    assert world.controller.state().speed == 0
    world.auto()
    assert world.controller.state().speed == 30
    world.controller.press_stop()
    assert world.controller.state().speed == 0
    assert World().manual(speed=-20).controller.state().speed == -20
