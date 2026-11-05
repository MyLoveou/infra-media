import hashlib
import io
import json
import tarfile
import threading
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest

from infra.core.config import MediaConfig
from infra.media.bootstrap import (
    BootstrapError,
    extract_archive,
    extract_zip,
    load_manifest,
    platform_key,
    run_bootstrap,
)


def test_manifest_contains_supported_tools():
    manifest = load_manifest()

    assert manifest["schema_version"] == 1
    assert {"realesrgan", "realcugan", "waifu2x", "ffmpeg"} <= set(
        manifest["tools"]
    )
    assert manifest["tools"]["waifu2x"]["assets"]["windows-x64"]["sha256"]
    assert manifest["tools"]["ffmpeg"]["default"] is False
    assert manifest["tools"]["ffmpeg"]["assets"]["windows-x64"]["sha256"]


def test_platform_key_mapping():
    assert platform_key("Windows", "AMD64") == "windows-x64"
    assert platform_key("Linux", "x86_64") == "linux-x64"
    assert platform_key("Darwin", "arm64") == "macos-arm64"


def test_extract_zip_rejects_path_traversal(tmp_path):
    archive = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("../escape.txt", "bad")

    with pytest.raises(BootstrapError, match="unsafe|escapes"):
        extract_zip(archive, tmp_path / "out")


def test_extract_zip_can_strip_top_level_components(tmp_path):
    archive = tmp_path / "ffmpeg.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("ffmpeg-version/bin/ffmpeg.exe", "binary")
        handle.writestr("ffmpeg-version/bin/ffprobe.exe", "binary")

    extract_zip(archive, tmp_path / "out", strip_components=2)

    assert (tmp_path / "out" / "ffmpeg.exe").read_text(encoding="utf-8") == "binary"
    assert (tmp_path / "out" / "ffprobe.exe").exists()


def test_extract_tar_can_strip_top_level_components(tmp_path):
    archive = tmp_path / "ffmpeg.tar.xz"
    payload = b"ffmpeg-binary"
    with tarfile.open(archive, "w:xz") as handle:
        info = tarfile.TarInfo("ffmpeg-release/ffmpeg")
        info.size = len(payload)
        handle.addfile(info, io.BytesIO(payload))

    extract_archive(archive, tmp_path / "out", "tar.xz", strip_components=1)

    assert (tmp_path / "out" / "ffmpeg").read_bytes() == payload


def test_bootstrap_dry_run_can_include_ffmpeg(tmp_path):
    config = MediaConfig(tool_dir=str(tmp_path / "tools"))

    assert (
        run_bootstrap(
            config,
            dry_run=True,
            run_checks=False,
            with_ffmpeg=True,
        )
        == 0
    )


def test_bootstrap_installs_from_manifest(tmp_path):
    payload = b"fake media binary"
    archive = tmp_path / "waifu2x.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("waifu2x-ncnn-vulkan.exe", payload)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()

    handler = partial(SimpleHTTPRequestHandler, directory=str(tmp_path))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        key = platform_key()
        manifest = {
            "schema_version": 1,
            "tools": {
                "waifu2x": {
                    "version": "test",
                    "license": "MIT",
                    "destination": "waifu2x",
                    "assets": {
                        key: {
                            "url": f"http://127.0.0.1:{server.server_port}/waifu2x.zip",
                            "sha256": digest,
                            "archive": "zip",
                            "executable": "waifu2x-ncnn-vulkan.exe",
                        }
                    },
                }
            },
        }
        manifest_path = tmp_path / "tools.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        config = MediaConfig(tool_dir=str(tmp_path / "tools"))

        assert (
            run_bootstrap(
                config,
                manifest_path=manifest_path,
                only=["waifu2x"],
                cache_dir=tmp_path / "cache",
                run_checks=False,
            )
            == 0
        )
        assert (tmp_path / "tools" / "waifu2x" / "waifu2x-ncnn-vulkan.exe").read_bytes() == payload
        lock = json.loads((tmp_path / "tools" / "tools.lock.json").read_text(encoding="utf-8"))
        assert lock["tools"]["waifu2x"]["sha256"] == digest
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_bootstrap_dry_run_does_not_write_lock(tmp_path):
    manifest = {
        "schema_version": 1,
        "tools": {
            "waifu2x": {
                "version": "test",
                "license": "MIT",
                "destination": "waifu2x",
                "assets": {
                    platform_key(): {
                        "url": "https://example.test/waifu2x.zip",
                        "sha256": "",
                        "archive": "zip",
                        "executable": "waifu2x-ncnn-vulkan.exe",
                    }
                },
            }
        },
    }
    manifest_path = tmp_path / "tools.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    config = MediaConfig(tool_dir=str(tmp_path / "tools"))

    assert (
        run_bootstrap(
            config,
            manifest_path=manifest_path,
            only=["waifu2x"],
            dry_run=True,
            run_checks=False,
        )
        == 0
    )
    assert not (tmp_path / "tools" / "tools.lock.json").exists()
