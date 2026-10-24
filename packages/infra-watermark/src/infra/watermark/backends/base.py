from __future__ import annotations

from typing import Protocol

from PIL import Image


class InpaintBackend(Protocol):
    name: str

    def inpaint(self, image: Image.Image, mask: Image.Image) -> Image.Image: ...
