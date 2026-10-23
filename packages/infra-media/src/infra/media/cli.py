"""python -m infra.media 命令行入口。"""

from __future__ import annotations

import argparse
import contextlib
import sys
from pathlib import Path

from infra.core.config import Settings
from infra.media.doctor import run_doctor
from infra.media.frames import FramesOptions, run_frames
from infra.media.images import ENGINES, PROFILES, ImageOptions, run_images
from infra.media.video import PROCESSORS, VideoOptions, run_video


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
    parser.add_argument("--input", required=True, type=Path, help="图片文件或目录")
    parser.add_argument("--output", required=True, type=Path, help="输出文件或目录")
    parser.add_argument("--profile", choices=PROFILES, default="anime", help="内容类型")
    parser.add_argument("--engine", choices=ENGINES, default="auto", help="超分引擎")
    parser.add_argument("--scale", type=_positive_int, default=2, help="放大倍数")
    parser.add_argument("--denoise", type=_non_negative_int, help="降噪等级")
    parser.add_argument("--tile", type=_non_negative_int, default=0, help="tile 大小，0 为自动")
    parser.add_argument("--format", default="png", choices=["png", "jpg", "webp"])
    parser.add_argument("--recursive", action="store_true", help="递归处理子目录")
    parser.add_argument("--gpu", help="GPU id，默认读取配置")
    parser.add_argument("--model", help="覆盖模型名")
    parser.add_argument("--dry-run", action="store_true")


def _add_video_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--input", required=True, type=Path, help="视频文件或目录")
    parser.add_argument("--output", required=True, type=Path, help="输出文件或目录")
    parser.add_argument("--processor", choices=PROCESSORS, default="realesrgan")
    parser.add_argument("--profile", choices=("anime", "general"), default="anime")
    parser.add_argument("--model", help="Video2X 模型名")
    parser.add_argument("--shader", help="libplacebo GLSL shader 路径")
    parser.add_argument("--scale", type=_positive_int, default=2)
    parser.add_argument("--gpu", help="GPU id，默认读取配置")
    parser.add_argument("--extra-arg", action="append", default=[], help="透传给 Video2X 的参数")
    parser.add_argument("--recursive", action="store_true")
    parser.add_argument("--dry-run", action="store_true")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m infra.media",
        description="本地图片 / 视频超分工具（调用成熟二进制，不重新实现模型）",
    )
    parser.add_argument("--config", type=Path, help="配置文件路径，默认 INFRA_CONFIG 或 config/config.toml")
    sub = parser.add_subparsers(dest="command", required=True)

    doctor = sub.add_parser("doctor", help="检查 ffmpeg / 超分工具 / GPU")
    doctor.add_argument("--strict", action="store_true", help="有缺失时返回非 0")

    images = sub.add_parser("images", help="图片批量超分")
    _add_image_args(images)

    video = sub.add_parser("video", help="视频超分")
    _add_video_args(video)

    frames = sub.add_parser("frames", help="抽帧 → 图片超分 → 合成（适合人脸视频）")
    frames.add_argument("--input", required=True, type=Path)
    frames.add_argument("--output", required=True, type=Path)
    frames.add_argument("--profile", choices=PROFILES, default="face")
    frames.add_argument("--engine", choices=ENGINES, default="auto")
    frames.add_argument("--scale", type=_positive_int, default=2)
    frames.add_argument("--denoise", type=_non_negative_int)
    frames.add_argument("--tile", type=_non_negative_int, default=0)
    frames.add_argument("--gpu")
    frames.add_argument("--workdir", type=Path)
    frames.add_argument("--keep-workdir", action="store_true")
    frames.add_argument("--dry-run", action="store_true")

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
        if args.command == "doctor":
            return run_doctor(config, strict=args.strict)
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
                    dry_run=args.dry_run,
                ),
                config,
            )
            return 0
        if args.command == "video":
            run_video(
                VideoOptions(
                    input=args.input,
                    output=args.output,
                    processor=args.processor,
                    profile=args.profile,
                    model=args.model,
                    shader=args.shader,
                    scale=args.scale,
                    gpu=args.gpu,
                    extra_args=args.extra_arg,
                    recursive=args.recursive,
                    dry_run=args.dry_run,
                ),
                config,
            )
            return 0
        if args.command == "frames":
            run_frames(
                FramesOptions(
                    input=args.input,
                    output=args.output,
                    profile=args.profile,
                    engine=args.engine,
                    scale=args.scale,
                    denoise=args.denoise,
                    tile=args.tile,
                    gpu=args.gpu,
                    workdir=args.workdir,
                    keep_workdir=args.keep_workdir,
                    dry_run=args.dry_run,
                ),
                config,
            )
            return 0
    except Exception as exc:
        print(f"[media] 失败：{exc}", file=sys.stderr)
        return 1
    return 0
