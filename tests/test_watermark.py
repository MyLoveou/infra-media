from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from infra.watermark.backends import lama_onnx, opencv
from infra.watermark.backends.iopaint import IOPaintBackend
from infra.watermark.errors import WatermarkError
from infra.watermark.image import MaskOptions, ProcessOptions, build_mask, remove_watermark
from infra.watermark.masks import apply_mask, dilate_mask, load_mask
from infra.watermark.sidecar import sidecar_path


class FakeBackend:
    name = "fake"

    def inpaint(self, image: Image.Image, mask: Image.Image) -> Image.Image:
        return Image.new(image.mode, image.size, "blue")


def test_apply_mask_preserves_pixels_outside_mask() -> None:
    original = Image.new("RGB", (12, 12), "red")
    inpainted = Image.new("RGB", (12, 12), "blue")
    mask = Image.new("L", (12, 12), 0)
    mask.putpixel((5, 5), 255)

    result = apply_mask(original, inpainted, mask)

    assert result.getpixel((0, 0)) == (255, 0, 0)
    assert result.getpixel((5, 5)) == (0, 0, 255)


def test_load_mask_uses_alpha_only_when_it_contains_transparency(tmp_path: Path) -> None:
    path = tmp_path / "mask.png"
    mask = Image.new("RGBA", (4, 4), (255, 255, 255, 255))
    mask.putpixel((0, 0), (0, 0, 0, 255))
    mask.save(path)

    loaded = load_mask(path, (4, 4))

    assert loaded.getpixel((0, 0)) == 0
    assert loaded.getpixel((1, 1)) == 255


def test_build_mask_combines_rect_and_explicit_mask(tmp_path: Path) -> None:
    mask_path = tmp_path / "mask.png"
    explicit = Image.new("L", (10, 10), 0)
    explicit.putpixel((0, 0), 255)
    explicit.save(mask_path)

    mask = build_mask(
        (10, 10),
        MaskOptions(mask=mask_path, rects=((5, 5, 8, 8),), dilate=0),
    )

    assert mask.getpixel((0, 0)) == 255
    assert mask.getpixel((6, 6)) == 255
    assert mask.getpixel((2, 2)) == 0


def test_dilate_mask_expands_region() -> None:
    mask = Image.new("L", (10, 10), 0)
    mask.putpixel((5, 5), 255)

    expanded = dilate_mask(mask, 1)

    assert expanded.getpixel((4, 5)) == 255
    assert expanded.getpixel((5, 4)) == 255


def test_remove_watermark_writes_output_and_sidecar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("infra.watermark.image.get_backend", lambda *args, **kwargs: FakeBackend())
    source = tmp_path / "source.png"
    output = tmp_path / "out.png"
    Image.new("RGB", (20, 20), "red").save(source)

    result = remove_watermark(
        source,
        output,
        MaskOptions(rects=((5, 5, 10, 10),), dilate=0),
        ProcessOptions(backend="fake"),
    )

    assert result.backend == "fake"
    assert output.is_file()
    assert result.sidecar == sidecar_path(output)
    payload = json.loads(result.sidecar.read_text(encoding="utf-8"))
    assert payload["source"] == str(source)
    assert payload["rects"] == [[5, 5, 10, 10]]

    with Image.open(output) as rendered:
        assert rendered.getpixel((0, 0)) == (255, 0, 0)
        assert rendered.getpixel((6, 6)) == (0, 0, 255)


def test_remove_watermark_refuses_overwrite_without_force(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("infra.watermark.image.get_backend", lambda *args, **kwargs: FakeBackend())
    source = tmp_path / "source.png"
    output = tmp_path / "out.png"
    source.write_bytes(b"source")
    output.write_bytes(b"existing")

    with pytest.raises(WatermarkError, match="output exists"):
        remove_watermark(
            source,
            output,
            MaskOptions(rects=((0, 0, 1, 1),)),
            ProcessOptions(),
        )


def test_iopaint_backend_invokes_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("infra.watermark.backends.iopaint.shutil.which", lambda name: "iopaint")
    captured: list[list[str]] = []

    def fake_run(command, **kwargs):
        output = next(arg for arg in command if arg.startswith("--output=")).split("=", 1)[1]
        Image.new("RGB", (4, 4), "green").save(Path(output) / "input.png")
        captured.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("infra.watermark.backends.iopaint.subprocess.run", fake_run)
    backend = IOPaintBackend(model="lama", device="cpu")

    result = backend.inpaint(Image.new("RGB", (4, 4), "red"), Image.new("L", (4, 4), 255))

    assert result.getpixel((0, 0)) == (0, 128, 0)
    assert "--model=lama" in captured[0]
    assert "--device=cpu" in captured[0]


@pytest.mark.skipif(not opencv.available(), reason="OpenCV is not installed")
def test_opencv_backend_processes_image() -> None:
    backend = opencv.OpenCVBackend()
    image = Image.new("RGB", (20, 20), "red")
    mask = Image.new("L", (20, 20), 0)
    mask.putpixel((10, 10), 255)

    result = backend.inpaint(image, mask)

    assert result.size == image.size
    assert result.mode == "RGB"


def test_resolve_lama_model_path(tmp_path: Path) -> None:
    model = tmp_path / "lama_fp32.onnx"
    model.write_bytes(b"model")

    assert lama_onnx.resolve_model_path(model, None) == model
    assert lama_onnx.resolve_model_path(None, tmp_path) == model


def test_lama_crop_box_stays_inside_image() -> None:
    left, top, side = lama_onnx._crop_box((1212, 2096), (790, 1900, 1212, 2070))

    assert side >= 170
    assert 0 <= left <= 1212 - side
    assert 0 <= top <= 2096 - side
