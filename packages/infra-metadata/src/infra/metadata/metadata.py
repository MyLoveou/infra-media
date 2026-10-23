from __future__ import annotations

import base64
import hashlib
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".avif", ".heic"}
VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".ts", ".flv", ".wmv", ".mts"}


class MetadataError(RuntimeError):
    """Raised when a file cannot be read as image or video metadata."""


def _value(raw: Any) -> Any:
    if raw is None or isinstance(raw, (str, int, float, bool)):
        return raw
    if isinstance(raw, bytes):
        return base64.b64encode(raw).decode("ascii")
    if isinstance(raw, dict):
        return {str(key): _value(value) for key, value in raw.items()}
    if isinstance(raw, (list, tuple)):
        return [_value(item) for item in raw]
    return str(raw)


def _int(raw: Any) -> int | None:
    try:
        return int(raw) if raw not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _float(raw: Any) -> float | None:
    try:
        return float(raw) if raw not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _ratio(raw: Any) -> float | None:
    text = str(raw or "").strip()
    if not text:
        return None
    if "/" in text:
        numerator, denominator = text.split("/", 1)
        try:
            return float(numerator) / float(denominator) if float(denominator) else None
        except ValueError:
            return None
    return _float(text)


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _base(path: Path, kind: str) -> dict[str, Any]:
    stat = path.stat()
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": kind,
        "path": str(path.resolve()),
        "name": path.name,
        "extension": path.suffix.lower(),
        "size": stat.st_size,
        "mtime": stat.st_mtime,
        "ctime": stat.st_ctime,
    }


def _exif_data(image: Any, include_gps: bool) -> tuple[dict[str, Any], dict[str, Any] | None]:
    from PIL import ExifTags

    try:
        raw = image.getexif()
    except Exception:
        return {}, None
    exif: dict[str, Any] = {}
    for tag, value in raw.items():
        exif[ExifTags.TAGS.get(tag, str(tag))] = _value(value)
    gps: dict[str, Any] | None = None
    if include_gps:
        try:
            gps = {
                ExifTags.GPSTAGS.get(tag, str(tag)): _value(value)
                for tag, value in raw.get_ifd(0x8825).items()
            }
        except Exception:
            gps = None
    return exif, gps


def _image_metadata(path: Path, include_gps: bool) -> dict[str, Any]:
    from PIL import Image

    with Image.open(path) as image:
        exif, gps = _exif_data(image, include_gps)
        info = image.info or {}
        dpi = info.get("dpi")
        result = _base(path, "image")
        result.update(
            {
                "format": image.format or path.suffix.lstrip(".").upper(),
                "width": image.width,
                "height": image.height,
                "mode": image.mode,
                "has_alpha": "A" in image.getbands() or "transparency" in info,
                "is_animated": bool(getattr(image, "is_animated", False)),
                "frames": int(getattr(image, "n_frames", 1)),
                "dpi": list(dpi) if isinstance(dpi, tuple) else dpi,
                "icc_profile": len(info.get("icc_profile", b"") or b""),
                "exif": exif,
                "captured_at": exif.get("DateTimeOriginal") or exif.get("DateTime"),
            }
        )
        if include_gps:
            result["gps"] = gps
        return result


def _stream_tags(stream: dict[str, Any]) -> dict[str, Any]:
    return _value(stream.get("tags") or {})


def _rotation(stream: dict[str, Any]) -> int | None:
    tags = stream.get("tags") or {}
    value = tags.get("rotate")
    if value is not None:
        parsed = _int(value)
        if parsed is not None:
            return parsed
    for item in stream.get("side_data_list") or []:
        if "rotation" in item:
            return _int(item["rotation"])
    return None


def _video_metadata(path: Path, ffprobe: str) -> dict[str, Any]:
    command = [
        ffprobe,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        "-show_chapters",
        str(path),
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except FileNotFoundError as exc:
        raise MetadataError(f"ffprobe not found: {ffprobe}") from exc
    except subprocess.TimeoutExpired as exc:
        raise MetadataError("ffprobe timed out") from exc
    if result.returncode != 0:
        raise MetadataError(result.stderr.strip() or f"ffprobe exit={result.returncode}")
    try:
        data = json.loads(result.stdout)
    except ValueError as exc:
        raise MetadataError("ffprobe returned invalid JSON") from exc

    fmt = data.get("format") or {}
    streams = data.get("streams") or []
    videos: list[dict[str, Any]] = []
    audios: list[dict[str, Any]] = []
    subtitles: list[dict[str, Any]] = []
    for stream in streams:
        codec_type = stream.get("codec_type")
        if codec_type == "video":
            transfer = stream.get("color_transfer")
            videos.append(
                {
                    "index": stream.get("index"),
                    "codec": stream.get("codec_name"),
                    "profile": stream.get("profile"),
                    "width": stream.get("width"),
                    "height": stream.get("height"),
                    "fps": _ratio(stream.get("avg_frame_rate") or stream.get("r_frame_rate")),
                    "pix_fmt": stream.get("pix_fmt"),
                    "bit_depth": _int(stream.get("bits_per_raw_sample") or stream.get("bits_per_sample")),
                    "display_aspect_ratio": stream.get("display_aspect_ratio"),
                    "color_range": stream.get("color_range"),
                    "color_space": stream.get("color_space"),
                    "color_transfer": transfer,
                    "color_primaries": stream.get("color_primaries"),
                    "rotation": _rotation(stream),
                    "bit_rate": _int(stream.get("bit_rate")),
                    "duration": _float(stream.get("duration")),
                    "hdr": transfer in {"smpte2084", "arib-std-b67"},
                    "tags": _stream_tags(stream),
                }
            )
        elif codec_type == "audio":
            audios.append(
                {
                    "index": stream.get("index"),
                    "codec": stream.get("codec_name"),
                    "channels": stream.get("channels"),
                    "channel_layout": stream.get("channel_layout"),
                    "sample_rate": _int(stream.get("sample_rate")),
                    "bit_rate": _int(stream.get("bit_rate")),
                    "language": _stream_tags(stream).get("language"),
                    "title": _stream_tags(stream).get("title"),
                }
            )
        elif codec_type == "subtitle":
            subtitles.append(
                {
                    "index": stream.get("index"),
                    "codec": stream.get("codec_name"),
                    "language": _stream_tags(stream).get("language"),
                    "title": _stream_tags(stream).get("title"),
                }
            )

    chapters = [
        {
            "start": _float(chapter.get("start_time")),
            "end": _float(chapter.get("end_time")),
            "title": (chapter.get("tags") or {}).get("title"),
        }
        for chapter in data.get("chapters") or []
    ]
    result = _base(path, "video")
    result.update(
        {
            "container": fmt.get("format_name"),
            "container_long": fmt.get("format_long_name"),
            "duration": _float(fmt.get("duration")),
            "bit_rate": _int(fmt.get("bit_rate")),
            "format_size": _int(fmt.get("size")),
            "tags": _value(fmt.get("tags") or {}),
            "video_streams": videos,
            "audio_streams": audios,
            "subtitle_streams": subtitles,
            "chapters": chapters,
            "width": videos[0].get("width") if videos else None,
            "height": videos[0].get("height") if videos else None,
            "fps": videos[0].get("fps") if videos else None,
            "video_codec": videos[0].get("codec") if videos else None,
            "hdr": any(item.get("hdr") for item in videos),
        }
    )
    return result


def probe(
    path: str | Path,
    *,
    ffprobe: str = "ffprobe",
    include_hash: bool = False,
    include_gps: bool = False,
    strict: bool = False,
) -> dict[str, Any]:
    source = Path(path).expanduser()
    try:
        if source.suffix.lower() in IMAGE_EXTS:
            result = _image_metadata(source, include_gps)
        elif source.suffix.lower() in VIDEO_EXTS:
            result = _video_metadata(source, ffprobe)
        else:
            raise MetadataError(f"unsupported media extension: {source.suffix}")
        if include_hash:
            result["sha256"] = _hash(source)
        return result
    except Exception as exc:
        if strict:
            raise
        try:
            kind = "image" if source.suffix.lower() in IMAGE_EXTS else "video"
            result = _base(source, kind)
        except OSError:
            result = {
                "schema_version": SCHEMA_VERSION,
                "kind": "unknown",
                "path": str(source),
                "name": source.name,
                "extension": source.suffix.lower(),
            }
        result["metadata_available"] = False
        result["error"] = {"type": type(exc).__name__, "message": str(exc)}
        return result


def scan(
    paths: str | Path | list[str | Path],
    *,
    recursive: bool = False,
    workers: int = 4,
    ffprobe: str = "ffprobe",
    include_hash: bool = False,
    include_gps: bool = False,
) -> list[dict[str, Any]]:
    roots = [Path(item).expanduser() for item in (paths if isinstance(paths, list) else [paths])]
    files: list[Path] = []
    for root in roots:
        if root.is_file():
            files.append(root)
            continue
        if not root.is_dir():
            continue
        iterator = root.rglob("*") if recursive else root.iterdir()
        try:
            files.extend(
                path
                for path in iterator
                if path.is_file() and path.suffix.lower() in IMAGE_EXTS | VIDEO_EXTS
            )
        except OSError:
            continue
    files = sorted(set(files))
    if not files:
        return []
    with ThreadPoolExecutor(max_workers=max(1, min(32, workers))) as executor:
        return list(
            executor.map(
                lambda item: probe(
                    item,
                    ffprobe=ffprobe,
                    include_hash=include_hash,
                    include_gps=include_gps,
                ),
                files,
            )
        )
