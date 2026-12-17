import dataclasses
import io
import socket
import statistics
import time

import numpy as np
import pytest
from app.depth import DepthModel
from PIL import Image as Picture

from app.settings import load_settings


def jpeg(picture):
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=85)
    return out.getvalue()


def room(width=320, height=240):
    """A grey floor up to a light wall, with a dark box standing on the floor at the left."""
    rows, columns = np.mgrid[0:height, 0:width]
    floor = rows > height * 0.5
    shade = np.where(floor, 60 + 120 * (rows / height), 210.0)
    tiles = floor & (((columns - width / 2) / np.maximum(rows - height * 0.45, 1) * 4).astype(int) % 2 == 0)
    image = np.stack([shade - 25 * tiles] * 3, 2)
    top, bottom, left, right = (int(v) for v in (height * 0.35, height * 0.9, width * 0.1, width * 0.35))
    image[top:bottom, left:right] = (40, 50, 90)
    return Picture.fromarray(image.clip(0, 255).astype(np.uint8))


@pytest.fixture(scope="module")
def model():
    return DepthModel(load_settings())


pytestmark = [pytest.mark.model, pytest.mark.timeout(120)]


@pytest.mark.parametrize("size", [(320, 240), (640, 480), (400, 300)])
def test_the_answer_has_one_size(model, size):
    near = model.look(jpeg(room(*size)))
    assert near.shape == (518, 686) and near.dtype == np.float32
    assert np.isfinite(near).all()


def test_larger_is_nearer(model):
    near = model.look(jpeg(room()))
    floor = np.median(near[:, 300:640], 1)
    assert floor[500] > floor[400] > floor[300], "the floor comes nearer towards the bottom"
    box = near[250:400, 100:200].mean()
    wall = near[100:160, 400:600].mean()
    assert box > wall


def test_the_same_picture_gives_the_same_answer(model):
    data = jpeg(room())
    assert np.allclose(model.look(data), model.look(data), rtol=1e-3, atol=1e-3)


def test_a_grey_picture_works(model):
    assert model.look(jpeg(room().convert("L"))).shape == (518, 686)


@pytest.mark.parametrize("data", [b"", b"no image", jpeg(room())[:1500], b"\xff\xd8\xff\xd9"])
def test_bytes_that_are_no_image_are_an_error(model, data):
    with pytest.raises(ValueError):
        model.look(data)


def test_it_is_fast_enough_for_driving(model):
    data = jpeg(room())
    times = []
    for _ in range(20):
        began = time.monotonic()
        model.look(data)
        times.append(time.monotonic() - began)
    assert statistics.median(times) < 0.2


def test_it_loads_without_internet(monkeypatch):
    def no_internet(*args, **kwargs):
        raise OSError("no internet")

    monkeypatch.setattr(socket.socket, "connect", no_internet)
    monkeypatch.setattr(socket, "getaddrinfo", no_internet)
    assert DepthModel(load_settings()).look(jpeg(room())).shape == (518, 686)


def test_missing_files_are_told_with_the_command(tmp_path):
    settings = dataclasses.replace(load_settings(), model_dir=str(tmp_path / "none"))
    with pytest.raises(FileNotFoundError, match="app.model_files"):
        DepthModel(settings)
    assert not (tmp_path / "none").exists()
