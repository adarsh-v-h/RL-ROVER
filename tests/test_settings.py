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
    assert (s.forward_sign, s.swap_sides) == (1, False)
    assert s.auto_max_speed == 40
    assert (s.max_image_age_s, s.page_silence_s, s.restart_limit_s, s.drop_window_s) == (0.5, 0.3, 1.0, 5.0)
    assert s.max_rover_timeout_ms == 300
    assert s.min_free_gb == 2.0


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
        ("min_free_gb = -1", "min_free_gb"),
        ('min_power = "high"', "min_power"),
    ],
)
def test_a_wrong_setting_is_refused_by_name(tmp_path, text, name):
    with pytest.raises(ValueError, match=name):
        load_settings(write(tmp_path, text))


def test_a_missing_file_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_settings(tmp_path / "nothing.toml")


def test_settings_cannot_change_while_driving():
    with pytest.raises(dataclasses.FrozenInstanceError):
        load_settings().min_power = 10
