import sys
from pathlib import Path

import pytest

from infra.core.config import MediaConfig
from infra.media.images import ImageOptions, build_image_command, resolve_engine, sharpen_image
from infra.media.sidecar import sidecar_path, write_sidecar
from infra.media.tools import parse_frame_rate, resolve_tool


def _config(tmp_path: Path, **overrides) -> MediaConfig:
    for name in ("realesrgan.exe", "realcugan.exe", "waifu2x.exe", "script.py"):
        (tmp_path / name).write_text("", encoding="utf-8")
    values = {
        "tool_dir": str(tmp_path),
        "realesrgan": "realesrgan.exe",
        "realcugan": "realcugan.exe",
        "waifu2x": "waifu2x.exe",
        "gfpgan_command": ["python", str(tmp_path / "script.py")],
    }
    values.update(overrides)
    return MediaConfig(**values)


def test_resolve_engine_by_profile(tmp_path):
    config = _config(tmp_path)
    assert resolve_engine("anime", "auto", config) == "realcugan"
    assert resolve_engine("general", "auto", config) == "realesrgan"
    assert resolve_engine("face", "auto", config) == "gfpgan"


def test_face_requires_gfpgan_command(tmp_path):
    config = _config(tmp_path, gfpgan_command=[])
    with pytest.raises(ValueError, match="gfpgan"):
        resolve_engine("face", "auto", config)


def test_build_realesrgan_command(tmp_path):
    config = _config(tmp_path)
    command = build_image_command(
        "realesrgan",
        Path("in.jpg"),
        Path("out.png"),
        ImageOptions(input=Path("in.jpg"), output=Path("out.png"), profile="anime"),
        config,
    )

    assert command[:2] == [str(tmp_path / "realesrgan.exe"), "-i"]
    assert "-n" in command
    assert command[command.index("-n") + 1] == "realesrgan-x4plus-anime"
    assert command[command.index("-s") + 1] == "2"
    assert command[command.index("-f") + 1] == "png"


def test_build_realcugan_command_denoise_default(tmp_path):
    config = _config(tmp_path)
    command = build_image_command(
        "realcugan",
        Path("in.jpg"),
        Path("out.png"),
        ImageOptions(input=Path("in.jpg"), output=Path("out.png"), profile="general"),
        config,
    )

    assert command[command.index("-n") + 1] == "0"
    assert command[command.index("-c") + 1] == "3"


def test_build_waifu2x_command(tmp_path):
    config = _config(tmp_path)
    command = build_image_command(
        "waifu2x",
        Path("in.jpg"),
        Path("out.png"),
        ImageOptions(input=Path("in.jpg"), output=Path("out.png"), profile="anime", denoise=2),
        config,
    )

    assert command[command.index("-n") + 1] == "2"
    assert command[0].endswith("waifu2x.exe")


def test_build_gfpgan_command(tmp_path):
    config = _config(tmp_path)
    command = build_image_command(
        "gfpgan",
        Path("faces"),
        Path("out"),
        ImageOptions(input=Path("faces"), output=Path("out"), profile="face", scale=2),
        config,
    )

    assert command[0] == sys.executable
    assert command[1] == str(tmp_path / "script.py")
    assert "-i" in command and "faces" in command
    assert "--bg_upsampler" in command


def test_sidecar_contains_metadata(tmp_path):
    output = tmp_path / "result.png"
    output.write_bytes(b"image")

    target = write_sidecar(output, {"kind": "image-repair", "profile": "face"})

    assert target == sidecar_path(output)
    payload = target.read_text(encoding="utf-8")
    assert '"kind": "image-repair"' in payload
    assert '"output": "' in payload


def test_resolve_tool_finds_binary_inside_tool_directory(tmp_path):
    tool_dir = tmp_path / "ffmpeg"
    tool_dir.mkdir()
    executable = tool_dir / "ffmpeg.exe"
    executable.write_bytes(b"binary")

    assert resolve_tool("ffmpeg", tmp_path) == str(executable)


def test_parse_frame_rate():
    assert parse_frame_rate("30000/1001") == pytest.approx(29.97002997)
    assert parse_frame_rate("30") == 30
    with pytest.raises(ValueError):
        parse_frame_rate("0/0")


def test_sharpen_image_uses_ffmpeg_unsharp(tmp_path, monkeypatch):
    target = tmp_path / "image.png"
    target.write_bytes(b"old")
    commands: list[list[str]] = []

    def fake_run(command, *, dry_run=False):
        commands.append([str(part) for part in command])
        Path(command[-1]).write_bytes(b"sharpened")

    monkeypatch.setattr("infra.media.images.ensure_tool", lambda *args: "ffmpeg")
    monkeypatch.setattr("infra.media.images.run_command", fake_run)
    options = ImageOptions(input=target, output=target, sharpen=0.5)

    sharpen_image(target, options, _config(tmp_path))

    assert target.read_bytes() == b"sharpened"
    assert "unsharp=5:5:0.5:5:5:0" in commands[0]
