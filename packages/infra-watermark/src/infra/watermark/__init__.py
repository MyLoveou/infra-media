"""Image watermark removal with explicit masks and optional AI inpainting."""

from infra.watermark.errors import WatermarkError
from infra.watermark.image import (
    IMAGE_EXTENSIONS,
    MaskOptions,
    ProcessOptions,
    ProcessResult,
    remove_watermark,
)
from infra.watermark.masks import Rect, apply_mask, dilate_mask, load_mask, rect_mask

__all__ = [
    "IMAGE_EXTENSIONS",
    "MaskOptions",
    "ProcessOptions",
    "ProcessResult",
    "Rect",
    "WatermarkError",
    "apply_mask",
    "dilate_mask",
    "load_mask",
    "rect_mask",
    "remove_watermark",
]
