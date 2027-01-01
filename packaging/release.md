**Windows 10 / 11 x64** · English / 简体中文

Download **ClearFrame-1.13.0-Windows-x64.zip** under Assets. Extract everything to a fresh writable folder and open **ClearFrame.exe**. Keep `app` and `runtime` beside it. Python is included. For diagnostics, run `.\Start.cmd --check` in PowerShell.

- Fixed the PyAV 18 side-data error that could stop test encodes with `'Type' object has no attribute 'type'`.
- Test and full encodes can repair specific timestamp errors. Ambiguous timing still stops a full encode. Source files stay unchanged.
- **Metric → Portrait** adds local cheek texture checks and falls back to Smart if face detection is unavailable or finds no usable faces. Inspect the sample clips before a full encode.
- Select multiple queue entries and press Delete to remove them. Advanced settings now include NVIDIA P6/P7 and temporal AQ.

Compression requires a supported NVIDIA NVENC or Intel QSV encoder. Stream-copy trimming works without a hardware encoder.

---

请在下方 Assets 下载 **ClearFrame-1.13.0-Windows-x64.zip**，完整解压到新的可写目录，保留 `app` 和 `runtime`，双击 **ClearFrame.exe**。无需安装 Python。可在 PowerShell 运行 `.\Start.cmd --check` 检查环境。

- 修复 PyAV 18 读取帧附加信息时导致试压失败的 `'Type' object has no attribute 'type'` 错误。
- 试压和正式压缩都会修复可确认的时间戳异常。无法判断时仍会停止正式编码，原视频保持不变。
- **指标 → 人物细节优先** 增加本机脸颊纹理检查。检测不可用或没有合适人脸时会回退到智能模式。建议先查看试压样片。
- 任务列表支持多选后按 Delete 移除。更多设置增加 NVIDIA P6/P7 和时间 AQ。

压缩需要支持所选编码器的 NVIDIA NVENC 或 Intel QSV。仅无损剪辑无需硬件编码器。
