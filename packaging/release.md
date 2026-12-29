**Windows 10 / 11 x64** · English / 简体中文

Download **ClearFrame-1.12.0-Windows-x64.zip** under Assets, extract the entire folder and open **ClearFrame.exe**. Keep the `app` and `runtime` folders next to it. Python is included. The source archives are for developers.

- Select **Metric → Smart** for SSIM probes and continuous-frame VMAF. VMAF is built in. SSIM remains the faster default.
- Up to three extra scenes test motion, texture and shadows without skewing the size estimate.
- Smart checks the mean, fifth percentile and worst second of each tested window. At a target of 96 the floors are 96, 91 and 93. Review the timestamps in Details or the CSV.
- Use Standard or Strict verification with Smart. Scoring is sampled and cannot guarantee visual transparency. Standalone VMAF also uses continuous frames, so rerun older comparisons.
- AV1 and HEVC compression still require compatible NVIDIA NVENC or Intel QSV hardware. Lossless trimming needs no hardware encoder.

**Windows 免安装版** · 在下方 Assets 下载 **ClearFrame-1.12.0-Windows-x64.zip**，完整解压到可写目录，双击 **ClearFrame.exe**。请保留同目录的 `app` 和 `runtime` 文件夹，无需安装 Python。升级时请解压到新目录。

- 在 **指标 → 智能** 中启用 SSIM 初筛和连续帧 VMAF。免安装版自带 VMAF，默认仍为速度更快的 SSIM。
- 最多额外检查 3 段运动、纹理或暗部场景，不影响文件大小估算。
- 智能模式逐段检查均分、P5 和最弱一秒。目标为 96 时，三项下限分别为 96、91 和 93。处理明细和 CSV 可查看最弱一秒的位置。
- 智能模式支持标准和严格复核。抽样可能漏检。单独选择 VMAF 也改用连续帧，建议重新试压后比较。
- AV1 与 HEVC 仍需兼容的 NVIDIA NVENC 或 Intel QSV 硬件。无损剪辑无需硬件编码器。

This build is unsigned. ZIP checksums are in `SHA256SUMS.txt`.

此版本未做代码签名，ZIP 校验值见 `SHA256SUMS.txt`。

### Preview · 动态演示

![Preview two clips in ClearFrame](https://raw.githubusercontent.com/hwd9053/ClearFrame/v1.12.0/docs/images/trim-en.gif)

[中文操作动图](https://github.com/hwd9053/ClearFrame/releases/download/v1.12.0/trim-zh-CN.gif) · [English GIF](https://github.com/hwd9053/ClearFrame/releases/download/v1.12.0/trim-en.gif)

Demo photos by [danielbuechele](https://www.flickr.com/photos/danielbuechele/6061409035/) and [vultilion](https://www.flickr.com/photos/vultilion/6056698931/) ([CC BY 2.0](https://creativecommons.org/licenses/by/2.0/)), cropped and scaled.
