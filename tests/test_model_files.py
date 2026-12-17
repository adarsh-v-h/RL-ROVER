import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.settings import load_settings


WEIGHTS = "3152477ce0d8d6978d76b995120de97cb5b928701fd0f817769f59e249a16b70"


@pytest.mark.model
def test_the_weights_are_depth_anything_v2_small():
    weights = Path(load_settings().model_dir) / "model.safetensors"
    assert hashlib.sha256(weights.read_bytes()).hexdigest() == WEIGHTS


@pytest.mark.model
def test_model_loads_without_internet():
    folder = load_settings().model_dir
    code = (
        "from transformers import AutoImageProcessor as P, AutoModelForDepthEstimation as M;"
        f"P.from_pretrained({folder!r}, local_files_only=True);"
        f"m = M.from_pretrained({folder!r}, local_files_only=True);"
        "print(sum(p.numel() for p in m.parameters()))"
    )
    env = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-500:]
    assert int(out.stdout.split()[-1]) == 24_785_089
