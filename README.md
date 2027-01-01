# ClearFrame

**English** · [简体中文](README.zh-CN.md)

**Is a video worth compressing? Find out before encoding the entire file.** ClearFrame is a local video compressor for Windows. It tests short clips on your NVIDIA or Intel GPU and skips files that miss your quality or space-saving target. Batch encode to AV1 or H.265 (HEVC) with NVENC or QSV, or trim and join clips without re-encoding.

[**Download for Windows x64 · Portable ZIP**](https://github.com/hwd9053/ClearFrame/releases/download/v1.13.1/ClearFrame-1.13.1-Windows-x64.zip) · [Source ZIP with automatic setup](https://github.com/hwd9053/ClearFrame/releases/download/v1.13.1/ClearFrame-1.13.1-Source-AutoSetup.zip) · [Release notes](https://github.com/hwd9053/ClearFrame/releases/tag/v1.13.1) · [Quick start](#quick-start) · [Real test results](#which-videos-are-worth-compressing)

## Which videos are worth compressing?

Both H.264 videos below met the default **0.990 SSIM** target in test encodes. Neither would clear the default **20% savings** threshold. You can skip both full encodes.

| Source | Original size | CQ | Test SSIM | Estimated size | Estimated change |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1920 × 1080 | 4.4 GB | 28 | 0.9947 | ≈ 4.3 GB | **1.5%** smaller |
| 1280 × 720 | 3.1 GB | 25 | 0.9900 | ≈ 3.9 GB | **28.4%** larger |

These anonymized results come from two early tests on real videos. SSIM was measured on encoded clips. Full file sizes and percentage changes are estimates. Percentages are shown as reported because displayed file sizes are rounded.

**Try it on your own footage.** Click **Test encode** and double-click a result. Compare matching frames at native size, especially hair, shadows and text edges. Play the silent sample to check motion.

![ClearFrame test encode showing estimated savings of 32% and 1.5%, plus one file predicted to grow by 28.4%](docs/images/compression-en.png)

*The screenshot uses illustrative data. The 32% estimate for Coast.mp4 shows what a passing result looks like.*

<details>
<summary>Full encode comparison · clean and noisy synthetic clips</summary>

During development we encoded two synthetic 30-second, 1080p, 30 fps H.264 clips to AV1. These are measured sizes of the full encodes. Percentage changes are approximate, calculated from the rounded sizes below.

| Clip | Encoder | Source → AV1 | Size change | SSIM |
| --- | --- | ---: | ---: | ---: |
| Clean | RTX 5070 Ti NVENC | 1.51 → 0.80 MB | 47.0% smaller | 0.996621 |
| Clean | Intel QSV | 1.51 → 0.96 MB | 36.4% smaller | 0.996715 |
| Noisy | RTX 5070 Ti NVENC | 4.51 → 17.39 MB | 285.6% larger | 0.991773 |
| Noisy | Intel QSV | 4.51 → 7.56 MB | 67.6% larger | 0.992590 |

All four scored above 0.990, yet both noisy outputs grew. This is why the size check matters. The original notes lack complete encoder settings, so these results cannot rank GPUs or predict savings on other footage.

</details>

### How ClearFrame decides on a full encode

1. **Sample the video.** Test the entire clip if it runs under 15 seconds. Otherwise take three 4-second samples at different points, or five for videos of 10 minutes or longer.
2. **Check quality.** Choose SSIM, VMAF, Smart or Portrait. At each CQ or ICQ setting, the lowest mean score among the clips must meet your target. One failing clip rules out that setting.
3. **Estimate savings.** Choose the smallest estimated output among the settings tested that passed. Include audio in the estimate. By default, skip files predicted to save less than 20%.
4. **Verify the result.** Check the actual file size against the savings target. Standard scores selected sections. Strict also decodes the entire file. Quick reuses the test score and is available with standalone SSIM or VMAF.

## Choose a mode

Select **Compress**, **Trim**, or both. Open **More settings** for output format, naming and duplicate filenames. When compression is off, ClearFrame hides the encoder controls and keeps the original format.

| Goal | Compress | Trim | Result |
| --- | :---: | :---: | --- |
| Save space on a batch of videos | ✓ | — | Keep copies that meet your quality and size targets. |
| Keep selected scenes at original quality | — | ✓ | Copy the original streams at keyframe boundaries. Join clips or export them separately. |
| Cut at specific frames and compress | ✓ | ✓ | Re-encode the selected video frames and copy compatible audio tracks. |

Trimming alone needs no hardware encoder. Compression requires a GPU and driver that support AV1 or H.265 (HEVC) encoding through NVIDIA NVENC or Intel Quick Sync Video (QSV). ClearFrame does not offer CPU encoding.

## Quick start

**Windows 10 / 11 x64** · English and Simplified Chinese · [MITNC-1.1](LICENSE)

1. [Download the portable ZIP](https://github.com/hwd9053/ClearFrame/releases/download/v1.13.1/ClearFrame-1.13.1-Windows-x64.zip) and extract the **entire folder** to a writable location. For upgrades, use a fresh folder.
2. Double-click **ClearFrame.exe**. Keep the `app` and `runtime` folders beside it. Python is bundled. For console output, run `.\Start.cmd` in PowerShell. Run `.\Start.cmd --check` to check the installation and encoder detection.
3. Choose **Add videos** or **Add folder**. Try one short video first and check the output before starting a batch.

<details>
<summary>Run from source with Python 3.12, 3.13 or 3.14</summary>

1. Install 64-bit [Python for Windows](https://www.python.org/downloads/windows/) with Tk, venv and pip if you do not already have it.
2. [Download the lightweight source ZIP](https://github.com/hwd9053/ClearFrame/releases/download/v1.13.1/ClearFrame-1.13.1-Source-AutoSetup.zip) and extract the entire folder to a writable location, or clone this repository.
3. Double-click **Start.cmd**. It checks the available Python environments and installs missing dependencies in a project virtual environment. The first installation needs internet access. Later launches reuse the environment.

Keep `launch.py` and `requirements.txt` beside the script. In PowerShell, use `.\Start.cmd --check` to check dependencies and encoder detection without installing anything, or `.\Start.cmd --setup` to prepare the environment without opening the GUI. **Install.cmd** remains available for compatibility.

</details>

ClearFrame leaves the originals untouched. It saves results in `ClearFrame_Output` by default and skips existing filenames unless you change that setting.

**Language** · ClearFrame 1.13 starts in Simplified Chinese on a Chinese-language Windows desktop and in English elsewhere. Use the selector at the top right to switch between **English** and **简体中文** when idle. Your choice is saved for the next launch. Existing results and reports keep their original language.

## Trim multiple clips

![ClearFrame adds a second clip, sets its end point and plays the two selections back to back](docs/images/trim-en.gif)

**Preview the join before exporting.** The demo keeps seconds 1–3 and 6–9 of a ten-second video. Click **Play all** to see the cut from the pavilion to the flower.

### Select and join two clips

![Two selected ranges in the ClearFrame preview with a total of five minutes](docs/images/preview-en.png)

Green bars show your selections. Yellow lines show the actual cuts.

To keep minutes **1–3** and **6–9** of one video without re-encoding, follow these steps.

1. Check **Trim**, uncheck **Compress**, then double-click the video to open the preview.
2. Enter `01:00` to `03:00`. Click **＋ Add clip** and enter `06:00` to `09:00`.
3. Choose **Join clips** or **Export separately**. Joined clips must be in chronological order and must not overlap.
4. Click **Play all** to check the transition between clips. Use **Last 3 s** to check the end of the current clip.
5. Click **Apply cuts**, then **Check cuts** and **Export lossless clips**. For a batch, **Apply to batch** applies the same ranges to each source independently.

### Export result

ClearFrame joined the two clips into a **five-minute MP4** and verified the copied streams. With compression off, the file is smaller because it contains only half of the original ten minutes.

![Export result for Beijing.mp4 showing two clips, a duration of 00:05:00 and verified streams](docs/images/joined-en.png)

**Check the actual cuts before sharing.** Stream copying may start at an earlier keyframe or end slightly early. Audio is cut at packet boundaries, so you may hear a brief gap at a join. The preview plays the source video. To judge compression quality, use a test encode.

| Shortcut | Action |
| --- | --- |
| Space | Play or pause |
| I / O | Set the start or end. The end frame is excluded. |
| ← / → | Step back or forward one frame |
| Shift + ← / → | Jump back or forward five seconds |
| Mouse wheel | Zoom the timeline |

## Compression and verification

- **Set your targets.** The defaults are a minimum SSIM of 0.990 and at least 20% space savings. A high score does not guarantee a visually lossless result.
- **Check compatibility.** The main target is 8-bit SDR video in YUV420P. ClearFrame may skip HDR, 10-bit video, unsupported subtitles or multiple video tracks. MP4 and MKV output depend on track compatibility.

### Smart quality checks

Choose **Smart** under **Metric** and run **Test encode** first. The Windows portable ZIP includes VMAF. SSIM remains the default for faster batches.

- **Find challenging scenes.** Up to three extra clips cover motion, fine detail or dark areas. These clips check quality only. They are excluded from the size estimate.
- **Narrow the search.** SSIM suggests a starting point. Continuous-frame VMAF screens one clip before checking all clips at candidate settings. A single failing clip disqualifies a setting.
- **Catch brief drops.** At the default target of 96, each checked window needs a mean of 96, a fifth percentile (P5) of 91 and a worst one-second mean of 93. P5 and the worst second track the target minus 5 and 3 points respectively. These are initial project heuristics. A score of 96 does not mean 96% of the original quality.
- **Find the weak spot.** Details and CSV reports show when the weakest second starts in the original. Smart uses at least Standard verification and revisits challenging scenes. Strict also verifies every frame timestamp and scores more continuous windows. Both can miss unsampled scenes.

Standalone **VMAF** also uses continuous frames, with P5 and the worst second shown for reference only. Scoring uses the current libvmaf default model. Rerun older tests for a comparable baseline.

### Portrait and timestamp repair

Choose **Metric → Portrait** to add cheek texture checks to Smart. ClearFrame uses Windows PowerShell 5.1 and Windows face detection locally. It can test up to four extra clips without including them in the size estimate. If detection is unavailable or finds no usable faces, ClearFrame reports the fallback to Smart. Sampling can miss fine detail. Compare the test clips before committing to a full encode.

Test and full encodes now correct certain repeated or backward timestamps. ClearFrame verifies the repaired timeline frame by frame and stops a full encode if timing remains ambiguous. The source file stays unchanged. Stream-copy trimming keeps the original timing.

### Compare your own results

Run a full encode with standard or strict verification. Download [case_report.py](tools/case_report.py) with **Download raw file** and place it beside ClearFrame.exe. In PowerShell, run the following from that folder, replacing the CSV path with yours.

```powershell
.\runtime\python.exe .\case_report.py "C:\Videos\report.csv"
```

The script reads a ClearFrame 1.13 report locally and prints a Markdown table of completed full encodes. It omits filenames, paths, trims and skipped jobs. Savings use actual byte counts. **Test min** is the lowest clip score. **Output mean** is the verified average across sections or sampled frames. Quick verification shows **N/A**. Review the table before sharing and include the GPU and type of footage.

Reports include local file paths. Remove personal details before posting them publicly. See the [detailed guide in Chinese](使用说明.txt) for format limitations and version history.

## Development and tests

Run `.\Start.cmd --setup` from the project root. The examples assume `.venv` was created. If the launcher reused another interpreter, use the path printed by `.\Start.cmd --check`. The second command generates temporary footage and requires NVIDIA H.264 and AV1 encoding support.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe selftest.py
```

[ClearFrame.py](ClearFrame.py) contains the Tkinter interface. [engine.py](engine.py) handles encoding, stream copying and verification. [preview.py](preview.py) and [preview_worker.py](preview_worker.py) handle the preview window and decoding process.

## AI-assisted development

[hwd9053](https://github.com/hwd9053) defined ClearFrame’s features and tested the app on Windows. OpenAI’s ChatGPT and Codex assisted with implementation, debugging, automated tests and documentation. ClearFrame processes videos locally and needs no AI service to run.

## License

ClearFrame uses the [MIT + No Capture License 1.1](LICENSE) (`LicenseRef-MITNC-1.1`). This source-available license permits commercial use by parties outside its exclusions. The exclusions place it outside the OSI Open Source Definition. See [LICENSE](LICENSE) for the full terms. Third-party dependencies retain their own licenses.

The sample footage uses photos by [danielbuechele](https://www.flickr.com/photos/danielbuechele/6061409035/) and [vultilion](https://www.flickr.com/photos/vultilion/6056698931/) ([CC BY 2.0](https://creativecommons.org/licenses/by/2.0/)), cropped and scaled for the demo.
