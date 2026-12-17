import json
import os
import signal
import subprocess
import sys
import time
import urllib.request

import pytest

JPEG = b"\xff\xd8" + b"x" * 500 + b"\xff\xd9"


def test_the_command_starts_both_fakes_on_the_fixed_ports(tmp_path):
    (tmp_path / "one.jpg").write_bytes(JPEG)
    env = {**os.environ, "PYTHONUNBUFFERED": "1"}
    command = [sys.executable, "-m", "fakes", "--images", str(tmp_path)]
    running = subprocess.Popen(command, stdout=subprocess.PIPE, text=True, env=env)
    try:
        end = time.monotonic() + 10
        while True:
            try:
                with urllib.request.urlopen("http://127.0.0.1:8082/api/drive?l=70&r=70", timeout=1) as reply:
                    assert json.loads(reply.read())["left"] == 70
                break
            except OSError:
                if time.monotonic() > end:
                    pytest.fail("the fakes did not start")
                time.sleep(0.1)
        with urllib.request.urlopen("http://127.0.0.1:8080/stream", timeout=2) as stream:
            assert JPEG in stream.read(700)
    finally:
        running.send_signal(signal.SIGINT)
        text, _ = running.communicate(timeout=10)
    for port in (8080, 8081, 8082, 8083):
        assert str(port) in text


def test_the_app_never_uses_the_fakes():
    from pathlib import Path

    assert [p.name for p in Path("app").rglob("*.py") if "fakes" in p.read_text(encoding="utf-8")] == []
