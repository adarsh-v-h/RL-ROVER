import io

import numpy as np
import torch
from PIL import Image
from transformers import AutoImageProcessor, AutoModelForDepthEstimation

from app.model_files import FILES, REPO_ROOT
from app.settings import Settings

ROWS, COLUMNS = 518, 686


def _decode(jpeg: bytes) -> Image.Image:
    try:
        return Image.open(io.BytesIO(jpeg)).convert("RGB")
    except Exception as error:
        raise ValueError(f"not an image: {error}") from error


class DepthModel:
    def __init__(self, settings: Settings) -> None:
        folder = REPO_ROOT / settings.model_dir
        for name in FILES:
            if not (folder / name).is_file():
                raise FileNotFoundError(f"{folder / name} is missing, run: python -m app.model_files")
        self._device = torch.device("mps" if torch.backends.mps.is_available() else "cpu")
        self._processor = AutoImageProcessor.from_pretrained(folder, local_files_only=True)
        model = AutoModelForDepthEstimation.from_pretrained(folder, local_files_only=True)
        self._model = model.to(self._device).eval()
        self._look(Image.new("RGB", (COLUMNS, ROWS)))

    def look(self, jpeg: bytes) -> np.ndarray:
        return self._look(_decode(jpeg))

    def _look(self, picture: Image.Image) -> np.ndarray:
        size = {"height": ROWS, "width": COLUMNS}
        inputs = self._processor(picture, size=size, keep_aspect_ratio=False, return_tensors="pt")
        with torch.inference_mode():
            near = self._model(inputs["pixel_values"].to(self._device)).predicted_depth
        return near[0].float().cpu().numpy()
