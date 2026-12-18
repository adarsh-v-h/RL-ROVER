import logging
import os
import sqlite3
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import imagecodecs

from app.settings import load_settings

log = logging.getLogger(__name__)

GROUP = 100


def _only_copy(folder: Path, number: int, jxl: Path) -> tuple[int, str] | None:
    try:
        imagecodecs.jpegxl_decode_jpeg(jxl.read_bytes())
    except Exception:
        return None
    return number, jxl.relative_to(folder).as_posix()


def _compress_one(folder: Path, number: int, file: str) -> tuple[int, str] | None:
    jpg = folder / file
    jxl = jpg.with_suffix(".jxl")
    if not jpg.exists():
        return _only_copy(folder, number, jxl)
    try:
        original = jpg.read_bytes()
        encoded = imagecodecs.jpegxl_encode_jpeg(original)
        with open(jxl, "wb") as out:
            out.write(encoded)
            out.flush()
            os.fsync(out.fileno())
        if imagecodecs.jpegxl_decode_jpeg(jxl.read_bytes()) == original:
            return number, jxl.relative_to(folder).as_posix()
    except Exception:
        pass
    jxl.unlink(missing_ok=True)
    return None


def compress_drive(folder: str | Path) -> tuple[int, int]:
    folder = Path(folder)
    done = kept = 0
    db = sqlite3.connect(folder / "drive.db", timeout=1)
    try:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA locking_mode=EXCLUSIVE")
        db.execute("BEGIN EXCLUSIVE")
        db.commit()
        rows = db.execute(
            "SELECT number, file FROM images WHERE file LIKE '%.jpg' OR file LIKE '%.jxl'"
        ).fetchall()
        for _, file in rows:
            if file.endswith(".jxl") and (folder / file).exists():
                (folder / file).with_suffix(".jpg").unlink(missing_ok=True)
        todo = [(number, file) for number, file in rows if file.endswith(".jpg")]
        with ThreadPoolExecutor() as pool:
            for start in range(0, len(todo), GROUP):
                group = todo[start : start + GROUP]
                results = pool.map(lambda row: _compress_one(folder, *row), group)
                converted = [r for r in results if r is not None]
                with db:
                    db.executemany(
                        "UPDATE images SET file = ? WHERE number = ?", [(f, n) for n, f in converted]
                    )
                for _, jxl in converted:
                    (folder / jxl).with_suffix(".jpg").unlink(missing_ok=True)
                done += len(converted)
                kept += len(group) - len(converted)
    finally:
        db.close()
    return done, kept


def compress_all(
    recordings_dir: str | Path, on_drive: Callable[[Path, int, int], None] | None = None
) -> None:
    base = Path(recordings_dir)
    if not base.is_dir():
        return
    for folder in sorted(p for p in base.iterdir() if (p / "drive.db").is_file()):
        try:
            done, kept = compress_drive(folder)
        except sqlite3.OperationalError:
            continue
        except Exception:
            log.exception("compressing %s failed", folder.name)
            continue
        if on_drive:
            on_drive(folder, done, kept)


def read_image(folder: str | Path, file: str) -> bytes:
    folder = Path(folder)
    path = (folder / file).resolve()
    if (
        path.parent != (folder / "images").resolve()
        or not path.is_file()
        or path.suffix not in (".jpg", ".jxl")
    ):
        raise ValueError(f"not an image of this drive: {file}")
    data = path.read_bytes()
    return imagecodecs.jpegxl_decode_jpeg(data) if path.suffix == ".jxl" else data


if __name__ == "__main__":
    compress_all(
        load_settings().recordings_dir,
        lambda folder, done, kept: print(f"{folder.name}: {done} compressed, {kept} kept as JPEG"),
    )
