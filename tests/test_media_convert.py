from pathlib import Path

import pytest

from infra.core.config import MediaConfig
from infra.media.convert import (
    ConvertOptions,
    build_ffmpeg_command,
    build_magick_command,
    normalize_format,
    resolve_backend,
    run_convert,
)


def _config(tmp_path: Path, **overrides) -> MediaConfig:
    for name in ("ffmpeg.exe", "magick.exe"):
        (tmp_path / name).write_text("", encoding="utf-8")
    values = {
        "tool_dir": str(tmp_path),
        "ffmpeg": "ffmpeg.exe",
        "imagemagick": "magick.exe",
    }
    values.update(overrides)
    return MediaConfig(**values)


def _options(**overrides) -> ConvertOptions:
    values = {"input": Path("in.png"), "output": Path("out.webp")}
    values.update(overrides)
    return ConvertOptions(**values)


def _silent_run(command, *, dry_run=False) -> None:
    if not dry_run:
        Path(command[-1]).write_bytes(b"converted")


def test_normalize_format_aliases():
    assert normalize_format("JPEG") == "jpg"
    assert normalize_format(".tif") == "tiff"
    assert normalize_format("webp") == "webp"


def test_resolve_backend_prefers_ffmpeg_for_common_formats(tmp_path):
    assert resolve_backend("auto", "webp", _config(tmp_path)) == "ffmpeg"


def test_resolve_backend_falls_back_to_magick_when_ffmpeg_missing(tmp_path):
    config = _config(tmp_path, ffmpeg="missing-ffmpeg")
    assert resolve_backend("auto", "png", config) == "magick"


def test_resolve_backend_requires_magick_for_heic(tmp_path):
    config = _config(tmp_path, imagemagick="missing-magick")
    with pytest.raises(ValueError, match="ImageMagick"):
        resolve_backend("auto", "heic", config)


def test_explicit_ffmpeg_rejects_extended_format(tmp_path):
    with pytest.raises(ValueError, match="magick"):
        resolve_backend("ffmpeg", "heic", _config(tmp_path))


def test_explicit_magick_requires_binary(tmp_path):
    config = _config(tmp_path, imagemagick="missing-magick")
    with pytest.raises(RuntimeError, match="ImageMagick"):
        resolve_backend("magick", "png", config)


def test_build_ffmpeg_command_webp_quality():
    command = build_ffmpeg_command("ffmpeg", Path("in.png"), Path("out.webp"), "webp", _options(quality=72))

    assert command[0] == "ffmpeg"
    assert command[command.index("-quality") + 1] == "72"
    assert command[-1] == "out.webp"


def test_build_ffmpeg_command_jpg_maps_quality_to_qscale():
    high = build_ffmpeg_command("ffmpeg", Path("in.png"), Path("out.jpg"), "jpg", _options(quality=100))
    low = build_ffmpeg_command("ffmpeg", Path("in.png"), Path("out.jpg"), "jpg", _options(quality=1))

    assert high[high.index("-q:v") + 1] == "2"
    assert low[low.index("-q:v") + 1] == "31"


def test_build_ffmpeg_command_avif_uses_crf():
    command = build_ffmpeg_command("ffmpeg", Path("in.png"), Path("out.avif"), "avif", _options(quality=80))

    assert command[command.index("-crf") + 1] == "13"
    assert command[command.index("-b:v") + 1] == "0"


def test_build_ffmpeg_command_gif_uses_palette():
    command = build_ffmpeg_command("ffmpeg", Path("in.png"), Path("out.gif"), "gif", _options(quality=100))
    filter_graph = command[command.index("-vf") + 1]

    assert "palettegen" in filter_graph
    assert "paletteuse" in filter_graph


def test_build_ffmpeg_command_ignores_quality_for_lossless_formats():
    command = build_ffmpeg_command("ffmpeg", Path("in.png"), Path("out.png"), "png", _options())

    assert "-quality" not in command
    assert "-q:v" not in command


def test_build_ffmpeg_command_animated_source_takes_first_frame():
    command = build_ffmpeg_command("ffmpeg", Path("in.gif"), Path("out.jpg"), "jpg", _options(input=Path("in.gif")))

    assert command[command.index("-frames:v") + 1] == "1"


def test_build_ffmpeg_command_strip_metadata():
    command = build_ffmpeg_command("ffmpeg", Path("in.png"), Path("out.webp"), "webp", _options(strip=True))

    assert command[command.index("-map_metadata") + 1] == "-1"


def test_build_magick_command():
    command = build_magick_command("magick", Path("in.heic"), Path("out.jpg"), _options(strip=True))

    assert command == ["magick", "in.heic", "-auto-orient", "-strip", "-quality", "85", "out.jpg"]


def test_run_convert_requires_target_format(tmp_path):
    source = tmp_path / "src"
    source.mkdir()
    (source / "a.png").write_bytes(b"x")

    with pytest.raises(ValueError, match="--to"):
        run_convert(ConvertOptions(input=source, output=tmp_path / "out"), _config(tmp_path))


def test_run_convert_rejects_quality_out_of_range(tmp_path):
    with pytest.raises(ValueError, match="quality"):
        run_convert(ConvertOptions(input=tmp_path / "a.png", output=tmp_path / "a.webp", quality=0), _config(tmp_path))


def test_run_convert_rejects_format_suffix_mismatch(tmp_path):
    source = tmp_path / "a.png"
    source.write_bytes(b"x")

    with pytest.raises(ValueError, match="不一致"):
        run_convert(ConvertOptions(input=source, output=tmp_path / "a.jpg", format="webp"), _config(tmp_path))


def test_run_convert_rejects_output_matching_input(tmp_path):
    source = tmp_path / "a.png"
    source.write_bytes(b"x")

    with pytest.raises(ValueError, match="differ"):
        run_convert(ConvertOptions(input=source, output=source, format="png"), _config(tmp_path))


def test_run_convert_dry_run_does_not_write(tmp_path, monkeypatch):
    source = tmp_path / "src"
    source.mkdir()
    (source / "a.png").write_bytes(b"x")
    monkeypatch.setattr("infra.media.convert.run_command", _silent_run)

    outputs = run_convert(
        ConvertOptions(input=source, output=tmp_path / "out", format="webp", dry_run=True),
        _config(tmp_path),
    )

    assert outputs == [tmp_path / "out" / "a.webp"]
    assert not (tmp_path / "out").exists()


def test_run_convert_skips_existing_without_force(tmp_path, monkeypatch):
    source = tmp_path / "src"
    source.mkdir()
    (source / "a.png").write_bytes(b"x")
    output = tmp_path / "out"
    output.mkdir()
    (output / "a.webp").write_bytes(b"old")
    monkeypatch.setattr("infra.media.convert.run_command", _silent_run)

    outputs = run_convert(ConvertOptions(input=source, output=output, format="webp", dry_run=True), _config(tmp_path))

    assert outputs == []
    assert (output / "a.webp").read_bytes() == b"old"


def test_run_convert_force_overwrites(tmp_path, monkeypatch):
    source = tmp_path / "a.png"
    source.write_bytes(b"x")
    output = tmp_path / "a.webp"
    output.write_bytes(b"old")
    monkeypatch.setattr("infra.media.convert.run_command", _silent_run)

    outputs = run_convert(
        ConvertOptions(input=source, output=output, force=True),
        _config(tmp_path),
    )

    assert outputs == [output]
    assert output.read_bytes() == b"converted"


def test_run_convert_writes_sidecar(tmp_path, monkeypatch):
    source = tmp_path / "src"
    source.mkdir()
    (source / "a.png").write_bytes(b"source")
    monkeypatch.setattr("infra.media.convert.run_command", _silent_run)

    outputs = run_convert(
        ConvertOptions(input=source, output=tmp_path / "out", format="webp", quality=80),
        _config(tmp_path),
    )

    target = outputs[0]
    sidecar = target.with_name(target.name + ".infra.json")
    assert target.read_bytes() == b"converted"
    assert '"kind": "image-convert"' in sidecar.read_text(encoding="utf-8")


def test_run_convert_file_to_directory(tmp_path, monkeypatch):
    source = tmp_path / "a.png"
    source.write_bytes(b"x")
    monkeypatch.setattr("infra.media.convert.run_command", _silent_run)

    outputs = run_convert(
        ConvertOptions(input=source, output=tmp_path / "out", format="avif"),
        _config(tmp_path),
    )

    assert outputs == [tmp_path / "out" / "a.avif"]
