# myloveou-infra-watermark

图片去水印工具。采用 **显式 mask + 图像修复（inpainting）** 的方式，只替换 mask 区域，mask 外像素保持原图。

当前只支持图片，不处理视频。

## 安装

基础版（OpenCV fallback）：

```powershell
.\install-infra.ps1 -Feature watermark -Version v0.3.0
```

或源码安装：

```bash
pip install -e packages/infra-watermark
```

AI 版（IOPaint）：

```bash
pip install -e "packages/infra-watermark[ai]"
# 也可以单独安装
pip install iopaint
```

IOPaint 会按需下载模型；模型目录可通过 `--model-dir` 指定。

LaMa ONNX（推荐，依赖更轻）：

```bash
pip install -e "packages/infra-watermark[onnx]"
```

准备 `lama_fp32.onnx`，通过 `--onnx-model` 指定路径。

## 检查环境

```bash
infra-watermark doctor
infra-watermark doctor --strict
```

输出 OpenCV、IOPaint、LaMa ONNX 是否可用。

## 单图

显式 mask：

```bash
infra-watermark image \
  --input input.jpg \
  --output out.jpg \
  --mask mask.png
```

矩形区域：

```bash
infra-watermark image \
  --input input.jpg \
  --output out.jpg \
  --rect 1200,40,1600,120
```

mask 与矩形可以同时使用，结果取并集。

AI backend，IOPaint：

```bash
infra-watermark image \
  --input input.jpg \
  --output out.jpg \
  --mask mask.png \
  --backend iopaint:lama
```

AI backend，LaMa ONNX：

```bash
infra-watermark image \
  --input input.jpg \
  --output out.jpg \
  --rect 1200,40,1600,120 \
  --backend lama-onnx \
  --onnx-model ./lama_fp32.onnx
```

自动选择：

```text
IOPaint 可用             → iopaint
onnxruntime + LaMa 模型  → lama-onnx
否则                     → opencv
```

## 批量

```bash
infra-watermark batch \
  --input ./images \
  --output ./out \
  --mask-dir ./masks \
  --backend iopaint:lama \
  --recursive
```

mask 目录按相对路径匹配，例如：

```text
images/a.jpg     → masks/a.png
images/sub/b.jpg → masks/sub/b.png
```

也可以对整批使用相同矩形：

```bash
infra-watermark batch \
  --input ./images \
  --output ./out \
  --rect 1200,40,1600,120 \
  --backend opencv
```

## 参数

| 参数 | 说明 |
|---|---|
| `--mask` | 灰度 PNG，白色区域会被修复 |
| `--rect x1,y1,x2,y2` | 矩形区域，可重复 |
| `--dilate` | mask 膨胀像素，默认 8 |
| `--backend` | `auto` / `opencv` / `iopaint` / `iopaint:<model>` / `lama-onnx` |
| `--model` | IOPaint 模型，默认 `lama` |
| `--onnx-model` | `lama_fp32.onnx` 路径 |
| `--device` | `auto` / `cpu` / `cuda` / `mps` |
| `--model-dir` | IOPaint / LaMa ONNX 模型目录 |
| `--force` | 覆盖已存在的输出 |
| `--no-sidecar` | 不写 `.infra.json` |

## 输出

默认生成：

```text
out.jpg
out.jpg.infra.json
```

sidecar 记录：

- 原图
- mask / rect
- dilate
- backend / model
- device
- 耗时

## 方案边界

- 只支持图片。
- 自动检测 mask 尚未实现；当前只接受显式 mask 或矩形。
- AI 修复是“重建”，不是恢复原始像素。
- 大面积遮挡、文字、人脸和商品区域可能失真，需要人工抽检。
- 不默认覆盖源文件。
- 请只处理自有或已授权素材。

## 依赖与模型

基础包依赖：

```text
Pillow
numpy
opencv-python-headless
```

AI backend 不把模型权重打进 wheel：

- `iopaint` 通过外部命令调用，模型缓存由 IOPaint 管理。
- `lama-onnx` 使用 `onnxruntime`，模型路径由 `--onnx-model` 或 `--model-dir` 指定。

示例 LaMa ONNX 模型：

```text
https://hf-mirror.com/Carve/LaMa-ONNX/resolve/main/lama_fp32.onnx
```

使用前请确认模型许可证。
