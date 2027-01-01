"""Build and test the Windows x64 archive with CPython 3.13 and VS 2022."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
VERSION = (HERE / 'VERSION').read_text().strip()


def launcher(base):
    vswhere = Path(os.environ['ProgramFiles(x86)']) / 'Microsoft Visual Studio/Installer/vswhere.exe'
    install = subprocess.check_output([
        vswhere, '-latest', '-products', '*', '-requires',
        'Microsoft.VisualStudio.Component.VC.Tools.x86.x64', '-property', 'installationPath'
    ], text=True).strip()
    setup = Path(install) / 'VC/Auxiliary/Build/vcvars64.bat'
    shutil.copy(HERE / 'launcher.cpp', base)
    script = base / 'compile.cmd'
    script.write_text(
        f'@call "{setup}" || exit /b 1\n'
        'cl /nologo /utf-8 /std:c++17 /EHsc /MT /O2 /W4 launcher.cpp /Fe:ClearFrame.exe '
        '/link /SUBSYSTEM:WINDOWS user32.lib\n', encoding='ascii')
    subprocess.run(['cmd.exe', '/d', '/c', 'compile.cmd'], cwd=base, check=True)


def bundle(base):
    launcher(base)
    app = base / 'ClearFrame'
    app.mkdir()
    shutil.move(base / 'ClearFrame.exe', app)
    code = app / 'app'
    code.mkdir()
    for name in ('ClearFrame', 'engine', 'preview', 'preview_worker', 'i18n', 'clocktext', 'mkv_display', 'ui', 'quality', 'timeline', 'portrait'):
        shutil.copy(ROOT / (name + '.py'), code)
    shutil.copy(ROOT / 'faces.ps1', code)
    shutil.copy(HERE / 'Start.cmd', app)
    for name in ('LICENSE', '使用说明.txt'):
        shutil.copy(ROOT / name, app)
    shutil.copy(HERE / 'Readme.txt', app)
    runtime = app / 'runtime'
    runtime.mkdir()
    home = Path(sys.base_prefix)
    for pattern in ('python.exe', 'pythonw.exe', 'python*.dll', 'vcruntime*.dll', 'LICENSE.txt'):
        for path in home.glob(pattern):
            shutil.copy(path, runtime)
    for name in ('DLLs', 'Lib', 'tcl'):
        shutil.copytree(home / name, runtime / name, ignore=shutil.ignore_patterns(
            '__pycache__', '*.pyc', '*.pdb', '*.lib', 'site-packages', 'ensurepip',
            'idlelib', 'venv', 'test', 'tests', 'turtledemo'))
    subprocess.run([sys.executable, '-m', 'pip', 'install', '--no-compile', '--only-binary=:all:',
                    '--require-hashes', '-r', HERE / 'windows.txt', '--target', runtime / 'Lib/site-packages'],
                   check=True)
    return app


def source_package(base):
    """Build from an explicit file list so local settings and footage stay private."""
    name = f'ClearFrame-{VERSION}-Source'
    archive = base / f'{name}-AutoSetup.zip'
    files = (
        'ClearFrame.py',
        'clocktext.py',
        'engine.py',
        'i18n.py',
        'launch.py',
        'mkv_display.py',
        'portrait.py',
        'preview.py',
        'preview_worker.py',
        'quality.py',
        'timeline.py',
        'ui.py',
        'faces.ps1',
        'requirements.txt',
        'Start.cmd',
        'Install.cmd',
        '使用说明.txt',
        'LICENSE',
        'selftest.py',
        'tests/test_case_report.py',
        'tests/test_helpers.py',
        'tests/test_language.py',
        'tests/test_quality.py',
        'tools/case_report.py',
        'tests/test_periodic.py',
        'tests/test_portrait.py',
        'tests/test_timeline.py',
    )
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path in files:
            z.write(ROOT / path, f'{name}/{path}')
    test = base / 'source 测试'
    with zipfile.ZipFile(archive) as z:
        z.extractall(test)
    folder = test / name
    env = os.environ.copy()
    # Prefer a preinstalled 3.14 on hosted Windows runners when available.
    python = Path(sys.executable)
    if env.get('RUNNER_TOOL_CACHE'):
        cache = Path(env['RUNNER_TOOL_CACHE']) / 'Python'
        for candidate in sorted(cache.glob('3.14.*/x64/python.exe'), reverse=True):
            if candidate.is_file():
                python = candidate
                break
    env['PATH'] = str(python.parent) + os.pathsep + env['PATH']
    print('Testing source ZIP with', python, flush=True)
    for script, flag in [('Start.cmd', '--setup'), ('Start.cmd', '--check'), ('Install.cmd', '--check')]:
        subprocess.run(['cmd.exe', '/d', '/c', script, flag], cwd=folder,
                       env=env, check=True, timeout=240)
    return archive


def build():
    if sys.platform != 'win32' or sys.version_info[:2] != (3, 13) or sys.maxsize < 2**32:
        raise RuntimeError('Use 64-bit Windows CPython 3.13 with Tcl/Tk.')
    dist = ROOT / 'dist'
    dist.mkdir(exist_ok=True)
    name = f'ClearFrame-{VERSION}-Windows-x64.zip'
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        app = bundle(base)
        archive = base / name
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for path in sorted(app.rglob('*')):
                if path.is_file():
                    z.write(path, path.relative_to(base))
        test = base / 'portable 测试'
        with zipfile.ZipFile(archive) as z:
            z.extractall(test)
        exe = test / 'ClearFrame/runtime/python.exe'
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('PYTHON', 'TCL_', 'TK_'))}
        env['PATH'] = os.path.expandvars(r'%SystemRoot%\System32;%SystemRoot%')
        subprocess.run([exe, '-I', '-B', '-X', 'utf8', HERE / 'smoke.py'], cwd=test,
                       env=env, check=True, timeout=90)
        source = source_package(base)
        checksums = []
        for item in (archive, source):
            digest = hashlib.sha256(item.read_bytes()).hexdigest()
            print(f'{item.name} ({item.stat().st_size:,} bytes) SHA256 {digest}')
            shutil.copy(item, dist)
            checksums.append(f'{digest}  {item.name}\n')
        (dist / 'SHA256SUMS.txt').write_text(''.join(checksums), encoding='ascii', newline='\n')


if __name__ == '__main__':
    build()
