"""本地媒体超分工具。

封装成熟的命令行工具：
- Real-ESRGAN / Real-CUGAN / waifu2x ncnn Vulkan：图片
- GFPGAN：人脸
- Video2X：视频

不重新实现模型，也不把重任务放进 FastAPI 请求链路。
"""

from infra.media.doctor import run_doctor
from infra.media.frames import FramesOptions, run_frames
from infra.media.images import ImageOptions, build_image_command, resolve_engine, run_images
from infra.media.video import VideoOptions, build_video2x_command, run_video

__all__ = [
    "FramesOptions",
    "ImageOptions",
    "VideoOptions",
    "build_image_command",
    "build_video2x_command",
    "resolve_engine",
    "run_doctor",
    "run_frames",
    "run_images",
    "run_video",
]
