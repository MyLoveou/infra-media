"""抽帧 → 图片超分 → 合成，用于视频人脸修复或自定义逐帧处理。"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from infra.core.config import MediaConfig
from infra.media.images import ImageOptions, run_images
from infra.media.tools import ensure_tool, parse_frame_rate, run_command


@dataclass
class FramesOptions:
    input: Path
    output: Path
    profile: str = "anime"
    engine: str = "auto"
    scale: int = 2
    denoise: int | None = None
    tile: int = 0
    gpu: str | None = None
    workdir: Path | None = None
    keep_workdir: bool = False
    dry_run: bool = False


def probe_fps(input_path: Path, ffprobe: str) -> float:
    command = [
        ffprobe,
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=avg_frame_rate",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(input_path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe 失败：{result.stderr.strip()}")
    return parse_frame_rate(result.stdout)


def extract_frames(input_path: Path, frames_dir: Path, ffmpeg: str, dry_run: bool = False) -> None:
    frames_dir.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-y",
        "-i",
        str(input_path),
        "-vsync",
        "0",
        "-qscale:v",
        "2",
        str(frames_dir / "%08d.png"),
    ]
    run_command(command, dry_run=dry_run)


def assemble_frames(
    input_path: Path,
    frames_dir: Path,
    output_path: Path,
    fps: float,
    ffmpeg: str,
    dry_run: bool = False,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-y",
        "-framerate",
        f"{fps:.6f}".rstrip("0").rstrip("."),
        "-i",
        str(frames_dir / "%08d.png"),
        "-i",
        str(input_path),
        "-map",
        "0:v:0",
        "-map",
        "1:a?",
        "-c:v",
        "libx264",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "copy",
        "-shortest",
        str(output_path),
    ]
    run_command(command, dry_run=dry_run)


def _normalize_frames(source_dir: Path, target_dir: Path) -> int:
    files = sorted(
        path for path in source_dir.rglob("*") if path.is_file() and path.suffix.lower() == ".png"
    )
    target_dir.mkdir(parents=True, exist_ok=True)
    for index, path in enumerate(files, 1):
        shutil.copy2(path, target_dir / f"{index:08d}.png")
    return len(files)


def run_frames(options: FramesOptions, config: MediaConfig) -> None:
    source = options.input
    if not source.is_file():
        raise FileNotFoundError(source)

    ffmpeg = ensure_tool(config.ffmpeg, config.tool_dir, "ffmpeg")
    ffprobe = ensure_tool(config.ffprobe, config.tool_dir, "ffprobe")
    fps = probe_fps(source, ffprobe)

    work_root = options.workdir
    temp_root: tempfile.TemporaryDirectory[str] | None = None
    if work_root is None:
        temp_root = tempfile.TemporaryDirectory(prefix="infra-media-")
        work_root = Path(temp_root.name)
    else:
        work_root.mkdir(parents=True, exist_ok=True)

    frames = work_root / "frames"
    upscaled = work_root / "upscaled"
    normalized = work_root / "normalized"

    try:
        print(f"[media] 抽帧：{source} -> {frames}")
        extract_frames(source, frames, ffmpeg, options.dry_run)
        print("[media] 图片超分")
        run_images(
            ImageOptions(
                input=frames,
                output=upscaled,
                profile=options.profile,
                engine=options.engine,
                scale=options.scale,
                denoise=options.denoise,
                tile=options.tile,
                format="png",
                gpu=options.gpu,
                dry_run=options.dry_run,
            ),
            config,
        )
        if options.dry_run:
            print("[media] dry-run：跳过帧归一化与合成")
            return
        count = _normalize_frames(upscaled, normalized)
        if count == 0:
            raise RuntimeError("超分后没有生成任何帧")
        print(f"[media] 合成 {count} 帧 -> {options.output}")
        assemble_frames(source, normalized, options.output, fps, ffmpeg)
    finally:
        if temp_root is not None:
            temp_root.cleanup()
        elif options.keep_workdir:
            print(f"[media] 保留工作目录：{work_root}")
