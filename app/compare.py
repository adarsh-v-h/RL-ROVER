import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path
from statistics import median

from app.settings import load_settings, settings_file

TURN_DEG = 15.0
WORDS = ("left", "forward", "right", "blocked")
SHOWN_DIFFERENCES = 30

SHADOW_SQL = "SELECT id, camera_number, decision, confidence FROM shadow_answers ORDER BY id"
OURS_SQL = """
SELECT m.id, i.camera_number, m.angle, m.blocked, m.took_ms, i.file
FROM model_answers m JOIN images i ON i.number = m.image_number
ORDER BY m.id
"""


@dataclass
class Difference:
    camera_number: int
    shadow: str
    ours: str
    angle: float
    confidence: float | None
    file: str | None


@dataclass
class Comparison:
    pairs: int
    same: int
    table: dict[tuple[str, str], int]
    ours_only: int
    shadow_only: int
    our_median_ms: float | None
    different: list[Difference]


def _our_word(angle: float, blocked: int) -> str:
    if blocked:
        return "blocked"
    if angle < -TURN_DEG:
        return "left"
    return "right" if angle > TURN_DEG else "forward"


def _read(folder: Path) -> tuple[list, list]:
    path = folder / "drive.db"
    if not path.is_file():
        raise ValueError(f"{folder}: no drive.db in this folder")
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            return db.execute(SHADOW_SQL).fetchall(), db.execute(OURS_SQL).fetchall()
        finally:
            db.close()
    except sqlite3.Error as error:
        raise ValueError(f"{folder}: cannot read drive.db ({error})") from error


def compare(folder: Path) -> Comparison:
    shadow_rows, our_rows = _read(folder)
    shadow_first: dict[int, tuple] = {}
    for row in shadow_rows:
        if row[1] is not None:
            shadow_first.setdefault(row[1], row)
    our_first: dict[int, tuple] = {}
    for row in our_rows:
        if row[1] is not None:
            our_first.setdefault(row[1], row)

    table = {(s, o): 0 for s in WORDS for o in WORDS}
    different = []
    for camera_number in sorted(shadow_first.keys() & our_first.keys()):
        _, _, shadow, confidence = shadow_first[camera_number]
        _, _, angle, blocked, _, file = our_first[camera_number]
        ours = _our_word(angle, blocked)
        table[(shadow, ours)] += 1
        if shadow != ours:
            different.append(Difference(camera_number, shadow, ours, angle, confidence, file))

    pairs = len(different) + sum(table[(w, w)] for w in WORDS)
    return Comparison(
        pairs=pairs,
        same=pairs - len(different),
        table=table,
        ours_only=sum(1 for row in our_rows if row[1] not in shadow_first),
        shadow_only=sum(1 for row in shadow_rows if row[1] not in our_first),
        our_median_ms=median(row[4] for row in our_rows) if our_rows else None,
        different=different,
    )


def _link(difference: Difference) -> str:
    if difference.file is None:
        return f"{difference.camera_number:06d}"
    return f"[{Path(difference.file).stem}]({difference.file})"


def _summary(result: Comparison) -> str:
    percent = round(100 * result.same / result.pairs)
    return f"Both models judged {result.pairs} pictures. They agreed on {result.same} of them ({percent}%)."


def _report(folder: Path, result: Comparison) -> str:
    lines = [f"# Model comparison for {folder.name}", ""]
    if result.pairs == 0:
        lines.append(
            "The two models never judged the same picture. "
            "Our model only works in Auto, so drive in Auto to compare them."
        )
    else:
        lines.append(_summary(result))
    lines += ["", "## Table", "", "Rows: the math model. Columns: our model.", ""]
    lines.append("| | " + " | ".join(WORDS) + " |")
    lines.append("|---|" + "---|" * len(WORDS))
    for shadow in WORDS:
        counts = " | ".join(str(result.table[(shadow, ours)]) for ours in WORDS)
        lines.append(f"| {shadow} | {counts} |")

    lines += ["", "## Speed and unpaired answers", ""]
    if result.our_median_ms is None:
        lines.append("Our model gave no answers.")
    else:
        lines.append(f"Our model took a median of {round(result.our_median_ms)} ms per answer.")
    lines.append(f"{result.ours_only} answers of our model had no partner from the math model.")
    lines.append(f"{result.shadow_only} answers of the math model had no partner from our model.")

    lines += ["", "## Differences", ""]
    if result.different:
        lines.append(f"The first {min(len(result.different), SHOWN_DIFFERENCES)} of {len(result.different)}:")
        lines += [
            "",
            "| Picture | Math model | Ours | Our angle | Math model confidence |",
            "|---|---|---|---|---|",
        ]
        for d in result.different[:SHOWN_DIFFERENCES]:
            confidence = "none" if d.confidence is None else f"{d.confidence:.2f}"
            lines.append(f"| {_link(d)} | {d.shadow} | {d.ours} | {d.angle:.1f} | {confidence} |")
    else:
        lines.append("There are no differences.")
    lines += [
        "",
        "This says how often the two models agree, not which one is right. For that, look at the pictures.",
        "",
    ]
    return "\n".join(lines)


def _write(folder: Path, result: Comparison) -> Path:
    path = folder / "comparison.md"
    path.write_text(_report(folder, result))
    return path


def write_report(folder: Path) -> Path:
    return _write(folder, compare(folder))


def _latest_drive() -> Path:
    settings = load_settings(settings_file(None))
    base = Path(settings.recordings_dir)
    drives = sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else []
    if not drives:
        raise ValueError(f"{base}: no drive folders")
    return drives[-1]


def main(argv: list[str]) -> int:
    try:
        folder = Path(argv[0]) if argv else _latest_drive()
        result = compare(folder)
        path = _write(folder, result)
    except ValueError as error:
        print(error)
        return 1
    print(path)
    if result.pairs:
        print(_summary(result))
    else:
        print("The two models never judged the same picture.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
