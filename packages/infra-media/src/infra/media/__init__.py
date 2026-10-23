"""Image processing utilities for infra.

- Real-ESRGAN / Real-CUGAN / waifu2x image upscaling
- GFPGAN face restoration
- ffmpeg sharpening
- tool bootstrap and sidecar metadata

Video processing is intentionally outside this package.
"""

from infra.media.bootstrap import run_bootstrap
from infra.media.doctor import run_doctor
from infra.media.images import ImageOptions, build_image_command, resolve_engine, run_images
from infra.media.sidecar import sidecar_path, write_sidecar

__all__ = [
    "ImageOptions",
    "build_image_command",
    "resolve_engine",
    "run_bootstrap",
    "run_doctor",
    "run_images",
    "sidecar_path",
    "write_sidecar",
]
