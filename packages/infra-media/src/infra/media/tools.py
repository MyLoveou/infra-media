"""媒体工具定位、命令构造与进程执行。"""

from __future__ import annotations

import shlex
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path


def resolve_tool(value: str, tool_dir: str | Path) -> str:
    """优先使用 tool_dir 下的文件，其次交给 PATH 查找。"""
    raw = Path(value).expanduser()
    if raw.is_absolute():
        return str(raw)
    candidate = Path(tool_dir).expanduser() / raw
    if candidate.exists():
        return str(candidate)
    if raw.exists():
        return str(raw)
    return value


def find_tool(value: str, tool_dir: str | Path) -> str | None:
    resolved = resolve_tool(value, tool_dir)
    if Path(resolved).exists():
        return resolved
    return shutil.which(resolved)


def run_command(command: Sequence[str], *, dry_run: bool = False) -> None:
    printable = " ".join(str(part) for part in command)
    print(f"$ {printable}")
    if dry_run:
        return
    result = subprocess.run([str(part) for part in command], check=False)
    if result.returncode != 0:
        raise RuntimeError(f"命令失败（exit={result.returncode}）：{printable}")


def ensure_tool(value: str, tool_dir: str | Path, label: str) -> str:
    resolved = find_tool(value, tool_dir)
    if not resolved:
        raise RuntimeError(
            f"找不到 {label}: {value}。请安装并配置 [media].{label} 或放入 {tool_dir}/"
        )
    return resolved


def parse_frame_rate(value: str) -> float:
    """解析 ffprobe 的 30000/1001 形式帧率。"""
    text = value.strip()
    if not text:
        raise ValueError("empty frame rate")
    if "/" in text:
        numerator, denominator = text.split("/", 1)
        denominator_value = float(denominator)
        if denominator_value == 0:
            raise ValueError(f"invalid frame rate: {value}")
        return float(numerator) / denominator_value
    return float(text)


def python_command(command: Sequence[str] | str) -> list[str]:
    """把配置里的 GFPGAN 命令中的 python 解析为当前解释器。"""
    parts = shlex.split(command) if isinstance(command, str) else list(command)
    if not parts:
        return []
    if parts[0] in {"python", "python3"}:
        return [sys.executable, *parts[1:]]
    return parts
