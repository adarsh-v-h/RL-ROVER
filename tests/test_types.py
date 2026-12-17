import dataclasses

import pytest

from app.types import Command, Decision, Drop, Image, ModelAnswer, Sent, ShadowAnswer

COMMAND = Command(30, -15, False)
DECISION = Decision(COMMAND, "auto", "model", "normal")


@pytest.mark.parametrize(
    ("value", "empty"),
    [
        (Image(1, 10.0, b"x"), {"camera_number", "captured_ms"}),
        (COMMAND, set()),
        (DECISION, {"image_number"}),
        (Sent(DECISION, 10.0, 102, 78, "no_reply"), {"replied_at", "reply_left", "reply_right"}),
        (ModelAnswer(1, 10.0, 10.1, 80.0, 30, 0, False), set()),
        (ShadowAnswer(10.0, "left", 0.6, 0.4, 0.3, 0.33), {"camera_number"}),
        (Drop(10.0, "video", "stopped"), {"ended_at"}),
    ],
    ids=lambda v: type(v).__name__,
)
def test_types_are_fixed_and_say_what_may_be_empty(value, empty):
    names = {f.name for f in dataclasses.fields(value)}
    assert {n for n in names if getattr(value, n) is None} == empty
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(value, next(iter(names)), 0)


def test_fields_are_in_the_planned_order():
    assert (COMMAND.speed, COMMAND.angle, COMMAND.stop) == (30, -15, False)
    assert (DECISION.command, DECISION.mode, DECISION.decided_by, DECISION.reason) == (
        COMMAND,
        "auto",
        "model",
        "normal",
    )
    shadow = ShadowAnswer(10.0, "left", 0.6, 0.4, 0.3, 0.33, 1842)
    assert (shadow.score_left, shadow.score_centre, shadow.score_right) == (0.6, 0.4, 0.3)
    assert (shadow.confidence, shadow.camera_number) == (0.33, 1842)
