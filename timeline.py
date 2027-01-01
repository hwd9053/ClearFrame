"""Conservative PTS repair on decoded video only. Never retime audio or remuxed cuts."""
from i18n import tr


class Skip(Exception):
    pass


class TimingSkip(Skip):
    def __init__(self, message, left, right):
        super().__init__(message)
        self.left = left
        self.right = right


class TimingLog:
    def __init__(self, origin, emit):
        self.origin = origin
        self.emit = emit
        self.events = {}
        self.replacements = []
        self.full_repairs = {}

    def note(self, segment, index, prev, raw, base, fixed, reason):
        # Key by source position, not by the number of CQ probes or verification passes.
        key = (prev * base, raw * base)
        at, actual = (float(t) - self.origin for t in key)
        stage = tr('样片 @ {0:.3f}s', segment[0]-self.origin) if segment else tr('正式编码')
        kind = tr('重复') if prev == raw else tr('倒退') if prev > raw else tr('片尾间隔过短')
        action = tr('修复为 {0:.6f}s', float(fixed*base)-self.origin) if fixed is not None else reason
        detail = tr('{0} #{1} {2}  {3:.6f}s → {4:.6f}s  {5}', stage,index,kind,at,actual,action)
        if fixed is not None and not segment:
            self.full_repairs[(prev, raw)] = fixed
        if self.events.get(key) == detail:
            return
        self.events[key] = detail
        if fixed is None or segment or len(self.full_repairs) <= 8 or len(self.full_repairs)%100 == 0:
            self.flush()

    def flush(self):
        if not self.events:
            return
        details = list(self.events.values())
        if len(details)>64:
            details = details[:60]+[tr('另有 {0} 处，已计入总数',len(details)-64)]+details[-4:]
        self.emit(pts_count=len(self.events), pts_full=len(self.full_repairs),
                  pts_details=' | '.join(details))

    def replace(self, old, new):
        self.replacements.append(f'{old-self.origin:.3f}s → {new-self.origin:.3f}s')
        self.emit(pts_retests=' | '.join(self.replacements))


def repair(frames, fps, segment=None, log=None, bounds=None):
    """Normalize in decode order *before* selecting a half-open range.

    Keep only a few frames of lookahead. Never use packet order or change
    the time base. Consumers are free to rewrite the frames after yield.
    """
    from collections import deque
    it = iter(frames)
    pending = deque()
    def peek(n):
        while len(pending) < n:
            item = next(it, None)
            if item is None:
                return None
            pending.append(item)
        return pending[n-1]

    begin, end = (-float('inf'), float('inf')) if bounds is None else (bounds[0]-1e-6, sum(bounds)-1e-6)
    previous = base = last_fix = None
    fixes = index = stable = 0
    while True:
        frame = pending.popleft() if pending else next(it, None)
        if frame is None:
            break
        raw = frame.pts
        if raw is None or not frame.time_base:
            raise Skip(tr('视频时间戳缺失'))
        if base is None:
            base = frame.time_base
            tick = float(base)
            step = 1 / (fps * tick)
        elif frame.time_base != base:
            raise Skip(tr('视频时基变化'))

        delta = None if previous is None else raw - previous
        # A very short penultimate frame can be the same defect at EOF.
        # Require a normal declared duration and six stable preceding intervals.
        tail = (delta is not None and 0 < delta < .025*step and stable >= 6
                and abs((getattr(frame,'duration',0) or 0)-step) <= .05*step)
        if delta is not None and (delta <= 0 or tail):
            right = peek(1)
            gap = None
            if right is not None and right.time_base == base and right.pts is not None:
                gap = right.pts - previous
            bracket = gap is not None and gap >= 2 and 1.90*step <= gap <= 2.10*step
            # Do not convert a positive VFR interval based on a sample ending.
            if tail:
                tail = (bracket and peek(2) is None and not getattr(right,'is_corrupt',False)
                        and abs((right.duration or 0)-step) <= .05*step)
            if delta <= 0 or tail:
                key = (getattr(frame,'key_frame',False) and stable >= 2 and bracket
                       and (delta == 0 or 1.90*step <= -delta <= 2.10*step)
                       and not getattr(frame,'is_corrupt',False)
                       and not getattr(right,'is_corrupt',False))
                if key:
                    after = peek(2)
                    key = (after is not None and after.time_base == base and after.pts is not None
                           and abs(after.pts-right.pts-step) <= .10*step
                           and not getattr(after,'is_corrupt',False))
                fixed = None
                reason = ''
                if not key and -delta > min(.25*step, .010/tick):
                    reason = tr('倒退过大')
                elif ((not tail and last_fix is not None and (previous-last_fix)*base < 1)
                      or (not key and not tail and fixes >= 64)):
                    reason = tr('异常过于频繁')
                elif gap is None:
                    reason = tr('缺少可靠的后帧')
                elif gap < 2 or not .75*step <= gap <= 2.5*step:
                    reason = tr('相邻帧间隔异常')
                else:
                    fixed = previous + gap//2
                # Preroll must not contaminate the log or abort unrelated clips.
                relevant = (begin <= fixed*tick < end if fixed is not None else
                            previous*tick < end and max(raw,previous)*tick >= begin)
                if relevant and log:
                    log.note(segment, index+1, previous, raw, base, fixed, reason)
                if fixed is None and relevant:
                    raise TimingSkip(tr('时间戳异常 @ {0:.3f}s · {1}',
                                        raw*tick-(log.origin if log else 0), reason),
                                     raw*tick, previous*tick)
                if fixed is not None:
                    frame.pts = fixed
                    frame.duration = right.pts - fixed
                    if relevant:
                        last_fix = fixed
                        if not key and not tail:
                            fixes += 1

        pts = frame.pts
        if previous is not None and abs(pts-previous-step) <= .10*step:
            stable += 1
        else:
            stable = 0
        previous = pts
        if begin <= pts*tick < end:
            index += 1
            yield frame


def nearby(segment, segments, first, duration):
    """Bound retries and never count a duplicate/overlapping window as another sample."""
    start, length = segment
    # A short video may have no free slot. Allow a partial overlap with the
    # discarded window only. The caller also excludes the offending timestamps.
    for delta in (-1, 1, -2, 2, -.5, .5, -.75, .75, -.25, .25):
        candidate = start + delta*length
        if candidate < first or candidate+length > first+duration+1e-6:
            continue
        if all(candidate+length <= t+1e-6 or candidate >= t+n-1e-6
               for t,n in segments if (t,n)!=segment):
            yield candidate, length
