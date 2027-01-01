**Windows 10 / 11 x64** · English / 简体中文

- **ClearFrame-1.13.1-Source-AutoSetup.zip** · For 64-bit Python 3.12, 3.13 or 3.14 with Tk, venv and pip. Extract the entire ZIP and double-click **Start.cmd**. Missing dependencies are installed locally in a project virtual environment on first use. Internet access is required for installation.
- **ClearFrame-1.13.1-Windows-x64.zip** · Includes Python and dependencies. Extract the entire ZIP and open **ClearFrame.exe**.

The source launcher detects Python even if the Python launcher (`py`) cannot find it. Run `.\Start.cmd --check` in PowerShell for diagnostics. In the source edition, `.\Start.cmd --setup` prepares the environment without opening the GUI. Existing v1.13.0 portable users can stay on their current build.

---

- **ClearFrame-1.13.1-Source-AutoSetup.zip** · 轻量源码版，适合已安装 64 位 Python 3.12、3.13 或 3.14 的电脑，需保留 Tk、venv 和 pip。完整解压，双击 **Start.cmd**。缺少依赖时，首次运行会联网安装到项目虚拟环境。
- **ClearFrame-1.13.1-Windows-x64.zip** · 免安装版，已包含 Python 及相关依赖，完整解压后双击 **ClearFrame.exe**。

修复了系统已安装 Python 但 `py` 命令找不到时源码版无法启动的问题。可在 PowerShell 运行 `.\Start.cmd --check` 检查环境和编码器。源码版还可运行 `.\Start.cmd --setup` 单独准备环境。已使用 v1.13.0 免安装版的用户可以继续使用原版本。
