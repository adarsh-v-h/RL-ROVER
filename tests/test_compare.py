import contextlib
import dataclasses
import io
import os
import re
import sqlite3
import subprocess
import sys
import time

import pytest
from PIL import Image as Picture

from app.compare import TURN_DEG, compare, write_report
from app.recorder import Recorder
from app.settings import load_settings
from app.types import Image, ModelAnswer, ShadowAnswer


def jpeg(seed):
    out = io.BytesIO()
    Picture.new("RGB", (32, 24), (seed * 40 % 255, 90, 160)).save(out, "JPEG")
    return out.getvalue()


def record(tmp_path, ours=(), shadows=(), images=6, numbered=True):
    """ours: (image number, angle, blocked, took_ms); shadows: (camera number, decision, confidence)."""
    settings = dataclasses.replace(load_settings(), recordings_dir=str(tmp_path / "rec"))
    recorder = Recorder(settings, free_bytes=lambda folder: 10**12)
    recorder.start()
    for number in range(1, images + 1):
        camera = 100 + number if numbered else None
        recorder.image(Image(number, 10.0 + number, jpeg(number), camera_number=camera))
    for number, angle, blocked, took in ours:
        recorder.model(ModelAnswer(number, 10.0 + number, 10.1 + number, took, 20, angle, blocked))
    for camera, decision, confidence in shadows:
        recorder.shadow(ShadowAnswer(20.0, decision, 0.3, 0.4, 0.3, confidence, camera_number=camera))
    recorder.stop()
    return recorder.folder


def test_pairs_are_found_by_the_camera_number(tmp_path):
    folder = record(
        tmp_path,
        ours=[
            (1, 0, False, 80),
            (2, -40, False, 90),
            (3, 40, False, 100),
            (4, 0, True, 85),
            (6, 0, False, 70),
        ],
        shadows=[(101, "forward", 0.9), (102, "right", 0.8), (103, "right", 0.7), (104, "blocked", 0.6)],
    )
    result = compare(folder)
    assert (result.pairs, result.same) == (4, 3)
    assert result.table[("forward", "forward")] == 1
    assert result.table[("right", "left")] == 1
    assert result.table[("right", "right")] == 1
    assert result.table[("blocked", "blocked")] == 1
    assert len(result.table) == 16 and sum(result.table.values()) == 4
    assert (result.ours_only, result.shadow_only) == (1, 0)
    assert result.our_median_ms == 85
    (difference,) = result.different
    assert difference.camera_number == 102
    assert (difference.shadow, difference.ours, difference.angle) == ("right", "left", -40)
    assert difference.confidence == 0.8
    assert difference.file == "images/000002.jpg"


@pytest.mark.parametrize(
    ("angle", "blocked", "word"),
    [
        (-TURN_DEG - 0.1, False, "left"),
        (-TURN_DEG, False, "forward"),
        (0, False, "forward"),
        (TURN_DEG, False, "forward"),
        (TURN_DEG + 0.1, False, "right"),
        (60, True, "blocked"),
    ],
)
def test_our_answer_as_a_word(tmp_path, angle, blocked, word):
    folder = record(tmp_path, ours=[(1, angle, blocked, 50)], shadows=[(101, word, 0.5)])
    assert compare(folder).same == 1


def test_the_first_answer_counts_and_pictures_without_a_number_do_not_pair(tmp_path):
    folder = record(
        tmp_path,
        ours=[(1, 40, False, 50), (1, 0, False, 50), (2, 0, False, 50)],
        shadows=[(101, "right", 0.5), (101, "left", 0.5), (999, "forward", 0.5)],
    )
    result = compare(folder)
    assert (result.pairs, result.same) == (1, 1)
    assert (result.ours_only, result.shadow_only) == (1, 1)
    folder = record(tmp_path / "b", ours=[(1, 0, False, 50)], shadows=[(101, "forward", 0.5)], numbered=False)
    assert compare(folder).pairs == 0


def test_a_drive_without_pairs_is_no_error(tmp_path):
    folder = record(tmp_path, shadows=[(101, "left", 0.5)])
    result = compare(folder)
    assert (result.pairs, result.same, result.ours_only, result.shadow_only) == (0, 0, 0, 1)
    assert result.our_median_ms is None
    text = write_report(folder).read_text()
    assert "never judged the same picture" in text and "Auto" in text


def test_the_report(tmp_path):
    ours = [(n, 40 if n % 2 else 0, False, 90) for n in range(1, 81)]
    shadows = [(100 + n, "forward", 0.5) for n in range(1, 81)]
    folder = record(tmp_path, ours=ours, shadows=shadows, images=80)
    path = write_report(folder)
    assert path == folder / "comparison.md"
    text = path.read_text()
    assert folder.name in text
    assert "Both models judged 80 pictures. They agreed on 40 of them (50%)." in text
    assert text.count("(images/") == 30, "at most 30 differences, each with one link"
    assert "(images/000001.jpg)" in text and "(images/000059.jpg)" in text
    assert "(images/000061.jpg)" not in text and "(images/000002.jpg)" not in text
    assert "not which one is right" in text
    assert len(compare(folder).different) == 40
    assert "90 ms" in text, "the median of our times"
    for word in ("left", "forward", "right", "blocked"):
        assert word in text


def test_a_broken_drive_is_an_error(tmp_path):
    with pytest.raises(ValueError, match=re.escape(str(tmp_path / "nothing"))):
        compare(tmp_path / "nothing")
    (tmp_path / "empty").mkdir()
    with pytest.raises(ValueError, match=re.escape(str(tmp_path / "empty"))):
        compare(tmp_path / "empty")
    assert list((tmp_path / "empty").iterdir()) == []
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "drive.db").write_bytes(b"no database" * 50)
    with pytest.raises(ValueError, match=re.escape(str(tmp_path / "bad"))):
        compare(tmp_path / "bad")


def test_a_drive_that_is_still_recorded_can_be_compared(tmp_path):
    settings = dataclasses.replace(load_settings(), recordings_dir=str(tmp_path / "rec"))
    recorder = Recorder(settings, free_bytes=lambda folder: 10**12)
    recorder.start()
    try:
        recorder.image(Image(1, 1.0, jpeg(1), camera_number=101))
        recorder.model(ModelAnswer(1, 1.0, 1.1, 50, 20, 0, False))
        recorder.shadow(ShadowAnswer(1.2, "forward", 0.3, 0.4, 0.3, 0.5, camera_number=101))
        end = time.monotonic() + 3
        while time.monotonic() < end and compare(recorder.folder).pairs == 0:
            time.sleep(0.01)
        assert compare(recorder.folder).pairs == 1
        recorder.image(Image(2, 2.0, jpeg(2), camera_number=102))
    finally:
        recorder.stop()
    with contextlib.closing(sqlite3.connect(recorder.folder / "drive.db")) as db:
        assert db.execute("SELECT count(*) FROM images").fetchone() == (2,)


def test_the_command(tmp_path):
    folder = record(tmp_path, ours=[(1, 0, False, 50)], shadows=[(101, "forward", 0.5)])
    done = subprocess.run(
        [sys.executable, "-m", "app.compare", str(folder)], capture_output=True, text=True, timeout=30
    )
    assert done.returncode == 0, done.stderr
    assert "comparison.md" in done.stdout and "1 of them (100%)" in done.stdout
    done = subprocess.run(
        [sys.executable, "-m", "app.compare", str(tmp_path / "nothing")],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert done.returncode == 1 and "Traceback" not in done.stdout + done.stderr


def test_the_command_takes_the_newest_drive(tmp_path):
    older = record(tmp_path / "a", ours=[(1, 0, False, 50)], shadows=[(101, "left", 0.5)])
    newer = record(tmp_path / "b", ours=[(1, 0, False, 50)], shadows=[(101, "forward", 0.5)])
    (tmp_path / "recordings").mkdir()
    older.rename(tmp_path / "recordings" / "2026-12-18_10-00-00")
    newer.rename(tmp_path / "recordings" / "2026-12-18_11-00-00")
    env = {**os.environ, "PYTHONPATH": os.getcwd()}
    done = subprocess.run(
        [sys.executable, "-m", "app.compare"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert done.returncode == 0, done.stderr
    assert "2026-12-18_11-00-00" in done.stdout and "1 of them (100%)" in done.stdout
    assert not (tmp_path / "recordings" / "2026-12-18_10-00-00" / "comparison.md").exists()
