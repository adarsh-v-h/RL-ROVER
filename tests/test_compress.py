import contextlib
import dataclasses
import io
import logging
import os
import random
import shutil
import signal
import sqlite3
import subprocess
import sys
import time

import numpy as np
import pytest
from PIL import Image as Picture

from app.compress import compress_all, compress_drive, read_image
from app.recorder import Recorder
from app.settings import load_settings
from app.types import Image


def photo(seed):
    rng = np.random.default_rng(seed)
    small = rng.integers(0, 255, (12, 16, 3), dtype=np.uint8)
    out = io.BytesIO()
    Picture.fromarray(small).resize((320, 240)).save(out, "JPEG", quality=80)
    return out.getvalue()


def drive(tmp_path, jpegs):
    recorder = Recorder(dataclasses.replace(load_settings(), recordings_dir=str(tmp_path), min_free_gb=0.0))
    recorder.start()
    for number, body in enumerate(jpegs, 1):
        recorder.image(Image(number, 1000.0 + number, body))
    recorder.stop()
    assert recorder.warning is None
    return recorder.folder


def files(folder):
    with contextlib.closing(sqlite3.connect(folder / "drive.db")) as db:
        return [file for (file,) in db.execute("SELECT file FROM images ORDER BY number")]


def on_disk(folder):
    return sorted(f"images/{p.name}" for p in (folder / "images").iterdir())


def test_images_become_smaller_and_come_back_exactly(tmp_path):
    jpegs = [photo(i) for i in range(30)]
    folder = drive(tmp_path, jpegs)
    assert compress_drive(folder) == (30, 0)
    assert files(folder) == [f"images/{n:06d}.jxl" for n in range(1, 31)]
    assert on_disk(folder) == files(folder)
    assert [read_image(folder, file) for file in files(folder)] == jpegs
    assert sum((folder / f).stat().st_size for f in files(folder)) < sum(map(len, jpegs))


def test_read_image_also_reads_a_jpeg(tmp_path):
    folder = drive(tmp_path, [photo(1)])
    assert read_image(folder, "images/000001.jpg") == photo(1)


def test_a_broken_image_stays_as_it_is(tmp_path):
    broken = photo(2)[:700]
    folder = drive(tmp_path, [photo(1), broken, b"no image", photo(3)])
    assert compress_drive(folder) == (2, 2)
    assert [file[-5:] for file in files(folder)] == ["1.jxl", "2.jpg", "3.jpg", "4.jxl"]
    assert on_disk(folder) == sorted(files(folder))
    assert (folder / "images/000002.jpg").read_bytes() == broken


def test_a_second_run_does_nothing(tmp_path):
    folder = drive(tmp_path, [photo(i) for i in range(5)])
    compress_drive(folder)
    before = {p: p.stat().st_mtime_ns for p in (folder / "images").iterdir()}
    assert compress_drive(folder) == (0, 0)
    assert {p: p.stat().st_mtime_ns for p in (folder / "images").iterdir()} == before


def test_an_image_that_would_not_come_back_is_kept(tmp_path, monkeypatch):
    import imagecodecs

    folder = drive(tmp_path, [photo(1), photo(2)])
    monkeypatch.setattr(imagecodecs, "jpegxl_decode_jpeg", lambda data, *a, **k: photo(9))
    assert compress_drive(folder) == (0, 2)
    assert files(folder) == on_disk(folder) == ["images/000001.jpg", "images/000002.jpg"]


def test_left_overs_of_an_interrupted_run_are_cleaned_up(tmp_path):
    jpegs = [photo(i) for i in range(4)]
    folder = drive(tmp_path, jpegs)
    (folder / "images/000002.jxl").write_bytes(b"half a file")
    assert compress_drive(folder)[0] == 4
    assert on_disk(folder) == files(folder)
    (folder / "images/000003.jpg").write_bytes(jpegs[2])
    compress_drive(folder)
    assert on_disk(folder) == files(folder) == [f"images/{n:06d}.jxl" for n in range(1, 5)]
    assert [read_image(folder, file) for file in files(folder)] == jpegs


def test_killed_at_any_moment_nothing_is_lost(tmp_path):
    jpegs = [photo(i) for i in range(400)]
    folder = drive(tmp_path, jpegs)
    code = f"from app.compress import compress_drive as c; from pathlib import Path; c(Path({str(folder)!r}))"
    chance = random.Random(4)
    half_done = 0
    for _ in range(6):
        before = len(list((folder / "images").glob("*.jxl")))
        running = subprocess.Popen([sys.executable, "-c", code], stderr=subprocess.DEVNULL)
        while running.poll() is None and len(list((folder / "images").glob("*.jxl"))) <= before:
            time.sleep(0.001)
        time.sleep(chance.random() * 0.02)
        running.send_signal(signal.SIGKILL)
        running.wait()
        named = files(folder)
        assert [read_image(folder, file) for file in named] == jpegs
        half_done += len(list((folder / "images").glob("*.jpg"))) > 0
    assert half_done >= 2, "the kills came too late to prove anything"
    compress_drive(folder)
    assert on_disk(folder) == files(folder) == [f"images/{n:06d}.jxl" for n in range(1, 401)]
    assert [read_image(folder, file) for file in files(folder)] == jpegs


def test_all_drives_and_a_broken_one(tmp_path):
    first = drive(tmp_path, [photo(1)])
    broken = tmp_path / "2000-01-01_00-00-00"
    (broken / "images").mkdir(parents=True)
    (broken / "drive.db").write_bytes(b"this is not a database" * 100)
    (tmp_path / "notes").mkdir()
    (tmp_path / "file.txt").write_text("x")
    last = tmp_path / "2999-01-01_00-00-00"
    drive(tmp_path / "other", [photo(2), photo(3)]).rename(last)
    seen = []
    compress_all(tmp_path, lambda folder, done, kept: seen.append((folder.name, done, kept)))
    assert [s for s in seen if s[0] != broken.name] == [(first.name, 1, 0), (last.name, 2, 0)]
    assert files(last) == ["images/000001.jxl", "images/000002.jxl"]


def test_no_recordings_yet_is_fine(tmp_path):
    compress_all(tmp_path / "nothing")


@pytest.mark.parametrize("file", ["../secret.jpg", "images/../../secret.jpg", "ABS", "images/sub/secret.jpg"])
def test_read_image_stays_in_its_folder(tmp_path, file):
    folder = drive(tmp_path, [photo(1)])
    for place in (folder.parent / "secret.jpg", folder / "images/sub/secret.jpg"):
        place.parent.mkdir(exist_ok=True)
        place.write_bytes(b"secret")
    with pytest.raises(ValueError):
        read_image(folder, str(folder.parent / "secret.jpg") if file == "ABS" else file)


def test_the_row_changes_before_the_jpeg_is_deleted(tmp_path, monkeypatch):
    folder = drive(tmp_path, [photo(i) for i in range(20)])
    wrong = []

    def after_a_crash():
        copy = tmp_path / "copy"
        copy.mkdir(exist_ok=True)
        for name in ("drive.db", "drive.db-wal"):
            (copy / name).unlink(missing_ok=True)
            if (folder / name).exists():
                shutil.copy(folder / name, copy / name)
        return files(copy)

    def checked(real):
        def remove(path, *a, **k):
            name = f"images/{os.path.basename(os.fspath(path))}"
            if name.startswith("images/0") and name.endswith(".jpg") and name in after_a_crash():
                wrong.append(name)
            return real(path, *a, **k)

        return remove

    monkeypatch.setattr(os, "unlink", checked(os.unlink))
    monkeypatch.setattr(os, "remove", checked(os.remove))
    assert compress_drive(folder) == (20, 0)
    assert wrong == []


def test_the_command_compresses_the_drives_of_the_settings(tmp_path):
    folder = drive(tmp_path / "recordings", [photo(1)])
    command = [sys.executable, "-m", "app.compress"]
    env = {**os.environ, "PYTHONPATH": os.getcwd()}
    done = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    assert folder.name in done.stdout
    assert files(folder) == ["images/000001.jxl"]


def test_the_only_copy_is_never_deleted(tmp_path):
    jpegs = [photo(1), photo(2)]
    folder = drive(tmp_path, jpegs)
    compress_drive(folder)
    with contextlib.closing(sqlite3.connect(folder / "drive.db")) as db, db:
        db.execute("UPDATE images SET file = replace(file, '.jxl', '.jpg')")
    (folder / "images/000002.jxl").write_bytes(b"damaged")
    assert compress_drive(folder) == (1, 1)
    assert files(folder) == ["images/000001.jxl", "images/000002.jpg"]
    assert read_image(folder, "images/000001.jxl") == jpegs[0]
    assert (folder / "images/000002.jxl").read_bytes() == b"damaged"


def test_a_drive_in_use_is_left_alone(tmp_path):
    settings = dataclasses.replace(load_settings(), recordings_dir=str(tmp_path))
    recorder = Recorder(settings, free_bytes=lambda folder: 10**12)
    recorder.start()
    try:
        recorder.image(Image(1, 1.0, photo(1)))
        while not files(recorder.folder):
            time.sleep(0.01)
        with pytest.raises(sqlite3.OperationalError):
            compress_drive(recorder.folder)
        assert on_disk(recorder.folder) == files(recorder.folder) == ["images/000001.jpg"]
        recorder.image(Image(2, 2.0, photo(2)))
    finally:
        recorder.stop()
    assert recorder.warning is None
    assert compress_drive(recorder.folder) == (2, 0)


def test_two_compressions_at_once_lose_nothing(tmp_path):
    jpegs = [photo(i % 8) for i in range(400)]
    folder = drive(tmp_path, jpegs)
    code = f"from app.compress import compress_drive as c; from pathlib import Path; c(Path({str(folder)!r}))"
    started = [subprocess.Popen([sys.executable, "-c", code], stderr=subprocess.DEVNULL) for _ in range(3)]
    codes = [p.wait(60) for p in started]
    assert 0 in codes
    assert [read_image(folder, file) for file in files(folder)] == jpegs
    assert on_disk(folder) == files(folder)


def test_compress_all_reports_a_broken_drive_but_not_one_in_use(tmp_path, caplog):
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "drive.db").write_bytes(b"not a database" * 100)
    busy = tmp_path / "busy"
    busy.mkdir()
    holder = sqlite3.connect(busy / "drive.db")
    holder.execute("CREATE TABLE images (number INTEGER, file TEXT)")
    holder.commit()
    holder.execute("BEGIN EXCLUSIVE")
    try:
        with caplog.at_level(logging.ERROR):
            compress_all(tmp_path)
    finally:
        holder.close()
    named = [record.getMessage() for record in caplog.records]
    assert any("broken" in message for message in named)
    assert not any("busy" in message for message in named)
