import argparse
import errno
import functools
import os
import signal
import sys
import threading
import webbrowser
from pathlib import Path

from app.compress import compress_all, compress_drive
from app.model_files import REPO_ROOT
from app.program import DEFAULT_PORT, Program
from app.settings import load_settings

say = functools.partial(print, flush=True)


def _settings_path(given: Path | None) -> Path | None:
    if given is None and (REPO_ROOT / "rover.toml").is_file():
        return REPO_ROOT / "rover.toml"
    return given


def _start_failure(error: OSError, port: int, recordings_dir: Path) -> str:
    if error.errno == errno.EADDRINUSE:
        return f"Port {port} is taken: another copy of the program may be running."
    if isinstance(error, FileNotFoundError):
        return str(error)
    if error.filename is not None and Path(os.fsdecode(error.filename)).is_relative_to(recordings_dir):
        return f"The folder for the recordings could not be made: {error}."
    return f"The program could not start: {error}."


def _fail(sentence: str) -> int:
    print(sentence, file=sys.stderr, flush=True)
    return 1


def _compress_last(folder: Path) -> None:
    try:
        done, kept = compress_drive(folder)
        say(f"Drive {folder.name}: {done} images compressed, {kept} kept as JPEG.")
    except Exception as error:
        say(f"Drive {folder.name} could not be compressed: {error}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.main")
    parser.add_argument("--settings", type=Path, help="settings file, default rover.toml in the repo root")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true", help="do not open the page")
    args = parser.parse_args(argv)
    path = _settings_path(args.settings)
    try:
        settings = load_settings(path)
    except FileNotFoundError:
        return _fail(f"The settings file {path} does not exist.")
    except ValueError as error:
        return _fail(f"A setting in {path} is wrong: {error}.")

    ending = threading.Event()
    compressing = False

    def on_signal(*_) -> None:
        if compressing:
            os._exit(130)
        ending.set()

    for name in ("SIGINT", "SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), on_signal)

    program = Program(settings, port=args.port, say=say)
    try:
        program.start()
    except OSError as error:
        return _fail(_start_failure(error, args.port, Path(settings.recordings_dir)))
    try:
        say(f"The page: {program.url}")
        if not args.no_browser:
            webbrowser.open(program.url)
        older = threading.Thread(target=compress_all, args=(settings.recordings_dir,), daemon=True)
        older.start()
        ending.wait()
    finally:
        program.stop()
    compressing = True
    older.join()
    _compress_last(program.recorder.folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
