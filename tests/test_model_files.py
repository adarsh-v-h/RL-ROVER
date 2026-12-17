import os
import subprocess
import sys

import pytest

from app.settings import load_settings


@pytest.mark.model
def test_model_loads_without_internet():
    code = (
        "from transformers import AutoModelForDepthEstimation as M;"
        f"m = M.from_pretrained({str(load_settings().model_dir)!r}, local_files_only=True);"
        "print(sum(p.numel() for p in m.parameters()))"
    )
    env = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-500:]
    assert 24_000_000 < int(out.stdout.split()[-1]) < 26_000_000
