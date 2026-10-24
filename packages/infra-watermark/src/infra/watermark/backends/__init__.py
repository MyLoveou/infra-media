from __future__ import annotations

from pathlib import Path

from ..errors import WatermarkError
from . import iopaint, lama_onnx, opencv
from .base import InpaintBackend
from .iopaint import IOPaintBackend
from .lama_onnx import LamaOnnxBackend
from .opencv import OpenCVBackend


def available_backends() -> dict[str, bool]:
    return {
        "opencv": opencv.available(),
        "iopaint": iopaint.available(),
        "lama-onnx": lama_onnx.available(),
    }


def get_backend(
    name: str,
    model: str = "lama",
    device: str = "auto",
    model_dir: Path | None = None,
    onnx_model: Path | None = None,
) -> InpaintBackend:
    selected = name
    if selected == "auto":
        if iopaint.available():
            selected = "iopaint"
        elif lama_onnx.available() and _has_lama_model(onnx_model, model_dir):
            selected = "lama-onnx"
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

    if selected == "lama-onnx":
        if not lama_onnx.available():
            raise WatermarkError("LaMa ONNX backend requires onnxruntime: pip install onnxruntime")
        try:
            path = lama_onnx.resolve_model_path(onnx_model, model_dir)
        except ValueError as exc:
            raise WatermarkError(str(exc)) from exc
        return LamaOnnxBackend(path, device=device)

    raise WatermarkError(f"unknown backend: {name}")


def _has_lama_model(onnx_model: Path | None, model_dir: Path | None) -> bool:
    try:
        lama_onnx.resolve_model_path(onnx_model, model_dir)
    except ValueError:
        return False
    return True
