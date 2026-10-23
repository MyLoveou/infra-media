"""视频超分 / 插帧：Video2X 封装。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from infra.core.config import MediaConfig
from infra.media.tools import ensure_tool, run_command

VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".ts", ".flv"}
PROCESSORS = ("realesrgan", "realcugan", "libplacebo")


@dataclass
class VideoOptions:
    input: Path
    output: Path
    processor: str = "realesrgan"
    profile: str = "anime"
    model: str | None = None
    shader: str | None = None
    scale: int = 2
    gpu: str | None = None
    extra_args: list[str] = field(default_factory=list)
    recursive: bool = False
    dry_run: bool = False


def build_video2x_command(
    input_path: Path,
    output_path: Path,
    options: VideoOptions,
    config: MediaConfig,
) -> list[str]:
    if options.processor not in PROCESSORS:
        raise ValueError(f"unknown video processor: {options.processor}")
    if options.scale < 1:
        raise ValueError("scale must be >= 1")
    tool = ensure_tool(config.video2x, config.tool_dir, "video2x")
    command = [
        tool,
        "-i",
        str(input_path),
        "-o",
        str(output_path),
        "-p",
        options.processor,
        "-s",
        str(options.scale),
    ]
    gpu = options.gpu or config.gpu
    if gpu != "auto":
        command += ["-d", gpu]
    if options.processor == "realesrgan":
        model = options.model or (
            "realesr-animevideov3" if options.profile == "anime" else "realesrgan-plus"
        )
        command += ["--realesrgan-model", model]
    if options.processor == "realcugan" and options.model:
        command += ["--realcugan-model", options.model]
    shader = options.shader or (options.model if options.processor == "libplacebo" else None)
    if shader:
        command += ["--libplacebo-shader", shader]
    command += options.extra_args
    return command


def _run_one(source: Path, target: Path, options: VideoOptions, config: MediaConfig) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    before = target.stat().st_mtime_ns if target.exists() else None
    try:
        run_command(
            build_video2x_command(source, target, options, config),
            dry_run=options.dry_run,
        )
    except RuntimeError:
        # Video2X 6.4.0 在部分 Windows + NVIDIA 环境会在写完后以
        # 0xC0000005 退出；只接受本次运行新生成的非空输出。
        after = target.stat().st_mtime_ns if target.exists() else None
        if after is not None and target.stat().st_size > 0 and after != before:
            print(f"[media] 警告：Video2X 退出码异常，但输出已生成：{target}")
            return
        raise


def run_video(options: VideoOptions, config: MediaConfig) -> None:
    source = options.input
    if not source.exists():
        raise FileNotFoundError(source)
    if source.is_file():
        _run_one(source, options.output, options, config)
        return
    if not source.is_dir():
        raise NotADirectoryError(source)

    files = [
        path
        for path in (source.rglob("*") if options.recursive else source.iterdir())
        if path.is_file() and path.suffix.lower() in VIDEO_EXTS
    ]
    if not files:
        raise RuntimeError(f"没有找到视频：{source}")
    print(f"[media] {len(files)} 个视频")
    for index, path in enumerate(files, 1):
        relative = path.relative_to(source)
        target = options.output / relative
        print(f"[media] ({index}/{len(files)}) {path} -> {target}")
        _run_one(path, target, options, config)
