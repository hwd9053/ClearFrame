# ClearFrame

[English](README.md) · **简体中文**

**Windows 本地视频压缩与无损剪辑工具。** 批量压缩前，先试压一小段，看看画质如何、能省多少空间。只想剪辑时，可以连续预览多个片段，直接合并，无需重新编码。

[**下载 Windows x64 免安装版 ZIP**](https://github.com/hwd9053/ClearFrame/releases/download/v1.11.0/ClearFrame-1.11.0-Windows-x64.zip) · [发布说明](https://github.com/hwd9053/ClearFrame/releases/tag/v1.11.0) · [快速开始](#快速开始) · [试压示例](#哪些视频值得压缩)

![ClearFrame 添加第二段、设置终点并连续预览两段画面的操作演示](docs/images/trim-zh-CN.gif)

**先看两段怎么衔接，再导出。** 动图中保留了 10 秒视频的第 1–3 秒和第 6–9 秒。点击 **连续预览**，就能看到画面从楼阁切到花朵。[查看分步教程](#多段剪辑示例)

## 哪些视频值得压缩？

点击 **只试压**，先看每个视频的画质评分和预计大小。双击结果，可以查看原片与样片的同帧对比图，也可以播放无声样片。

![ClearFrame 试压界面，三个视频分别预计缩小 32%、缩小 1.5% 和增大 28.4%](docs/images/compression-zh-CN.png)

*图中使用演示数据说明如何判断试压结果，数值不代表显卡实测表现。*

三个样片的 SSIM 都达到了 **0.990**，但只有 **Coast.mp4** 达到了默认的 **20% 节省目标**。按默认设置批量压缩时，程序会跳过预计只缩小 1.5% 的 **City.mp4** 和预计增大 28.4% 的 **Trail.mp4**。表格中的 `≈` 表示估算值。

## 选择处理方式

**压缩视频** 和 **剪辑视频** 可以单独或同时勾选。打开 **更多设置** 可以调整封装、成片命名和同名文件处理方式。仅剪辑时会隐藏编码选项，保留原封装。

| 你的目标 | 压缩视频 | 剪辑视频 | 导出结果 |
| --- | :---: | :---: | --- |
| 给一批视频节省空间 | ✓ | — | 保留符合画质和节省目标的副本 |
| 保留原画质，剪出几段 | — | ✓ | 按关键帧对齐，直接复制原码流，合并或分别导出 |
| 按指定画面帧剪辑并压缩 | ✓ | ✓ | 硬件重编码选中的画面，直接复制兼容的音轨 |

仅剪辑无需硬件编码器。压缩需要显卡及驱动支持通过 NVIDIA NVENC 或 Intel Quick Sync Video（QSV）编码所选的 AV1 或 H.265（HEVC）格式。程序不提供 CPU 编码。

## 快速开始

**Windows 10 / 11 x64** · 简体中文与英文界面 · [MITNC-1.1](LICENSE)

1. [下载免安装版 ZIP](https://github.com/hwd9053/ClearFrame/releases/download/v1.11.0/ClearFrame-1.11.0-Windows-x64.zip)，**完整解压**到可写目录。升级时请解压到新目录。
2. 双击 **ClearFrame.exe**，保留同目录的 `app` 和 `runtime` 文件夹。无需另装 Python。
3. 点击 **添加视频** 或 **添加文件夹**。建议先用一段短视频试试，确认输出目录和播放效果后再批量处理。

<details>
<summary>从源码运行（Python 3.12 或 3.13）</summary>

1. 安装 64 位 [Python for Windows](https://www.python.org/downloads/windows/) 3.12 或 3.13，保留 Tk、pip 和 Python 启动器。
2. [下载源码 ZIP](https://github.com/hwd9053/ClearFrame/archive/refs/heads/main.zip) 并完整解压到可写目录，或使用 Git 克隆仓库。
3. 首次双击 **Install.cmd**。它会创建虚拟环境，联网安装 PyAV 和 Pillow，然后启动 ClearFrame。以后双击 **Start.cmd** 即可。从 1.9 升级时也请运行一次 **Install.cmd**，将 PyAV 更新至 18.1.1。

</details>

ClearFrame 保留原片，默认将结果保存到 `ClearFrame_Output`，遇到同名文件默认跳过。

**界面语言** · ClearFrame 1.11 首次启动时跟随 Windows 显示语言，中文系统默认简体中文，其他系统默认英文。在主窗口空闲时，使用右上角的下拉菜单选择 **简体中文** 或 **English**。切换立即生效，下次启动沿用选择。已有任务记录和报告保留原语言。

## 多段剪辑示例

![ClearFrame 剪辑预览，10 分钟的时间轴上已选中两段，实际总时长为 5 分钟](docs/images/preview-zh-CN.png)

时间轴上的绿色条表示你选的区间，黄色线表示实际保留的范围。

以保留同一视频的 **第 1 到 3 分钟** 和 **第 6 到 9 分钟** 为例，下面的操作无需重新编码。

1. 勾选 **剪辑视频**，取消勾选 **压缩视频**，双击视频打开预览。
2. 第一段填 `01:00` 到 `03:00`。点击 **＋ 添加下一段**，第二段填 `06:00` 到 `09:00`。
3. 选择 **合并为一个视频** 或 **分别导出**。合并时，各段需要按时间先后排列，且不能重叠。
4. 点击 **连续预览** 检查两段的衔接，也可以点击 **试看末尾 3 秒** 检查当前片段的结尾。
5. 点击 **应用剪点** 回到主窗口，再点 **检查剪点**，确认后点 **导出无损片段**。批量处理时，**应用到整批** 会对每个源视频分别使用同一组时间。

### 实际导出结果

两段合并后得到一个 **5 分钟** 的 MP4，处理状态显示“已合并 2 段 · 原码流一致”。本次关闭了压缩，文件变小是因为时长从 10 分钟缩短到了 5 分钟。

![Beijing.mp4 的导出结果，已合并 2 段，总时长 00:05:00，原码流一致](docs/images/joined-zh-CN.png)

**分享前请核对实际剪点，尤其是涉及隐私的画面。** 直接复制码流时，起点可能提前到上一个关键帧，终点也可能略早。音频按完整数据包裁切，拼接处可能有短暂的空隙。预览播放的是原片，想看压缩后的画质请用“只试压”。

| 快捷键 | 功能 |
| --- | --- |
| 空格 | 播放或暂停 |
| I / O | 设置起点或终点，终点帧不包含在内 |
| ← / → | 后退或前进一帧 |
| Shift + ← / → | 后退或前进 5 秒 |
| 鼠标滚轮 | 缩放时间轴 |

## 压缩与复核

- **设置目标。** 默认要求 SSIM 至少为 0.990，且节省空间至少 20%。高分不能保证视觉无损。使用可选的 VMAF 指标需要另行安装带 `libvmaf` 滤镜的 FFmpeg。
- **复核成片。** 整片压缩提供快速、标准、严格三档复核。多段合并压缩会逐段复核，再按合并后的总大小判断是否达到节省目标。
- **确认兼容性。** 主要支持 8 位 SDR、YUV420P 视频。HDR、10 位视频、不支持的字幕或多视频轨可能被跳过。能否输出 MP4 或 MKV 取决于轨道组合。

报告包含本地文件路径，公开反馈前请删除个人信息。详细限制和各版本功能见 [使用说明](使用说明.txt)。

## 开发与测试

在项目根目录运行以下命令。单元测试只使用 Python 标准库。第二条命令会在临时目录生成测试画面，需要已安装项目依赖和支持 H.264、AV1 编码的 NVIDIA 显卡。

```powershell
py -3 -m unittest discover -s tests -v
.\.venv\Scripts\python.exe selftest.py
```

[ClearFrame.py](ClearFrame.py) 包含 Tkinter 桌面界面。[engine.py](engine.py) 负责转码、码流直拷和复核。[preview.py](preview.py) 和 [preview_worker.py](preview_worker.py) 分别负责预览窗口和解码进程。

## AI 辅助开发声明

[hwd9053](https://github.com/hwd9053) 负责确定 ClearFrame 的功能需求，并在 Windows 上进行实际测试。开发过程中使用了 OpenAI 的 ChatGPT 和 Codex，协助编写代码、排查问题、编写自动化测试和整理文档。ClearFrame 在本地处理视频，运行时无需调用 AI 服务。

## 许可

ClearFrame 采用 [MIT + No Capture 1.1](LICENSE)（`LicenseRef-MITNC-1.1`）。这是一份源码公开许可，未被排除的使用者可按条款商用。由于对特定主体设有限制，它不符合 OSI 的开源定义。完整条款见 [LICENSE](LICENSE)。第三方依赖沿用各自的许可证。

演示视频使用了 [danielbuechele](https://www.flickr.com/photos/danielbuechele/6061409035/) 和 [vultilion](https://www.flickr.com/photos/vultilion/6056698931/) 拍摄的照片（[CC BY 2.0](https://creativecommons.org/licenses/by/2.0/)），制作时对照片进行了裁切和缩放。
