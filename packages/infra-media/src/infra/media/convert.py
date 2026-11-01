"""图片格式转换。

默认使用 ffmpeg（`infra-media` 已经依赖它做锐化），覆盖 jpg / png / webp /
avif / gif / tiff / bmp / jxl；检测到 ImageMagick 时可处理 HEIC、ICO、SVG、
PDF、PSD 等扩展格式。这里只构造命令，真正的转换交给成熟工具完成。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from infra.core.config import MediaConfig
from infra.media.sidecar import write_sidecar
from infra.media.tools import find_tool, run_command

FFMPEG_FORMATS = ("jpg", "png", "webp", "avif", "gif", "tiff", "bmp", "jxl")
MAGICK_FORMATS = (
    *FFMPEG_FORMATS,
    "heic",
    "heif",
    "ico",
    "pdf",
    "psd",
    "svg",
    "tga",
    "exr",
    "dds",
    "hdr",
)
FORMAT_ALIASES = {"jpeg": "jpg", "tif": "tiff"}
BACKENDS = ("auto", "ffmpeg", "magick")

SOURCE_EXTS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".avif",
    ".gif",
    ".bmp",
    ".tif",
    ".tiff",
    ".jxl",
    ".heic",
    ".heif",
    ".ico",
}


@dataclass
class ConvertOptions:
    input: Path
    output: Path
    format: str = ""
    quality: int = 85
    backend: str = "auto"
    recursive: bool = False
    force: bool = False
    strip: bool = False
    dry_run: bool = False


def normalize_format(value: str) -> str:
    """归一化格式名：去点、转小写、展开别名。"""
    name = value.strip().lower().lstrip(".")
    return FORMAT_ALIASES.get(name, name)


def resolve_backend(backend: str, fmt: str, config: MediaConfig) -> str:
    """决定用 ffmpeg 还是 ImageMagick，并检查该格式是否受支持。"""
    if backend not in BACKENDS:
        raise ValueError(f"unknown backend: {backend}")
    ffmpeg = find_tool(config.ffmpeg, config.tool_dir)
    magick = find_tool(config.imagemagick, config.tool_dir)

    if backend == "ffmpeg":
        if not ffmpeg:
            raise RuntimeError(f"找不到 ffmpeg：{config.ffmpeg}，请安装或配置 [media].ffmpeg")
        if fmt not in FFMPEG_FORMATS:
            raise ValueError(f"ffmpeg 不支持 {fmt}，请改用 --backend magick")
        return "ffmpeg"
    if backend == "magick":
        if not magick:
            raise RuntimeError(f"找不到 ImageMagick：{config.imagemagick}，请安装或配置 [media].imagemagick")
        return "magick"

    if fmt in FFMPEG_FORMATS and ffmpeg:
        return "ffmpeg"
    if magick:
        return "magick"
    if ffmpeg:
        raise ValueError(f"ffmpeg 不支持 {fmt}；请安装 ImageMagick 或配置 [media].imagemagick")
    raise RuntimeError("没有可用的转换后端：请安装 ffmpeg 或 ImageMagick")


def _ffmpeg_quality_args(fmt: str, quality: int) -> list[str]:
    if fmt == "jpg":
        qscale = max(2, min(31, round(31 - (quality - 1) * 29 / 99)))
        return ["-q:v", str(qscale)]
    if fmt == "webp":
        return ["-quality", str(quality)]
    if fmt == "avif":
        return ["-crf", str(round(63 - quality * 63 / 100)), "-b:v", "0"]
    if fmt == "gif":
        colors = max(2, min(256, round(quality * 256 / 100)))
        return ["-vf", f"split[s0][s1];[s0]palettegen=max_colors={colors}[p];[s1][p]paletteuse=dither=sierra2_4a"]
    return []


def _needs_first_frame(source: Path, fmt: str) -> bool:
    """动图转单帧格式时只取首帧，避免 image2 muxer 多帧写出失败。"""
    return source.suffix.lower() in {".gif", ".webp", ".avif"} and fmt in {"jpg", "bmp", "tiff", "jxl"}


def build_ffmpeg_command(
    tool: str,
    source: Path,
    target: Path,
    fmt: str,
    options: ConvertOptions,
) -> list[str]:
    command = [tool, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source)]
    if _needs_first_frame(source, fmt):
        command += ["-frames:v", "1"]
    command += _ffmpeg_quality_args(fmt, options.quality)
    if options.strip:
        command += ["-map_metadata", "-1"]
    command.append(str(target))
    return command


def build_magick_command(
    tool: str,
    source: Path,
    target: Path,
    options: ConvertOptions,
) -> list[str]:
    command = [tool, str(source), "-auto-orient"]
    if options.strip:
        command.append("-strip")
    command += ["-quality", str(options.quality)]
    command.append(str(target))
    return command


def build_convert_command(
    backend: str,
    tool: str,
    source: Path,
    target: Path,
    fmt: str,
    options: ConvertOptions,
) -> list[str]:
    if backend == "ffmpeg":
        return build_ffmpeg_command(tool, source, target, fmt, options)
    if backend == "magick":
        return build_magick_command(tool, source, target, options)
    raise ValueError(f"unknown backend: {backend}")


def _infer_format(output: Path) -> str:
    if output.suffix:
        return normalize_format(output.suffix)
    return ""


def _targets(options: ConvertOptions, fmt: str) -> list[tuple[Path, Path]]:
    source = options.input
    if not source.exists():
        raise FileNotFoundError(source)

    if source.is_file():
        if options.output.is_dir() or not options.output.suffix:
            target = options.output / f"{source.stem}.{fmt}"
        else:
            target = options.output
        if target.resolve() == source.resolve():
            raise ValueError("output must differ from input")
        return [(source, target)]

    if not source.is_dir():
        raise NotADirectoryError(source)
    if options.output.suffix:
        raise ValueError("目录输入需要目录输出，请去掉 --output 的扩展名")
    if options.output.resolve() == source.resolve():
        raise ValueError("output must differ from input")

    pattern = "**/*" if options.recursive else "*"
    files = [
        path
        for path in source.glob(pattern)
        if path.is_file() and path.suffix.lower() in SOURCE_EXTS
    ]
    if not files:
        if options.dry_run:
            return []
        raise RuntimeError(f"没有找到图片：{source}")
    return [
        (path, options.output / path.relative_to(source).with_suffix(f".{fmt}"))
        for path in sorted(files)
    ]


def run_convert(options: ConvertOptions, config: MediaConfig) -> list[Path]:
    """执行格式转换，返回实际产出（跳过的不计）。"""
    if not 1 <= options.quality <= 100:
        raise ValueError("quality must be between 1 and 100")

    fmt = normalize_format(options.format) if options.format else _infer_format(options.output)
    if not fmt:
        raise ValueError("请用 --to 指定目标格式，或给 --output 带扩展名")
    if fmt not in MAGICK_FORMATS:
        raise ValueError(f"不支持的格式：{fmt}（可选：{', '.join(MAGICK_FORMATS)}）")
    if options.format and options.output.suffix:
        given = normalize_format(options.output.suffix)
        if given != fmt:
            raise ValueError(f"--to {fmt} 与输出扩展名 {options.output.suffix} 不一致")

    backend = resolve_backend(options.backend, fmt, config)
    tool = (
        find_tool(config.ffmpeg, config.tool_dir)
        if backend == "ffmpeg"
        else find_tool(config.imagemagick, config.tool_dir)
    )
    if not tool:
        raise RuntimeError(f"找不到转换工具：{backend}")

    outputs: list[Path] = []
    for source, target in _targets(options, fmt):
        if target.exists() and not options.force:
            print(f"[media] skip existing: {target}")
            continue
        if not options.dry_run:
            target.parent.mkdir(parents=True, exist_ok=True)
        run_command(
            build_convert_command(backend, tool, source, target, fmt, options),
            dry_run=options.dry_run,
        )
        if options.dry_run:
            outputs.append(target)
            continue
        if not target.exists():
            raise RuntimeError(f"转换没有生成输出：{target}")
        write_sidecar(
            target,
            {
                "kind": "image-convert",
                "input": str(source),
                "format": fmt,
                "quality": options.quality,
                "backend": backend,
                "strip": options.strip,
                "input_bytes": source.stat().st_size,
                "output_bytes": target.stat().st_size,
            },
        )
        outputs.append(target)
    return outputs
