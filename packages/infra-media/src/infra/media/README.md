# infra.media —— 本地图片处理工具

本包只负责图片处理：放大、修复、锐化，以及外部工具安装。视频处理不在本包范围内。

## 工具

- Real-ESRGAN
- Real-CUGAN
- waifu2x
- GFPGAN
- ffmpeg / ffprobe

工具安装：

```bash
python -m infra.media bootstrap
python -m infra.media bootstrap --with-ffmpeg
python -m infra.media bootstrap --only realesrgan,waifu2x
```

## 配置

```toml
[media]
tool_dir = "tools/media"
ffmpeg = "ffmpeg"
ffprobe = "ffprobe"
realesrgan = "realesrgan/realesrgan-ncnn-vulkan.exe"
realcugan = "realcugan/realcugan-ncnn-vulkan.exe"
waifu2x = "waifu2x/waifu2x-ncnn-vulkan.exe"
gfpgan_command = []
gfpgan_model = "1.3"
gpu = "auto"
```

## 命令

```bash
python -m infra.media doctor

python -m infra.media images --profile anime --input covers/ --output out/covers/ --scale 2

python -m infra.media images --profile general --input images/ --output out/ --scale 4

python -m infra.media images --profile face --input faces/ --output out/faces/ --scale 2

python -m infra.media repair --profile old-photo --input old/ --output out/old/

python -m infra.media images --profile general --input images/ --output out/ --sharpen 0.8
```

## 说明

- `images` 的目录模式对 ncnn 工具是一次批量调用；`--recursive` 时逐文件调用并保留目录结构。
- `repair` 会为每个输出写入 `.infra.json` sidecar，记录输入、profile、模型参数和锐化参数。
- 大体积二进制和模型不提交仓库，放在 `tools/media/`。
