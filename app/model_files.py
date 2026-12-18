import hashlib
import os
import urllib.request
from pathlib import Path

from app.settings import load_settings

REPO_ROOT = Path(__file__).resolve().parent.parent
REPOSITORY = "depth-anything/Depth-Anything-V2-Small-hf"
REVISION = "5426e4f0f36572d16453bbda7a8389317b1bef99"
URL = "https://huggingface.co/{repository}/resolve/{revision}/{file}"
FILES = {
    "config.json": "c56698d3643dde1f83ea2212759e6b31a22b8f827246a36dd007ee8a22b3ff75",
    "preprocessor_config.json": "d41175c0d889477ca8fc67191e540faef14baf6275157b3fdecf78469e6bbf84",
    "model.safetensors": "3152477ce0d8d6978d76b995120de97cb5b928701fd0f817769f59e249a16b70",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        while block := file.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def _download(name: str, target: Path, sha256: str) -> None:
    url = URL.format(repository=REPOSITORY, revision=REVISION, file=name)
    partial = target.with_name(target.name + ".part")
    with urllib.request.urlopen(url, timeout=60) as response, open(partial, "wb") as out:
        while block := response.read(1 << 20):
            out.write(block)
    if _sha256(partial) != sha256:
        partial.unlink()
        raise RuntimeError(f"{name}: downloaded file does not match its SHA-256")
    os.replace(partial, target)


def ensure_model_files(model_dir: str | Path) -> Path:
    folder = Path(model_dir)
    folder.mkdir(parents=True, exist_ok=True)
    for name, sha256 in FILES.items():
        target = folder / name
        if target.exists() and _sha256(target) == sha256:
            continue
        _download(name, target, sha256)
    return folder


if __name__ == "__main__":
    ensure_model_files(REPO_ROOT / load_settings().model_dir)
