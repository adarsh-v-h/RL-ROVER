import contextlib
import dataclasses
import sqlite3
import threading
import time
from datetime import datetime

import pytest
from app.recorder import Recorder

from app.settings import load_settings
from app.types import Command, Decision, Drop, Image, ModelAnswer, Sent, ShadowAnswer

PLENTY = 500_000_000_000
DRIVE = Decision(Command(30.5, -12.25, False), "auto", "model", "normal", 1)
STOP = Decision(Command(0, 0, True), "stopped", "controller", "rover_silent")


def jpeg(number):
    return b"\xff\xd8" + bytes([number % 256]) * 900 + b"\xff\xd9"


def image(number):
    return Image(number, 1000.5 + number, jpeg(number), 5000 + number, 40 * number)


@pytest.fixture
def make(tmp_path):
    made = []

    def build(free=lambda folder: PLENTY, start=True, **changes):
        changes["recordings_dir"] = str(tmp_path / "new" / "rec")
        settings = dataclasses.replace(load_settings(), **changes)
        recorder = Recorder(settings, now=lambda: 1234.5, free_bytes=free)
        if start:
            recorder.start()
        made.append(recorder)
        return recorder

    yield build
    for recorder in made:
        recorder.stop()


def rows(recorder, sql):
    with contextlib.closing(sqlite3.connect(recorder.folder / "drive.db")) as db:
        return db.execute(sql).fetchall()


def wait_for(check, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


def test_folder_is_named_after_the_start_time(make):
    before = datetime.now().replace(microsecond=0)
    recorder = make()
    started = datetime.strptime(recorder.folder.name, "%Y-%m-%d_%H-%M-%S")
    assert before <= started <= datetime.now()
    assert (recorder.folder / "images").is_dir()


def test_two_drives_in_the_same_second_get_their_own_folders(make):
    folders = [make().folder for _ in range(4)]
    assert len(set(folders)) == 4
    assert all((f / "drive.db").is_file() for f in folders)
    assert any(f.name.endswith("-2") for f in folders)


def test_everything_comes_back_as_it_was(make):
    recorder = make()
    recorder.image(image(1))
    recorder.image(Image(2, 1002.5, jpeg(2)))
    recorder.sent(Sent(DRIVE, 1003.25, 102, -78, "accepted", 1003.26, 101, -77))
    recorder.sent(Sent(STOP, 1004.0, 0, 0, "no_reply"))
    recorder.model(ModelAnswer(1, 1001.5, 1001.6, 81.5, 30.5, -12.25, False))
    recorder.model(ModelAnswer(2, 1002.5, 1002.6, 80, 20, 90, True))
    recorder.shadow(ShadowAnswer(1001.7, "left", 0.6, 0.4, 0.3, 0.2, 5001))
    recorder.drop(Drop(1005.0, "both", "stopped", 1007.5))
    recorder.drop(Drop(1008.0, "video", "continued"))
    recorder.rover_moved(0, 0, "timeout")
    recorder.stop()

    assert rows(recorder, "SELECT * FROM images ORDER BY number") == [
        (1, 1001.5, 5001, 40, "images/000001.jpg"),
        (2, 1002.5, None, None, "images/000002.jpg"),
    ]
    assert (recorder.folder / "images/000001.jpg").read_bytes() == jpeg(1)
    assert (recorder.folder / "images/000002.jpg").read_bytes() == jpeg(2)
    assert rows(
        recorder,
        "SELECT sent_at, mode, decided_by, reason, image_number, speed, angle, stop, left_power,"
        " right_power, result, replied_at, reply_left, reply_right FROM commands ORDER BY id",
    ) == [
        (1003.25, "auto", "model", "normal", 1, 30.5, -12.25, 0, 102, -78, "accepted", 1003.26, 101, -77),
        (1004.0, "stopped", "controller", "rover_silent", None, 0, 0, 1, 0, 0, "no_reply", None, None, None),
    ]
    assert rows(
        recorder, "SELECT image_number, answered_at, took_ms, speed, angle, blocked FROM model_answers"
    ) == [(1, 1001.6, 81.5, 30.5, -12.25, 0), (2, 1002.6, 80, 20, 90, 1)]
    assert rows(
        recorder,
        "SELECT received_at, camera_number, decision, score_left, score_centre, score_right, confidence"
        " FROM shadow_answers",
    ) == [(1001.7, 5001, "left", 0.6, 0.4, 0.3, 0.2)]
    assert rows(recorder, "SELECT started_at, ended_at, lost, action FROM drops") == [
        (1005.0, 1007.5, "both", "stopped"),
        (1008.0, None, "video", "continued"),
    ]
    assert rows(recorder, "SELECT moved_at, left_power, right_power, moved_by FROM rover_moves") == [
        (1234.5, 0, 0, "timeout")
    ]
    assert recorder.warning is None


def test_things_are_on_disk_at_once(make):
    recorder = make()
    recorder.image(image(1))
    recorder.sent(Sent(STOP, 1.0, 0, 0, "no_reply"))
    assert wait_for(lambda: rows(recorder, "SELECT count(*) FROM commands") == [(1,)], 2)
    assert rows(recorder, "SELECT file FROM images") == [("images/000001.jpg",)]
    assert (recorder.folder / "images/000001.jpg").read_bytes() == jpeg(1)
    assert rows(recorder, "PRAGMA journal_mode") == [("wal",)]


def test_many_threads_at_once_lose_nothing(make):
    recorder = make()

    def images():
        for number in range(1, 301):
            recorder.image(image(number))

    def commands():
        for _ in range(300):
            recorder.sent(Sent(DRIVE, 1.0, 1, 1, "accepted", 1.0, 1, 1))

    threads = [threading.Thread(target=images), *(threading.Thread(target=commands) for _ in range(3))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    recorder.stop()
    assert rows(recorder, "SELECT count(*), min(number), max(number) FROM images") == [(300, 1, 300)]
    assert rows(recorder, "SELECT count(*) FROM commands") == [(900,)]
    assert len(list((recorder.folder / "images").iterdir())) == 300
    assert recorder.warning is None


def test_saving_never_waits_for_a_slow_disk(make):
    slow = threading.Event()

    def free(folder):
        slow.wait(3)
        return PLENTY

    recorder = make(free)
    timer = threading.Timer(1.0, slow.set)
    timer.start()
    began = time.monotonic()
    for number in range(1, 51):
        recorder.image(image(number))
        recorder.sent(Sent(STOP, 1.0, 0, 0, "no_reply"))
    took = time.monotonic() - began
    slow.set()
    timer.cancel()
    assert took < 0.5
    recorder.stop()
    assert rows(recorder, "SELECT count(*) FROM images WHERE file IS NOT NULL") == [(50,)]


def test_a_nearly_full_disk_stops_the_images_only(make):
    free = [2_000_000_000]
    recorder = make(lambda folder: free[0], min_free_gb=2.0)
    recorder.image(image(1))
    assert wait_for(lambda: len(rows(recorder, "SELECT * FROM images")) == 1)
    assert recorder.warning is None
    free[0] = 1_999_999_999
    recorder.image(image(2))
    recorder.sent(Sent(STOP, 1.0, 0, 0, "no_reply"))
    assert wait_for(lambda: len(rows(recorder, "SELECT * FROM commands")) == 1)
    assert recorder.warning == "disk_full"
    free[0] = PLENTY
    recorder.image(image(3))
    assert wait_for(lambda: len(rows(recorder, "SELECT * FROM images")) == 3)
    assert wait_for(lambda: recorder.warning is None)
    recorder.stop()
    assert rows(recorder, "SELECT file FROM images ORDER BY number") == [
        ("images/000001.jpg",),
        (None,),
        ("images/000003.jpg",),
    ]
    assert sorted(p.name for p in (recorder.folder / "images").iterdir()) == ["000001.jpg", "000003.jpg"]


def test_a_failed_image_file_keeps_its_row_and_the_rest(make):
    recorder = make()
    (recorder.folder / "images").rmdir()
    recorder.image(image(1))
    recorder.sent(Sent(STOP, 1.0, 0, 0, "no_reply"))
    recorder.stop()
    assert rows(recorder, "SELECT number, file FROM images") == [(1, None)]
    assert rows(recorder, "SELECT count(*) FROM commands") == [(1,)]
    assert recorder.warning == "write_failed"


def test_a_failed_row_does_not_end_the_recording(make):
    recorder = make()
    recorder.image(image(1))
    recorder.image(Image(1, 7.0, jpeg(9)))
    recorder.drop(Drop(1.0, "nothing", "continued"))
    recorder.image(image(2))
    recorder.stop()
    assert rows(recorder, "SELECT number FROM images ORDER BY number") == [(1,), (2,)]
    assert (recorder.folder / "images/000001.jpg").read_bytes() == jpeg(1), "never overwritten"
    assert recorder.warning == "write_failed"


def test_a_folder_that_cannot_be_made_is_an_error_at_the_start(tmp_path):
    (tmp_path / "file").write_text("not a folder")
    settings = dataclasses.replace(load_settings(), recordings_dir=str(tmp_path / "file" / "rec"))
    with pytest.raises(OSError):
        Recorder(settings).start()


def test_calls_outside_the_drive_are_ignored(make):
    before = threading.active_count()
    recorder = make(start=False)
    recorder.image(image(1))
    recorder.start()
    recorder.image(image(2))
    recorder.stop()
    recorder.stop()
    recorder.image(image(3))
    recorder.rover_moved(1, 1, "dashboard")
    assert rows(recorder, "SELECT number, file FROM images") == [(2, "images/000002.jpg")]
    assert rows(recorder, "SELECT count(*) FROM rover_moves") == [(0,)]
    assert threading.active_count() == before


def test_the_real_disk_is_asked_without_a_replacement(tmp_path):
    settings = dataclasses.replace(load_settings(), recordings_dir=str(tmp_path), min_free_gb=10_000_000.0)
    recorder = Recorder(settings)
    recorder.start()
    recorder.image(image(1))
    recorder.stop()
    assert recorder.warning == "disk_full"
    assert rows(recorder, "SELECT file FROM images") == [(None,)]


def test_the_query_that_compares_both_models_works(make):
    recorder = make()
    recorder.image(image(1))
    recorder.model(ModelAnswer(1, 1001.5, 1001.6, 81.5, 30, -12, False))
    recorder.shadow(ShadowAnswer(1001.7, "left", 0.6, 0.4, 0.3, 0.2, 5001))
    recorder.stop()
    found = rows(
        recorder,
        "SELECT i.number, i.file, m.speed, m.angle, s.decision FROM model_answers m"
        " JOIN images i ON i.number = m.image_number"
        " JOIN shadow_answers s ON s.camera_number = i.camera_number"
        " AND abs(s.received_at - i.received_at) < 5 ORDER BY i.number",
    )
    assert found == [(1, "images/000001.jpg", 30, -12, "left")]


def test_each_thing_is_written_before_the_next_one(make):
    reached, go, calls = threading.Event(), threading.Event(), []

    def free(folder):
        calls.append(1)
        if len(calls) == 2:
            reached.set()
            go.wait(10)
        return PLENTY

    recorder = make(free)
    recorder.image(image(1))
    recorder.sent(Sent(STOP, 1.0, 0, 0, "no_reply"))
    recorder.image(image(2))
    assert reached.wait(5)
    try:
        assert rows(recorder, "SELECT file FROM images") == [("images/000001.jpg",)]
        assert rows(recorder, "SELECT count(*) FROM commands") == [(1,)]
    finally:
        go.set()


def test_a_row_never_names_a_file_that_is_not_complete(make):
    recorder = make()
    body = b"\xff\xd8" + bytes(3_000_000) + b"\xff\xd9"
    wrong, done = [], threading.Event()

    def watch():
        while not done.is_set():
            for (file,) in rows(recorder, "SELECT file FROM images ORDER BY number DESC LIMIT 1"):
                path = recorder.folder / file
                if not path.is_file() or path.stat().st_size != len(body):
                    wrong.append(file)

    watcher = threading.Thread(target=watch)
    watcher.start()
    for number in range(1, 61):
        recorder.image(Image(number, 1.0, body))
    recorder.stop()
    done.set()
    watcher.join()
    assert wrong == []


def test_a_failed_write_is_told_before_a_full_disk(make):
    recorder = make(lambda folder: 0, min_free_gb=1.0)
    recorder.drop(Drop(1.0, "nothing", "continued"))
    recorder.image(image(1))
    recorder.stop()
    assert recorder.warning == "write_failed"


def test_stop_without_a_start_is_fine(make):
    make(start=False).stop()
