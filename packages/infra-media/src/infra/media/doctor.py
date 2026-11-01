"""媒体工具环境检查。"""

from __future__ import annotations

import shutil
import subprocess

from infra.core.config import MediaConfig
from infra.media.tools import find_tool, python_command


def _check(label: str, value: str, tool_dir: str, *, required: bool = True) -> tuple[bool, str]:
    path = find_tool(value, tool_dir)
    if path:
        return True, f"{label:<12} OK   {path}"
    marker = "MISS" if required else "WARN"
    return not required, f"{label:<12} {marker} {value}"


def _nvidia() -> list[str]:
    if not shutil.which("nvidia-smi"):
        return []
    result = subprocess.run(
        ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def run_doctor(config: MediaConfig, *, strict: bool = False) -> int:
    checks: list[tuple[bool, str]] = [
        _check("ffmpeg", config.ffmpeg, config.tool_dir),
        _check("ffprobe", config.ffprobe, config.tool_dir),
        _check("realesrgan", config.realesrgan, config.tool_dir, required=False),
        _check("realcugan", config.realcugan, config.tool_dir, required=False),
        _check("waifu2x", config.waifu2x, config.tool_dir, required=False),
        _check("imagemagick", config.imagemagick, config.tool_dir, required=False),
    ]

    if config.gfpgan_command:
        command = python_command(config.gfpgan_command)
        first = command[0]
        path = find_tool(first, config.tool_dir)
        checks.append(
            (
                bool(path),
                f"{'gfpgan':<12} {'OK' if path else 'MISS'} {first} {' '.join(command[1:])}".rstrip(),
            )
        )
    else:
        checks.append((True, f"{'gfpgan':<12} WARN 未配置 [media].gfpgan_command"))

    for ok, line in checks:
        print(line)

    gpus = _nvidia()
    if gpus:
        print("\nNVIDIA GPU:")
        for gpu in gpus:
            print(f"  - {gpu}")
    else:
        print("\nNVIDIA GPU: 未检测到 nvidia-smi（ncnn Vulkan 仍可能可用）")

    if shutil.which("vulkaninfo"):
        print("vulkaninfo: OK")
    else:
        print("vulkaninfo: 未安装（可选）")

    failed = [line for ok, line in checks if not ok]
    return 1 if strict and failed else 0
