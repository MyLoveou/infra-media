"""python -m infra.media image processing CLI."""

from __future__ import annotations

import argparse
import contextlib
import sys
from dataclasses import replace
from pathlib import Path

from infra.core.config import Settings
from infra.media.bootstrap import run_bootstrap
from infra.media.convert import BACKENDS, ConvertOptions, run_convert
from infra.media.doctor import run_doctor
from infra.media.images import ENGINES, PROFILES, ImageOptions, run_images
from infra.media.sidecar import write_sidecar


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be >= 1")
    return number


def _non_negative_int(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be >= 0")
    return number


def _add_image_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--input", required=True, type=Path, help="input file or directory")
    parser.add_argument("--output", required=True, type=Path, help="output file or directory")
    parser.add_argument("--profile", choices=PROFILES, default="anime", help="content profile")
    parser.add_argument("--engine", choices=ENGINES, default="auto", help="upscale engine")
    parser.add_argument("--scale", type=_positive_int, default=2, help="upscale factor")
    parser.add_argument("--denoise", type=_non_negative_int, help="denoise level")
    parser.add_argument("--tile", type=_non_negative_int, default=0, help="tile size, 0 = auto")
    parser.add_argument("--format", default="png", choices=["png", "jpg", "webp"])
    parser.add_argument("--recursive", action="store_true", help="process subdirectories")
    parser.add_argument("--gpu", help="GPU id, defaults to config")
    parser.add_argument("--model", help="override model name")
    parser.add_argument(
        "--sharpen",
        nargs="?",
        const=0.8,
        type=float,
        help="ffmpeg unsharp amount, default 0.8 when omitted",
    )
    parser.add_argument("--dry-run", action="store_true")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m infra.media",
        description="Image upscaling, restoration, sharpening, format conversion, and tool bootstrap.",
    )
    parser.add_argument("--config", type=Path, help="config file, defaults to INFRA_CONFIG or config/config.toml")
    sub = parser.add_subparsers(dest="command", required=True)

    bootstrap = sub.add_parser("bootstrap", help="download and install media tools")
    bootstrap.add_argument("--tool-dir", type=Path, help="override [media].tool_dir")
    bootstrap.add_argument("--manifest", type=Path, help="custom tools.json manifest")
    bootstrap.add_argument("--only", action="append", default=[], help="comma-separated tool names")
    bootstrap.add_argument("--cache-dir", type=Path, help="download cache directory")
    bootstrap.add_argument("--force", action="store_true", help="reinstall existing tools")
    bootstrap.add_argument("--dry-run", action="store_true", help="print install plan")
    bootstrap.add_argument("--require-verified", action="store_true", help="fail when sha256 is missing")
    bootstrap.add_argument("--with-ffmpeg", action="store_true", help="also install ffmpeg/ffprobe")
    bootstrap.add_argument("--no-doctor", action="store_true", help="skip post-install doctor")

    doctor = sub.add_parser("doctor", help="check ffmpeg, image tools, and GPU")
    doctor.add_argument("--strict", action="store_true", help="return non-zero on missing tools")

    images = sub.add_parser("images", help="batch image upscaling")
    _add_image_args(images)

    convert = sub.add_parser("convert", help="convert image formats with ffmpeg or ImageMagick")
    convert.add_argument("--input", required=True, type=Path, help="input file or directory")
    convert.add_argument("--output", required=True, type=Path, help="output file or directory")
    convert.add_argument("--to", dest="format", help="target format, e.g. webp / avif / jpg")
    convert.add_argument("--quality", type=int, default=85, help="1-100, applies to lossy formats")
    convert.add_argument("--backend", choices=BACKENDS, default="auto")
    convert.add_argument("--recursive", action="store_true", help="process subdirectories")
    convert.add_argument("--force", action="store_true", help="overwrite existing outputs")
    convert.add_argument("--strip", action="store_true", help="drop metadata")
    convert.add_argument("--dry-run", action="store_true")

    repair = sub.add_parser("repair", help="AI-assisted image repair")
    repair.add_argument("--input", required=True, type=Path)
    repair.add_argument("--output", required=True, type=Path)
    repair.add_argument(
        "--profile",
        choices=("general", "anime", "face", "old-photo"),
        default="general",
    )
    repair.add_argument("--engine", choices=ENGINES, default="auto")
    repair.add_argument("--scale", type=_positive_int, default=2)
    repair.add_argument("--denoise", type=_non_negative_int)
    repair.add_argument("--tile", type=_non_negative_int, default=0)
    repair.add_argument("--format", default="png", choices=["png", "jpg", "webp"])
    repair.add_argument("--recursive", action="store_true")
    repair.add_argument("--gpu")
    repair.add_argument("--model")
    repair.add_argument("--sharpen", nargs="?", const=0.8, type=float)
    repair.add_argument("--dry-run", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            with contextlib.suppress(Exception):
                stream.reconfigure(encoding="utf-8", errors="replace")

    args = build_parser().parse_args(argv)
    settings = Settings.load(args.config)
    config = settings.media

    try:
        if args.command == "bootstrap":
            if args.tool_dir:
                config = replace(config, tool_dir=str(args.tool_dir))
            only = None
            if args.only:
                only = [
                    item.strip()
                    for value in args.only
                    for item in value.split(",")
                    if item.strip()
                ]
            return run_bootstrap(
                config,
                manifest_path=args.manifest,
                only=only,
                force=args.force,
                dry_run=args.dry_run,
                require_verified=args.require_verified,
                cache_dir=args.cache_dir,
                run_checks=not args.no_doctor,
                with_ffmpeg=args.with_ffmpeg,
            )
        if args.command == "doctor":
            return run_doctor(config, strict=args.strict)
        if args.command == "convert":
            outputs = run_convert(
                ConvertOptions(
                    input=args.input,
                    output=args.output,
                    format=args.format or "",
                    quality=args.quality,
                    backend=args.backend,
                    recursive=args.recursive,
                    force=args.force,
                    strip=args.strip,
                    dry_run=args.dry_run,
                ),
                config,
            )
            if not args.dry_run:
                print(f"[media] 已转换 {len(outputs)} 张")
            return 0
        if args.command == "repair":
            profile = "face" if args.profile == "old-photo" else args.profile
            sharpen = args.sharpen
            if sharpen is None:
                sharpen = 0.4 if args.profile == "old-photo" else 0.2
            metadata = {
                "kind": "image-repair",
                "input": str(args.input),
                "profile": args.profile,
                "engine": args.engine,
                "scale": args.scale,
                "denoise": args.denoise,
                "tile": args.tile,
                "sharpen": sharpen,
                "model": args.model,
                "gpu": args.gpu,
                "tool_dir": config.tool_dir,
                "note": "AI-assisted output; review before replacing originals.",
            }
            outputs = run_images(
                ImageOptions(
                    input=args.input,
                    output=args.output,
                    profile=profile,
                    engine=args.engine,
                    scale=args.scale,
                    denoise=args.denoise,
                    tile=args.tile,
                    format=args.format,
                    recursive=args.recursive,
                    gpu=args.gpu,
                    model=args.model,
                    sharpen=sharpen,
                    dry_run=args.dry_run,
                ),
                config,
            )
            if not args.dry_run:
                for output in outputs:
                    write_sidecar(output, metadata)
            return 0
        if args.command == "images":
            run_images(
                ImageOptions(
                    input=args.input,
                    output=args.output,
                    profile=args.profile,
                    engine=args.engine,
                    scale=args.scale,
                    denoise=args.denoise,
                    tile=args.tile,
                    format=args.format,
                    recursive=args.recursive,
                    gpu=args.gpu,
                    model=args.model,
                    sharpen=args.sharpen,
                    dry_run=args.dry_run,
                ),
                config,
            )
            return 0
    except Exception as exc:
        print(f"[media] failed: {exc}", file=sys.stderr)
        return 1
    return 0
