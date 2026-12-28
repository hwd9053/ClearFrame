"""Generate a silent test pattern and exercise the GPU without touching user videos."""
import av, tempfile,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import engine as e
from fractions import Fraction
def pattern(src,seconds=5,start=0):
    with av.open(str(src),'w') as o:
        v=o.add_stream('h264_nvenc',rate=24,options={'rc':'constqp','qp':'6'})
        v.width,v.height,v.pix_fmt=640,360,'yuv420p'
        for i in range(24*seconds):
            f=av.VideoFrame(640,360,'yuv420p')
            for k,p in enumerate(f.planes):
                line=bytes([16+(j+i*3)%220 for j in range(p.line_size)]) if not k else bytes([128])*p.line_size
                p.update(b''.join(line[(r//6)%100:]+line[:(r//6)%100] for r in range(p.height)))
            f.pts=i+start
            f.time_base=Fraction(1,24)
            for p in v.encode(f): o.mux(p)
        for p in v.encode(None): o.mux(p)
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as folder:
        base=Path(folder)
        src=base/'测试 01.mp4'
        pattern(src,16)
        e.cancel=base/'stop'
        e.codec='av1_nvenc'
        e.ff=None
        info=e.inspect(src)
        print(info)
        for trial in [True,False]:
            print(e.handle(src,base/'out',trial,.985,0))
        assert src.exists()
        try: e.handle(src,base/'out',False,.985,0)
        except e.Skip: print('No overwrite: OK')
        else: raise AssertionError()

        delayed=base/'delayed.mp4'
        pattern(delayed,3,start=48)
        info=e.inspect(delayed)
        assert abs(info[1]-2)<.001
        out=base/'normalized.mp4'
        counts=e.transcode(delayed,out,28,info)
        assert abs(e.verify(delayed,out,counts,info)+2)<.005
        assert counts[0]==72
        print('Delayed start: OK')

        # Lossless export verifies original packet hashes; no transcode in copy_clip.
        cliproot=base/'clips'
        e.copy_clip(delayed,cliproot,(0.,2.,'before'),False,True)
        assert not cliproot.exists()
        e.copy_clip(delayed,cliproot,(0.,2.,'before'),False,False)
        assert len(list(cliproot.glob('*.mp4')))==1
        try:e.copy_clip(delayed,cliproot,(0.,2.,'before'),False,False)
        except e.Skip:pass
        else:raise AssertionError('clip overwrite')
        print('Stream copy: OK')

        # Test the segment planner and direct joining with known independent GOPs.
        with av.open(str(src)) as f:
            keys=[float(e.stamp(p)) for p in f.demux(video=0) if p.is_keyframe and p.pts is not None]
        if len(keys)>1:
            span=min(1.,(keys[1]-keys[0])*.5)
            cuts=[(t,t+span,'before') for t in keys[:2]]
            e.joined_job(src,cliproot,cuts,dict(compress=False,trial=False))
            assert len(list(cliproot.glob('*.mp4')))==2
            print('Multi-clip copy: OK')
