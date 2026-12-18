import contextlib
import dataclasses
import errno
import io
import json
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import numpy as np
import pytest
from PIL import Image as Picture
from websockets.sync.client import connect

from app.clock import steady_clock
from app.compress import read_image
from app.program import Program
from app.recorder import Recorder
from app.settings import load_settings
from app.types import Image
from fakes.camera import FakeCamera
from fakes.rover import FakeRover


def jpeg(seed):
    rng = np.random.default_rng(seed)
    out = io.BytesIO()
    Picture.fromarray(rng.integers(0, 255, (12, 16, 3), dtype=np.uint8)).resize((320, 240)).save(out, "JPEG")
    return out.getvalue()


JPEGS = [jpeg(i) for i in range(20)]


def wait_for(check, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


class FreeFloor:
    def __init__(self, settings):
        rows = (np.arange(60) + 0.5) / 60
        bottom, line = 1 / settings.floor_bottom_m, 1 / settings.floor_line_m
        inverse = np.maximum(line + (bottom - line) * (rows - 0.75) / 0.25, 0.1)
        self.answer = np.repeat(inverse[:, None], 80, 1).astype(np.float32)
        self.wait = threading.Event()
        self.wait.set()

    def look(self, data):
        self.wait.wait(20)
        time.sleep(0.05)
        return self.answer


class Page:
    def __init__(self, program):
        host = program.url.split("//")[1].strip("/")
        self.link = connect(f"ws://{host}/ws", origin=f"http://{host}")
        self.speed, self.angle, self.presses, self.state = 0, 0, 0, {}
        self.done = threading.Event()
        self.threads = [threading.Thread(target=t, daemon=True) for t in (self._send, self._read)]
        for thread in self.threads:
            thread.start()

    def _send(self):
        with contextlib.suppress(Exception):
            while not self.done.is_set():
                values = {"speed": self.speed, "angle": self.angle, "presses": self.presses}
                self.link.send(json.dumps({"type": "drive", **values}))
                time.sleep(0.05)

    def _read(self):
        with contextlib.suppress(Exception):
            for text in self.link:
                message = json.loads(text)
                if message["type"] == "state":
                    self.state = message

    def mode(self, mode):
        self.link.send(json.dumps({"type": "mode", "mode": mode}))

    def press(self, speed, angle=0):
        self.speed, self.angle, self.presses = speed, angle, self.presses + 1

    def stop(self):
        self.link.send(json.dumps({"type": "stop"}))

    def is_in(self, mode, reason):
        return wait_for(lambda: (self.state.get("mode"), self.state.get("reason")) == (mode, reason), 4)

    def close(self):
        self.done.set()
        self.link.close()


@pytest.fixture
def world(tmp_path):
    class World:
        pass

    w = World()
    with FakeCamera(JPEGS) as w.camera, FakeRover() as w.rover:
        w.settings = dataclasses.replace(
            load_settings(),
            camera_stream_url=w.camera.stream_url,
            rover_ws_url=w.rover.ws_url,
            rover_http_url=w.rover.http_url,
            recordings_dir=str(tmp_path / "rec"),
        )
        w.depth = FreeFloor(w.settings)
        w.said = []
        w.page = None
        w.program = Program(w.settings, depth=w.depth, port=0, say=w.said.append)
        try:
            w.program.start()
            w.page = Page(w.program)
            assert wait_for(lambda: w.page.state.get("video_ok") and w.page.state.get("rover_ok"))
            yield w
        finally:
            if w.page:
                w.page.close()
            w.depth.wait.set()
            w.program.stop()


def rows(program, sql):
    with contextlib.closing(sqlite3.connect(program.recorder.folder / "drive.db")) as db:
        return db.execute(sql).fetchall()


def drive_manual(w):
    w.page.mode("manual")
    assert w.page.is_in("manual", "waiting_for_key")
    w.page.press(50)
    assert wait_for(lambda: w.rover.motors == (128, 128, "laptop"), 2)


def drive_auto(w):
    w.page.mode("auto")
    assert w.page.is_in("auto", "normal")
    assert wait_for(lambda: w.rover.motors[0] > 0 and w.rover.motors[2] == "laptop", 2)


def test_starts_stopped(world):
    assert world.page.is_in("stopped", "program_start")
    world.page.press(80)
    time.sleep(0.5)
    assert world.rover.motors[:2] == (0, 0)
    assert all(stop for _, _, _, stop in world.rover.received)


def test_a_person_drives_and_stops(world):
    drive_manual(world)
    began = time.monotonic()
    world.page.stop()
    assert wait_for(lambda: world.rover.motors[:2] == (0, 0), 1)
    assert time.monotonic() - began < 0.3
    assert world.page.is_in("stopped", "stop_pressed")


def test_the_model_drives_and_a_key_takes_over(world):
    drive_auto(world)
    assert world.rover.motors[:2] == (115, 115), "40 percent straight ahead"
    world.page.press(-50)
    assert wait_for(lambda: world.rover.motors == (-128, -128, "laptop"), 1)
    assert world.page.is_in("manual", "normal")


def test_the_model_rests_outside_auto(world):
    drive_manual(world)
    time.sleep(0.5)
    world.program.recorder.stop()
    assert rows(world.program, "SELECT count(*) FROM model_answers") == [(0,)]


@pytest.mark.parametrize("lost", ["camera", "rover", "page", "model"])
def test_a_lost_part_stops_auto(world, lost):
    drive_auto(world)
    if lost == "camera":
        world.camera.pause()
    elif lost == "rover":
        world.rover.go_silent()
    elif lost == "page":
        world.page.done.set()
    else:
        world.depth.wait.clear()
    assert wait_for(lambda: world.rover.motors[:2] == (0, 0), 1.2)
    assert wait_for(lambda: world.program.controller.state().mode == "stopped", 2)
    world.rover.speak()
    world.camera.resume()
    time.sleep(0.5)
    assert world.rover.motors[:2] == (0, 0), "must not start again by itself"


def test_a_stop_on_the_rover_stops_the_program(world):
    drive_auto(world)
    world.rover.dashboard_stop()
    assert world.page.is_in("stopped", "dashboard_stop")
    time.sleep(0.8)
    assert world.rover.motors[:2] == (0, 0)


def test_a_program_that_hangs_stops_the_rover(world, monkeypatch):
    drive_manual(world)

    def broken():
        raise RuntimeError("broken")

    with monkeypatch.context() as patch:
        patch.setattr(world.program.controller, "decide", broken)
        assert wait_for(lambda: world.rover.motors[:2] == (0, 0), 1)
    assert wait_for(lambda: world.rover.motors == (128, 128, "laptop"), 2), "the loop must go on"


def test_a_long_freeze_does_not_end_in_driving(world, monkeypatch):
    drive_auto(world)

    def broken():
        raise RuntimeError("broken")

    with monkeypatch.context() as patch:
        patch.setattr(world.program.controller, "decide", broken)
        time.sleep(1.3)
    assert world.page.is_in("stopped", "program_silent")
    time.sleep(0.3)
    assert world.rover.motors[:2] == (0, 0)


def test_a_broken_recorder_does_not_stop_the_driving(world, monkeypatch):
    def broken(*_):
        raise RuntimeError("broken")

    for name in ("image", "sent", "model"):
        monkeypatch.setattr(world.program.recorder, name, broken)
    drive_auto(world)
    time.sleep(0.5)
    assert world.page.is_in("auto", "normal")


def test_lost_and_found_parts_are_said(world):
    assert wait_for(lambda: {"Camera found.", "Rover found."} <= set(world.said), 2)
    world.camera.pause()
    assert wait_for(lambda: world.said[-1] == "Camera lost.", 2)
    world.camera.resume()
    assert wait_for(lambda: world.said[-1] == "Camera found.", 2)
    assert world.said.count("Camera found.") == 2 and world.said.count("Rover found.") == 1


def test_stop_with_a_silent_rover_still_records_the_last_stop(world):
    drive_manual(world)
    world.rover.go_silent()
    began = time.monotonic()
    world.program.stop()
    assert time.monotonic() - began < 8
    assert rows(world.program, "SELECT result FROM commands WHERE reason = 'link_stopped'") == [("no_reply",)]


def test_a_normal_end_is_no_drop(world):
    drive_auto(world)
    world.program.stop()
    assert rows(world.program, "SELECT count(*) FROM drops") == [(0,)]


def test_a_model_that_cannot_be_loaded_leaves_manual(tmp_path, monkeypatch):
    def broken(settings):
        raise RuntimeError("no memory")

    with FakeCamera(JPEGS) as camera, FakeRover() as rover:
        settings = dataclasses.replace(
            load_settings(),
            camera_stream_url=camera.stream_url,
            rover_ws_url=rover.ws_url,
            recordings_dir=str(tmp_path / "rec"),
        )
        monkeypatch.setattr("app.depth.DepthModel", broken)
        said = []
        program = Program(settings, port=0, say=said.append)
        page = None
        try:
            program.start()
            page = Page(program)
            assert wait_for(lambda: any("no memory" in line for line in said), 20)
            assert wait_for(lambda: page.state.get("rover_ok") and page.state.get("video_ok"))
            page.mode("manual")
            assert page.is_in("manual", "waiting_for_key")
            page.press(50)
            assert wait_for(lambda: rover.motors == (128, 128, "laptop"), 2)
            assert len([line for line in said if "no memory" in line]) == 1
        finally:
            if page:
                page.close()
            program.stop()


def test_everything_is_recorded_and_linked(world):
    drive_auto(world)
    sent = []
    for decision in ("left", "forward", "blocked"):
        time.sleep(0.2)
        number = world.camera.sent[-1][0]
        sent.append((number, decision))
        world.rover.send_shadow(number, decision, (0.5, 0.25, 0.125), 0.25)
    time.sleep(0.5)
    world.rover.dashboard_stop()
    assert world.page.is_in("stopped", "dashboard_stop")
    world.program.stop()
    program = world.program

    found = rows(
        program,
        "SELECT i.camera_number, s.decision FROM shadow_answers s JOIN images i"
        " ON i.camera_number = s.camera_number ORDER BY s.id",
    )
    assert found == sent, "each math model decision must have its image"
    count, saved = rows(program, "SELECT count(*), count(file) FROM images")[0]
    assert count == saved > 20
    by_number = dict(world.camera.sent)
    for camera_number, file in rows(program, "SELECT camera_number, file FROM images"):
        assert read_image(program.recorder.folder, file) == by_number[camera_number]
    modes = [m for (m,) in rows(program, "SELECT DISTINCT mode FROM commands")]
    assert set(modes) == {"stopped", "auto"}
    assert rows(program, "SELECT count(*) FROM rover_moves WHERE moved_by = 'dashboard'") == [(1,)]
    answers = rows(program, "SELECT count(*) FROM model_answers m JOIN images i ON i.number = m.image_number")
    assert answers[0][0] > 5
    broken = rows(
        program,
        "SELECT count(*) FROM commands WHERE decided_by = 'model' AND image_number NOT IN"
        " (SELECT image_number FROM model_answers)",
    )
    assert broken == [(0,)]


def test_stop_ends_with_the_rover_standing_still(world):
    drive_manual(world)
    began = time.monotonic()
    world.program.stop()
    assert time.monotonic() - began < 8
    assert world.rover.motors[:2] == (0, 0)
    assert world.rover.received[-1][3] is True, "the last command is a stop"
    count = len(world.rover.received)
    time.sleep(0.3)
    assert len(world.rover.received) == count
    world.program.stop()


def test_a_change_of_the_laptop_clock_changes_nothing(world, monkeypatch):
    drive_manual(world)
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 3600)
    time.sleep(0.6)
    assert world.rover.motors == (128, 128, "laptop"), "a jump forward must not stop the drive"
    monkeypatch.setattr(time, "time", lambda: 5.0)
    time.sleep(0.6)
    assert world.rover.motors == (128, 128, "laptop")
    world.page.done.set()
    assert wait_for(lambda: world.rover.motors[:2] == (0, 0), 1), "the limits still count after a jump back"
    world.program.stop()
    times = [t for (t,) in rows(world.program, "SELECT received_at FROM images ORDER BY number")]
    assert times == sorted(times) and times[0] > 1_000_000_000
    assert rows(world.program, "SELECT min(sent_at) > 1000000000 FROM commands") == [(1,)]


def test_the_page_works_while_the_model_is_still_busy(world):
    world.depth.wait.clear()
    world.page.mode("auto")
    assert world.page.is_in("auto", "waiting_for_model")
    assert world.rover.motors[:2] == (0, 0)
    assert wait_for(lambda: world.page.state["mode"] == "stopped", 3)


def test_the_example_settings_are_the_defaults():
    assert load_settings("rover.example.toml") == load_settings()


@pytest.mark.model
@pytest.mark.timeout(120)
def test_a_second_ctrl_c_still_closes_the_drive(tmp_path, port):
    with FakeCamera(JPEGS) as camera, FakeRover() as rover:
        running = run(write_settings(tmp_path, camera, rover), port)
        assert wait_for(lambda: answers(f"http://127.0.0.1:{port}/"), 60)
        time.sleep(2)
        running.send_signal(signal.SIGINT)
        time.sleep(0.05)
        running.send_signal(signal.SIGINT)
        text, _ = running.communicate(timeout=30)
        assert "Traceback" not in text and running.returncode in (0, 130)
        assert rover.received[-1][3] is True
        (folder,) = (tmp_path / "rec").iterdir()
        assert not (folder / "drive.db-wal").exists(), "the recorder must have closed the database"
        assert count(folder, "images") > 20


@pytest.mark.model
@pytest.mark.timeout(120)
def test_older_drives_are_compressed_at_the_start(tmp_path, port):
    with FakeCamera(JPEGS) as camera, FakeRover() as rover:
        settings = dataclasses.replace(load_settings(), recordings_dir=str(tmp_path / "rec"))
        old = Recorder(settings, free_bytes=lambda folder: 10**12)
        old.start()
        old.image(Image(1, 1.0, JPEGS[0]))
        old.stop()
        running = run(write_settings(tmp_path, camera, rover), port)
        try:
            assert wait_for(lambda: not (old.folder / "images/000001.jpg").exists(), 60)
            assert read_image(old.folder, "images/000001.jxl") == JPEGS[0]
        finally:
            running.send_signal(signal.SIGTERM)
            text, _ = running.communicate(timeout=60)
        assert running.returncode == 0 and "Traceback" not in text, text


def test_the_rover_comes_back(world):
    drive_manual(world)
    world.rover.drop_connections()
    assert wait_for(lambda: world.page.state["rover_ok"], 3)
    world.page.mode("manual")
    time.sleep(0.2)
    world.page.press(50)
    assert wait_for(lambda: world.rover.motors == (128, 128, "laptop"), 2)


def write_settings(folder, camera, rover, **more):
    values = {
        "camera_stream_url": camera.stream_url,
        "rover_ws_url": rover.ws_url,
        "rover_http_url": rover.http_url,
        "recordings_dir": str(folder / "rec"),
        **more,
    }
    path = folder / "rover.toml"
    path.write_text("".join(f"{name} = {json.dumps(value)}\n" for name, value in values.items()))
    return path


@pytest.fixture
def port():
    with socket.create_server(("127.0.0.1", 0)) as free:
        return free.getsockname()[1]


def run(path, port, *more):
    command = [sys.executable, "-m", "app.main", "--settings", str(path), "--port", str(port), "--no-browser"]
    return subprocess.Popen([*command, *more], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def test_missing_model_files_are_told_before_anything_moves(tmp_path, port):
    with FakeCamera(JPEGS) as camera, FakeRover() as rover:
        path = write_settings(tmp_path, camera, rover, model_dir=str(tmp_path / "none"))
        running = run(path, port)
        text, _ = running.communicate(timeout=40)
        assert running.returncode == 1
        assert "app.model_files" in text and "Traceback" not in text
        assert rover.received == []


def test_a_wrong_setting_is_told_by_name(tmp_path, port):
    (tmp_path / "rover.toml").write_text("max_powr = 100\n")
    running = run(tmp_path / "rover.toml", port)
    text, _ = running.communicate(timeout=40)
    assert running.returncode == 1
    assert "max_powr" in text and "Traceback" not in text


@pytest.mark.model
@pytest.mark.timeout(120)
def test_the_real_program_from_start_to_compressed_drive(tmp_path, port):
    with FakeCamera(JPEGS) as camera, FakeRover() as rover:
        path = write_settings(tmp_path, camera, rover)
        running = run(path, port)
        try:
            assert wait_for(lambda: answers(f"http://127.0.0.1:{port}/"), 60)
            second = run(path, port)
            text, _ = second.communicate(timeout=60)
            assert second.returncode == 1 and "Traceback" not in text and str(port) in text

            class Address:
                url = f"http://127.0.0.1:{port}/"

            page = Page(Address)
            assert wait_for(lambda: page.state.get("rover_ok") and page.state.get("video_ok"), 10)
            (folder,) = (tmp_path / "rec").iterdir()

            def auto_runs():
                page.mode("auto")
                return wait_for(lambda: count(folder, "model_answers") >= 1, 2)

            assert wait_for(auto_runs, 40), "the real model must answer"
            assert wait_for(lambda: count(folder, "model_answers") >= 10, 20)
            page.close()
        finally:
            running.send_signal(signal.SIGINT)
            text, _ = running.communicate(timeout=60)
        assert running.returncode == 0, text
        assert "Traceback" not in text and f"http://127.0.0.1:{port}" in text
        assert rover.motors[:2] == (0, 0)
        names = {p.suffix for p in (folder / "images").iterdir()}
        assert names == {".jxl"}
        with contextlib.closing(sqlite3.connect(folder / "drive.db")) as db:
            slow = db.execute("SELECT took_ms FROM model_answers ORDER BY took_ms").fetchall()
        assert slow[len(slow) // 2][0] < 300
        assert "Camera found." in text and "Rover found." in text


@pytest.mark.model
@pytest.mark.timeout(120)
def test_a_killed_program_leaves_the_rover_still_and_the_drive_readable(tmp_path, port):
    with FakeCamera(JPEGS) as camera, FakeRover() as rover:
        path = write_settings(tmp_path, camera, rover)
        running = run(path, port)
        assert wait_for(lambda: answers(f"http://127.0.0.1:{port}/"), 60)

        class Address:
            url = f"http://127.0.0.1:{port}/"

        page = Page(Address)
        assert wait_for(lambda: page.state.get("rover_ok"), 10)
        page.mode("manual")
        time.sleep(0.3)
        page.press(50)
        assert wait_for(lambda: rover.motors[0] == 128, 3)
        running.send_signal(signal.SIGKILL)
        running.communicate()
        assert wait_for(lambda: rover.motors == (0, 0, "timeout"), 1)
        (folder,) = (tmp_path / "rec").iterdir()
        assert count(folder, "images") > 5 and count(folder, "commands") > 5
        page.close()


def answers(url):
    try:
        return urllib.request.urlopen(url, timeout=1).status == 200
    except OSError:
        return False


def count(folder, table):
    with contextlib.closing(sqlite3.connect(folder / "drive.db")) as db:
        return db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_a_taken_port_is_an_error_before_the_rover_hears_anything(tmp_path):
    with FakeCamera(JPEGS) as camera, FakeRover() as rover, socket.create_server(("127.0.0.1", 0)) as taken:
        settings = dataclasses.replace(
            load_settings(),
            camera_stream_url=camera.stream_url,
            rover_ws_url=rover.ws_url,
            recordings_dir=str(tmp_path / "rec"),
        )
        program = Program(settings, depth=FreeFloor(settings), port=taken.getsockname()[1])
        with pytest.raises(OSError):
            program.start()
        time.sleep(0.3)
        assert rover.received == []
        assert not (tmp_path / "rec").exists()
        program.stop()


def test_the_clock_starts_at_the_real_time_and_never_jumps(monkeypatch):
    now = steady_clock()
    assert abs(now() - time.time()) < 0.05
    first = now()
    monkeypatch.setattr(time, "time", lambda: 5.0)
    time.sleep(0.1)
    assert 0.09 < now() - first < 0.2


def test_importing_the_program_does_not_load_the_model_library():
    code = "import sys, app.main; sys.exit('torch' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], timeout=30).returncode == 0


@pytest.mark.parametrize(
    ("error", "sentence"),
    [
        (OSError(errno.EADDRINUSE, "in use"), "Port 8123 is taken"),
        (
            PermissionError(errno.EACCES, "denied", "recordings/drive"),
            "The folder for the recordings could not be made",
        ),
        (PermissionError(errno.EACCES, "denied"), "The program could not start"),
        (PermissionError(errno.EACCES, "denied", "/somewhere/else"), "The program could not start"),
    ],
)
def test_a_start_error_names_its_real_cause(error, sentence):
    from app.main import _start_failure

    assert _start_failure(error, 8123, Path("recordings")).startswith(sentence)
