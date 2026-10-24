from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from .backends import get_backend
from .errors import WatermarkError
from .masks import Rect, apply_mask, combine_masks, dilate_mask, load_mask, rect_mask
from .sidecar import write_sidecar

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}


@dataclass(frozen=True)
class MaskOptions:
    mask: Path | None = None
    rects: tuple[Rect, ...] = field(default_factory=tuple)
    dilate: int = 8


@dataclass(frozen=True)
class ProcessOptions:
    backend: str = "auto"
    model: str = "lama"
    device: str = "auto"
    model_dir: Path | None = None
    onnx_model: Path | None = None
    force: bool = False
    sidecar: bool = True


@dataclass(frozen=True)
class ProcessResult:
    output: Path
    mask: Image.Image
    sidecar: Path | None
    backend: str
    elapsed: float


def build_mask(size: tuple[int, int], options: MaskOptions) -> Image.Image:
    pieces: list[Image.Image] = []
    if options.mask:
        pieces.append(load_mask(options.mask, size))
    if options.rects:
        pieces.append(rect_mask(size, options.rects))
    if not pieces:
        raise WatermarkError("provide --mask or at least one --rect")
    return dilate_mask(combine_masks(pieces, size), options.dilate)


def _save(image: Image.Image, output: Path, info: dict) -> None:
    suffix = output.suffix.lower()
    format_name = Image.registered_extensions().get(suffix)
    if not format_name:
        raise WatermarkError(f"unsupported output extension: {output.suffix or '<none>'}")
    image = image.convert("RGB") if format_name == "JPEG" else image
    kwargs: dict = {}
    if info.get("exif"):
        kwargs["exif"] = info["exif"]
    if info.get("icc_profile"):
        kwargs["icc_profile"] = info["icc_profile"]
    if info.get("dpi"):
        kwargs["dpi"] = info["dpi"]
    if format_name == "JPEG":
        kwargs["quality"] = 95
    image.save(output, format=format_name, **kwargs)


def remove_watermark(
    source: Path,
    output: Path,
    mask_options: MaskOptions,
    process_options: ProcessOptions,
) -> ProcessResult:
    if not source.is_file():
        raise WatermarkError(f"input image not found: {source}")
    if output.exists() and not process_options.force:
        raise WatermarkError(f"output exists; use --force to overwrite: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)

    started = time.perf_counter()
    with Image.open(source) as opened:
        image = opened.copy()
        info = dict(opened.info)

    mask = build_mask(image.size, mask_options)
    backend = get_backend(
        process_options.backend,
        model=process_options.model,
        device=process_options.device,
        model_dir=process_options.model_dir,
        onnx_model=process_options.onnx_model,
    )
    inpainted = backend.inpaint(image, mask)
    if inpainted.size != image.size:
        raise WatermarkError(
            f"backend returned unexpected size: {inpainted.size}, expected {image.size}"
        )

    result = apply_mask(image, inpainted, mask)
    _save(result, output, info)
    elapsed = round(time.perf_counter() - started, 3)
    sidecar = None
    if process_options.sidecar:
        sidecar = write_sidecar(
            output,
            {
                "source": str(source),
                "mask": str(mask_options.mask) if mask_options.mask else None,
                "rects": [list(rect) for rect in mask_options.rects],
                "dilate": mask_options.dilate,
                "backend": backend.name,
                "model": process_options.model,
                "onnx_model": str(process_options.onnx_model) if process_options.onnx_model else None,
                "device": process_options.device,
                "elapsed": elapsed,
            },
        )
    return ProcessResult(
        output=output,
        mask=mask,
        sidecar=sidecar,
        backend=backend.name,
        elapsed=elapsed,
    )
