# infra.media —— 本地媒体超分

封装成熟命令行工具，不重新实现模型，也不在 FastAPI 请求里跑重任务。

## 引擎

| profile | 默认引擎 | 用途 |
|---|---|---|
| `anime` | Real-CUGAN | 动漫图片、番剧截图 |
| `general` | Real-ESRGAN | 通用图片 |
| `face` | GFPGAN | 真人脸修复 |

视频统一走 Video2X；人脸为主的视频可用 `frames` 逐帧处理。

## 配置

```toml
[media]
tool_dir = "tools/media"
ffmpeg = "ffmpeg"
ffprobe = "ffprobe"
realesrgan = "realesrgan/realesrgan-ncnn-vulkan.exe"
realcugan = "realcugan/realcugan-ncnn-vulkan.exe"
waifu2x = "waifu2x/waifu2x-ncnn-vulkan.exe"
video2x = "video2x/video2x.exe"
gfpgan_command = []
gfpgan_model = "1.3"
gpu = "auto"
```

工具下载与许可证见 `tools/media/README.md`。

## 命令

```bash
# 环境检查
python -m infra.media doctor

# 动漫图片批量
python -m infra.media images --profile anime --input covers/ --output out/covers/ --scale 2

# 通用图片
python -m infra.media images --profile general --input images/ --output out/ --scale 4

# 人脸（需配置 GFPGAN）
python -m infra.media images --profile face --input faces/ --output out/faces/ --scale 2

# 视频超分
python -m infra.media video \
  --processor realesrgan \
  --model realesr-animevideov3 \
  --input clip.mp4 --output out/clip.mp4 --scale 2

# 抽帧 → 图片超分 → 合成（保留原音频）
python -m infra.media frames \
  --profile face --input clip.mp4 --output out/clip.mp4 --scale 2
```

## 说明

- `images` 的目录模式对 ncnn 工具是一次批量调用；`--recursive` 时逐文件调用并保留目录结构。
- `frames` 会先抽帧、逐帧超分，再按原帧率合成，适合人脸视频；逐帧人脸修复可能有轻微闪烁。
- `video` 依赖 Video2X；它使用 Vulkan/ncnn，NVIDIA/AMD/Intel 均可。
- Video2X 6.4.0 在部分 Windows + NVIDIA 环境处理完成后会以 `0xC0000005` 退出；只要输出文件已生成，包装层会打印警告并继续。
- 大体积二进制和模型不提交仓库，放在 `tools/media/`。
