from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import __version__ as pillow_version

from .backends import available_backends
from .errors import WatermarkError
from .image import IMAGE_EXTENSIONS, MaskOptions, ProcessOptions, remove_watermark
from .masks import Rect

MASK_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


def _rect(value: str) -> Rect:
    parts = value.split(",")
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("rectangle must be x1,y1,x2,y2")
    try:
        x1, y1, x2, y2 = (int(part) for part in parts)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("rectangle coordinates must be integers") from exc
    if x1 >= x2 or y1 >= y2:
        raise argparse.ArgumentTypeError("rectangle must satisfy x1 < x2 and y1 < y2")
    return x1, y1, x2, y2


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be >= 0")
    return number


def _add_mask_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--mask", type=Path, help="grayscale mask; white pixels are removed")
    parser.add_argument("--rect", type=_rect, action="append", default=[], help="x1,y1,x2,y2")
    parser.add_argument("--dilate", type=_positive_int, default=8, help="mask dilation in pixels")


def _add_backend_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--backend",
        default="auto",
        help="auto, opencv, iopaint:<model>, or lama-onnx",
    )
    parser.add_argument("--model", default="lama", help="IOPaint model, default lama")
    parser.add_argument("--device", default="auto", help="auto, cpu, cuda, or mps")
    parser.add_argument("--model-dir", type=Path, help="model directory for IOPaint / LaMa ONNX")
    parser.add_argument("--onnx-model", type=Path, help="path to lama_fp32.onnx")


def _add_output_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--force", action="store_true", help="overwrite existing output")
    parser.add_argument("--no-sidecar", action="store_true", help="do not write .infra.json")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="infra-watermark",
        description="Remove image watermarks with explicit masks and optional AI inpainting.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    doctor = sub.add_parser("doctor", help="check Pillow and inpainting backends")
    doctor.add_argument("--strict", action="store_true", help="return non-zero without a backend")

    image = sub.add_parser("image", help="remove a watermark from one image")
    image.add_argument("--input", required=True, type=Path)
    image.add_argument("--output", required=True, type=Path)
    _add_mask_args(image)
    _add_backend_args(image)
    _add_output_args(image)

    batch = sub.add_parser("batch", help="remove watermarks from a directory")
    batch.add_argument("--input", required=True, type=Path)
    batch.add_argument("--output", required=True, type=Path)
    batch.add_argument("--mask-dir", type=Path, help="masks matching relative image names")
    batch.add_argument("--recursive", action="store_true")
    batch.add_argument("--rect", type=_rect, action="append", default=[], help="x1,y1,x2,y2")
    batch.add_argument("--dilate", type=_positive_int, default=8)
    _add_backend_args(batch)
    _add_output_args(batch)
    return parser


def _mask_options(args: argparse.Namespace) -> MaskOptions:
    return MaskOptions(
        mask=args.mask,
        rects=tuple(args.rect),
        dilate=args.dilate,
    )


def _process_options(args: argparse.Namespace) -> ProcessOptions:
    return ProcessOptions(
        backend=args.backend,
        model=args.model,
        device=args.device,
        model_dir=args.model_dir,
        onnx_model=args.onnx_model,
        force=args.force,
        sidecar=not args.no_sidecar,
    )


def _doctor(strict: bool) -> int:
    backends = available_backends()
    print(f"Pillow: {pillow_version}")
    for name, available in backends.items():
        print(f"{name}: {'available' if available else 'unavailable'}")
    if strict and not any(backends.values()):
        return 1
    return 0


def _image(args: argparse.Namespace) -> int:
    result = remove_watermark(
        args.input,
        args.output,
        _mask_options(args),
        _process_options(args),
    )
    print(
        f"[watermark] {result.output} backend={result.backend} "
        f"elapsed={result.elapsed}s"
    )
    if result.sidecar:
        print(f"[watermark] sidecar={result.sidecar}")
    return 0


def _find_mask(mask_dir: Path, relative: Path) -> Path:
    for extension in MASK_EXTENSIONS:
        candidate = mask_dir / relative.with_suffix(extension)
        if candidate.is_file():
            return candidate
    raise WatermarkError(f"mask not found for {relative}")


def _iter_images(root: Path, recursive: bool) -> list[Path]:
    iterator = root.rglob("*") if recursive else root.glob("*")
    return sorted(path for path in iterator if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS)


def _batch(args: argparse.Namespace) -> int:
    if not args.input.is_dir():
        raise WatermarkError(f"input directory not found: {args.input}")
    if args.output.resolve() == args.input.resolve():
        raise WatermarkError("batch output must differ from input")
    if not args.mask_dir and not args.rect:
        raise WatermarkError("batch requires --mask-dir or at least one --rect")

    files = _iter_images(args.input, args.recursive)
    if not files:
        raise WatermarkError(f"no supported images found in {args.input}")

    failures = 0
    for source in files:
        relative = source.relative_to(args.input)
        output = args.output / relative
        mask_path = _find_mask(args.mask_dir, relative) if args.mask_dir else None
        mask_options = MaskOptions(
            mask=mask_path,
            rects=tuple(args.rect),
            dilate=args.dilate,
        )
        try:
            result = remove_watermark(source, output, mask_options, _process_options(args))
            print(f"[watermark] {source} -> {result.output} backend={result.backend}")
        except (WatermarkError, RuntimeError) as exc:
            failures += 1
            print(f"[watermark] failed {source}: {exc}", file=sys.stderr)

    print(f"[watermark] done: {len(files) - failures} succeeded, {failures} failed")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "doctor":
            return _doctor(args.strict)
        if args.command == "image":
            return _image(args)
        return _batch(args)
    except (WatermarkError, RuntimeError, ValueError) as exc:
        print(f"[watermark] error: {exc}", file=sys.stderr)
        return 1
