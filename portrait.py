"""Local, optional portrait sampling. No face identities, images or embeddings stored."""

from pathlib import Path

import math, os, queue, subprocess, threading, time

from i18n import tr
from timeline import Skip, TimingSkip


class Unavailable(Exception):
    pass


class Detector:
    """Read rectangles from a local Windows Media FaceAnalysis process."""
    def __init__(self, check):
        self.check = check
        self.lines = queue.Queue()
        ps = Path(os.environ.get('SystemRoot','C:/Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
        try:
            code = Path(__file__).with_name('faces.ps1').read_text(encoding='ascii')
            self.proc = subprocess.Popen([str(ps),'-NoProfile','-NonInteractive','-Command',code],
                                         stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        except OSError as err:
            raise Unavailable() from err
        def read():
            try:
                for line in self.proc.stdout:
                    self.lines.put(line.strip())
            finally:
                self.lines.put(None)
        self.reader = threading.Thread(target=read,daemon=True)
        self.reader.start()
        try:
            if self.receive() != b'READY':
                raise Unavailable()
        except BaseException:
            self.close()
            raise

    def receive(self):
        deadline = time.monotonic()+12
        while time.monotonic() < deadline:
            self.check()
            try:
                line=self.lines.get(timeout=.15)
            except queue.Empty:
                continue
            if line is None:
                raise Unavailable()
            return line
        raise Unavailable()

    def __call__(self,frame):
        self.check()
        gray=frame.reformat(width=640,height=360,format='gray')
        plane=gray.planes[0]
        view=memoryview(plane)
        try:
            self.proc.stdin.write(b''.join(view[i*plane.line_size:i*plane.line_size+640] for i in range(360)))
            self.proc.stdin.flush()
            boxes=[tuple(map(int,b.split(b','))) for b in self.receive().split(b';') if b]
        except (OSError,ValueError) as err:
            raise Unavailable() from err
        return sorted((b for b in boxes if len(b)==4 and b[2]>=64 and b[3]>=62),
                      key=lambda b:-b[2])

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
        self.proc.wait()
        self.reader.join(timeout=1)
        self.proc.stdin.close()
        self.proc.stdout.close()


def band(buf,i,s):
    # Two small low-pass stencils at different radii. Identical input yields zero error.
    inner=4*buf[i]+buf[i-1]+buf[i+1]+buf[i-s]+buf[i+s]
    outer=(buf[i-3]+buf[i+3]+buf[i-3*s]+buf[i+3*s]+
           buf[i-2*s-2]+buf[i-2*s+2]+buf[i+2*s-2]+buf[i+2*s+2])
    return inner-outer


def patches(frame,box):
    """Reference-only mask. Exclude clipped pixels, strong edges and flat areas."""
    if frame.format.name!='yuv420p':
        return []
    x,y,w,h=box
    sx,sy=frame.width/640,frame.height/360
    r=min(60,int(.095*min(w*sx,h*sy)))
    if r<10:return []
    Y,U,V=frame.planes
    a,b,c=map(memoryview,(Y,U,V))
    s=Y.line_size
    samples=[]
    for pos in (.27,.73):
        cx,cy=round((x+w*pos)*sx),round((y+.62*h)*sy)
        step=max(2,r//13)
        for dy in range(-r,r,step):
            j=cy+dy
            if not 3<=j<frame.height-3:continue
            for dx in range(-r,r,step):
                k=cx+dx
                if dx*dx+dy*dy>r*r or not 3<=k<frame.width-3:continue
                i=j*s+k
                u=b[(j//2)*U.line_size+k//2]
                v=c[(j//2)*V.line_size+k//2]
                if not (70<u<132 and 130<v<184 and v-u>9 and 36<a[i]<226):continue
                if abs(a[i-3]-a[i+3])+abs(a[i-3*s]-a[i+3*s])>20:continue
                texture=band(a,i,s)
                if abs(texture)<=104:samples.append((j,k,texture))
    if len(samples)<65 or sum(v*v for _,_,v in samples)<16*len(samples):
        return []
    return samples


def measure(frame,samples):
    p=frame.planes[0]
    buf=memoryview(p)
    s=p.line_size
    power=error=cross=0
    for y,x,a in samples:
        b=band(buf,y*s+x,s)
        power+=a*a
        error+=(a-b)**2
        cross+=a*b
    return power,error,cross


def collect(stream,detector,check,fps):
    tracks={}
    last=None
    motion=area=0
    for index,frame in enumerate(stream):
        check()
        if index%max(1,round(fps/5)):continue
        for box in detector(frame)[:2]:
            pixels=patches(frame,box)
            if not pixels:continue
            tracks[round(frame.time*1000000)]=pixels
            area=max(area,box[2])
            if last:
                motion+=min(1,math.hypot(box[0]-last[0],box[1]-last[1])/box[2])
            last=box
            break
    if len(tracks)<3:return None
    return tracks,area,motion


def plan(src,info,occupied,interval,check,progress):
    import av
    dur,first,_,_,fps,_=info
    try:
        detector=Detector(check)
        try:
            with av.open(str(src)) as f:
                v=f.streams.video[0]
                v.thread_type='AUTO'
                v.thread_count=4
                if dur<15:
                    hit=collect(interval(f,first,dur),detector,check,fps)
                    return {(first,dur):hit[0]} if hit else {}
                count=min(160,max(10,math.ceil(dur/55)))
                lead=min(45.,dur*.03)
                tail=min(60.,dur*.03)
                candidates=[]
                for i in range(count):
                    check()
                    t=first+lead+(dur-lead-tail)*i/count
                    if t+2>first+dur:continue
                    progress(tr('查找人物片段  {0}/{1}',i+1,count))
                    try:
                        frame=next(interval(f,t,.25),None)
                    except TimingSkip:
                        continue
                    if frame is None:continue
                    for box in detector(frame)[:2]:
                        points=patches(frame,box)
                        if not points:continue
                        candidates.append((box[2]*min(1,len(points)/180),t))
                        break
                ranked=[]
                for _,t in sorted(candidates,reverse=True)[:12]:
                    check()
                    try:
                        hit=collect(interval(f,t,2.),detector,check,fps)
                    except TimingSkip:
                        continue
                    if hit:
                        tracks,area,motion=hit
                        energy=sum(v*v for pts in tracks.values() for _,_,v in pts)/sum(map(len,tracks.values()))
                        ranked.append((t,tracks,area*min(1,len(tracks)/7),motion,energy))
                chosen={}
                # Look for large faces, motion, fine and low-contrast texture separately.
                for merit in (lambda r:r[2],lambda r:r[2]*(1+r[3]),lambda r:r[2]/math.sqrt(r[4]),
                              lambda r:min(1.,len(r[1])/8)/r[4]):
                    for t,tracks,*_ in sorted(ranked,key=merit,reverse=True):
                        if any(abs(t-a)<min(20.,dur*.08) for a,n in chosen):continue
                        overlap=next(((a,n) for a,n in occupied if a<=t and a+n>=t+2),None)
                        chosen.setdefault(overlap or (t,2.),{}).update(tracks)
                        break
                return chosen
        finally:
            detector.close()
    except Unavailable:
        return None


class Texture:
    def __init__(self,tracks):
        self.tracks=tracks
        self.seen=set()
        self.power=self.error=self.cross=0

    def pairs(self,pairs):
        try:
            for ref,dis in pairs:
                key=round(ref.time*1000000)
                if key in self.tracks and key not in self.seen:
                    if dis.format.name!='yuv420p' or (ref.width,ref.height)!=(dis.width,dis.height):
                        raise Skip(tr('人物细节复核格式不匹配'))
                    p,e,c=measure(dis,self.tracks[key])
                    self.power+=p
                    self.error+=e
                    self.cross+=c
                    self.seen.add(key)
                yield ref,dis
        finally:
            pairs.close()

    def result(self):
        if len(self.seen)!=len(self.tracks) or self.power<=0:
            raise Skip(tr('人物片段复核帧未对齐'))
        return math.sqrt(self.error/self.power),self.cross/self.power


class Limits:
    """Compare each scene with its own better-quality anchor, not another face."""
    def __init__(self, tracks, target, cap):
        self.tracks=tracks or {}
        self.level=min(cap, max(14, min(32, 28 + 96 - round(target))))
        self.limits={}
        self.checked={}
        self.origin=0.

    def set_reference(self, segment, result):
        error,gain=result
        self.limits[segment]=(error*1.03,gain-.03)

    def passes(self, segment, result):
        if segment not in self.tracks:
            return True
        err,gain=self.limits[segment]
        return result[0]<=err and result[1]>=gain

    def text(self, results):
        return ' | '.join(f'{seg[0]-self.origin:.2f}s  {err:.3f} / {gain:.3f}' for seg,(err,gain) in results.items())
