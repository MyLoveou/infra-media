from __future__ import annotations

import importlib.util

from PIL import Image


def available() -> bool:
    return bool(importlib.util.find_spec("cv2")) and bool(importlib.util.find_spec("numpy"))


class OpenCVBackend:
    name = "opencv"

    def inpaint(self, image: Image.Image, mask: Image.Image) -> Image.Image:
        try:
            import cv2
            import numpy as np
        except ImportError as exc:
            raise RuntimeError("OpenCV backend requires numpy and opencv-python-headless") from exc

        rgb = np.ascontiguousarray(np.asarray(image.convert("RGB")))
        mask_array = np.ascontiguousarray(np.asarray(mask.convert("L")))
        bgr = rgb[:, :, ::-1].copy()
        result = cv2.inpaint(bgr, mask_array, 3, cv2.INPAINT_TELEA)
        return Image.fromarray(result[:, :, ::-1])
