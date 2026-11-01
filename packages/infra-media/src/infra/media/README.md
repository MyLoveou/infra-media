# infra.media —— 本地图片处理工具

本包只负责图片处理：放大、修复、锐化、格式转换，以及外部工具安装。视频处理不在本包范围内。

## 工具

- Real-ESRGAN
- Real-CUGAN
- waifu2x
- GFPGAN
- ffmpeg / ffprobe
- ImageMagick（可选，格式转换扩展 HEIC / ICO / SVG / PDF / PSD）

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
imagemagick = "magick"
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

python -m infra.media convert --input images/ --output out/ --to webp --quality 85

python -m infra.media convert --input cover.png --output cover.avif

python -m infra.media convert --input images/ --output out/ --to jpg --recursive --force

python -m infra.media convert --input shot.heic --output shot.jpg --backend magick --strip
```

## 说明

- `images` 的目录模式对 ncnn 工具是一次批量调用；`--recursive` 时逐文件调用并保留目录结构。
- `repair` 会为每个输出写入 `.infra.json` sidecar，记录输入、profile、模型参数和锐化参数。
- `convert` 默认走 ffmpeg，覆盖 jpg / png / webp / avif / gif / tiff / bmp / jxl；装了 ImageMagick 时自动扩展 HEIC / ICO / SVG / PDF / PSD，也可用 `--backend` 强制指定。
- `convert` 的 `--quality` 只影响有损格式（jpg 映射到 `-q:v`，webp 用 `-quality`，avif 映射到 `-crf`，gif 控制调色板大小）；png / tiff / bmp 等无损格式忽略该参数。
- `convert` 默认跳过已存在的输出，`--force` 覆盖；目录批量会镜像目录结构，每个输出同样写 `.infra.json`。
- ffmpeg 后端丢弃 alpha 通道，透明区域不会自动合成白底；动图转单帧格式（jpg / bmp / tiff / jxl）只取首帧，需要背景色或完整动画请用 ImageMagick。
- 大体积二进制和模型不提交仓库，放在 `tools/media/`。
