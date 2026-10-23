from __future__ import annotations

import json
import os
import platform
import shutil
import tarfile
import tempfile
import time
import zipfile
from dataclasses import dataclass, replace
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from infra.core.config import MediaConfig
from infra.media.doctor import run_doctor

MANIFEST_NAME = "tools.json"
LOCK_NAME = "tools.lock.json"
USER_AGENT = "infra-media-bootstrap/0.1"


class BootstrapError(RuntimeError):
    """Raised when a media tool cannot be prepared."""


@dataclass
class InstallResult:
    name: str
    status: str
    version: str
    destination: str
    verified: bool
    sha256: str = ""


def platform_key(system: str | None = None, machine: str | None = None) -> str:
    current_system = (system or platform.system()).lower()
    current_machine = (machine or platform.machine()).lower()
    if current_system.startswith("win"):
        os_name = "windows"
    elif current_system == "darwin":
        os_name = "macos"
    elif current_system == "linux":
        os_name = "linux"
    else:
        raise BootstrapError(f"unsupported operating system: {current_system}")
    if current_machine in {"x86_64", "amd64", "x64"}:
        arch = "x64"
    elif current_machine in {"aarch64", "arm64"}:
        arch = "arm64"
    else:
        arch = current_machine
    return f"{os_name}-{arch}"


def load_manifest(path: str | Path | None = None) -> dict[str, Any]:
    if path is not None:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    text = resources.files(__package__).joinpath(MANIFEST_NAME).read_text(encoding="utf-8")
    return json.loads(text)


def _sha256(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_target(root: Path, name: str) -> Path:
    normalized = name.replace("\\", "/").lstrip("/")
    if not normalized or normalized.endswith("/"):
        raise BootstrapError(f"invalid archive entry: {name}")
    if any(part in {"", ".", ".."} for part in normalized.split("/")):
        raise BootstrapError(f"unsafe archive entry: {name}")
    target = (root / normalized).resolve()
    if root.resolve() not in target.parents:
        raise BootstrapError(f"archive entry escapes destination: {name}")
    return target


def _relative_name(
    name: str,
    strip_prefix: str = "",
    strip_components: int = 0,
) -> str | None:
    relative = name.replace("\\", "/").lstrip("/")
    prefix = strip_prefix.replace("\\", "/").strip("/")
    if prefix:
        if not relative.startswith(prefix + "/"):
            return None
        relative = relative[len(prefix) + 1 :]
    parts = [part for part in relative.split("/") if part]
    if strip_components:
        if len(parts) <= strip_components:
            return None
        parts = parts[strip_components:]
    return "/".join(parts)


def extract_zip(
    archive: Path,
    target: Path,
    strip_prefix: str = "",
    strip_components: int = 0,
) -> None:
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as handle:
        for info in handle.infolist():
            if info.is_dir():
                continue
            relative = _relative_name(info.filename, strip_prefix, strip_components)
            if relative is None:
                continue
            destination = _safe_target(target, relative)
            destination.parent.mkdir(parents=True, exist_ok=True)
            with handle.open(info) as source, destination.open("wb") as sink:
                shutil.copyfileobj(source, sink)


def extract_tar(
    archive: Path,
    target: Path,
    strip_prefix: str = "",
    strip_components: int = 0,
) -> None:
    target.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:*") as handle:
        for member in handle.getmembers():
            if not member.isfile():
                continue
            relative = _relative_name(member.name, strip_prefix, strip_components)
            if relative is None:
                continue
            destination = _safe_target(target, relative)
            destination.parent.mkdir(parents=True, exist_ok=True)
            source = handle.extractfile(member)
            if source is None:
                continue
            with source, destination.open("wb") as sink:
                shutil.copyfileobj(source, sink)


def extract_archive(
    archive: Path,
    target: Path,
    archive_type: str,
    strip_prefix: str = "",
    strip_components: int = 0,
) -> None:
    if archive_type == "zip":
        extract_zip(archive, target, strip_prefix, strip_components)
        return
    if archive_type in {"tar", "tar.gz", "tar.xz"}:
        extract_tar(archive, target, strip_prefix, strip_components)
        return
    raise BootstrapError(f"unsupported archive type: {archive_type}")


def _download(
    client: httpx.Client,
    url: str,
    destination: Path,
    expected_sha256: str,
    require_verified: bool,
) -> str:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        actual = _sha256(destination)
        if expected_sha256 and actual != expected_sha256:
            print(f"[media] cache hash mismatch, downloading again: {destination.name}")
            destination.unlink()
        elif expected_sha256:
            print(f"[media] using cached {destination.name}")
            return actual
        elif require_verified:
            raise BootstrapError(f"no trusted sha256 for {destination.name}")
        else:
            print(f"[media] WARNING: using unverified cached {destination.name}")
            return actual

    if require_verified and not expected_sha256:
        raise BootstrapError(f"no trusted sha256 for {destination.name}")

    partial = destination.with_name(destination.name + ".part")
    partial.unlink(missing_ok=True)
    print(f"[media] downloading {url}")
    with client.stream("GET", url) as response:
        response.raise_for_status()
        total = int(response.headers.get("content-length") or 0)
        written = 0
        next_report = 0
        with partial.open("wb") as sink:
            for chunk in response.iter_bytes(chunk_size=1024 * 1024):
                sink.write(chunk)
                written += len(chunk)
                if total and (written >= next_report or written == total):
                    print(f"  {written / 1024 / 1024:.1f}/{total / 1024 / 1024:.1f} MiB")
                    next_report = written + max(total // 10, 5 * 1024 * 1024)
    actual = _sha256(partial)
    if expected_sha256 and actual != expected_sha256:
        partial.unlink(missing_ok=True)
        raise BootstrapError(
            f"sha256 mismatch for {destination.name}: expected {expected_sha256}, got {actual}"
        )
    if not expected_sha256:
        print(f"[media] WARNING: sha256 not pinned for {destination.name}; recorded {actual}")
    os.replace(partial, destination)
    return actual


def _install(
    name: str,
    spec: dict[str, Any],
    asset: dict[str, Any],
    tool_dir: Path,
    cache_dir: Path,
    platform_name: str,
    force: bool,
    dry_run: bool,
    require_verified: bool,
    client: httpx.Client | None,
) -> InstallResult:
    destination = tool_dir / spec.get("destination", name)
    executable = destination / asset["executable"]
    version = str(spec.get("version", ""))
    url = str(asset["url"])
    expected = str(asset.get("sha256", "") or "")
    if executable.exists() and not force:
        print(f"[media] {name} already installed: {executable}")
        return InstallResult(name, "skipped", version, str(destination), bool(expected))

    if dry_run:
        trust = "verified" if expected else "UNVERIFIED"
        print(f"[media] plan {name} {version} {platform_name} ({trust}) -> {destination}")
        return InstallResult(name, "planned", version, str(destination), bool(expected))

    if client is None:
        raise BootstrapError("download client is not configured")
    filename = Path(urlparse(url).path).name
    archive = cache_dir / filename
    actual = _download(client, url, archive, expected, require_verified)

    with tempfile.TemporaryDirectory(prefix=f".{name}-", dir=tool_dir) as temp:
        extracted = Path(temp)
        extract_archive(
            archive,
            extracted,
            str(asset.get("archive", "zip")),
            str(asset.get("strip_prefix", "") or ""),
            int(asset.get("strip_components", 0) or 0),
        )
        if destination.exists():
            shutil.rmtree(destination)
        shutil.copytree(extracted, destination)
    if not executable.exists():
        raise BootstrapError(f"{name} archive did not contain {asset['executable']}")
    if os.name != "nt":
        executable.chmod(executable.stat().st_mode | 0o111)
    print(f"[media] installed {name} {version} -> {destination}")
    return InstallResult(name, "installed", version, str(destination), bool(expected), actual)


def _write_lock(path: Path, platform_name: str, results: list[InstallResult]) -> None:
    existing: dict[str, Any] = {}
    if path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            existing = {}
    tools = dict(existing.get("tools", {}))
    for result in results:
        if result.status in {"installed", "skipped"}:
            entry = {
                "version": result.version,
                "platform": platform_name,
                "destination": result.destination,
                "verified": result.verified,
                "updated_at": int(time.time()),
            }
            if result.sha256:
                entry["sha256"] = result.sha256
            tools[result.name] = entry
    path.write_text(
        json.dumps(
            {"schema_version": 1, "platform": platform_name, "tools": tools},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def run_bootstrap(
    config: MediaConfig,
    *,
    manifest_path: str | Path | None = None,
    only: list[str] | None = None,
    force: bool = False,
    dry_run: bool = False,
    require_verified: bool = False,
    cache_dir: str | Path | None = None,
    run_checks: bool = True,
    with_ffmpeg: bool = False,
) -> int:
    manifest = load_manifest(manifest_path)
    tools = manifest.get("tools") or {}
    if not isinstance(tools, dict) or not tools:
        raise BootstrapError("tools manifest is empty")
    defaults = [name for name, spec in tools.items() if spec.get("default", True)]
    if with_ffmpeg and "ffmpeg" in tools and "ffmpeg" not in defaults:
        defaults.append("ffmpeg")
    selected = list(only) if only is not None else defaults
    explicit = only is not None
    unknown = [name for name in selected if name not in tools]
    if unknown:
        raise BootstrapError(f"unknown media tools: {', '.join(unknown)}")

    platform_name = platform_key()
    tool_dir = Path(config.tool_dir).expanduser()
    if not tool_dir.is_absolute():
        tool_dir = (Path.cwd() / tool_dir).resolve()
    tool_dir.mkdir(parents=True, exist_ok=True)
    cache = Path(cache_dir).expanduser() if cache_dir else tool_dir / ".downloads"
    cache.mkdir(parents=True, exist_ok=True)

    print(f"[media] platform={platform_name} tool_dir={tool_dir}")
    print(f"[media] cache={cache}")

    results: list[InstallResult] = []
    failures: list[str] = []
    timeout = httpx.Timeout(60.0, read=None)
    with httpx.Client(
        timeout=timeout,
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        for name in selected:
            spec = tools[name]
            asset = (spec.get("assets") or {}).get(platform_name)
            if not asset:
                message = f"{name}: no asset for {platform_name}"
                print(f"[media] {message}")
                if explicit:
                    failures.append(message)
                continue
            try:
                results.append(
                    _install(
                        name,
                        spec,
                        asset,
                        tool_dir,
                        cache,
                        platform_name,
                        force,
                        dry_run,
                        require_verified,
                        client,
                    )
                )
            except Exception as exc:
                failures.append(f"{name}: {exc}")
                print(f"[media] {name} failed: {exc}")

    if not dry_run and results:
        _write_lock(tool_dir / LOCK_NAME, platform_name, results)

    if run_checks and not dry_run:
        print("[media] checking installed tools")
        run_doctor(replace(config, tool_dir=str(tool_dir)))

    installed = sum(1 for item in results if item.status == "installed")
    print(f"[media] bootstrap complete: installed={installed} selected={len(selected)}")
    if failures:
        print("[media] failures:")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    return 0
