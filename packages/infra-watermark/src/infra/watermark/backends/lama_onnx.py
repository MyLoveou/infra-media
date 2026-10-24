from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import numpy as np
from PIL import Image

MODEL_NAME = "lama_fp32.onnx"
MODEL_SIZE = 512


def available() -> bool:
    return bool(importlib.util.find_spec("onnxruntime")) and bool(
        importlib.util.find_spec("numpy")
    )


def resolve_model_path(model: Path | None, model_dir: Path | None) -> Path:
    candidates: list[Path] = []
    if model:
        candidates.append(model)
    if model_dir:
        candidates.append(model_dir / MODEL_NAME)
    if os.environ.get("INFRA_WATERMARK_LAMA_MODEL"):
        candidates.append(Path(os.environ["INFRA_WATERMARK_LAMA_MODEL"]))
    candidates.append(Path.home() / ".cache" / "infra" / "watermark" / "models" / MODEL_NAME)
    if os.environ.get("LOCALAPPDATA"):
        candidates.append(
            Path(os.environ["LOCALAPPDATA"]) / "infra" / "watermark" / "models" / MODEL_NAME
        )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise ValueError(
        "LaMa ONNX model not found; use --onnx-model or place lama_fp32.onnx "
        "in --model-dir"
    )


def _crop_box(size: tuple[int, int], bbox: tuple[int, int, int, int]) -> tuple[int, int, int]:
    width, height = size
    x1, y1, x2, y2 = bbox
    box_width = x2 - x1
    box_height = y2 - y1
    margin = max(64, int(max(box_width, box_height) * 0.75))
    side = max(box_width + margin * 2, box_height + margin * 2, 64)
    side = min(side, max(width, height))
    center_x = (x1 + x2) // 2
    center_y = (y1 + y2) // 2
    left = max(0, min(center_x - side // 2, max(0, width - side)))
    top = max(0, min(center_y - side // 2, max(0, height - side)))
    return left, top, side


def _crop(image: Image.Image, left: int, top: int, side: int) -> Image.Image:
    canvas = Image.new("RGB", (side, side), "white")
    source = image.crop((left, top, min(left + side, image.width), min(top + side, image.height)))
    canvas.paste(source, (0, 0))
    return canvas


def _crop_mask(mask: Image.Image, left: int, top: int, side: int) -> Image.Image:
    canvas = Image.new("L", (side, side), 0)
    source = mask.crop((left, top, min(left + side, mask.width), min(top + side, mask.height)))
    canvas.paste(source, (0, 0))
    return canvas


class LamaOnnxBackend:
    name = "lama-onnx"

    def __init__(self, model_path: Path, device: str = "auto") -> None:
        self.model_path = model_path
        self.device = device
        self._session = None

    def _get_session(self):
        if self._session is not None:
            return self._session
        import onnxruntime as ort

        providers = []
        if self.device in ("auto", "cuda") and "CUDAExecutionProvider" in ort.get_available_providers():
            providers.append("CUDAExecutionProvider")
        providers.append("CPUExecutionProvider")
        self._session = ort.InferenceSession(str(self.model_path), providers=providers)
        return self._session

    def inpaint(self, image: Image.Image, mask: Image.Image) -> Image.Image:
        bbox = mask.getbbox()
        if not bbox:
            return image.copy()

        left, top, side = _crop_box(image.size, bbox)
        crop = _crop(image.convert("RGB"), left, top, side)
        crop_mask = _crop_mask(mask, left, top, side)

        model_input = crop.resize((MODEL_SIZE, MODEL_SIZE), Image.Resampling.LANCZOS)
        model_mask = crop_mask.resize((MODEL_SIZE, MODEL_SIZE), Image.Resampling.NEAREST)
        pixels = np.asarray(model_input, dtype=np.float32) / 255.0
        mask_values = np.asarray(model_mask, dtype=np.float32) / 255.0
        image_tensor = np.transpose(pixels, (2, 0, 1))[None]
        mask_tensor = mask_values[None, None]

        session = self._get_session()
        output = session.run(None, {"image": image_tensor, "mask": mask_tensor})[0][0]
        output = np.clip(np.transpose(output, (1, 2, 0)), 0, 255)
        if output.max() <= 1.5:
            output = output * 255
        result = Image.fromarray(output.astype(np.uint8))
        if side != MODEL_SIZE:
            result = result.resize((side, side), Image.Resampling.LANCZOS)

        full = image.copy()
        region = result.crop((0, 0, min(side, image.width - left), min(side, image.height - top)))
        full.paste(region, (left, top))
        return full
