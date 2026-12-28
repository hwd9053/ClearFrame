"""Local preview: JSON control input, JSON headers and JPEG payloads on stdout."""
import sys, io, json, time, queue, threading, math, ctypes as ct
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from i18n import tr
import av, engine, i18n
from PIL import Image

output_lock=threading.Lock()
def emit(data=b'',**event):
    header=(json.dumps(dict(event,n=len(data)))+'\n').encode('ascii')
    with output_lock:
        sys.stdout.buffer.write(header+data)
        sys.stdout.buffer.flush()

# Use the default Windows audio device, leaving its volume untouched.
class Format(ct.Structure):
    _pack_=2
    _fields_=[('tag',ct.c_ushort),('channels',ct.c_ushort),('rate',ct.c_uint32),
              ('bps',ct.c_uint32),('align',ct.c_ushort),('bits',ct.c_ushort),('extra',ct.c_ushort)]
class Header(ct.Structure):
    _fields_=[('data',ct.c_void_p),('length',ct.c_uint32),('recorded',ct.c_uint32),
              ('user',ct.c_size_t),('flags',ct.c_uint32),('loops',ct.c_uint32),
              ('next',ct.c_void_p),('reserved',ct.c_size_t)]
class Speakers:
    def __init__(self):
        self.mm=ct.windll.winmm
        self.dev=ct.c_void_p()
        self.pending=[]
        fmt=Format(1,2,48000,192000,4,16,0)
        if self.mm.waveOutOpen(ct.byref(self.dev),-1,ct.byref(fmt),0,0,0):
            raise OSError(tr('默认音频设备不可用'))
    def clean(self,all_done=False):
        while self.pending and (all_done or self.pending[0][0].flags&1):
            hdr,buf=self.pending.pop(0)
            self.mm.waveOutUnprepareHeader(self.dev,ct.byref(hdr),ct.sizeof(hdr))
    def submit(self,data):
        self.clean()
        buf=ct.create_string_buffer(data)
        hdr=Header(ct.addressof(buf),len(data))
        args=self.dev,ct.byref(hdr),ct.sizeof(hdr)
        if self.mm.waveOutPrepareHeader(*args):raise OSError(tr('音频缓冲失败'))
        self.pending.append((hdr,buf))
        if self.mm.waveOutWrite(*args):raise OSError(tr('音频播放失败'))
    def close(self):
        self.mm.waveOutReset(self.dev)
        self.clean(True)
        self.mm.waveOutClose(self.dev)

def play_audio(src,start,end,wall,stop,seq):
    device=None
    try:
        with av.open(str(src)) as f:
            a=f.streams.audio[0]
            if start>.2:
                try:f.seek(round((start-.2)*av.time_base),backward=True)
                except (av.error.FFmpegError,ValueError):pass
            device=Speakers()
            convert=av.AudioResampler(format='s16',layout='stereo',rate=48000)
            cursor=0
            length=round((end-start)*48000)
            for frame in f.decode(a):
                if stop.is_set():return
                if frame.time is not None and frame.time>=end:break
                for pcm in convert.resample(frame):
                    if pcm.time is None:continue
                    pos=round((pcm.time-start)*48000)
                    left=max(0,-pos,cursor-pos)
                    right=min(pcm.samples,length-pos)
                    if right<=left:continue
                    if stop.wait(max(0,wall+(pos+left)/48000-time.monotonic()-.10)):return
                    now=round((time.monotonic()-wall)*48000)
                    if now>pos+left+2400:left=max(left,now-pos)
                    if right<=left:continue
                    gap=pos+left-max(cursor,now,0)
                    if gap>0:device.submit(bytes(min(4800,gap)*4))
                    device.submit(bytes(pcm.planes[0])[left*4:right*4])
                    cursor=pos+right
            stop.wait(max(0,wall+cursor/48000-time.monotonic()))
    except Exception as exc:
        if not stop.is_set():emit(audio_error=str(exc),seq=seq)
    finally:
        if device:device.close()

def newest(q,cmd):
    try:q.get_nowait()
    except queue.Empty:pass
    q.put(cmd)

def reader(commands,plans):
    try:
        for line in sys.stdin.buffer:
            cmd=json.loads(line)
            if cmd['op']=='plan':
                newest(plans,cmd)
                continue
            if reader.active:reader.active.set()
            if cmd['op']=='quit':break
            reader.active=threading.Event()
            newest(commands,(cmd,reader.active))
    finally:
        if reader.active:reader.active.set()
        newest(commands,(None,None))
        newest(plans,None)
reader.active=None

def planner(src,plans,base):
    engine.send=lambda **kw:None
    def check():
        if not plans.empty():raise engine.Stop()
    engine.check=check
    cache={}
    while True:
        cmd=plans.get()
        if cmd is None:return
        results=[]
        for trim in cmd['trims']:
            if not plans.empty():break
            if isinstance(trim,str):
                results.append(trim)
                continue
            try:
                key=(*trim,cmd['compress'])
                if key not in cache:
                    a,b,_=engine.cut_plan(src,trim,cmd['compress'])
                    if len(cache)>=512:cache.clear()
                    cache[key]=[float(a-base),float(b-base)]
                results.append(cache[key])
            except engine.Stop:break
            except Exception as exc:results.append(str(exc))
        else:emit(plan=cmd['id'],results=results)

class Viewer:
    def __init__(self,src,f):
        self.src,self.f=src,f
        if not f.streams.video:raise ValueError(tr('文件没有视频轨'))
        self.v=v=f.streams.video[0]
        v.thread_type='AUTO'
        v.thread_count=4
        frame=next(f.decode(v),None)
        if frame is None or frame.pts is None:raise ValueError(tr('无法读取视频首帧'))
        self.base=frame.pts*frame.time_base
        self.duration=engine.picture_duration(f,v,float(self.base))
        self.fps=float(v.average_rate or v.guessed_rate or 25)
        if self.duration<=0:raise ValueError(tr('无法获取视频时长'))
        self.aspect=float(engine.ratio(v))
        self.original=(frame.width,frame.height)
        self.iterator=None
        self.at=None
        emit(meta=True,duration=self.duration,fps=self.fps,audio=bool(f.streams.audio),
             codec=v.name,dimensions=self.original)
    def raster(self,frame,fast=False):
        w,h=frame.width*self.aspect,frame.height
        scale=min(1, (560 if fast else 1024)/w, (320 if fast else 576)/h)
        w,h=max(1,round(w*scale)),max(1,round(h*scale))
        img=frame.reformat(width=w,height=h,format='rgb24',interpolation='FAST_BILINEAR' if fast else 'BILINEAR').to_image()
        if frame.rotation:img=img.rotate(frame.rotation,expand=True)
        buf=io.BytesIO()
        img.save(buf,format='JPEG',quality=80 if fast else 91)
        return buf.getvalue()
    def frames(self,at):
        v=self.v
        target=float(self.base)+at
        try:self.f.seek(math.floor(target/v.time_base),stream=v,backward=True)
        except (av.error.FFmpegError,ValueError):
            self.f.seek(int(target*av.time_base),backward=True)
        for frame in self.f.decode(v):
            if frame.pts is not None:
                t=float(frame.pts*frame.time_base-self.base)
                if t>=-1e-6:yield max(0,t),frame
    def locate(self,t,op,abort):
        if op=='next' and self.at is not None and abs(self.at-t)<1e-6 and self.iterator:
            pair=next(self.iterator,None)
            if pair:return pair
        # Seek slightly before a reverse step so the preceding GOP is available.
        self.iterator=self.frames(max(0,t-(max(.15,2/self.fps) if op=='back' else 0)))
        last=None
        for u,fr in self.iterator:
            if abort.is_set():return None
            if op=='back' and u>=t-1e-6:
                self.iterator=None
                return last or (u,fr)
            if op=='next' and u>t+1e-6:return u,fr
            if op not in ('back','next') and u>=t-.000001:return u,fr
            last=u,fr
        return last
    def execute(self,cmd,abort):
        op,seq=cmd['op'],cmd['seq']
        t=min(max(0,cmd['time']),self.duration)
        pair=self.locate(t,op,abort)
        if abort.is_set():
            self.iterator=None
            return
        if not pair:raise ValueError(tr('无法定位该画面'))
        u,frame=pair
        self.at=u
        if op!='play':
            emit(self.raster(frame,op=='drag'),seq=seq,time=u)
            return
        end=min(self.duration,cmd.get('end',self.duration))
        if u>=end-1e-6:
            emit(seq=seq,ended=True)
            return
        data=self.raster(frame)
        sound=cmd.get('sound') and self.f.streams.audio
        wall=time.monotonic()+(.08 if sound else 0)
        if sound:
            threading.Thread(target=play_audio,args=(self.src,float(self.base)+u,float(self.base)+end,wall,abort,seq),daemon=True).start()
        if abort.wait(max(0,wall-time.monotonic())):return
        emit(data,seq=seq,time=u)
        prev=u
        last_display=time.monotonic()
        for pos,frame in self.iterator:
            if abort.is_set():return
            if pos>=end-1e-6:break
            if pos-prev<1/30-.0001 and pos+1/self.fps<end:continue
            due=wall+pos-u
            if time.monotonic()>due+.08 and time.monotonic()-last_display<.12 and pos+1/self.fps<end:continue
            data=self.raster(frame)
            if abort.wait(max(0,due-time.monotonic())):return
            emit(data,seq=seq,time=pos)
            prev=pos
            last_display=time.monotonic()
        if not abort.wait(min(.35,max(0,wall+end-u-time.monotonic()))):
            emit(seq=seq,ended=True)
        abort.set()

def main():
    commands,plans=queue.Queue(),queue.Queue()
    if len(sys.argv)>2:i18n.set_language(sys.argv[2])
    src=Path(sys.argv[1])
    with av.open(str(src)) as f:
        viewer=Viewer(src,f)
        threading.Thread(target=planner,args=(src,plans,viewer.base),daemon=True).start()
        threading.Thread(target=reader,args=(commands,plans),daemon=True).start()
        while True:
            cmd,event=commands.get()
            if cmd is None:return
            if cmd['op']=='pause':
                viewer.iterator=None
                continue
            try:viewer.execute(cmd,event)
            except Exception as exc:
                event.set()
                emit(seq=cmd['seq'],problem=str(exc))
if __name__=='__main__':
    try:main()
    except Exception as exc:emit(fatal=str(exc))
