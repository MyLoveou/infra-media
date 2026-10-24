from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

Rect = tuple[int, int, int, int]



def normalize_mask(mask: Image.Image, size: tuple[int, int]) -> Image.Image:
    if mask.size != size:
        mask = mask.resize(size, Image.Resampling.NEAREST)
    if mask.mode in ("RGBA", "LA"):
        alpha = mask.getchannel("A")
        mask = alpha if alpha.getextrema()[0] < 255 else mask.convert("L")
    else:
        mask = mask.convert("L")
    return mask.point(lambda value: 255 if value >= 128 else 0)


def load_mask(path: Path, size: tuple[int, int]) -> Image.Image:
    with Image.open(path) as source:
        return normalize_mask(source, size)


def rect_mask(size: tuple[int, int], rects: tuple[Rect, ...]) -> Image.Image:
    mask = Image.new("L", size, 0)
    draw = ImageDraw.Draw(mask)
    for rect in rects:
        x1, y1, x2, y2 = rect
        if not (0 <= x1 < x2 <= size[0] and 0 <= y1 < y2 <= size[1]):
            raise ValueError(f"rectangle outside image bounds: {rect}")
        draw.rectangle(rect, fill=255)
    return mask


def combine_masks(masks: list[Image.Image], size: tuple[int, int]) -> Image.Image:
    result = Image.new("L", size, 0)
    for mask in masks:
        result = Image.composite(mask, result, mask)
    return result


def dilate_mask(mask: Image.Image, pixels: int) -> Image.Image:
    if pixels <= 0:
        return mask
    if pixels > 64:
        raise ValueError("mask dilation must be <= 64 pixels")
    return mask.filter(ImageFilter.MaxFilter(pixels * 2 + 1))


def apply_mask(original: Image.Image, inpainted: Image.Image, mask: Image.Image) -> Image.Image:
    if original.size != mask.size or inpainted.size != mask.size:
        raise ValueError("original, inpainted, and mask sizes must match")
    mode = "RGBA" if "A" in original.getbands() else "RGB"
    base = original.convert(mode)
    result = inpainted.convert(mode)
    return Image.composite(result, base, normalize_mask(mask, original.size))
