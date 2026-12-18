from dataclasses import dataclass
from typing import Literal

Mode = Literal["stopped", "manual", "auto"]
DecidedBy = Literal["person", "model", "controller"]
Result = Literal["accepted", "refused", "no_reply"]
ShadowDecision = Literal["left", "forward", "right", "blocked"]
Lost = Literal["video", "commands", "both"]
Action = Literal["continued", "stopped"]


@dataclass(frozen=True)
class Image:
    number: int
    received_at: float
    jpeg: bytes
    camera_number: int | None = None
    captured_ms: int | None = None


@dataclass(frozen=True)
class Command:
    speed: float
    angle: float
    stop: bool


@dataclass(frozen=True)
class Decision:
    command: Command
    mode: Mode
    decided_by: DecidedBy
    reason: str
    image_number: int | None = None


@dataclass(frozen=True)
class Sent:
    decision: Decision
    sent_at: float
    left_power: int
    right_power: int
    result: Result
    replied_at: float | None = None
    reply_left: int | None = None
    reply_right: int | None = None


@dataclass(frozen=True)
class ModelAnswer:
    image_number: int
    image_received_at: float
    answered_at: float
    took_ms: float
    speed: float
    angle: float
    blocked: bool


@dataclass(frozen=True)
class ShadowAnswer:
    received_at: float
    decision: ShadowDecision
    score_left: float
    score_centre: float
    score_right: float
    confidence: float
    camera_number: int | None = None


@dataclass(frozen=True)
class Drop:
    started_at: float
    lost: Lost
    action: Action
    ended_at: float | None = None
