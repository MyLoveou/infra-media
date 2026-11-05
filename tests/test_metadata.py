import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from infra.metadata import probe, scan


def _image(path: Path) -> None:
    image = Image.new("RGBA", (32, 18), (12, 34, 56, 128))
    exif = Image.Exif()
    exif[274] = 6
    exif[36867] = "2026:10:23 12:00:00"
    image.save(path, format="PNG", exif=exif, dpi=(144, 144))


def test_probe_image_metadata(tmp_path):
    path = tmp_path / "cover.png"
    _image(path)

    result = probe(path, include_hash=True)

    assert result["schema_version"] == "1.0"
    assert result["kind"] == "image"
    assert result["width"] == 32
    assert result["height"] == 18
    assert result["mode"] == "RGBA"
    assert result["has_alpha"] is True
    assert result["format"] == "PNG"
    assert result["dpi"][0] == pytest.approx(144, abs=0.1)
    assert result["captured_at"] == "2026:10:23 12:00:00"
    assert len(result["sha256"]) == 64


def test_scan_recursive(tmp_path):
    nested = tmp_path / "nested"
    nested.mkdir()
    _image(tmp_path / "one.png")
    _image(nested / "two.png")
    (tmp_path / "ignore.txt").write_text("not media", encoding="utf-8")

    items = scan(tmp_path, recursive=True, workers=2)

    assert {item["name"] for item in items} == {"one.png", "two.png"}


def test_probe_video_metadata(tmp_path, monkeypatch):
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"fake")
    payload = {
        "format": {
            "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
            "format_long_name": "QuickTime / MOV",
            "duration": "7.5",
            "bit_rate": "1000000",
            "size": "4",
            "tags": {"creation_time": "2026-10-23T12:00:00Z"},
        },
        "streams": [
            {
                "index": 0,
                "codec_type": "video",
                "codec_name": "h264",
                "width": 1920,
                "height": 1080,
                "avg_frame_rate": "30000/1001",
                "pix_fmt": "yuv420p",
                "color_transfer": "bt709",
                "tags": {"rotate": "90"},
            },
            {
                "index": 1,
                "codec_type": "audio",
                "codec_name": "aac",
                "channels": 2,
                "sample_rate": "48000",
                "tags": {"language": "zh"},
            },
        ],
        "chapters": [{"start_time": "0", "end_time": "7.5", "tags": {"title": "intro"}}],
    }
    monkeypatch.setattr(
        "infra.metadata.metadata.subprocess.run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0,
            stdout=json.dumps(payload),
            stderr="",
        ),
    )

    result = probe(path)

    assert result["kind"] == "video"
    assert result["width"] == 1920
    assert result["fps"] == 29.97002997002997
    assert result["video_codec"] == "h264"
    assert result["video_streams"][0]["rotation"] == 90
    assert result["audio_streams"][0]["language"] == "zh"
    assert result["chapters"][0]["title"] == "intro"


def test_probe_returns_error_when_ffprobe_missing(tmp_path, monkeypatch):
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"fake")

    def missing(*args, **kwargs):
        raise FileNotFoundError()

    monkeypatch.setattr("infra.metadata.metadata.subprocess.run", missing)
    result = probe(path)

    assert result["metadata_available"] is False
    assert "ffprobe" in result["error"]["message"]
