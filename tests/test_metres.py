import dataclasses
import math

import numpy as np
import pytest
from app.metres import Floor

from app.settings import load_settings

SETTINGS = dataclasses.replace(load_settings(), floor_bottom_m=0.25, floor_line_m=0.5)
H, W = 259, 343
TAN = math.tan(math.radians(SETTINGS.camera_view_deg / 2))


def scene(*boxes, scale=3.0, shift=0.7, noise=0.0, height=H, width=W, settings=SETTINGS):
    """What a depth model sees: a floor, a wall at 8 m and boxes (distance, left, right) in metres."""
    rows = (np.arange(height) + 0.5) / height
    bottom, line = 1 / settings.floor_bottom_m, 1 / settings.floor_line_m
    floor = line + (bottom - line) * (rows - 0.75) / 0.25
    inverse = np.repeat(np.maximum(floor, 1 / 8)[:, None], width, 1)
    sides = (2 * (np.arange(width) + 0.5) / width - 1) * TAN
    for distance, left, right in boxes:
        covered = (sides * distance >= left) & (sides * distance <= right)
        inverse[:, covered] = np.maximum(inverse[:, covered], 1 / distance)
    if noise:
        inverse = inverse * np.random.default_rng(3).normal(1, noise, inverse.shape)
    return (scale * inverse + shift).astype(np.float32)


def test_an_empty_floor_has_no_obstacles():
    points = Floor(SETTINGS).points(scene())
    assert points.shape == (0, 2)


def test_an_empty_floor_with_noise_has_no_obstacles():
    assert Floor(SETTINGS).points(scene(noise=0.03)).shape == (0, 2)


@pytest.mark.parametrize("distance", [0.4, 0.7, 1.2, 2.0, 2.8])
def test_a_box_is_where_it_is(distance):
    points = Floor(SETTINGS).points(scene((distance, 0.05, 0.30)))
    assert len(points) >= 1
    assert np.allclose(points[:, 0], distance, rtol=0.05)
    strip = 2 * distance * TAN / 40
    assert points[:, 1].min() >= 0.05 - strip and points[:, 1].max() <= 0.30 + strip
    assert points[:, 1].max() > 0.05


def test_left_is_negative():
    points = Floor(SETTINGS).points(scene((0.7, -0.30, -0.05)))
    assert len(points) and (points[:, 1] < 0).all()


@pytest.mark.parametrize(("scale", "shift"), [(0.01, 0), (1, -0.1), (40, 12)])
def test_the_models_own_scale_does_not_matter(scale, shift):
    points = Floor(SETTINGS).points(scene((1.0, 0.0, 0.3), scale=scale, shift=shift))
    assert np.allclose(points[:, 0], 1.0, rtol=0.05)


def test_any_picture_size_works():
    points = Floor(SETTINGS).points(scene((1.0, 0.0, 0.3), height=518, width=686))
    assert np.allclose(points[:, 0], 1.0, rtol=0.05)


def test_other_floor_measurements_are_used():
    other = dataclasses.replace(SETTINGS, floor_bottom_m=0.4, floor_line_m=0.9)
    points = Floor(other).points(scene((1.5, 0.0, 0.3), settings=other))
    assert np.allclose(points[:, 0], 1.5, rtol=0.05)


def test_the_nearest_of_two_things_in_a_row_counts():
    points = Floor(SETTINGS).points(scene((2.0, -2, 2), (0.8, -0.1, 0.1)))
    middle = points[abs(points[:, 1]) < 0.05]
    assert len(middle) and np.allclose(middle[:, 0], 0.8, rtol=0.05)
    assert points[:, 0].max() == pytest.approx(2.0, rel=0.05)


def test_far_things_are_left_out():
    assert Floor(SETTINGS).points(scene((4.0, -1, 1))).shape == (0, 2)


@pytest.mark.parametrize(
    "near",
    [
        np.full((H, W), 5.0, np.float32),
        np.zeros((H, W), np.float32),
        np.full((H, W), np.nan, np.float32),
        -scene(),
        scene((0.2, -2, 2)),
        scene((0.26, -2, 2)),
        scene((0.3, -2, 2)),
        scene((0.33, -2, 2)),
    ],
    ids=[
        "flat",
        "zero",
        "not a number",
        "upside down",
        "wall at the bumper",
        "wall just ahead",
        "wall at 30 cm",
        "wall at 33 cm",
    ],
)
def test_a_floor_that_cannot_be_seen_is_none(near):
    assert Floor(SETTINGS).points(near) is None


def test_the_picture_is_not_changed():
    near = scene((1.0, 0, 0.3))
    before = near.copy()
    Floor(SETTINGS).points(near)
    assert np.array_equal(near, before)


def value(distance):
    return np.float32(3.0 / distance + 0.7)


def test_a_wall_at_45_cm_is_measured():
    points = Floor(SETTINGS).points(scene((0.45, -2, 2)))
    assert len(points) == 40 and np.allclose(points[:, 0], 0.45, rtol=0.05)


@pytest.mark.parametrize("view", [54.0, 90.0])
def test_the_strips_are_even_in_the_picture(view):
    points = Floor(dataclasses.replace(SETTINGS, camera_view_deg=view)).points(scene((1.0, -2, 2)))
    assert len(points) == 40
    middles = (2 * (np.arange(40) + 0.5) / 40 - 1) * math.tan(math.radians(view / 2))
    assert np.allclose(np.sort(points[:, 1] / points[:, 0]), middles, atol=1e-6)


def test_a_thing_that_hangs_above_the_floor_counts():
    near = scene()
    near[int(0.40 * H) : int(0.48 * H), W // 2 :] = value(2.0)
    points = Floor(SETTINGS).points(near)
    assert len(points) and (points[:, 1] > -0.06).all()
    assert np.allclose(points[:, 0], 2.0, rtol=0.05)


def test_a_thing_high_above_the_rover_is_ignored():
    near = scene()
    near[: int(0.30 * H)] = value(1.0)
    assert Floor(SETTINGS).points(near).shape == (0, 2)


def test_a_speck_is_ignored_and_does_not_set_the_distance():
    near = scene()
    near[int(0.42 * H) : int(0.42 * H) + 3, 100:103] = value(0.5)
    assert Floor(SETTINGS).points(near).shape == (0, 2)
    near = scene((2.0, -2, 2))
    near[int(0.42 * H) : int(0.42 * H) + 3, 100:103] = value(0.5)
    assert np.allclose(Floor(SETTINGS).points(near)[:, 0], 2.0, rtol=0.05)


def test_an_uneven_floor_is_no_obstacle_but_a_low_thing_is():
    rows, columns = slice(int(0.55 * H), int(0.90 * H)), slice(0, W // 3)
    for nearer, found in ((1.15, False), (1.5, True)):
        near = scene()
        near[rows, columns] = (near[rows, columns] - 0.7) * nearer + 0.7
        points = Floor(SETTINGS).points(near)
        assert (len(points) > 0) is found
        assert (points[:, 1] < 0).all()


def test_near_things_at_both_edges_do_not_spoil_the_fit():
    points = Floor(SETTINGS).points(scene((0.35, -2, -0.08), (0.35, 0.08, 2), (1.0, -0.05, 0.05)))
    middle = points[abs(points[:, 1]) < 0.04]
    assert len(middle) and np.allclose(middle[:, 0], 1.0, rtol=0.05)
