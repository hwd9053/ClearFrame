# ClearFrame

**English** · [简体中文](README.zh-CN.md)

**Video compression and lossless trimming for Windows.** Test a short sample to see how much space you could save, or preview and join clips without re-encoding. Everything runs locally.

[Download ZIP](https://github.com/hwd9053/ClearFrame/archive/refs/heads/main.zip) · [Quick start](#quick-start) · [Test compression](#which-videos-are-worth-compressing) · [Trim multiple clips](#trim-multiple-clips)

![ClearFrame preview with two selected ranges on a ten-minute timeline and a five-minute total](docs/images/preview-en.png)

**Two clips, one five-minute video.** Select `01:00–03:00` and `06:00–09:00`, then click **Play all** to preview the join. The green bars show your selections and the yellow lines show where the cuts will actually fall. [See the exported result](#export-result).

## Which videos are worth compressing?

Click **Test encode** to see a quality score and an estimated file size for each video. Double-click a result to compare matching frames and watch a short, silent sample.

![ClearFrame test encode showing estimated savings of 32% and 1.5%, plus one file predicted to grow by 28.4%](docs/images/compression-en.png)

*The screenshot uses sample data to illustrate how to read the estimates.*

All three samples meet the **0.990 SSIM** target. Only **Coast.mp4** clears the default **20% savings** threshold, so a batch encode skips **City.mp4** (only 1.5% smaller) and **Trail.mp4** (28.4% larger). The `≈` symbol marks estimates.

## Choose a mode

The two checkboxes control compression and trimming independently.

| Goal | Compress | Trim | Result |
| --- | :---: | :---: | --- |
| Save space on a batch of videos | ✓ | — | Keep copies that meet your quality and size targets. |
| Keep selected scenes at original quality | — | ✓ | Copy the original streams at keyframe boundaries. Join clips or export them separately. |
| Cut at specific frames and compress | ✓ | ✓ | Re-encode the selected video frames and copy compatible audio tracks. |

Trimming alone needs no hardware encoder. Compression requires a GPU and driver that support AV1 or H.265 (HEVC) encoding through NVIDIA NVENC or Intel Quick Sync Video (QSV). ClearFrame does not offer CPU encoding.

## Quick start

**Windows 10 / 11 x64** · Python 3.12 / 3.13 · English and Simplified Chinese · [MITNC-1.1](LICENSE)

1. Install 64-bit [Python for Windows](https://www.python.org/downloads/windows/) 3.12 or 3.13 with Tk, pip and the Python launcher.
2. [Download the ZIP](https://github.com/hwd9053/ClearFrame/archive/refs/heads/main.zip) and extract it to a writable folder, or clone the repository.
3. Double-click **Install.cmd**. It creates a virtual environment, downloads PyAV and Pillow, and opens ClearFrame. Use **Start.cmd** on subsequent runs. When upgrading from 1.9, run **Install.cmd** once to update PyAV to 18.1.1.
4. Click **Add videos** or **Add folder**. Try one short video first and check the output before starting a batch.

ClearFrame leaves the originals untouched. It saves results in `ClearFrame_Output` by default and skips existing filenames unless you change that setting.

**Language** · ClearFrame 1.10 starts in Simplified Chinese on a Chinese-language Windows desktop and in English elsewhere. Use the selector at the top right to switch between **English** and **简体中文** when idle. Your choice is saved for the next launch. Existing results and reports keep their original language.

## Trim multiple clips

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

- **Set your targets.** The defaults are a minimum SSIM of 0.990 and at least 20% space savings. A high score does not guarantee a visually lossless result. Optional VMAF scoring requires FFmpeg with the `libvmaf` filter.
- **Check the output.** Full videos offer quick, standard and strict verification. When compressing and joining clips, ClearFrame checks each clip and applies the savings threshold to the combined output.
- **Check compatibility.** The main target is 8-bit SDR video in YUV420P. ClearFrame may skip HDR, 10-bit video, unsupported subtitles or multiple video tracks. MP4 and MKV output depend on track compatibility.

Reports include local file paths. Remove personal details before posting them publicly. See the [detailed guide in Chinese](使用说明.txt) for format limitations and version history.

## Development and tests

Run these commands from the project root. The unit tests use only the Python standard library. The second command generates temporary test footage and requires the installed dependencies and an NVIDIA GPU with H.264 and AV1 encoding support.

```powershell
py -3 -m unittest discover -s tests -v
.\.venv\Scripts\python.exe selftest.py
```

[ClearFrame.py](ClearFrame.py) contains the Tkinter interface. [engine.py](engine.py) handles encoding, stream copying and verification. [preview.py](preview.py) and [preview_worker.py](preview_worker.py) handle the preview window and decoding process.

## AI-assisted development

[hwd9053](https://github.com/hwd9053) defined ClearFrame’s features and tested the app on Windows. OpenAI’s ChatGPT and Codex assisted with implementation, debugging, automated tests and documentation. ClearFrame processes videos locally and needs no AI service to run.

## License

ClearFrame uses the [MIT + No Capture License 1.1](LICENSE) (`LicenseRef-MITNC-1.1`). This source-available license permits commercial use by parties outside its exclusions. The exclusions place it outside the OSI Open Source Definition. See [LICENSE](LICENSE) for the full terms. Third-party dependencies retain their own licenses.

The preview uses [a photo by danielbuechele](https://www.flickr.com/photos/danielbuechele/6061409035/) ([CC BY 2.0](https://creativecommons.org/licenses/by/2.0/)), cropped and scaled for the demo video.
