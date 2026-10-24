from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image


def available() -> bool:
    return shutil.which("iopaint") is not None


def resolve_device(device: str) -> str:
    if device != "auto":
        return device
    try:
        import torch
    except ImportError:
        return "cpu"
    if torch.cuda.is_available():
        return "cuda"
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


class IOPaintBackend:
    def __init__(
        self,
        model: str = "lama",
        device: str = "auto",
        model_dir: Path | None = None,
    ) -> None:
        self.model = model
        self.device = resolve_device(device)
        self.model_dir = model_dir
        self.name = f"iopaint:{model}"

    def inpaint(self, image: Image.Image, mask: Image.Image) -> Image.Image:
        executable = shutil.which("iopaint")
        if not executable:
            raise RuntimeError("IOPaint is not installed; run: pip install iopaint")

        with tempfile.TemporaryDirectory(prefix="infra-watermark-") as temporary:
            root = Path(temporary)
            source = root / "input.png"
            mask_path = root / "mask.png"
            output_dir = root / "output"
            output_dir.mkdir()
            image.save(source)
            mask.save(mask_path)

            command = [
                executable,
                "run",
                f"--model={self.model}",
                f"--device={self.device}",
                f"--image={source}",
                f"--mask={mask_path}",
                f"--output={output_dir}",
            ]
            if self.model_dir:
                command.append(f"--model-dir={self.model_dir}")

            result = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                timeout=1800,
            )
            if result.returncode != 0:
                detail = (result.stderr or result.stdout).strip()
                raise RuntimeError(f"IOPaint failed with exit code {result.returncode}: {detail}")

            candidates = sorted(path for path in output_dir.iterdir() if path.is_file())
            if not candidates:
                raise RuntimeError("IOPaint completed without producing an output image")
            preferred = output_dir / "input.png"
            output = preferred if preferred.is_file() else candidates[0]
            with Image.open(output) as generated:
                return generated.copy()
