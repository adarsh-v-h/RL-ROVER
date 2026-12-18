import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    camera_stream_url: str = "http://192.168.4.50/stream"
    rover_http_url: str = "http://192.168.4.1"
    rover_ws_url: str = "ws://192.168.4.1:81/"
    min_power: int = 65
    max_power: int = 190
    forward_sign: int = 1
    swap_sides: bool = False
    auto_max_speed: int = 40
    max_image_age_s: float = 0.5
    page_silence_s: float = 0.3
    rover_silence_s: float = 0.3
    restart_limit_s: float = 1.0
    drop_window_s: float = 5.0
    blocked_limit_s: float = 5.0
    max_rover_timeout_ms: int = 300
    recordings_dir: str = "recordings"
    min_free_gb: float = 2.0
    model_dir: str = "models/depth-anything-v2-small"
    floor_bottom_m: float = 0.25
    floor_line_m: float = 0.5
    camera_view_deg: float = 54.0
    camera_ahead_m: float = 0.1
    rover_width_m: float = 0.24
    side_margin_m: float = 0.1
    full_speed_m_s: float = 0.5
    full_turn_deg_s: float = 290.0
    turn_speed: int = 20
    rover_protocol: str = "websocket"
    command_interval_s: float = 0.05
    reply_timeout_s: float = 0.2
    decision_life_s: float = 0.2


def _check(name: str, value, default) -> None:
    kind = type(default)
    ok = isinstance(value, (int, float)) if kind is float else isinstance(value, kind)
    if kind is not bool and isinstance(value, bool):
        ok = False
    if not ok:
        raise ValueError(f"{name}: expected {kind.__name__}, got {value!r}")


def _in_range(name: str, ok: bool, rule: str) -> None:
    if not ok:
        raise ValueError(f"{name}: {rule}")


def settings_file(given: Path | None) -> Path | None:
    toml = REPO_ROOT / "rover.toml"
    return given if given is not None or not toml.is_file() else toml


def load_settings(path: str | Path | None = None) -> Settings:
    if path is None:
        return Settings()
    with open(path, "rb") as file:
        raw = tomllib.load(file)
    defaults = Settings()
    known = {f.name for f in fields(Settings)}
    for name, value in raw.items():
        if name not in known:
            raise ValueError(f"{name}: unknown setting")
        _check(name, value, getattr(defaults, name))
    settings = Settings(**raw)
    _validate(settings)
    return settings


def _validate(s: Settings) -> None:
    _in_range("min_power", 0 <= s.min_power <= 255, "must be 0 to 255")
    _in_range("max_power", 0 <= s.max_power <= 255, "must be 0 to 255")
    _in_range(
        "min_power/max_power",
        s.min_power < s.max_power,
        f"min_power ({s.min_power}) must be below max_power ({s.max_power})",
    )
    _in_range("forward_sign", s.forward_sign in (1, -1), "must be 1 or -1")
    for name in ("auto_max_speed", "turn_speed"):
        _in_range(name, 0 <= getattr(s, name) <= 100, "must be 0 to 100")
    for name in (
        "max_image_age_s",
        "page_silence_s",
        "rover_silence_s",
        "restart_limit_s",
        "drop_window_s",
        "blocked_limit_s",
        "max_rover_timeout_ms",
        "floor_bottom_m",
        "floor_line_m",
        "camera_view_deg",
        "rover_width_m",
        "full_speed_m_s",
        "full_turn_deg_s",
        "command_interval_s",
        "reply_timeout_s",
        "decision_life_s",
    ):
        _in_range(name, getattr(s, name) > 0, "must be above 0")
    _in_range(
        "floor_bottom_m/floor_line_m",
        s.floor_bottom_m < s.floor_line_m,
        f"floor_bottom_m ({s.floor_bottom_m}) must be below floor_line_m ({s.floor_line_m})",
    )
    _in_range("camera_view_deg", s.camera_view_deg < 180, "must be below 180")
    for name in ("camera_ahead_m", "side_margin_m", "min_free_gb"):
        _in_range(name, getattr(s, name) >= 0, "must be 0 or more")
    _in_range("rover_protocol", s.rover_protocol in ("websocket", "http"), "must be websocket or http")
