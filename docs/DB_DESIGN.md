# Database Design

What the recorder saves while the rover runs, and how we read it later. The recorder's behaviour is Part 6 in [PIPELINE_DESIGN.md](PIPELINE_DESIGN.md).

## Choice: SQLite, one database per drive

A drive is one run of the program. Each drive gets its own folder, and nothing needs to be installed.

```
recordings/2026-12-17_21-30-05/
    images/000001.jpg
    images/000002.jpg
    drive.db
```

- A drive is shared by sending its folder, after the program has been closed.
- A broken file harms one drive only.
- Images are files, not database rows, so any tool can open them.
- `recordings/` stays out of git.

## Tables

```sql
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
```

- All times are laptop time, in seconds since 1970.
- `left_power` and `right_power` are the motor values we sent, from -255 to 255. `reply_left` and `reply_right` are what the rover says it set.
- A command and its reply share one row, so one row shows who decided, what we sent and what the rover accepted.
- `camera_number` is the number that the camera gives to an image. It is empty until the camera firmware sends it. Our own `number` cannot link the two models, because the rover does not know it.
- `captured_ms` is the camera's own clock when it took the picture. It starts again from 0 when the camera restarts.
- `file` is empty when the image was not saved, because the disk was nearly full or the write failed.
- `blocked` is 1 when the model found no free way.
- `rover_moves` holds the motor changes that the rover made by itself: its own timeout, or a person on its dashboard. Positive is forward.
- `ended_at` is empty when the program closed during a drop.

## Writing

Every image and every row is written at once, with no batching. The database uses `journal_mode=WAL` and `synchronous=NORMAL`. After a crash of the program, everything already written is still there. After a power cut, the last moments can be lost.

Measured on 17 December 2026 on a MacBook Air M5 (16 GB, Python 3.9), with random 8 KB files in place of real images. One minute at 25 images, 20 commands and 20 answers a second:

| | Median | Slowest |
|---|---|---|
| Image file and its row | 0.8 ms | 5.1 ms |
| Command row | 0.1 ms | 1.1 ms |
| Image file and its row, all 10 cores busy | 0.4 ms | 14.0 ms |
| Command row, all 10 cores busy | 0.1 ms | 11.5 ms |

A new image arrives every 40 ms, so even the slowest write finishes in time. Writing took about 2.5% of the time, and nothing was lost.

At 9 KB an image, one hour is about 800 MB of images before compressing. This is an estimate until we have real images. The rows add about 10 MB.

## Compressing

Images are turned into JPEG XL after each drive, and `file` then names the `.jxl` file. On 1225 robot images of 320x240, made worse to imitate the ESP32 camera, the size went down to 89%. All original files were restored byte for byte. One image takes about 1.2 ms.

## Reading

Both models on the same image:

```sql
SELECT i.number, i.file, m.speed, m.angle, s.decision
FROM model_answers m
JOIN images i ON i.number = m.image_number
JOIN shadow_answers s ON s.camera_number = i.camera_number
    AND abs(s.received_at - i.received_at) < 5
ORDER BY i.number;
```

The 5 second limit is there because the camera starts counting again after a reset.

Every stop, with its reason:

```sql
SELECT sent_at, mode, decided_by, reason, result FROM commands WHERE stop = 1 ORDER BY sent_at;
```

A table is exported to CSV with `sqlite3 -header -csv drive.db "SELECT * FROM commands" > commands.csv`.

## Not now

- Cleaning up old drives. We look at this when disk space runs low.
- Syncing between laptops. Sending the folder is enough.
