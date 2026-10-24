from __future__ import annotations

from pathlib import Path

from ..errors import WatermarkError
from . import iopaint, opencv
from .base import InpaintBackend
from .iopaint import IOPaintBackend
from .opencv import OpenCVBackend


def available_backends() -> dict[str, bool]:
    return {
        "opencv": opencv.available(),
        "iopaint": iopaint.available(),
    }


def get_backend(
    name: str,
    model: str = "lama",
    device: str = "auto",
    model_dir: Path | None = None,
) -> InpaintBackend:
    selected = name
    if selected == "auto":
        if iopaint.available():
            selected = "iopaint"
        elif opencv.available():
            selected = "opencv"
        else:
            raise WatermarkError("no inpainting backend is available")

    if selected == "opencv":
        if not opencv.available():
            raise WatermarkError("OpenCV backend is not installed; install numpy and opencv-python-headless")
        return OpenCVBackend()

    if selected == "iopaint" or selected.startswith("iopaint:"):
        if not iopaint.available():
            raise WatermarkError("IOPaint is not installed; run: pip install iopaint")
        if selected.startswith("iopaint:"):
            model = selected.split(":", 1)[1]
        return IOPaintBackend(model=model, device=device, model_dir=model_dir)

    raise WatermarkError(f"unknown backend: {name}")
