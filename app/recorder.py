import os
import queue
import shutil
import sqlite3
import threading
import time
from collections.abc import Callable
from pathlib import Path

from app.settings import Settings
from app.types import Drop, Image, ModelAnswer, Sent, ShadowAnswer

SCHEMA = """
CREATE TABLE images (
    number        INTEGER PRIMARY KEY,
    received_at   REAL NOT NULL,
    camera_number INTEGER,
    captured_ms   INTEGER,
    file          TEXT
);
CREATE TABLE commands (
    id           INTEGER PRIMARY KEY,
    sent_at      REAL NOT NULL,
    mode         TEXT NOT NULL CHECK (mode IN ('stopped', 'manual', 'auto')),
    decided_by   TEXT NOT NULL CHECK (decided_by IN ('person', 'model', 'controller')),
    reason       TEXT NOT NULL,
    image_number INTEGER REFERENCES images (number),
    speed        REAL NOT NULL,
    angle        REAL NOT NULL,
    stop         INTEGER NOT NULL,
    left_power   INTEGER NOT NULL,
    right_power  INTEGER NOT NULL,
    result       TEXT NOT NULL CHECK (result IN ('accepted', 'refused', 'no_reply')),
    replied_at   REAL,
    reply_left   INTEGER,
    reply_right  INTEGER
);
CREATE TABLE model_answers (
    id           INTEGER PRIMARY KEY,
    image_number INTEGER NOT NULL REFERENCES images (number),
    answered_at  REAL NOT NULL,
    took_ms      REAL NOT NULL,
    speed        REAL NOT NULL,
    angle        REAL NOT NULL,
    blocked      INTEGER NOT NULL
);
CREATE TABLE shadow_answers (
    id            INTEGER PRIMARY KEY,
    received_at   REAL NOT NULL,
    camera_number INTEGER,
    decision      TEXT NOT NULL CHECK (decision IN ('left', 'forward', 'right', 'blocked')),
    score_left    REAL,
    score_centre  REAL,
    score_right   REAL,
    confidence    REAL
);
CREATE TABLE drops (
    id         INTEGER PRIMARY KEY,
    started_at REAL NOT NULL,
    ended_at   REAL,
    lost       TEXT NOT NULL CHECK (lost IN ('video', 'commands', 'both')),
    action     TEXT NOT NULL CHECK (action IN ('continued', 'stopped'))
);
CREATE TABLE rover_moves (
    id          INTEGER PRIMARY KEY,
    moved_at    REAL NOT NULL,
    left_power  INTEGER NOT NULL,
    right_power INTEGER NOT NULL,
    moved_by    TEXT NOT NULL
);
CREATE INDEX images_camera_number ON images (camera_number);
CREATE INDEX shadow_camera_number ON shadow_answers (camera_number);
"""

INSERTS = {
    "image": (
        "INSERT INTO images (number, received_at, camera_number, captured_ms, file) VALUES (?, ?, ?, ?, ?)"
    ),
    "sent": (
        "INSERT INTO commands (sent_at, mode, decided_by, reason, image_number, speed, angle, stop,"
        " left_power, right_power, result, replied_at, reply_left, reply_right)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    ),
    "model": (
        "INSERT INTO model_answers (image_number, answered_at, took_ms, speed, angle, blocked)"
        " VALUES (?, ?, ?, ?, ?, ?)"
    ),
    "shadow": (
        "INSERT INTO shadow_answers (received_at, camera_number, decision, score_left, score_centre,"
        " score_right, confidence) VALUES (?, ?, ?, ?, ?, ?, ?)"
    ),
    "drop": "INSERT INTO drops (started_at, ended_at, lost, action) VALUES (?, ?, ?, ?)",
    "rover_moved": (
        "INSERT INTO rover_moves (moved_at, left_power, right_power, moved_by) VALUES (?, ?, ?, ?)"
    ),
}


def _sent_values(s: Sent) -> tuple:
    d, c = s.decision, s.decision.command
    return (
        s.sent_at,
        d.mode,
        d.decided_by,
        d.reason,
        d.image_number,
        c.speed,
        c.angle,
        int(c.stop),
        s.left_power,
        s.right_power,
        s.result,
        s.replied_at,
        s.reply_left,
        s.reply_right,
    )


class Recorder:
    def __init__(
        self,
        settings: Settings,
        now: Callable[[], float] = time.time,
        free_bytes: Callable[[Path], int] | None = None,
    ):
        self._settings = settings
        self._now = now
        self._free_bytes = free_bytes or (lambda folder: shutil.disk_usage(folder).free)
        self._queue: queue.SimpleQueue = queue.SimpleQueue()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._open = False
        self._write_failed = False
        self._disk_full = False
        self._start_error: BaseException | None = None
        self.folder: Path | None = None

    @property
    def warning(self) -> str | None:
        if self._write_failed:
            return "write_failed"
        return "disk_full" if self._disk_full else None

    def start(self) -> None:
        self.folder = self._make_folder()
        ready = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(ready,), name="recorder")
        self._thread.start()
        ready.wait()
        if self._start_error is not None:
            self._thread.join()
            raise self._start_error
        self._open = True

    def image(self, image: Image) -> None:
        self._put("image", image)

    def sent(self, sent: Sent) -> None:
        self._put("sent", sent)

    def model(self, answer: ModelAnswer) -> None:
        self._put("model", answer)

    def shadow(self, answer: ShadowAnswer) -> None:
        self._put("shadow", answer)

    def drop(self, drop: Drop) -> None:
        self._put("drop", drop)

    def rover_moved(self, left: int, right: int, by: str) -> None:
        self._put("rover_moved", (self._now(), left, right, by))

    def stop(self) -> None:
        with self._lock:
            if not self._open:
                return
            self._open = False
            self._queue.put(None)
        self._thread.join()

    def _put(self, kind: str, item) -> None:
        with self._lock:
            if self._open:
                self._queue.put((kind, item))

    def _make_folder(self) -> Path:
        base = Path(self._settings.recordings_dir)
        base.mkdir(parents=True, exist_ok=True)
        name = time.strftime("%Y-%m-%d_%H-%M-%S")
        for suffix in [""] + [f"-{n}" for n in range(2, 10000)]:
            folder = base / (name + suffix)
            try:
                folder.mkdir()
            except FileExistsError:
                continue
            (folder / "images").mkdir()
            return folder
        raise FileExistsError(f"no free folder name for {name}")

    def _run(self, ready: threading.Event) -> None:
        try:
            db = sqlite3.connect(self.folder / "drive.db")
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=NORMAL")
            db.executescript(SCHEMA)
        except BaseException as error:
            self._start_error = error
            ready.set()
            return
        ready.set()
        while (job := self._queue.get()) is not None:
            kind, item = job
            try:
                values = self._values(kind, item)
                db.execute(INSERTS[kind], values)
                db.commit()
            except Exception:
                db.rollback()
                self._write_failed = True
        db.close()

    def _values(self, kind: str, item) -> tuple:
        if kind == "image":
            return (
                item.number,
                item.received_at,
                item.camera_number,
                item.captured_ms,
                self._save_image(item),
            )
        if kind == "sent":
            return _sent_values(item)
        if kind == "model":
            return (
                item.image_number,
                item.answered_at,
                item.took_ms,
                item.speed,
                item.angle,
                int(item.blocked),
            )
        if kind == "shadow":
            return (
                item.received_at,
                item.camera_number,
                item.decision,
                item.score_left,
                item.score_centre,
                item.score_right,
                item.confidence,
            )
        if kind == "drop":
            return (item.started_at, item.ended_at, item.lost, item.action)
        return item

    def _save_image(self, image: Image) -> str | None:
        try:
            free = self._free_bytes(self.folder)
        except Exception:
            self._write_failed = True
            return None
        self._disk_full = free < self._settings.min_free_gb * 1_000_000_000
        if self._disk_full:
            return None
        relative = f"images/{image.number:06d}.jpg"
        path = self.folder / relative
        try:
            with open(path, "xb") as file:
                try:
                    file.write(image.jpeg)
                except BaseException:
                    file.close()
                    os.unlink(path)
                    raise
        except Exception:
            self._write_failed = True
            return None
        return relative
