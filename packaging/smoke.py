"""Run with the extracted interpreter, without a developer Python on PATH."""
import ctypes
import json
from pathlib import Path
import subprocess
import sys
import time
import av
from PIL import ImageTk

app = Path(sys.executable).resolve().parents[1]
code = app / 'app'
sys.path.insert(0, str(code))
import ClearFrame
import i18n


def window():
    user = ctypes.windll.user32
    version = Path(__file__).with_name('VERSION').read_text().strip()
    title = i18n.ENGLISH[f'ClearFrame {version}   /   视频压缩与剪辑']
    (code / 'language.json').write_text('"en"')
    assert not user.FindWindowW(None, title)
    subprocess.run([app / 'ClearFrame.exe'], check=True, timeout=10)
    for _ in range(150):
        hwnd = user.FindWindowW(None, title)
        if hwnd and user.IsWindowVisible(hwnd):
            # Give the encoder probe time to finish before closing the GUI.
            time.sleep(4)
            assert user.IsWindowVisible(hwnd)
            user.PostMessageW(hwnd, 0x0010, 0, 0)
            for _ in range(50):
                if not user.IsWindow(hwnd):
                    # Closing the Tk window can precede process and DLL teardown.
                    time.sleep(2)
                    print('ClearFrame.exe opened and closed the main window')
                    return
                time.sleep(.1)
            break
        time.sleep(.1)
    raise RuntimeError('Main window smoke test failed')


def media():
    src = Path.cwd() / '测试 clip.mp4'
    with av.open(str(src), 'w') as mux:
        v = mux.add_stream('mpeg4', rate=12)
        v.width, v.height, v.pix_fmt = 320, 180, 'yuv420p'
        v.codec_context.gop_size = 12
        for i in range(60):
            frame = av.VideoFrame(320, 180, 'yuv420p')
            for j, plane in enumerate(frame.planes):
                plane.update(bytes([128 if j else i + 45]) * plane.buffer_size)
            frame.pts = i
            for packet in v.encode(frame):
                mux.mux(packet)
        for packet in v.encode(None):
            mux.mux(packet)
    assert 'libvmaf' in av.filter.filters_available
    import engine
    from types import SimpleNamespace
    frame = SimpleNamespace(format=SimpleNamespace(name='yuv420p'), color_trc=1,
                            color_primaries=1, color_range=1, rotation=0,
                            interlaced_frame=False, is_corrupt=False,
                            side_data=[av.sidedata.sidedata.Type.SEI_UNREGISTERED])
    engine.guard(frame)
    engine.ff = 'pyav'
    engine.cancel = Path.cwd() / 'cancel'
    result = engine.vmaf(engine.trial_pairs(src, src, (0, 5)), 12., 0.)
    assert result.passes(95), result
    print('Bundled VMAF verified', result)
    cmd = [sys.executable, '-X', 'utf8']
    with subprocess.Popen(cmd + [code / 'preview_worker.py', src, 'en'],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as p:
        assert json.loads(p.stdout.readline())['meta']
        p.stdin.write(b'{"op":"seek","time":1,"seq":1}\n')
        p.stdin.flush()
        header = json.loads(p.stdout.readline())
        assert header['n'] and p.stdout.read(header['n']).startswith(b'\xff\xd8')
        p.communicate(b'{"op":"quit"}\n', timeout=15)
        assert p.returncode == 0
    job = dict(language='en', codec='av1_nvenc', cancel='stop', target=.99, root='output',
               paths=[str(src)], compress=False, trial=False, join=True,
               trims=[[0, 1, 'before'], [3, 4, 'before']])
    out = subprocess.check_output(cmd + [code / 'engine.py'], input=json.dumps(job).encode(), timeout=25)
    events = [json.loads(line) for line in out.splitlines()]
    assert any(e.get('copy_verified') for e in events), events
    assert any(e.get('outcome') == 'completed' for e in events), events
    print('Preview decoded a frame and two clips passed stream verification')


if __name__ == '__main__':
    # Windows temp paths may use an 8.3 alias for the user profile.
    for module in (av, ImageTk, ClearFrame):
        path = Path(module.__file__).resolve()
        assert path.is_relative_to(app), (path, app)
    assert 'ssim' in av.filter.filters_available
    assert Path(ClearFrame.probe()['backend']).samefile(sys.executable)
    assert (code / 'faces.ps1').is_file()
    subprocess.run(['cmd.exe', '/d', '/c', 'Start.cmd', '--check'], cwd=app, check=True, timeout=45)
    import unittest
    suite = unittest.defaultTestLoader.discover(str(Path(__file__).resolve().parents[1] / 'tests'),
                                                pattern='test_portrait.py')
    results = unittest.TextTestRunner(verbosity=2).run(suite)
    assert results.testsRun and results.wasSuccessful() and not results.skipped
    media()
    window()
