"""图片超分：动漫 / 通用 / 人脸。"""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from infra.core.config import MediaConfig
from infra.media.tools import ensure_tool, python_command, run_command

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
PROFILES = ("anime", "general", "face")
ENGINES = ("auto", "realesrgan", "realcugan", "waifu2x", "gfpgan")


@dataclass
class ImageOptions:
    input: Path
    output: Path
    profile: str = "anime"
    engine: str = "auto"
    scale: int = 2
    denoise: int | None = None
    tile: int = 0
    format: str = "png"
    recursive: bool = False
    gpu: str | None = None
    model: str | None = None
    dry_run: bool = False


def resolve_engine(profile: str, engine: str, config: MediaConfig) -> str:
    if profile not in PROFILES:
        raise ValueError(f"unknown profile: {profile}")
    if engine not in ENGINES:
        raise ValueError(f"unknown engine: {engine}")
    if engine != "auto":
        if engine == "gfpgan" and not config.gfpgan_command:
            raise ValueError("GFPGAN 未配置，请设置 [media].gfpgan_command")
        return engine
    if profile == "face":
        if not config.gfpgan_command:
            raise ValueError("face profile 需要配置 [media].gfpgan_command，或显式使用 --engine")
        return "gfpgan"
    if profile == "general":
        return "realesrgan"
    return "realcugan"


def build_image_command(
    engine: str,
    input_path: Path,
    output_path: Path,
    options: ImageOptions,
    config: MediaConfig,
) -> list[str]:
    if options.scale < 1:
        raise ValueError("scale must be >= 1")
    if options.tile < 0:
        raise ValueError("tile must be >= 0")
    if options.denoise is not None and options.denoise < 0:
        raise ValueError("denoise must be >= 0")
    gpu = options.gpu or config.gpu
    if engine == "realesrgan":
        tool = ensure_tool(config.realesrgan, config.tool_dir, "realesrgan")
        model = options.model or (
            "realesrgan-x4plus-anime" if options.profile == "anime" else "realesrgan-x4plus"
        )
        command = [
            tool,
            "-i",
            str(input_path),
            "-o",
            str(output_path),
            "-s",
            str(options.scale),
            "-n",
            model,
            "-t",
            str(options.tile),
            "-f",
            options.format,
        ]
        if gpu != "auto":
            command += ["-g", gpu]
        return command

    if engine == "realcugan":
        tool = ensure_tool(config.realcugan, config.tool_dir, "realcugan")
        denoise = options.denoise if options.denoise is not None else (1 if options.profile == "anime" else 0)
        command = [
            tool,
            "-i",
            str(input_path),
            "-o",
            str(output_path),
            "-s",
            str(options.scale),
            "-n",
            str(denoise),
            "-t",
            str(options.tile),
            "-c",
            "3",
            "-f",
            options.format,
        ]
        if gpu != "auto":
            command += ["-g", gpu]
        return command

    if engine == "waifu2x":
        tool = ensure_tool(config.waifu2x, config.tool_dir, "waifu2x")
        noise = options.denoise if options.denoise is not None else (1 if options.profile == "anime" else 0)
        command = [
            tool,
            "-i",
            str(input_path),
            "-o",
            str(output_path),
            "-s",
            str(options.scale),
            "-n",
            str(noise),
            "-t",
            str(options.tile),
            "-f",
            options.format,
        ]
        if gpu != "auto":
            command += ["-g", gpu]
        return command

    if engine == "gfpgan":
        command = python_command(config.gfpgan_command)
        if not command:
            raise ValueError("GFPGAN 未配置，请设置 [media].gfpgan_command")
        return [
            *command,
            "-i",
            str(input_path),
            "-o",
            str(output_path),
            "-v",
            config.gfpgan_model,
            "-s",
            str(options.scale),
            "--bg_upsampler",
            "realesrgan",
        ]

    raise ValueError(f"unsupported engine: {engine}")


def _run_one(engine: str, source: Path, target: Path, options: ImageOptions, config: MediaConfig) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    run_command(build_image_command(engine, source, target, options, config), dry_run=options.dry_run)


def _run_gfpgan_file(source: Path, target: Path, options: ImageOptions, config: MediaConfig) -> None:
    """GFPGAN 以目录为输入输出；单文件时用临时目录中转。"""
    if options.dry_run:
        _run_one("gfpgan", source, target.parent, options, config)
        return
    with tempfile.TemporaryDirectory(prefix="infra-gfpgan-") as temp:
        temp_root = Path(temp)
        temp_in = temp_root / "in"
        temp_out = temp_root / "out"
        temp_in.mkdir()
        shutil.copy2(source, temp_in / source.name)
        _run_one("gfpgan", temp_in, temp_out, options, config)
        outputs = [path for path in temp_out.rglob("*") if path.is_file()]
        if not outputs:
            raise RuntimeError(f"GFPGAN 没有生成输出文件：{source}")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(outputs[0], target)


def run_images(options: ImageOptions, config: MediaConfig) -> None:
    source = options.input
    if not source.exists():
        raise FileNotFoundError(source)
    engine = resolve_engine(options.profile, options.engine, config)

    if source.is_file():
        if options.output.suffix == "":
            options.output.mkdir(parents=True, exist_ok=True)
            target = options.output / f"{source.stem}_out.{options.format}"
        else:
            target = options.output
        if engine == "gfpgan":
            _run_gfpgan_file(source, target, options, config)
        else:
            _run_one(engine, source, target, options, config)
        return

    if not source.is_dir():
        raise NotADirectoryError(source)

    if options.recursive:
        files = [
            path
            for path in source.rglob("*")
            if path.is_file() and path.suffix.lower() in IMAGE_EXTS
        ]
        if not files:
            raise RuntimeError(f"没有找到图片：{source}")
        print(f"[media] {len(files)} 张图片")
        for index, path in enumerate(files, 1):
            relative = path.relative_to(source).with_suffix(f".{options.format}")
            target = options.output / relative
            print(f"[media] ({index}/{len(files)}) {path} -> {target}")
            if engine == "gfpgan":
                _run_gfpgan_file(path, target, options, config)
            else:
                _run_one(engine, path, target, options, config)
        return

    files = [path for path in source.iterdir() if path.is_file() and path.suffix.lower() in IMAGE_EXTS]
    if not files:
        raise RuntimeError(f"没有找到图片：{source}")
    options.output.mkdir(parents=True, exist_ok=True)
    if engine == "gfpgan":
        _run_one("gfpgan", source, options.output, options, config)
        return
    print(f"[media] 目录批量：{len(files)} 张图片")
    _run_one(engine, source, options.output, options, config)
