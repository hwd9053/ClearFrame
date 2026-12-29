"""Scene selection and continuous-frame VMAF for the single-job media worker."""
import gc
import json
import math
import os
from contextlib import chdir
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
import subprocess
import tempfile


@dataclass(frozen=True)
class Scores:
    mean: float
    p5: float
    worst: float
    at: float

    def passes(self, target):
        return self.mean >= target and self.p5 >= target - 5 and self.worst >= target - 3


def summarize(times, values):
    """Nearest-rank P5 and the weakest full second using actual presentation times."""
    if not times or len(times) != len(values) or not all(map(math.isfinite, values)):
        raise ValueError("Invalid VMAF frame scores")
    if any(a >= b for a, b in zip(times, times[1:])):
        raise ValueError("Non-increasing video timestamps")
    mean = math.fsum(values) / len(values)
    p5 = sorted(values)[math.ceil(len(values) * .05) - 1]
    end = times[-1] + ((times[-1] - times[-2]) if len(times) > 1 else 0)
    worst, at, right, total = math.inf, times[0], 0, 0.
    for left, t in enumerate(times):
        if t + 1 > end + .000001:
            break
        while right < len(times) and times[right] < t + 1 - .000001:
            total += values[right]
            right += 1
        avg = total / (right - left)
        if avg < worst:
            worst, at = avg, t
        total -= values[left]
    return Scores(mean, p5, mean if math.isinf(worst) else worst, at)


def features(a, b, width=160):
    """Two small luma planes. Favour moving, detailed and dim non-blank scenes."""
    n = len(a)
    motion = sum(abs(x-y) for x, y in zip(a, b)) / n
    edges = [abs(x-y) for i, (x, y) in enumerate(zip(a, a[1:]), 1) if i % width]
    edges.extend(abs(x-y) for x, y in zip(a, a[width:]))
    detail = sum(edges) / len(edges)
    # Strong edges also pick up small high-contrast text.
    texture = detail + 80 * sum(d > 48 for d in edges) / len(edges)
    dark = max(0., 115 - sum(a) / n) * min(1., detail / 3)
    return motion, texture, dark


def challenges(probes, regular):
    """Choose disjoint two-second windows. Do not use these for size prediction."""
    selected = []
    for field in range(3):
        for start, rank in sorted(probes, key=lambda x: -x[1][field]):
            if rank[field] < 1:
                break
            if all(start + 2 <= t or start >= t + span for t, span in regular + selected):
                selected.append((start, 2.))
                break
    return selected


def review_plan(duration, regular, extra, strict):
    if duration < 15:
        return [(0., duration)]
    plan = list(regular)
    if strict:
        count = min(30, max(5, math.ceil(duration / 30)))
        plan.extend(((duration-2)*i/(count-1), 2.) for i in range(count))
    # Always keep the exact challenge windows. Avoid near-duplicates elsewhere.
    result = list(extra)
    for start, span in plan:
        if all(abs(t-start) >= 1 for t, _ in result):
            result.append((start, span))
    return sorted(result)


def _native(pairs, fps):
    import av
    graph = av.filter.Graph()
    left = right = metric = sink = None
    try:
        for i, (ref, dis) in enumerate(pairs):
            # Align by index only after the caller has validated the timestamps.
            for frame in (ref, dis):
                frame.time_base = Fraction(1 / fps).limit_denominator(1000000)
                frame.pts = i
            if not i:
                left = graph.add_buffer(template=dis)
                right = graph.add_buffer(template=ref)
                metric = graph.add('libvmaf', 'n_threads=4:log_fmt=json:log_path=scores.json')
                sink = graph.add('buffersink')
                left.link_to(metric, 0, 0)
                right.link_to(metric, 0, 1)
                metric.link_to(sink)
                graph.configure()
            left.push(dis)
            right.push(ref)
            sink.pull()
        if left is not None:
            left.push(None)
            right.push(None)
            try:
                while True:
                    sink.pull()
            except av.error.EOFError:
                pass
    finally:
        # libvmaf writes its JSON when the filter graph is released.
        del left, right, metric, sink, graph
        gc.collect()


def _external(pairs, fps, ffmpeg, check):
    """Pipe already aligned frames to FFmpeg, avoiding a second independent seek."""
    import itertools
    first = next(pairs)
    w, h = first[0].width, first[0].height
    graph = (r'[0:v]split[d][r];[d]select=not(mod(n\,2)),setpts=N*2[dis];'
             r'[r]select=mod(n\,2),setpts=N*2[ref];'
             '[dis][ref]libvmaf=n_threads=4:log_fmt=json:log_path=scores.json')
    args = [ffmpeg, '-v', 'error', '-nostdin', '-f', 'rawvideo', '-pix_fmt', 'yuv420p',
            '-video_size', f'{w}x{h}', '-framerate', str(2*fps), '-i', 'pipe:0',
            '-filter_complex', graph, '-f', 'null', '-']
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)) as proc:
        try:
            for ref, dis in itertools.chain([first], pairs):
                for frame in (dis, ref):
                    if (frame.width, frame.height, frame.format.name) != (w, h, 'yuv420p'):
                        raise ValueError("VMAF requires aligned 8-bit yuv420p frames")
                    for plane in frame.planes:
                        buf = memoryview(plane)
                        stride = plane.line_size
                        if stride == plane.width:
                            proc.stdin.write(buf[:stride * plane.height])
                        else:
                            proc.stdin.write(b''.join(buf[i:i+plane.width] for i in range(0, stride*plane.height, stride)))
            proc.stdin.close()
            while proc.poll() is None:
                check()
                try:
                    proc.wait(timeout=.25)
                except subprocess.TimeoutExpired:
                    pass
            if proc.returncode:
                raise ValueError("FFmpeg libvmaf failed")
        finally:
            if proc.poll() is None:
                proc.kill()


def measure(pairs, fps, backend, origin, check):
    times = []

    def timed():
        for ref, dis in pairs:
            check()
            times.append(ref.time - origin)
            yield ref, dis

    # Relative ASCII log name also works on Windows with a Unicode temp directory.
    # Only the standalone worker changes directory. All input paths are absolute.
    with tempfile.TemporaryDirectory(prefix='cf-vmaf-') as folder, chdir(folder):
        if backend == 'pyav':
            _native(timed(), fps)
        else:
            _external(timed(), fps, backend, check)
        check()
        frames = json.loads(Path('scores.json').read_bytes())['frames']
        if any(row['frameNum'] != i for i, row in enumerate(frames)):
            raise ValueError("Missing VMAF frames")
        return summarize(times, [row['metrics']['vmaf'] for row in frames])
