"""Windows source launcher. Do not install packages in the system interpreter."""
from pathlib import Path
import os
import runpy
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
REQ = ROOT / 'requirements.txt'
ENVS = (ROOT / '.venv', ROOT / '.venv-clearframe')


def dependencies():
    """Check installed versions and native imports before starting any workers."""
    pins = dict(line.split('==', 1) for line in REQ.read_text(encoding='utf-8-sig').splitlines()
                if line.strip() and not line.lstrip().startswith('#'))
    try:
        # Check pins before loading extension DLLs, which Windows locks while in use.
        from importlib.metadata import version
        for name, expected in pins.items():
            installed = version(name)
            if installed != expected:
                return f'{name} {installed} -> {expected}'
        import av
        import PIL
        from PIL import ImageTk, Image
        if 'ssim' not in av.filter.filters_available:
            return 'PyAV lacks the SSIM filter'
    except (ImportError, OSError, AttributeError, RuntimeError) as exc:
        return str(exc)
    return ''


def local_env():
    # Never replace an existing folder, follow a junction for installation,
    # or install into a system interpreter via a copied python.exe.
    for directory in ENVS:
        if directory.is_symlink() or directory.is_junction():
            continue
        if not directory.exists():
            return directory
        if (directory / 'pyvenv.cfg').is_file() and Path(sys.prefix).resolve() == directory.resolve():
            return directory
    raise RuntimeError('已有环境不可用。请把源码解压到新的可写目录。 / Extract to a fresh writable folder.')


def prepare():
    folder = local_env()
    exe = folder / 'Scripts' / 'python.exe'
    print(f'正在准备项目环境 / Preparing local environment   {folder}', flush=True)
    if not folder.exists():
        subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-m', 'venv', str(folder)], check=True)
    prefix_check = ('import sys, pathlib; '
                    'sys.exit(0 if sys.prefix != sys.base_prefix and '
                    'pathlib.Path(sys.prefix).resolve() == pathlib.Path(sys.argv[1]).resolve() else 1)')
    subprocess.run([exe, '-I', '-B', '-X', 'utf8', '-c', prefix_check, folder], check=True)
    pip = [exe, '-I', '-B', '-X', 'utf8', '-m', 'pip']
    if subprocess.run(pip + ['--version'], stdout=subprocess.DEVNULL,
                      stderr=subprocess.DEVNULL).returncode:
        subprocess.run([exe, '-I', '-B', '-X', 'utf8', '-m', 'ensurepip', '--upgrade'], check=True)
    print('正在安装 PyAV 和 Pillow，首次运行可能需要联网。 / Installing dependencies…', flush=True)
    env = os.environ.copy()
    for name in ('PIP_USER', 'PIP_TARGET', 'PIP_PREFIX', 'PIP_ROOT'):
        env.pop(name, None)
    subprocess.run(pip + ['install', '--disable-pip-version-check', '--only-binary=:all:',
                          '--no-user', '-r', REQ], check=True, env=env)
    return exe


def main(args):
    os.chdir(ROOT)
    check = '--check' in args
    setup = '--setup' in args
    if check or setup:
        print(f'Python {sys.version.split()[0]}   {sys.executable}', flush=True)
    issue = dependencies()
    if issue:
        print(f'依赖检查 / Dependency check   {issue}', flush=True)
        if check:
            print('双击 Start.cmd 自动安装依赖。 / Run Start.cmd without --check to set up.')
            return 1
        if '--prepared' in args:
            print('依赖仍无法加载，请检查上方错误或使用免安装版。 / Dependency check failed after setup.')
            return 1
        try:
            exe = prepare()
        except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
            print(exc)
            print('安装失败，请检查网络、目录写入权限和 Python 的 venv、pip 组件，然后重试 Start.cmd。')
            print('Setup failed. Check network access, folder permissions, venv and pip, then retry Start.cmd.')
            return 1
        # Reload all native modules in a clean process. Never loop on a failed installation.
        return subprocess.call([exe, '-B', '-X', 'utf8', __file__, '--prepared', *args])

    if check or setup:
        import av
        import PIL
        import ClearFrame
        import engine
        print(f'PyAV {av.__version__}   Pillow {PIL.__version__}   OK')
        if check:
            probe = ClearFrame.probe()
            print(probe)
            return 0 if probe.get('backend') else 1
        return 0
    runpy.run_path(str(ROOT / 'ClearFrame.py'), run_name='__main__')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
