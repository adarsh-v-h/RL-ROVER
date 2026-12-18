import dataclasses

import pytest

from app.settings import load_settings


def write(tmp_path, text):
    path = tmp_path / "settings.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_defaults_match_the_rover_as_built():
    s = load_settings()
    assert s.camera_stream_url == "http://192.168.4.50/stream"
    assert s.rover_http_url == "http://192.168.4.1"
    assert s.rover_ws_url == "ws://192.168.4.1:81/"
    assert (s.min_power, s.max_power) == (65, 190)
    assert s.forward_sign == 1 and s.swap_sides is False
    assert s.auto_max_speed == 40
    assert (s.max_image_age_s, s.page_silence_s, s.rover_silence_s, s.restart_limit_s, s.drop_window_s) == (
        0.5,
        0.3,
        0.3,
        1.0,
        5.0,
    )
    assert s.max_rover_timeout_ms == 300
    assert s.min_free_gb == 2.0
    assert (s.recordings_dir, s.model_dir) == ("recordings", "models/depth-anything-v2-small")
    assert (s.floor_bottom_m, s.floor_line_m, s.camera_view_deg, s.camera_ahead_m) == (0.25, 0.5, 54, 0.1)
    assert (s.rover_width_m, s.side_margin_m) == (0.24, 0.1)
    assert (s.full_speed_m_s, s.full_turn_deg_s, s.turn_speed) == (0.5, 290, 20)


def test_file_changes_only_the_names_it_has(tmp_path):
    s = load_settings(write(tmp_path, "min_power = 90\nswap_sides = true\n"))
    assert (s.min_power, s.swap_sides) == (90, True)
    assert (s.max_power, s.auto_max_speed) == (190, 40)


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("min_powr = 90", "min_powr"),
        ("max_power = 256", "max_power"),
        ("min_power = -1", "min_power"),
        ("min_power = 190", "min_power"),
        ("forward_sign = 0", "forward_sign"),
        ("auto_max_speed = 101", "auto_max_speed"),
        ("max_image_age_s = 0", "max_image_age_s"),
        ("page_silence_s = -0.1", "page_silence_s"),
        ("rover_silence_s = -0.1", "rover_silence_s"),
        ("min_free_gb = -1", "min_free_gb"),
        ("blocked_limit_s = 0", "blocked_limit_s"),
        ("floor_bottom_m = 0", "floor_bottom_m"),
        ("floor_bottom_m = 0.5", "floor_line_m"),
        ("floor_line_m = 0.2", "floor_bottom_m"),
        ("camera_view_deg = 0", "camera_view_deg"),
        ("camera_view_deg = 180", "camera_view_deg"),
        ("camera_ahead_m = -0.1", "camera_ahead_m"),
        ("rover_width_m = 0", "rover_width_m"),
        ("side_margin_m = -0.1", "side_margin_m"),
        ("full_speed_m_s = 0", "full_speed_m_s"),
        ("full_turn_deg_s = 0", "full_turn_deg_s"),
        ("turn_speed = -1", "turn_speed"),
        ("turn_speed = 101", "turn_speed"),
        ("turn_speed = 20.5", "turn_speed"),
        ("command_interval_s = 0", "command_interval_s"),
        ("reply_timeout_s = 0", "reply_timeout_s"),
        ("decision_life_s = 0", "decision_life_s"),
        ('rover_protocol = "udp"', "rover_protocol"),
        ('min_power = "high"', "min_power"),
        ("min_power = 65.5", "min_power"),
        ("min_power = true", "min_power"),
        ("swap_sides = 1", "swap_sides"),
        ("recordings_dir = 5", "recordings_dir"),
        ("forward_sign = 2", "forward_sign"),
        ("auto_max_speed = -1", "auto_max_speed"),
        ("page_silence_s = 0", "page_silence_s"),
        ("rover_silence_s = 0", "rover_silence_s"),
        ("restart_limit_s = 0", "restart_limit_s"),
        ("drop_window_s = 0", "drop_window_s"),
        ("max_rover_timeout_ms = 0", "max_rover_timeout_ms"),
    ],
)
def test_a_wrong_setting_is_refused_by_name(tmp_path, text, name):
    with pytest.raises(ValueError, match=name):
        load_settings(write(tmp_path, text))


def test_edge_values_and_whole_seconds_are_allowed(tmp_path):
    text = (
        "min_power = 0\nmax_power = 255\nauto_max_speed = 100\n"
        "min_free_gb = 0\nforward_sign = -1\nrestart_limit_s = 1\n"
    )
    s = load_settings(write(tmp_path, text))
    assert (s.min_power, s.max_power, s.auto_max_speed) == (0, 255, 100)
    assert (s.min_free_gb, s.forward_sign, s.restart_limit_s) == (0, -1, 1)


def test_edge_values_of_the_model_are_allowed(tmp_path):
    text = (
        "camera_ahead_m = 0\nside_margin_m = 0\nturn_speed = 0\nfull_speed_m_s = 1\ncamera_view_deg = 60.5\n"
    )
    s = load_settings(write(tmp_path, text))
    assert (s.camera_ahead_m, s.side_margin_m, s.turn_speed) == (0, 0, 0)
    assert (s.full_speed_m_s, s.camera_view_deg) == (1, 60.5)


def test_a_missing_file_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_settings(tmp_path / "nothing.toml")


def test_settings_cannot_change_while_driving():
    with pytest.raises(dataclasses.FrozenInstanceError):
        load_settings().min_power = 10
