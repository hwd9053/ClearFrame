"""ClearFrame • local QSV / NVENC worker. stdin: JSON job, stdout: JSON events."""
import csv, json, os, re, shutil, subprocess, sys, tempfile, time, uuid
from fractions import Fraction
from pathlib import Path
from itertools import zip_longest
import av, hashlib
sys.path.insert(0,str(Path(__file__).resolve().parent))
from i18n import tr
import i18n
import quality

import portrait
smart=False
portrait_mode=False
preset='p6'
temporal=False
from clocktext import clock

EXT = {'.mp4','.mkv','.mov','.m4v','.avi','.webm','.mts','.ts','.m2ts','.flv','.wmv','.mpg','.mpeg'}
from timeline import Skip, TimingSkip, TimingLog, repair, nearby
class Stop(Exception): pass

def send(**event):
    print(json.dumps(event, ensure_ascii=True),flush=True)

def check():
    if cancel.exists(): raise Stop()

def progress(state):
    send(state=state)

def enc_params(cq,encoder):
    if encoder.endswith('_qsv'):
        return dict(preset='slow',global_quality=str(cq),b='0')
    opts=dict(preset=preset,tune='hq',rc='vbr',cq=str(cq),b='0')
    if temporal:opts['temporal-aq']='1'
    return opts

def test(codec):
    e=av.CodecContext.create(codec,'w')
    e.width,e.height,e.pix_fmt=640,360,('nv12' if codec.endswith('_qsv') else 'yuv420p')
    e.time_base=Fraction(1,30)
    e.framerate=Fraction(30)
    e.options=enc_params(22,codec)
    e.open()
    if temporal and codec.endswith('_nvenc') and 'temporal-aq' in e.options:
        raise RuntimeError(tr('当前编码器不支持时间 AQ'))
    if not e.encode(av.VideoFrame(640,360,e.pix_fmt))+e.encode(None):
        raise RuntimeError(tr('没有编码输出'))

def ratio(v):
    # Use FFmpeg's stream SAR, which includes container display metadata.
    r=v.sample_aspect_ratio
    if r is None or r==0:r=v.codec_context.sample_aspect_ratio
    if r is None or r==0:return Fraction(1)
    if r<0:raise Skip(tr('无效的像素宽高比'))
    return Fraction(r)

def ratio_text(r):
    return f'{r.numerator}:{r.denominator}'

def geometry(v):
    sar=ratio(v)
    return (v.width,v.height,sar,Fraction(v.width,v.height)*sar)

def check_geometry(vin,vout,stage):
    expected,actual=geometry(vin),geometry(vout)
    if expected[:2]!=actual[:2]:raise Skip(stage+tr('分辨率不符'))
    if expected[2:]!=actual[2:]:
        raise Skip(tr('{0} SAR {1} 与原片 {2} 不符，未保存，请换封装或编码器', stage, ratio_text(actual[2]), ratio_text(expected[2])))
    return actual

def stamp(pkt):
    pts=pkt.pts if pkt.pts is not None else pkt.dts
    if pts is None or pkt.time_base is None:raise Skip(tr('附属轨道时间戳缺失'))
    return pts*pkt.time_base

def audible_start(pkt):
    t=stamp(pkt)
    if pkt.stream.type=='audio' and pkt.stream.sample_rate:
        sd=pkt.get_sidedata('skip_samples')
        if sd:
            t+=Fraction(int.from_bytes(bytes(sd)[:4],'little'),pkt.stream.sample_rate)
    return t

def chapter_time(ch,key):
    return ch[key]*ch['time_base']

def chapter_shift(ch,origin):
    shift=round(origin/ch['time_base'])
    return dict(ch,start=ch['start']-shift,end=ch['end']-shift)

def picture_duration(f,v,first):
    if v.duration:return float(v.duration*v.time_base)
    duration=(f.duration or 0)/av.time_base
    if 'matroska' in f.format.name:
        # Matroska DURATION is commonly an end timestamp, not an elapsed span.
        tag=v.metadata.get('DURATION','')
        if re.fullmatch(r'\d+:\d\d:\d\d(?:\.\d+)?',tag):
            hh,mm,ss=tag.split(':')
            end=int(hh)*3600+int(mm)*60+float(ss)
            if end>first and abs(duration-end)<max(60,duration*.1):return end-first
        if duration>first:return duration-first
    return duration

def inspect(src):
    with av.open(str(src)) as f:
        if len(f.streams.video)!=1 or any(s.type not in ('video','audio','subtitle','attachment') for s in f.streams):
            raise Skip(tr('多视频、封面或特殊数据轨，留待人工处理'))
        v=f.streams.video[0]
        if v.disposition & av.stream.Disposition.attached_pic: raise Skip(tr('封面轨'))
        if v.width%2 or v.height%2 or min(v.width,v.height)<144: raise Skip(tr('尺寸不适合硬件编码'))
        _,_,sar,dar=geometry(v)
        send(sar=ratio_text(sar),dar=ratio_text(dar))
        starts={}
        frame=None
        for pkt in f.demux():
            check()
            if pkt.stream.index==v.index:
                decoded=pkt.decode()
                if decoded:
                    frame=decoded[0]
                    break
            elif pkt.size and pkt.stream.type in ('audio','subtitle') and pkt.stream.index not in starts:
                starts[pkt.stream.index]=audible_start(pkt)
        if frame is None or frame.time is None: raise Skip(tr('无法定位首帧'))
        guard(frame)
        first=frame.pts*frame.time_base
        duration=picture_duration(f,v,float(first))
        if duration<1 or not v.average_rate or v.average_rate>240: raise Skip(tr('时长或帧率异常 / 不足 1 秒'))
        for s in f.streams.audio:
            if s.start_time is not None:starts.setdefault(s.index,s.start_time*s.time_base)
        origin=min([first,*starts.values(),*(chapter_time(c,'start') for c in f.chapters())])
        send(video_start=round(float(first),6),timeline_shift=round(float(-origin),6))
        abr=sum(s.bit_rate or 192000 for s in f.streams.audio)
        return duration,float(first),abr,f'{v.name}  {v.width}×{v.height}',float(v.average_rate),origin

def guard(frame):
    if frame.format.name!='yuv420p' or frame.color_trc in (16,18) or frame.color_primaries==9 or frame.color_range==2:
        raise Skip(tr('HDR、广色域、全范围、10 位或特殊像素格式'))
    if frame.rotation or frame.interlaced_frame or frame.is_corrupt:
        raise Skip(tr('旋转、隔行或损坏的画面'))
    # PyAV 18 iterates side-data type keys. Older versions may yield SideData.
    for entry in frame.side_data:
        kind=getattr(entry,'type',entry)
        if any(x in str(kind) for x in ('DOVI','HDR','MASTERING','CONTENT_LIGHT')):
            raise Skip(tr('检测到 HDR 元数据'))

def seek(f,v,start):
    if start>0 and (v.start_time is None or start>float(v.start_time*v.time_base)+.000001):f.seek(int(start/v.time_base),stream=v,backward=True)

def transcode(src,out,cq,info,segment=None,cut=None,timing=None):
    if out.exists() or src.resolve()==out.resolve():raise Skip(tr('临时目标已存在'))
    try:
        count,packets,w,h,sar,edges=_encode(src,out,cq,info,segment,cut,timing)
    finally:
        if timing and not segment:timing.flush()
    if sar!=1 and out.suffix.lower()=='.mkv':
        # Some encoders emit square-pixel AV1 even when given an explicit SAR.
        # Set the Matroska display fields on this new scratch file, before validation.
        import runpy
        helper=runpy.run_path(str(Path(__file__).resolve().with_name('mkv_display.py')))
        try:helper['set_display'](out,w,h,sar)
        except helper['LayoutError'] as exc:
            raise Skip(tr('无法精确保留 MKV 显示比例，请尝试 MP4 · ')+str(exc)) from exc
    return count,packets,edges

def _encode(src,out,cq,info,segment=None,cut=None,timing=None):
    dur,first,_,_,fps,origin=info
    begin,length=segment or (first,dur)
    mp4=out.suffix.lower()=='.mp4'
    with av.open(str(src)) as f, av.open(str(out),'w',format='mp4' if mp4 else 'matroska') as dest:
        vin=f.streams.video[0]
        vin.thread_type='AUTO'
        vin.thread_count=4
        if segment: seek(f,vin,begin-PREROLL)
        elif cut:cut_seek(f,vin,cut[0])
        vo=dest.add_stream(codec,rate=vin.average_rate,options=enc_params(cq,codec))
        if mp4 and codec.startswith('hevc'): vo.codec_context.codec_tag='hvc1'
        vo.width,vo.height=vin.width,vin.height
        sar=ratio(vin)
        if sar!=1:vo.codec_context.sample_aspect_ratio=sar
        initial_codec_sar=None
        vo.pix_fmt='nv12' if codec.endswith('_qsv') else 'yuv420p'
        vo.codec_context.time_base=vin.time_base
        vo.codec_context.gop_size=max(12,round(fps*4))
        for attr in ('colorspace','color_primaries','color_trc','color_range'):
            setattr(vo.codec_context,attr,getattr(vin.codec_context,attr))
        copies={}
        if not segment:
            dest.metadata.update(f.metadata)
            vo.metadata.update(vin.metadata)
            vo.disposition=vin.disposition
            chapters=trim_chapters(f.chapters(),*cut) if cut else [chapter_shift(ch,origin) for ch in f.chapters()]
            if chapters:dest.set_chapters(chapters)
            for s in f.streams:
                if s.index==vin.index: continue
                t=dest.add_stream_from_template(s)
                t.metadata.update(s.metadata)
                t.disposition=s.disposition
                copies[s.index]=t
        count=0
        packets=0
        edges={}
        shifts={}
        anchor=None
        tick=0
        def selected():
            nonlocal packets
            for packet in f.demux(*([vin] if segment else list(f.streams))):
                check()
                if packet.stream.index!=vin.index:
                    if packet.size:
                        if packet.pts is None and packet.dts is None: raise Skip(tr('附属轨道时间戳缺失'))
                        if cut and not trim_aux(packet,*cut):continue
                        new_stream=copies[packet.stream.index]
                        if packet.stream.type in ('audio','subtitle'):
                            key=new_stream.index
                            if key not in edges:
                                audible=audible_start(packet)
                                # Matroska re-applies AAC priming at a new stream boundary.
                                # Check the effective first sample, and the unmodified last PTS.
                                if cut and not mp4 and packet.stream.name=='aac' and packet.stream.codec_context.delay:
                                    audible=stamp(packet)+Fraction(packet.stream.codec_context.delay,packet.stream.sample_rate)
                                edges[key]=[packet.stream.type,audible,stamp(packet),stamp(packet)]
                                shifts[key]=round(origin/packet.time_base)
                            edges[key][3]=stamp(packet)
                            delta=shifts[key]
                            if packet.pts is not None:packet.pts-=delta
                            if packet.dts is not None:packet.dts-=delta
                        packet.stream=new_stream
                        dest.mux(packet)
                        packets+=1
                    continue
                for frame in packet.decode():
                    if frame.pts is None: raise Skip(tr('视频时间戳缺失'))
                    t=frame.time
                    if (segment or cut) and t>begin+length+PREROLL:
                        if segment or t>begin+length+2:return
                        continue
                    yield frame

        bounds=(begin,length) if segment or cut else None
        for frame in repair(selected(),fps,segment,timing,bounds):
            t=frame.time
            guard(frame)
            stream_sar=vin.codec_context.sample_aspect_ratio
            if stream_sar:
                if initial_codec_sar is not None and stream_sar!=initial_codec_sar:
                    raise Skip(tr('编码过程中像素比例发生变化，未保存'))
                initial_codec_sar=stream_sar
            if (frame.width,frame.height)!=(vo.width,vo.height): raise Skip(tr('分辨率发生变化'))
            if anchor is None: anchor=frame.pts if segment else round(origin/frame.time_base)
            frame.pts-=anchor
            frame.pict_type=0
            for p in vo.encode(frame): dest.mux(p)
            count+=1
            if not segment and time.monotonic()>tick:
                progress(tr('整片编码  {0:.1f}%', min(100, (t - first) / dur * 100)))
                tick=time.monotonic()+.5
        if count<1: raise Skip(tr('没有可编码帧'))
        for p in vo.encode(None): dest.mux(p)
        return count,packets,vin.width,vin.height,sar,edges

PREROLL = .5

def decoded_window(f,start,length):
    v=f.streams.video[0]
    for frame in f.decode(v):
        check()
        if frame.time is None:raise Skip(tr('视频时间戳缺失'))
        if frame.time>start+length+PREROLL:break
        yield frame

def frames(f,start,length):
    v=f.streams.video[0]
    v.thread_type='AUTO'
    v.thread_count=4
    seek(f,v,start-PREROLL)
    yield from repair(decoded_window(f,start,length),float(v.average_rate),bounds=(start,length))

def all_frames(container,expected_aux):
    # Count the copied tracks as we decode. No second read of the entire container.
    aux=0
    for packet in container.demux():
        if packet.stream.type=='video':
            yield from packet.decode()
        elif packet.size:
            aux+=1
    if aux!=expected_aux: raise Skip(tr('音频或字幕包数量不符'))

def compare(src,out,info,segment=None,shots=None,expected_aux=None,ssim=False):
    """Frame alignment, decoded length and sampled SSIM. Both clips decode to EOF."""
    dur,first,_,_,fps,origin=info
    begin,length=segment or (first,dur)
    with av.open(str(src)) as left,av.open(str(out)) as right:
        check_geometry(left.streams.video[0],right.streams.video[0],tr('样片') if segment else tr('成片'))
        if not segment:
            left.streams.video[0].thread_type='AUTO'
            left.streams.video[0].thread_count=4
        ref=frames(left,begin,length) if segment else repair(left.decode(video=0),fps)
        right.streams.video[0].thread_type='AUTO'
        right.streams.video[0].thread_count=4
        scores=[]
        step=max(1,round(fps/(8 if segment or dur<15 else 2)))
        graph=None
        tick=0
        decoded=right.decode(video=0) if expected_aux is None else all_frames(right,expected_aux)
        aligned=False
        last_out=None
        for n,(a,b) in enumerate(zip_longest(ref,decoded)):
            check()
            if a is None or b is None or b.is_corrupt or b.time is None: raise Skip(tr('解码帧数或完整性不符'))
            if last_out is not None and b.time<=last_out:raise Skip(tr('成片时间戳未递增'))
            last_out=b.time
            if n==0:
                offset=b.time-a.time
                if not segment and abs(offset+float(origin))>.15: raise Skip(tr('时间轴偏移过大'))
            if abs(b.time-a.time-offset)>.005: raise Skip(tr('帧时间戳不匹配'))
            if n%step: continue
            if not segment and time.monotonic()>tick:
                progress(tr('复核帧数与画质  {0:.1f}%', min(100, (a.time - first) / dur * 100)))
                tick=time.monotonic()+.5
            aligned=True
            if ff and not ssim and not shots:continue
            if shots and a.time>=begin+length*.5:
                a.to_image().save(str(shots)+tr('_A_原帧.png'))
                b.to_image().save(str(shots)+tr('_B_压缩.png'))
                shots=None
            if ff and not ssim:continue
            for frame in (a,b):
                frame.time_base=Fraction(1,1000)
                frame.pts=n
            if graph is None:
                graph=av.filter.Graph()
                l=graph.add_buffer(template=a)
                r=graph.add_buffer(template=b)
                s=graph.add('ssim')
                sink=graph.add('buffersink')
                l.link_to(s,0,0)
                r.link_to(s,0,1)
                s.link_to(sink)
                graph.configure()
            l.push(a)
            r.push(b)
            scores.append(float(sink.pull().metadata['lavfi.ssim.All']))
        if ff and not ssim and aligned:return None
        if not scores: raise Skip(tr('没有有效评分'))
        return sum(scores)/len(scores)

def luma(frame):
    small=frame.reformat(width=160,height=90,format='gray')
    plane=small.planes[0]
    buf=memoryview(plane)
    return b''.join(buf[j*plane.line_size:j*plane.line_size+160] for j in range(90))

def scene_plan(src,info,regular):
    dur,first=info[:2]
    if dur<15:return []
    count=min(24,max(8,int(dur/30)))
    probes=[]
    with av.open(str(src)) as f:
        v=f.streams.video[0]
        v.thread_type='AUTO'
        v.thread_count=4
        for i in range(count):
            check()
            start=first+(dur-2)*i/(count-1)
            if any(start<t+span and t<start+2 for t,span in regular):continue
            progress(tr('分析运动、纹理与暗部 {0}/{1}',i+1,count))
            images=[]
            try:
                for frame in source_interval(f,start+.75,.5):
                    if images and frame.time<start+1:continue
                    images.append(luma(frame))
                    if len(images)==2:break
            except TimingSkip:
                # Ranking is advisory. Preserve this candidate so the actual
                # probe can report the problem and choose a substitute.
                images=[]
                for frame in interval(f,start+.75,.5,False):
                    if images and frame.time<start+1:continue
                    images.append(luma(frame))
                    if len(images)==2:break
            if len(images)==2:probes.append((start,quality.features(*images)))
    return quality.challenges(probes,regular)


def trial_pairs(src,out,seg):
    with av.open(str(src)) as a,av.open(str(out)) as b:
        check_geometry(a.streams.video[0],b.streams.video[0],tr('样片'))
        source=frames(a,*seg)
        last_out=None
        for i,(ref,dis) in enumerate(zip_longest(source,b.decode(video=0))):
            check()
            if ref is None or dis is None or dis.is_corrupt or dis.time is None or ref.time is None:
                raise Skip(tr('解码帧数或完整性不符'))
            if last_out is not None and dis.time<=last_out:raise Skip(tr('成片时间戳未递增'))
            last_out=dis.time
            if not i:offset=dis.time-ref.time
            if abs(dis.time-ref.time-offset)>.005:raise Skip(tr('帧时间戳不匹配'))
            yield ref,dis


def review_pairs(a,b,start,length,offset,fps):
    right=interval(b,start+offset-.012,length+.024,False)
    dst=next(right,None)
    last=None
    try:
        for ref in source_interval(a,start,length):
            if ref.is_corrupt:raise Skip(tr('抽查帧损坏或没有时间戳'))
            t=ref.time
            while dst is not None and dst.time<t+offset-.005:
                if last is not None:raise Skip(tr('抽查范围内有额外帧'))
                dst=next(right,None)
            if dst is None or abs(dst.time-t-offset)>.005:raise Skip(tr('抽查时间轴未对齐'))
            if last is None and t-start>max(.2,2/fps):raise Skip(tr('抽查起点不完整'))
            last=t
            yield ref,dst
            dst=next(right,None)
        if last is None or start+length-last>max(.2,2/fps):
            raise Skip(tr('片段不完整'))
        if dst is not None and dst.time<start+length+offset-.005:
            raise Skip(tr('抽查范围内有额外帧'))
    finally:right.close()


def vmaf(pairs,fps,origin):
    try:
        return quality.measure(pairs,fps,ff,origin,check)
    except (ValueError,KeyError,TypeError,StopIteration,OSError,av.error.FFmpegError) as exc:
        raise Skip(tr('VMAF 计算失败 ')+str(exc)[:160]) from exc
    finally:pairs.close()


def diagnostics(results,phase):
    low=min(results,key=lambda x:x.worst)
    p5=min(x.p5 for x in results)
    return {phase+'_p5':round(p5,4),phase+'_worst':round(low.worst,4),phase+'_at':round(low.at,3)}


def vmaf_review(src,out,info,offset,extra,target,origin,strict,faces=None):
    dur,first,_,_,fps,_=info
    plan=quality.review_plan(dur,windows(dur),[(t-first,n) for t,n in extra],strict)
    face_windows={(t-first,n):(t,n) for t,n in faces.tracks} if faces else {}
    plan=sorted(set(plan).union(face_windows))
    measured={}
    results=[]
    with av.open(str(src)) as a,av.open(str(out)) as b:
        for f in (a,b):
            f.streams.video[0].thread_type='AUTO'
            f.streams.video[0].thread_count=4
        for pos,length in plan:
            check()
            progress(tr('连续帧 VMAF  {0}/{1}',len(results)+1,len(plan)))
            pairs=review_pairs(a,b,first+pos,length,offset,fps)
            seg=face_windows.get((pos,length))
            if seg is not None:
                meter=portrait.Texture(faces.tracks[seg])
                score=vmaf(meter.pairs(pairs),fps,origin)
                measured[seg]=meter.result()
                send(face_review=faces.text(measured))
                if not faces.passes(seg,measured[seg]):
                    raise Skip(tr('成片人物纹理未达标 @ {0:.2f}s',first+pos-origin))
            else:
                score=vmaf(pairs,fps,origin)
            results.append(score)
            send(review_samples=' | '.join(f'{tm+first-origin:.2f}s {s.mean:.4f}' for (tm,_),s in zip(plan,results)),
                 **diagnostics(results,'review'))
            if smart and not score.passes(target):
                send(score=round(score.mean,5),score_origin=tr('未达标片段均分'))
                raise Skip(tr('局部画质未达标 · {0:.2f}s  VMAF {1:.2f} / P5 {2:.2f} / 1s {3:.2f}',
                              score.at,score.mean,score.p5,score.worst))
    send(score_origin=tr('成片分段均分'))
    return sum(x.mean for x in results)/len(results)


def verify_sync(out,edges,first,offset):
    # Compare the first and last packet of each copied track against video time.
    # Seek near each boundary instead of scanning the entire output again.
    if not edges:
        send(sync_result=tr('无音频或字幕时间戳需核对'))
        return
    notes=[]
    worst=0.
    with av.open(str(out)) as f:
        v=f.streams.video[0]
        for index,(kind,effective,raw,last) in edges.items():
            check()
            stream=f.streams[index]
            name=(tr('音轨') if kind=='audio' else tr('字幕'))+str(index)
            if stream.type!=kind:raise Skip(name+tr(' 顺序异常'))
            for head,original in ((True,raw),(False,last)):
                aim=float(original)+offset
                if not head and last==raw:continue
                # Read from the beginning for early starts (including AAC priming).
                if head and aim<3:
                    with av.open(str(out)) as initial:
                        for pkt in initial.demux(initial.streams[index]):
                            check()
                            if pkt.size:
                                hit=float(audible_start(pkt))
                                break
                        else:raise Skip(name+tr(' 没有数据'))
                else:
                    try:f.seek(max(0,int((aim-1.)/v.time_base)),stream=v,backward=True)
                    except (ValueError,av.error.FFmpegError):raise Skip(name+tr(' 无法定位轨道边界'))
                    hit=None
                    for pkt in f.demux():
                        check()
                        if not pkt.size:continue
                        if pkt.stream.type=='video' and pkt.pts is not None and float(pkt.pts*pkt.time_base)>aim+2:break
                        if pkt.stream.index!=index:continue
                        hit=float(audible_start(pkt) if head else stamp(pkt))
                        if head or hit>aim+.005:break
                    if hit is None:raise Skip(name+tr(' 无法复核首尾时间戳'))
                diff=hit-float(effective if head else last)-offset
                worst=max(worst,abs(diff))
                boundary=tr('起点') if head else tr('尾点')
                if abs(diff)>.005:raise Skip(tr('{0} {1}相对视频变化 {2:+.1f} ms', name, boundary, diff * 1000))
            notes.append(f'{name} {1000*(float(effective)-first):+.1f} ms')
    send(sync_result=' / '.join(notes),sync_error_ms=round(worst*1000,3))

def verify(src,out,counts,info):
    with av.open(str(src)) as a, av.open(str(out)) as b:
        fmt='mp4' if out.suffix.lower()=='.mp4' else 'matroska'
        if fmt not in b.format.name.split(','): raise Skip(tr('实际封装格式与目标不符'))
        def tracks(f):
            return sorted((s.type,s.name) for s in f.streams if s.type!='video')
        if tracks(a)!=tracks(b) or len(a.chapters())!=len(b.chapters()): raise Skip(tr('轨道或章节不符'))
        def span(file):
            elapsed=(file.duration or 0)/av.time_base
            if 'matroska' in file.format.name: elapsed-=(file.start_time or 0)/av.time_base
            return elapsed
        if a.duration and b.duration and abs(span(a)-span(b))>.5:raise Skip(tr('归一化后时长相差超过 0.5 秒'))
        if b.streams.video[0].name not in ('av1','libdav1d','libaom-av1','hevc'): raise Skip(tr('编码格式错误'))
        if len(b.streams.video)!=1: raise Skip(tr('视频轨数量异常'))
        vin,vout=a.streams.video[0],b.streams.video[0]
        _,_,sar,dar=check_geometry(vin,vout,tr('成片'))
        send(out_sar=ratio_text(sar),out_dar=ratio_text(dar))
        if vout.frames and vout.frames!=counts[0]:raise Skip(tr('成片帧数与转码记录不符'))
        if vout.duration and vin.duration and abs(float(vout.duration*vout.time_base-vin.duration*vin.time_base))>.5:
            raise Skip(tr('视频轨时长不符'))
        first=next(b.decode(video=0),None)
        if first is None or first.time is None or first.is_corrupt:raise Skip(tr('无法解码成片首帧'))
        offset=first.time-info[1]
        if abs(offset+float(info[5]))>.15:raise Skip(tr('归一化后视频起点异常'))
        for before,after in zip(a.chapters(),b.chapters()):
            for key in ('start','end'):
                if abs(float(chapter_time(after,key)-chapter_time(before,key))-offset)>.005:
                    raise Skip(tr('章节相对视频的时间变化超过 5 ms'))
        send(out_video_start=round(first.time,6))
    verify_sync(out,counts[2],info[1],offset)
    return offset

def windows(dur):
    # Fixed seed makes comparisons repeatable across different encoders.
    from random import Random
    rng=Random(int(dur*1000))
    count=3 if dur<180 else 5 if dur<1800 else 7
    length=2.
    return [(0.,length)]+[((dur-length)*(i+rng.uniform(-.22,.22))/(count-1),length)
                          for i in range(1,count-1)]+[(dur-length,length)]

def source_interval(f,t,length):
    v=f.streams.video[0]
    f.seek(int(max(float((v.start_time or 0)*v.time_base),t-PREROLL)/v.time_base),
           stream=v,backward=True)
    yield from repair(decoded_window(f,t,length),float(v.average_rate),bounds=(t,length))

def interval(f,t,length,tail):
    v=f.streams.video[0]
    # Decode the output unchanged. Never mask a timing error in a saved frame.
    f.seek(int(max(float((v.start_time or 0)*v.time_base),t-.08)/v.time_base),stream=v,backward=True)
    for x in f.decode(v):
        check()
        if x.time is None or x.is_corrupt:raise Skip(tr('抽查帧损坏或没有时间戳'))
        if x.time<t-.000001:continue
        if not tail and x.time>=t+length-.000001:break
        yield x

def sampled(src,out,info,offset):
    dur,first,_,_,fps,origin=info
    plan=windows(dur)
    values=[]
    with av.open(str(src)) as a,av.open(str(out)) as b:
        for f in (a,b):
            f.streams.video[0].thread_type='AUTO'
            f.streams.video[0].thread_count=4
        for ix,(pos,length) in enumerate(plan,1):
            check()
            progress(tr('标准复核  {0}/{1}  ·  {2}分{3:02d}秒', ix, len(plan), int(pos) // 60, int(pos) % 60))
            start=pos+first
            tail=ix==len(plan)
            # Follow the source clock and match the nearest output frame within 5 ms.
            right=interval(b,start+offset-.012,length+.024,tail)
            dst=next(right,None)
            graph=None
            local=[]
            last=None
            for j,ref in enumerate(source_interval(a,start,length)):
                if ref.is_corrupt:raise Skip(tr('抽查帧损坏或没有时间戳'))
                t=ref.time
                while dst is not None and dst.time<t+offset-.005:
                    if last is not None:raise Skip(tr('抽查范围内有额外帧'))
                    dst=next(right,None)
                if dst is None or abs(dst.time-t-offset)>.005:raise Skip(tr('抽查时间轴未对齐'))
                if last is None and t-start>max(.2,2/fps):raise Skip(tr('抽查起点不完整'))
                last=t
                if j%max(1,round(fps/6))==0:
                    for frame in (ref,dst):
                        frame.time_base=Fraction(1,1000)
                        frame.pts=j
                    if graph is None:
                        graph=av.filter.Graph()
                        l=graph.add_buffer(template=ref)
                        r=graph.add_buffer(template=dst)
                        ssim=graph.add('ssim')
                        sink=graph.add('buffersink')
                        l.link_to(ssim,0,0)
                        r.link_to(ssim,0,1)
                        ssim.link_to(sink)
                        graph.configure()
                    l.push(ref)
                    r.push(dst)
                    local.append(float(sink.pull().metadata['lavfi.ssim.All']))
                dst=next(right,None)
            if last is None or start+length-last>max(.2,2/fps) or (tail and dst is not None):
                raise Skip(tr('片段不完整'))
            right.close()
            if not local:raise Skip(tr('抽查无有效帧'))
            values.append(sum(local)/len(local))
            send(review_samples=' | '.join(f'{tm:.2f}s {score:.5f}' for (tm,_),score in zip(plan,values)))
    return sum(values)/len(values)

REVIEWS={'fast':'快速','standard':'标准','strict':'严格'}
def review_file(src,out,counts,info,review,target,extra,origin,fixes=None,faces=None):
    if fixes:
        review='strict'
        send(review_reason=tr('已修复时间戳，逐帧复核'),fast_review=False)
    if smart and review=='fast':review='standard'
    started=time.perf_counter()
    kind=tr(REVIEWS[review])
    try:
        check()
        progress(kind+tr('复核 · 核对封装、轨道与时长'))
        offset=verify(src,out,counts,info)
        if review=='fast' and not smart:
            send(score_origin=tr('试压最低分（成片未评分）'))
            return None
        if ff:
            if review=='strict' or info[0]<25:
                if review=='standard':kind=tr('标准（短片全检）')
                compare(src,out,info,expected_aux=counts[1])
            return vmaf_review(src,out,info,offset,extra,target,origin,review=='strict',faces)
        if review=='standard' and info[0]>=25:
            try:
                value=sampled(src,out,info,offset)
            except (Skip,av.error.FFmpegError,ValueError,RuntimeError) as exc:
                reason=str(exc)[:120]
            else:
                if value>=target:
                    send(score_origin=tr('成片分段均分'))
                    return value
                reason=tr('抽查均分低于目标，改用全片均分判定')
            kind=tr('标准转严格')
            send(review_reason=reason)
            progress(tr('抽查需确认 · 转为严格复核'))
        elif review=='standard':
            kind=tr('标准（短片全检）')
        value=compare(src,out,info,expected_aux=counts[1])
        send(score_origin=tr('全片抽帧均分'))
        return value
    finally:
        send(review_done=kind,review_seconds=round(time.perf_counter()-started,3))

def sample_plan(dur,first):
    length=dur if dur<15 else 4.
    positions=(.07,.27,.5,.73,.93) if dur>=600 else ((.1,.5,.9) if dur>=15 else (.5,))
    return [(first+(dur-length)*k,length) for k in positions]

def audio_rate(src,segments,fallback):
    # Sample unknown-rate MKV tracks by payload, ignoring seek preroll.
    with av.open(str(src)) as f:
        if not f.streams.audio or all(a.bit_rate for a in f.streams.audio): return fallback
        total=0
        for start,length in segments:
            check()
            seek(f,f.streams.video[0],start)
            for pkt in f.demux():
                check()
                if pkt.pts is None: continue
                t=float(pkt.pts*pkt.time_base)
                if pkt.stream.type=='video' and t>start+length+.5: break
                if pkt.stream.type=='audio' and start<=t<start+length: total+=pkt.size
        return round(total*8/sum(x[1] for x in segments)) if total else fallback

def container_for(src,preference):
    if preference not in ('auto','mp4','mkv'): raise ValueError(tr('未知封装格式'))
    with av.open(str(src)) as f:
        audio=list(f.streams.audio)
        subtitles=[s.name for s in f.streams.subtitles]
        mov_text='mov_text' in subtitles
        complex_audio=len(audio)>1 or any(s.name!='aac' for s in audio)
        mp4_ok=(not any(s.type=='attachment' for s in f.streams)
                and not f.chapters() and all(s.name=='aac' for s in audio)
                and all(sub=='mov_text' for sub in subtitles))
        if preference=='auto':
            if mov_text and mp4_ok:return 'mp4'
            preference='mp4' if mp4_ok and not complex_audio and not subtitles else 'mkv'
        if preference=='mp4' and not mp4_ok: raise Skip(tr('当前直拷策略不支持该 MP4 组合，请选自动或 MKV'))
        if preference=='mkv' and mov_text: raise Skip(tr('mov_text 字幕不能直接复制到 MKV，请选 MP4 或保留原片'))
        return preference

def output_path(src,root,encoder,ext,naming):
    video,hardware=encoder.split('_')
    tag='AV1' if video=='av1' else 'H.265'
    suffix={'plain':'','codec':f' [{tag}]','device':f' [{tag}-{hardware.upper()}]'}[naming]
    return root/(src.stem+suffix+'.'+ext)

def available(path,number):
    if not path.exists():return path
    if not number:raise Skip(tr('已有同名文件，未覆盖'))
    for n in range(2,10001):
        p=path.with_name(f'{path.stem} ({n}){path.suffix}')
        if not p.exists():return p
    raise Skip(tr('同名文件过多'))

def handle(src,root,trial,target,minimum,cap=44,force=False,container='auto',naming='codec',number=False,review='standard',trim=None,partial=False):
    original=src.stat()
    size=original.st_size
    send(size=size)
    mode='ICQ' if codec.endswith('_qsv') else 'CQ'
    progress(tr('分析视频'))
    info=inspect(src)
    origin=info[1]
    timing=TimingLog(origin,send)
    cut=None
    named=src
    if trim:
        info,suffix,size,cut=cut_params(src,trim,info)
        named=src.with_name(src.stem+suffix+src.suffix)
    ext=container_for(src,container)
    dest=output_path(named,root,codec,ext,naming)
    if not trial: dest=available(dest,number)
    send(planned=str(dest),container=ext.upper())
    dur,first,abr,label,fps,origin=info
    send(media=label,seconds=round(dur,2),mbps=round(size*8/dur/1e6,2))
    regular=sample_plan(dur,first)
    extra=scene_plan(src,info,regular) if smart else []
    tracks=portrait.plan(src,info,regular+extra,source_interval,check,progress) if portrait_mode else {}
    faces=portrait.Limits(tracks,target,cap)
    faces.origin=timing.origin
    if portrait_mode:
        if not tracks:
            reason=tr('人脸检测组件不可用，已回退智能') if tracks is None else tr('未检测到合适的人脸，已回退智能')
            send(face_status=reason,face_fallback=True,state=reason)
        else:
            for seg in tracks:
                if seg not in regular and seg not in extra:extra.append(seg)
            send(face_status=tr('已选 {0} 个人物片段',len(tracks)),face_fallback=False,
                 face_times=' | '.join(f'{t-timing.origin:.2f}s' for t,n in tracks))
    segments=regular+extra
    if not cut:abr=audio_rate(src,regular,abr)
    if ff:send(vmaf_backend='PyAV' if ff=='pyav' else 'FFmpeg',smart_mode=smart,
               challenges=' | '.join(f'{t-origin:.2f}s' for t,_ in extra))
    send(audio_kbps=round(abr/1000),samples=len(segments),encoder=codec,cap=cap)
    root.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(root).free<128*1024**2: raise Skip(tr('可用空间不足 128 MB'))
    with tempfile.TemporaryDirectory(prefix='.cf-',dir=root) as tmp:
        scratch=Path(tmp)
        best=None
        lo,hi=14,cap
        order=list(range(len(regular),len(segments)))+list(range(len(regular)))
        history=[]
        seed=min(28,cap)
        cache={}
        if faces.tracks:
            order.sort(key=lambda i:segments[i] not in faces.tracks)
        lead=order[0]

        def trial_encode(index, path, level):
            original=segments[index]
            alternatives=nearby(original,segments,first,dur)
            window=original
            while True:
                check()
                try:
                    transcode(src,path,level,info,window,timing=timing)
                except TimingSkip as failure:
                    if original in faces.tracks:raise
                    window=next((w for w in alternatives if
                                 w[0]+w[1] <= failure.left or w[0] > failure.right),None)
                    if window is None:raise
                    # This path belongs to this attempt in the private scratch directory.
                    path.unlink(missing_ok=True)
                    progress(tr('时间戳异常，附近补测 @ {0:.2f}s',window[0]-timing.origin))
                    continue
                if window!=original:
                    segments[index]=window
                    if index<len(regular):
                        regular[index]=window
                    else:
                        extra[index-len(regular)]=window
                        send(challenges=' | '.join(f'{t-origin:.2f}s' for t,_ in extra))
                    timing.replace(original[0],window[0])
                return window

        def grade(path,seg,level):
            pairs=trial_pairs(src,path,seg)
            if seg not in faces.tracks:return vmaf(pairs,fps,origin)
            meter=portrait.Texture(faces.tracks[seg])
            result=vmaf(meter.pairs(pairs),fps,origin)
            faces.checked[seg,level]=meter.result()
            return result

        if faces.tracks:
            for i,(seg,regions) in enumerate(faces.tracks.items(),1):
                progress(tr('校准人物纹理  {0}/{1}',i,len(faces.tracks)))
                path=scratch/f'anchor{i}.{ext}'
                transcode(src,path,faces.level,info,seg,timing=timing)
                meter=portrait.Texture(regions)
                for _ in meter.pairs(trial_pairs(src,path,seg)):pass
                faces.set_reference(seg,meter.result())
                path.unlink()
            send(face_limit=f'{mode} {faces.level}  '+faces.text(faces.limits))
        if smart:
            # SSIM only orders the search. A low SSIM never rules out a VMAF candidate.
            seg=segments[lead]
            lower,upper=lo,hi
            for step in range(3):
                check()
                progress(tr('SSIM 初筛  {0} {1}',mode,seed))
                probe=scratch/f'probe{seed}.{ext}'
                seg=trial_encode(lead,probe,seed)
                hint=compare(src,probe,info,seg,ssim=True)
                cache[seed]=(probe,None)
                if hint>=.99:lower=seed+1
                else:upper=seed-1
                if lower>upper or step==2:break
                seed=(lower+upper)//2
            # Find an upper bound on one difficult window before testing every
            # window. Reuse the encoded probes and their continuous-frame scores.
            if len(segments)>1:
                lower,upper=lo,hi
                while lower<=upper:
                    check()
                    progress(tr('VMAF 初筛  {0} {1}',mode,seed))
                    if seed in cache:
                        probe=cache[seed][0]
                    else:
                        probe=scratch/f'probe{seed}.{ext}'
                        seg=trial_encode(lead,probe,seed)
                    stats=grade(probe,seg,seed)
                    cache[seed]=(probe,stats)
                    texture_ok=faces.passes(seg,faces.checked.get((seg,seed)))
                    if stats.passes(target) and texture_ok:
                        lower=seed+1
                    else:
                        upper=seed-1
                        history.append(f'{mode} {seed}    {stats.mean:.5f}    '+(tr('未达标') if texture_ok else tr('纹理未达标'))+
                                       f'  P5 {stats.p5:.2f} · 1s {stats.worst:.2f} @ {stats.at:.2f}s')
                        send(cq=seed,score=round(stats.mean,5),history=' | '.join(history),
                             **diagnostics([stats],'trial'))
                    seed=(lower+upper+1)//2
                hi=upper
                seed=hi
        cq=seed
        while lo<=hi:
            check()
            clips={}
            scores=[]
            details=[]
            texture_ok=True
            local_scores={}
            passed=True
            for j,index in enumerate(order,1):
                seg=segments[index]
                progress(tr('试压 {0} {1}  ·  {2}/{3}', mode, cq, j, len(segments)))
                result=None
                if index==lead and cq in cache:
                    out,result=cache.pop(cq)
                else:
                    out=scratch/f'CQ{cq}_{index}.{ext}'
                    seg=trial_encode(index,out,cq)
                clips[index]=out
                if ff:
                    if result is None:result=grade(out,seg,cq)
                    details.append(result)
                    sc=result.mean
                    passed=result.passes(target) if smart else sc>=target
                    if seg in faces.tracks:
                        local_scores[seg]=faces.checked[seg,cq]
                        texture_ok=faces.passes(seg,local_scores[seg])
                        passed=passed and texture_ok
                else:
                    sc=compare(src,out,info,seg)
                    passed=sc>=target
                scores.append(sc)
                if not passed:break
            value=min(scores)
            stats=diagnostics(details,'trial') if details else {}
            if local_scores:stats['face_trial']=faces.text(local_scores)
            label=tr('未达标') if texture_ok else tr('纹理未达标')
            if passed:
                video_bytes=sum(clips[k].stat().st_size for k in range(len(regular)))
                estimated=video_bytes*dur/sum(n for _,n in regular)+abr*dur/8
                label=(tr('预计节省 {0:.1f}%', 100 * (1 - estimated / size)) if estimated<size else tr('预计增大 {0:.1f}%', 100 * (estimated / size - 1)))
                if best is None or estimated<best[0]:
                    if best:
                        for old in best[3]:old.unlink(missing_ok=True)
                    best=estimated,cq,value,[clips[k] for k in range(len(segments))],stats
            if smart:
                label+=f"  P5 {stats['trial_p5']:.2f} · 1s {stats['trial_worst']:.2f} @ {stats['trial_at']:.2f}s"
            history.append(f'{mode} {cq}    {value:.5f}    {label}')
            send(cq=cq,score=round(value,5),history=' | '.join(history),**stats)
            if passed: lo=cq+1
            else:
                hi=cq-1
                if smart:
                    order.remove(index)
                    order.insert(0,index)
            # Test near the calibrated quality first. Avoid fully scoring
            # every window at overly expensive levels after a narrow miss.
            if faces.tracks and not passed and lo<=faces.level<=hi:
                cq=faces.level
            elif faces.tracks and not passed and cq==faces.level:
                cq=hi
            else:
                cq=(lo+hi+1)//2
            for clip in clips.values():
                if not best or clip not in best[3]: clip.unlink(missing_ok=True)
        if best is None: raise Skip(tr('{0} 14–{1} 未找到达标档位', mode, cap))
        estimated,cq,value,clips,stats=best
        for probe,_ in cache.values():probe.unlink(missing_ok=True)
        if stats:send(**stats)
        gain=100*(1-estimated/size)
        send(cq=cq,score=round(value,5),gain=round(gain,1),estimated=int(estimated),trial_score=round(value,5),score_origin=tr('试压最低分'))
        if trial:
            ready=scratch/'ready'
            ready.mkdir()
            for i,(seg,out) in enumerate(zip(segments,clips),1):
                prefix=tr('{0} - 样片{1:02}', dest.stem, i)
                compare(src,out,info,seg,ready/prefix)
                out.rename(ready/f'{prefix} - {seg[0]-first:.2f}s {mode}{cq}.{ext}')
            check()
            keep=root/tr('试压样片')/f'{dest.stem} - {codec.split("_")[1].upper()} {mode}{cq}'
            keep.parent.mkdir(exist_ok=True)
            keep=available(keep,True)
            ready.rename(keep)
            send(result=str(keep))
            result=tr('试压完成') if gain>=minimum else tr('试压完成 · 收益低')
            if gain<0:result=tr('试压完成 · 预计增大')
            if timing.replacements:return result+tr(' · 已补测')
            if timing.events:return result+tr(' · 样片时间戳已修复')
            return result
        if gain<0 and not force:raise Skip(tr('预计增大，保留原片'))
        if gain<minimum and not force: raise Skip(tr('预计节省不足') + (tr('（已到 {0} 上限）', mode) if cq==cap else ''))
        if shutil.disk_usage(root).free<estimated*1.1+128*1024**2: raise Skip(tr('预计可用空间不足'))
        out=scratch/tr('{0}.处理中.{1}', dest.stem, ext)
        started=time.perf_counter()
        counts=transcode(src,out,cq,info,cut=cut,timing=timing)
        send(encode_seconds=round(time.perf_counter()-started,2))
        actual=out.stat().st_size
        gain=100*(1-actual/size)
        send(gain=round(gain,1),actual=actual)
        if not partial and actual>size:raise Skip(tr('实际增大，未保存成片'))
        if not partial and (gain<minimum or actual>=size): raise Skip(tr('实际节省不足'))
        fixes=timing.full_repairs
        value=review_clip(src,out,counts,info,cut,extra,target,origin,faces) if cut else review_file(src,out,counts,info,review,target,extra,origin,fixes,faces)
        if value is not None:
            send(score=round(value,5))
            if not value>=target: raise Skip(tr('成片抽帧均分未达标'))
        check()
        if src.stat().st_mtime_ns!=original.st_mtime_ns or src.stat().st_size!=original.st_size: raise Skip(tr('源文件已变动'))
        if dest.exists(): raise Skip(tr('已有输出'))
        out.rename(dest) # Windows refuses to replace an existing file
        send(result=str(dest))
        return tr('已完成')

# Cutting uses the original presentation timeline, with zero at the first picture.
def trim_chapters(chapters,start,stop):
    result=[]
    for c in chapters:
        tb=c['time_base']
        a=max(start,chapter_time(c,'start'))
        b=min(stop,chapter_time(c,'end'))
        if b>a:
            x,y=round((a-start)/tb),round((b-start)/tb)
            if y>x:result.append(dict(c,start=x,end=y))
    return result

def trim_aux(p,start,stop):
    t=stamp(p)
    if p.stream.type=='subtitle':
        if p.stream.name not in ('subrip','srt','ass','ssa','webvtt'):
            raise Skip(tr('该字幕格式暂不支持安全剪辑'))
        if not p.duration:raise Skip(tr('字幕时长缺失，无法确定剪点'))
        lo,hi=max(t,start),min(t+p.duration*p.time_base,stop)
        if hi<=lo:return False
        p.pts=p.dts=round(lo/p.time_base)
        p.duration=round((hi-lo)/p.time_base)
        return p.duration>0
    if p.stream.type!='audio':raise Skip(tr('剪辑暂不支持此附属轨道'))
    if not start<=t<stop:return False
    if p.duration:duration=p.duration*p.time_base
    elif p.stream.frame_size and p.stream.sample_rate:duration=Fraction(p.stream.frame_size,p.stream.sample_rate)
    else:raise Skip(tr('音频包时长缺失，无法确定剪点'))
    return t+duration<=stop

def cut_seek(f,v,t):
    # Leave room for reordered packets. Text subtitles may span the cut.
    if not f.streams.subtitles and t>0:
        seek(f,v,max(0.,float(t)-1))

def cut_plan(src,trim,compressed):
    requested,ending,mode=trim
    send(requested=clock(requested)+' → '+clock(ending),operation=tr('剪辑并压缩') if compressed else tr('无损剪辑'))
    with av.open(str(src)) as f:
        if len(f.streams.video)!=1 or any(s.type not in ('video','audio','subtitle') for s in f.streams):
            raise Skip(tr('剪辑暂不支持多视频、附件或特殊轨道'))
        v=f.streams.video[0]
        if v.disposition & av.stream.Disposition.attached_pic:raise Skip(tr('封面轨'))
        frame=next(f.decode(video=0),None)
        if frame is None or frame.pts is None:raise Skip(tr('无法确定原片起点'))
        base=frame.pts*frame.time_base
        dur=picture_duration(f,v,float(base))
        if dur<=0:raise Skip(tr('无法确定原片时长'))
        if requested>=dur:raise Skip(tr('开始时间已超出视频时长 ')+clock(dur))
        if ending is not None and ending>dur+.05:raise Skip(tr('结束时间超出视频时长 ')+clock(dur)+tr('，可留空到片尾'))
        if not v.average_rate:raise Skip(tr('无法确定帧率'))
        step=1/v.average_rate
        begin=base+Fraction(str(requested))
        limit=base+Fraction(str(min(ending,dur) if ending is not None else dur))
        send(media=f'{v.name}  {v.width}×{v.height}',original_seconds=round(dur,3),source_size=src.stat().st_size)
    progress(tr('定位剪辑起点'))
    with av.open(str(src)) as f:
        v=f.streams.video[0]
        start=None
        if compressed:
            for fr in frames(f,float(begin),float(limit-begin)):
                check()
                if fr.pts is None:raise Skip(tr('剪辑起点时间戳缺失'))
                t=fr.pts*fr.time_base
                if t>=begin:
                    start=t
                    break
        else:
            seek(f,v,float(begin))
            for p in f.demux(v):
                check()
                if not p.size or not p.is_keyframe:continue
                t=stamp(p)
                if t<base:continue
                # Float seconds such as 250/24 may fall a fraction of a tick
                # before the exact keyframe when round-tripped through JSON.
                epsilon=Fraction(1,10**9)
                if mode=='before' and t>begin+epsilon:break
                if mode=='after' and t<begin-epsilon:continue
                if mode=='exact' and abs(t-begin)>Fraction(1,2000):
                    if t>begin:break
                    continue
                start=t
                if t>=begin or mode!='before':break
        if start is None or start>=limit:
            raise Skip(tr('区间内无可用起始帧，请调整起点或关键帧选项'))
    progress(tr('核对剪辑终点'))
    last=None
    with av.open(str(src)) as f:
        v=f.streams.video[0]
        if compressed:
            near=float(max(start,limit-1))
            for fr in frames(f,near,float(limit)-near+float(2*step)):
                t=fr.pts*fr.time_base
                if t>=limit:
                    if last is not None:last=t
                    break
                if t>=start:last=t+(fr.duration*fr.time_base if fr.duration else step)
        else:
            seek(f,v,float(max(start,limit-1)))
            # Stop before the first reference picture outside the requested range.
            # Dependent B pictures cannot be retained without that reference.
            for p in f.demux(v):
                check()
                if not p.size:continue
                t=stamp(p)
                end=t+(p.duration*p.time_base if p.duration else step)
                if t>=limit or (ending is not None and end>limit+Fraction(1,2000)):break
                if t>=start:last=max(last or end,end)
    if last is None or last<=start:raise Skip(tr('区间过短，没有可保留的完整画面'))
    if not compressed and (start>begin+Fraction(1,10**9) or last<=begin) and mode=='before':raise Skip(tr('剪点无法覆盖指定范围'))
    if not compressed and mode=='exact' and ending is not None and abs(last-limit)>Fraction(1,2000):
        raise Skip(tr('终点无法精确直拷，可改用关键帧对齐'))
    a,b=clock(start-base),clock(last-base)
    send(cut_start=a,cut_end=b,seconds=round(float(last-start),3),cut_range=a+' → '+b)
    return start,last,tr(' [剪辑 ')+a.replace(':','-')+'_'+b.replace(':','-')+']'

def packet_signature():
    return [hashlib.sha256(),0,None,None]

def add_packet(sig,p):
    sig[0].update(p.size.to_bytes(8,'big'))
    sig[0].update(p)
    sig[1]+=1
    if sig[2] is None:sig[2]=stamp(p)
    sig[3]=stamp(p)

def verify_copy(src,out,expected,start,stop,chapters):
    progress(tr('核对原始音视频数据与时间戳'))
    with av.open(str(src)) as a,av.open(str(out)) as b:
        if [(s.type,s.name) for s in a.streams]!=[(s.type,s.name) for s in b.streams]:
            raise Skip(tr('剪辑后轨道或编码不符'))
        vin,vout=a.streams.video[0],b.streams.video[0]
        check_geometry(vin,vout,tr('剪辑'))
        first=next(b.decode(video=0),None)
        if first is None or first.time is None or first.is_corrupt:raise Skip(tr('剪辑首帧无法独立解码'))
        seek(a,vin,float(start))
        ref=next((x for x in a.decode(vin) if x.pts is not None and x.pts*x.time_base>=start),None)
        if ref is None or ref.pts*ref.time_base!=start or ref.rotation!=first.rotation:
            raise Skip(tr('首帧位置或旋转信息不符'))
        if len(b.chapters())!=len(chapters):raise Skip(tr('剪辑后章节数量变化'))
        for x,y in zip(chapters,b.chapters()):
            if any(abs(float(chapter_time(x,k)-chapter_time(y,k))+first.time)>.005 for k in ('start','end')):
                raise Skip(tr('剪辑章节时间不符'))
        if vout.duration and abs(float(vout.duration*vout.time_base-(stop-start)))>.1:
            raise Skip(tr('剪辑后视频时长不符'))
        shift=first.time-float(start)
    with av.open(str(out)) as b:
        actual=[packet_signature() for s in b.streams]
        for p in b.demux():
            check()
            if p.size:add_packet(actual[p.stream.index],p)
        for s,x,y in zip(b.streams,expected,actual):
            if s.type in ('audio','video') and not x[1]:raise Skip(tr('所选区间内音视频轨道为空'))
            if x[1]!=y[1] or x[0].digest()!=y[0].digest():raise Skip(tr('轨道 {0} 数据包发生变化，未保存', s.index))
            if x[1] and any(abs(float(y[i]-x[i])-shift)>.005 for i in (2,3)):
                raise Skip(tr('轨道 {0} 时间差变化超过 5 ms，未保存', s.index))

def copy_clip(src,root,trim,number,preview):
    original=src.stat()
    send(size=original.st_size,encoder=tr('原码流直拷'))
    start,stop,suffix=cut_plan(src,trim,False)
    if src.suffix.lower() not in ('.mp4','.mov','.m4v','.mkv','.webm','.ts','.mts','.m2ts'):
        raise Skip(tr('无损剪辑暂不支持该封装'))
    ext=src.suffix.lower()
    dest=root/(src.stem+suffix+ext)
    send(container=ext[1:].upper(),planned=str(dest))
    if preview:return tr('已检查 · 未写出视频')
    root.mkdir(parents=True,exist_ok=True)
    dest=available(dest,number)
    send(planned=str(dest))
    fmt={'.mkv':'matroska','.webm':'webm','.mov':'mov','.mp4':'mp4','.m4v':'mp4'}.get(ext,'mpegts')
    with tempfile.TemporaryDirectory(prefix='.cf-',dir=root) as tmp:
        out=Path(tmp)/('clip'+ext)
        with av.open(str(src)) as f,av.open(str(out),'w',format=fmt) as o:
            v=f.streams.video[0]
            tracks=[]
            for s in f.streams:
                t=o.add_stream_from_template(s,opaque=True)
                t.metadata.update({k:z for k,z in s.metadata.items() if k.upper()!='DURATION'})
                t.disposition=s.disposition
                tracks.append(t)
            chapters=trim_chapters(f.chapters(),start,stop)
            if chapters:o.set_chapters(chapters)
            expected=[packet_signature() for s in tracks]
            cut_seek(f,v,start)
            tick=0
            for p in f.demux():
                check()
                if not p.size:continue
                i=p.stream.index
                ts=stamp(p)
                if p.stream.type=='video':
                    if ts>stop+2:break
                    if ts<start or ts>=stop:continue
                    if not expected[i][1] and (not p.is_keyframe or ts!=start):raise Skip(tr('起始关键帧不可用'))
                    if time.monotonic()>tick:
                        progress(tr('无损剪辑  {0:.1f}%', float((ts - start) / (stop - start)) * 100))
                        tick=time.monotonic()+.5
                elif not trim_aux(p,start,stop):continue
                add_packet(expected[i],p)
                delta=round(start/p.time_base)
                if p.pts is not None:p.pts-=delta
                if p.dts is not None:p.dts-=delta
                p.stream=tracks[i]
                o.mux(p)
        verify_copy(src,out,expected,start,stop,chapters)
        check()
        if src.stat().st_mtime_ns!=original.st_mtime_ns or src.stat().st_size!=original.st_size:raise Skip(tr('源文件已变动'))
        if dest.exists():raise Skip(tr('已有输出，未覆盖'))
        out.rename(dest)
        send(result=str(dest),actual=dest.stat().st_size,copy_verified=True)
        return tr('已剪辑 · 原码流一致')
# Compare compressed size against data in the selected interval, not the entire source.
def cut_params(src,trim,info):
    start,stop,suffix=cut_plan(src,trim,True)
    size=audio=0
    progress(tr('统计选段大小'))
    with av.open(str(src)) as f:
        v=f.streams.video[0]
        cut_seek(f,v,start)
        for p in f.demux():
            check()
            if not p.size:continue
            t=stamp(p)
            if p.stream.type=='video':
                if t>stop+2:break
                if not start<=t<stop:continue
            elif not trim_aux(p,start,stop):continue
            size+=p.size
            if p.stream.type=='audio':audio+=p.size
    dur=float(stop-start)
    if size<=0:raise Skip(tr('选段没有有效数据'))
    send(video_start=round(float(start),6),timeline_shift=round(float(-start),6),size=size)
    return (dur,float(start),round(audio*8/dur),info[3],info[4],start),suffix,size,(start,stop)

def review_clip(src,out,counts,info,cut,extra,target,origin,faces=None):
    started=time.perf_counter()
    progress(tr('复核选段帧数、音轨与画质'))
    try:
        with av.open(str(src)) as a,av.open(str(out)) as b:
            if len(b.streams.video)!=1 or b.streams.video[0].name not in ('av1','libdav1d','libaom-av1','hevc'):
                raise Skip(tr('剪辑视频编码不符'))
            tracks=lambda f:sorted((s.type,s.name) for s in f.streams if s.type!='video')
            if tracks(a)!=tracks(b):raise Skip(tr('剪辑轨道不符'))
            first=next(b.decode(video=0),None)
            if first is None or first.time is None or abs(first.time)>.15:raise Skip(tr('剪辑视频起点异常'))
            expected=trim_chapters(a.chapters(),*cut)
            if len(b.chapters())!=len(expected):raise Skip(tr('剪辑章节数不符'))
            for x,y in zip(expected,b.chapters()):
                if any(abs(float(chapter_time(x,k)-chapter_time(y,k))+first.time)>.005 for k in ('start','end')):
                    raise Skip(tr('剪辑章节时间不符'))
            send(out_video_start=round(first.time,6))
            offset=first.time-info[1]
        verify_sync(out,counts[2],info[1],offset)
        seg=info[1],info[0]
        value=compare(src,out,info,segment=seg,expected_aux=counts[1])
        if ff:return vmaf_review(src,out,info,offset,extra,target,origin,True,faces)
        send(score_origin=tr('选段抽帧均分'))
        return value
    finally:send(review_done=tr('选段全检'),review_seconds=round(time.perf_counter()-started,3))

# One timeline per input. Keep the original packet order inside every cut.
def ranges_text(ranges):
    return ' | '.join(f'{clock(a)} → {clock(b)}' for a,b,*_ in ranges)

def validate_ranges(ranges):
    for i,(a,b,*_) in enumerate(ranges):
        if not 0<=a<36000001 or b is not None and not a<b<36000001:
            raise Skip(tr('第 {0} 段的起止时间无效', i + 1))
        if i and (ranges[i-1][1] is None or a<ranges[i-1][1]):
            raise Skip(tr('第 {0} 段与前段重叠或顺序不对，请按时间先后排列', i + 1))

def multi_plan(src,trims,compress):
    global send
    validate_ranges(trims)
    outer=send
    with av.open(str(src)) as f:
        frame=next(f.decode(video=0),None)
        if frame is None or frame.pts is None:raise Skip(tr('无法定位原片起点'))
        base=frame.pts*frame.time_base
        v=f.streams.video[0]
        send(media=f'{v.name}  {v.width}×{v.height}',original_seconds=round(picture_duration(f,v,float(base)),3),
             source_size=src.stat().st_size,requested=ranges_text(trims))
    result=[]
    try:
        send=lambda **kw:None
        for i,trim in enumerate(trims,1):
            check()
            outer(state=tr('定位第 {0}/{1} 段', i, len(trims)))
            try:a,b,_=cut_plan(src,trim,compress)
            except Skip as err:raise Skip(tr('第 {0} 段 · {1}', i, err)) from err
            if result and a<result[-1][1]:
                raise Skip(tr('第 {0} 段对齐后与前一段重叠，请调整剪点或向后找关键帧', i))
            result.append((a,b))
    finally:send=outer
    length=sum(b-a for a,b in result)
    send(cut_range=ranges_text([(a-base,b-base) for a,b in result]),seconds=round(float(length),3),
         cut_start=tr('{0} 段', len(result)),cut_end=clock(length),segments=len(result))
    return result

def join_verify(out,template,signatures,chapters,total,starts):
    progress(tr('核对拼接处的画面、音轨与数据包'))
    with av.open(str(template)) as src,av.open(str(out)) as dst:
        if [(s.type,s.name) for s in src.streams]!=[(s.type,s.name) for s in dst.streams]:
            raise Skip(tr('拼接后轨道不符'))
        v=dst.streams.video[0]
        check_geometry(src.streams.video[0],v,tr('拼接后'))
        first=next(dst.decode(video=0),None)
        if first is None or first.pts is None:raise Skip(tr('无法解码拼接结果'))
        shift=first.pts*first.time_base
        if abs(picture_duration(dst,v,float(shift))-float(total))>.12:raise Skip(tr('拼接后总时长不符'))
        if len(dst.chapters())!=len(chapters):raise Skip(tr('拼接后章节数量不符'))
        for x,y in zip(chapters,dst.chapters()):
            if any(abs(chapter_time(x,k)+shift-chapter_time(y,k))>.005 for k in ('start','end')):
                raise Skip(tr('拼接后章节位置不符'))
        for i,(t,path,source_time) in enumerate(starts):
            check()
            if i:
                seek(dst,v,float(t+shift))
                first=next((f for f in dst.decode(v) if f.time is not None and f.time>=float(t+shift)-.005),None)
            if first is None or first.is_corrupt or abs(first.time-float(t+shift))>.005:
                raise Skip(tr('第 {0} 段起点解码异常', i + 1))
            with av.open(str(path)) as orig:
                vin=orig.streams.video[0]
                seek(orig,vin,float(source_time))
                ref=next((f for f in orig.decode(vin) if f.pts is not None and f.pts*f.time_base>=source_time),None)
                if ref is None or ref.rotation!=first.rotation or ref.to_image().tobytes()!=first.to_image().tobytes():
                    raise Skip(tr('第 {0} 段接缝首帧不符', i + 1))
    # Verify the payload, count and first/last timestamps separately for every track of every part.
    with av.open(str(out)) as dst:
        pending=[[x[j] for x in signatures if x[j][1]] for j in range(len(dst.streams))]
        at=[0]*len(pending)
        current=[packet_signature() for _ in pending]
        for p in dst.demux():
            check()
            if not p.size:continue
            j=p.stream.index
            if at[j]>=len(pending[j]):raise Skip(tr('拼接后出现额外数据包'))
            expected=pending[j][at[j]]
            got=current[j]
            add_packet(got,p)
            if got[1]==expected[1]:
                if expected[0].digest()!=got[0].digest():raise Skip(tr('拼接轨道 {0} 的数据发生变化', j))
                if any(abs(got[k]-expected[k]-shift)>.005 for k in (2,3)):
                    raise Skip(tr('拼接轨道 {0} 的相对时间变化超过 5 ms', j))
                current[j]=packet_signature()
                at[j]+=1
        if any(n!=len(items) for n,items in zip(at,pending)):raise Skip(tr('拼接后存在缺失的数据包'))

def stitch(parts,out,encoded):
    # parts = (input path, first presentation time, duration). All come from one original.
    fmt={'.mkv':'matroska','.webm':'webm','.mov':'mov','.mp4':'mp4','.m4v':'mp4',
         '.ts':'mpegts','.mts':'mpegts','.m2ts':'mpegts'}.get(out.suffix.lower())
    if not fmt:raise Skip(tr('该封装暂不支持多段拼接'))
    chapters=[]
    offset=Fraction()
    starts=[]
    for path,start,length in parts:
        starts.append((offset,path,start))
        with av.open(str(path)) as f:
            for c in trim_chapters(f.chapters(),start,start+length):
                ticks=round(offset/c['time_base'])
                chapters.append(dict(c,id=len(chapters)+1,start=c['start']+ticks,end=c['end']+ticks))
        offset+=length
    total=offset
    signatures=[]
    with av.open(str(parts[0][0])) as template,av.open(str(out),'w',format=fmt) as dest:
        tracks=[]
        for s in template.streams:
            t=dest.add_stream_from_template(s,opaque=True)
            t.metadata.update({k:v for k,v in s.metadata.items() if k.upper()!='DURATION'})
            t.disposition=s.disposition
            tracks.append(t)
        if chapters:dest.set_chapters(chapters)
        for index,((path,start,length),(offset,_,_)) in enumerate(zip(parts,starts),1):
            check()
            progress(tr('拼接第 {0}/{1} 段', index, len(parts)))
            stop=start+length
            sig=[packet_signature() for s in tracks]
            signatures.append(sig)
            with av.open(str(path)) as f:
                v=f.streams.video[0]
                if encoded:
                    if [(s.type,s.name,s.codec_context.extradata) for s in f.streams]!=[(s.type,s.name,s.codec_context.extradata) for s in template.streams]:
                        raise Skip(tr('分段编码参数不兼容，请分别导出'))
                else:cut_seek(f,v,start)
                for p in f.demux():
                    check()
                    if not p.size:continue
                    j=p.stream.index
                    ts=stamp(p)
                    if p.stream.type=='video':
                        if not encoded and ts>stop+2:break
                        if not encoded and not start<=ts<stop:continue
                        if not sig[j][1] and (not p.is_keyframe or abs(ts-start)>.001):
                            raise Skip(tr('第 {0} 段缺少起始关键帧', index))
                    elif not encoded and not trim_aux(p,start,stop):continue
                    delta=round((offset-start)/p.time_base)
                    if p.pts is not None:p.pts+=delta
                    if p.dts is not None:p.dts+=delta
                    add_packet(sig[j],p)
                    p.stream=tracks[j]
                    dest.mux(p)
                if not sig[v.index][1]:raise Skip(tr('第 {0} 段没有视频画面', index))
    join_verify(out,parts[0][0],signatures,chapters,total,starts)

def joined_job(src,folder,trims,job):
    global send
    original=src.stat()
    compressed=job.get('compress',True)
    send(operation=tr('多段剪辑并压缩') if compressed else tr('多段无损剪辑'),size=original.st_size,
         encoder=codec if compressed else tr('原码流直拷'),requested=ranges_text(trims))
    ranges=multi_plan(src,trims,compressed)
    name=src.with_name(src.stem+tr(' [合并 {0} 段]', len(ranges))+src.suffix)
    dest=output_path(name,folder,codec,container_for(src,job.get('container','auto')),job.get('naming','codec')) if compressed else folder/name.name
    send(container=dest.suffix[1:].upper(),planned=str(dest))
    if job['trial']:return tr('已检查 · 未写出视频')
    dest=available(dest,job.get('number',False))
    folder.mkdir(parents=True,exist_ok=True)
    send(planned=str(dest))
    outer=send
    started=time.monotonic()
    with tempfile.TemporaryDirectory(prefix='.cf-',dir=folder) as tmp:
        tmp=Path(tmp)
        parts=[]
        rows=[]
        for i,((a,b),trim) in enumerate(zip(ranges,trims),1):
            if not compressed:
                parts.append((src,a,b-a))
                continue
            row={}
            def note(**event):
                row.update(event)
                if any(k.startswith('face_') for k in event):
                    group=rows+[row]
                    outer(face_fallback=any(r.get('face_fallback') for r in group),
                          **{k:' | '.join(f'[{j}] '+r[k] for j,r in enumerate(group,1) if r.get(k))
                             for k in ('face_status','face_times','face_limit','face_trial','face_review')})
                if 'pts_details' in event or 'pts_retests' in event:
                    group=rows+[row]
                    outer(pts_count=sum(r.get('pts_count',0) for r in group),
                          pts_full=sum(r.get('pts_full',0) for r in group),
                          **{k:' | '.join(f'[{j}] '+r[k] for j,r in enumerate(group,1) if r.get(k))
                             for k in ('pts_details','pts_retests')})
                if 'state' in event:outer(state=tr('第 {0}/{1} 段 · ', i, len(trims))+event['state'])
            send=note
            try:
                handle(src,tmp/str(i),False,job['target'],job['minimum'],job.get('cap',44),True,
                       job.get('container','auto'),'plain',False,'strict',trim,partial=True)
            except Skip as exc:raise Skip(tr('第 {0} 段 · {1}', i, exc)) from exc
            finally:send=outer
            path=Path(row['result'])
            with av.open(str(path)) as part:
                first=next(part.decode(video=0))
                parts.append((path,first.pts*first.time_base,b-a))
            rows.append(row)
        if rows:
            if ff:
                for phase in ('trial','review'):
                    low=min(rows,key=lambda x:x[phase+'_worst'])
                    send(**{phase+'_p5':min(x[phase+'_p5'] for x in rows),
                            phase+'_worst':low[phase+'_worst'],phase+'_at':low[phase+'_at']})
                send(smart_mode=smart,vmaf_backend=rows[0]['vmaf_backend'],
                     challenges=' | '.join(x['challenges'] for x in rows if x['challenges']))
            size=sum(x['size'] for x in rows)
            send(size=size,score=min(x['score'] for x in rows),metric='VMAF' if ff else 'SSIM',target=job['target'],
                 cq=tr('分段'),score_origin=tr('各段成片最低均分'),part_scores=' | '.join(
                   tr('第 {0} 段  {1}  ·  {2:.5f}', j, x['cq'], x['score']) for j,x in enumerate(rows,1)))
            if shutil.disk_usage(tmp).free<sum(x['actual'] for x in rows)+32*1024**2:raise Skip(tr('拼接可用空间不足'))
        out=tmp/('merged'+dest.suffix)
        stitch(parts,out,compressed)
        actual=out.stat().st_size
        send(actual=actual)
        if rows:
            gain=100*(1-actual/size)
            send(gain=round(gain,1),encode_seconds=round(time.monotonic()-started,2))
            if actual>=size or gain<job['minimum']:raise Skip(tr('合并后实际节省不足'))
        check()
        if src.stat().st_mtime_ns!=original.st_mtime_ns or src.stat().st_size!=original.st_size:raise Skip(tr('源文件已变动'))
        if dest.exists():raise Skip(tr('已有同名文件，未覆盖'))
        out.rename(dest)
        send(result=str(dest),copy_verified=not compressed)
        return tr('已合并 {0} 段', len(parts))+(tr(' · 原码流一致') if not compressed else tr(' · 已复核'))

def scan(paths,root):
    seen=set()
    for p in paths:
        if p.is_dir():
            def onerror(e): send(warning=str(e))
            for base,dirs,names in os.walk(p,onerror=onerror):
                check()
                dirs[:]=[n for n in dirs if n not in ('ClearFrame_Output','试压样片','ClearFrame_Samples') and not n.startswith('.cf-')
                         and not (Path(base)/n).is_symlink() and (Path(base)/n).resolve()!=root
                         and not getattr(os.path,'isjunction',lambda p:False)(Path(base)/n)]
                for name in names:
                    f=Path(base)/name
                    if re.search(r'\[(?:合并 \d+ 段|Joined \d+)\](?: \(\d+\))?\.[a-zA-Z0-9]+$',name):continue
                    if re.search(r'\[(?:剪辑|Clip) [\d.-]+_[\d.-]+\](?: \(\d+\))?\.[a-zA-Z0-9]+$',name):continue
                    if re.search(r'(?i)(?:\[(?:av1|h\.265)(?:-qsv|-nvenc)?\](?: \(\d+\))?|\.(?:处理中|processing)| - (?:样片|Sample )\d+ - [\d.]+s I?CQ\d+)\.(?:mp4|mkv)$',name): continue
                    if f.suffix.lower() in EXT and not f.is_symlink() and not name.lower().endswith(('.cf-av1.mkv','.cf-hevc.mkv','.cf-av1-qsv.mkv','.cf-hevc-qsv.mkv','.cf-av1-nvenc.mkv','.cf-hevc-nvenc.mkv')) and f not in seen:
                        seen.add(f)
                        yield f,root/p.name/f.parent.relative_to(p)
        elif p not in seen:
            seen.add(p)
            yield p,root

def main(job):
    global codec,cancel,ff,send,smart,portrait_mode,preset,temporal
    i18n.set_language(job.get('language','zh'))
    codec=job['codec']
    cancel=Path(job['cancel']).resolve()
    ff=job.get('ff')
    portrait_mode=bool(job.get('portrait') and job.get('compress',True))
    smart=bool((job.get('smart') or portrait_mode) and job.get('compress',True))
    preset='p7' if job.get('preset')=='p7' else 'p6'
    temporal=bool(codec.endswith('_nvenc') and job.get('temporal'))
    if smart and not ff:raise ValueError(tr('智能模式需要 libvmaf'))
    target=job['target']
    root=Path(job['root']).resolve()
    paths=[Path(x).resolve() for x in job['paths']]
    if any(p.is_dir() and (root==p or root in p.parents) for p in paths):
        raise ValueError(tr('请将输出设为独立子目录或其他位置'))
    root.mkdir(parents=True,exist_ok=True)
    compress=job.get('compress',True)
    trim=job.get('trim')
    trims=job.get('trims') or ([trim] if trim else [])
    joined=len(trims)>1 and job.get('join',True) and not (compress and job['trial'])
    if not compress and not trims:raise ValueError(tr('请选择压缩或剪辑'))
    for start,end,mode in trims:
        if not 0<=start<36000001 or (end is not None and not start<end<36000001) or mode not in ('before','after','exact'):
            raise ValueError(tr('无效的剪辑范围'))
    try:
        if compress:test(codec)
    except Exception as exc:
        raise RuntimeError(tr('{0} 无法启动。请检查显卡驱动或切换编码设备。{1}', codec, exc)) from exc
    send(state=tr('扫描文件夹…'))
    excluded={Path(s) for s in job.get('exclude',())}
    files=[(src,folder) for src,folder in scan(paths,root) if src not in excluded]
    if not files: raise ValueError(tr('没有找到支持的视频'))
    report=root/(time.strftime(tr('报告_%Y%m%d_%H%M%S_'))+uuid.uuid4().hex[:5]+'.csv')
    tasks=[(src,folder,part,k) for src,folder in files
           for k,part in enumerate([None] if joined else (trims or [None]),1)]
    send(total=len(tasks),report=str(report))
    emit=send
    keys='file media seconds mbps size metric target cq score estimated actual gain state result encoder cap audio_kbps samples history encode_seconds container planned trial_score review_mode review_done review_seconds score_origin review_samples review_reason sar dar out_sar out_dar video_start timeline_shift out_video_start sync_result sync_error_ms operation requested cut_start cut_end original_seconds source_size copy_verified cut_range part_scores segment_index'.split()
    keys+='smart_mode vmaf_backend challenges trial_p5 trial_worst trial_at review_p5 review_worst review_at'.split()
    keys+='pts_count pts_full pts_details pts_retests'.split()
    keys+='nv_settings face_status face_times face_limit face_trial face_review face_fallback'.split()
    with report.open('x',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream)
        writer.writerow(tr('源文件 编码与分辨率 秒 Mbps 原片或选段字节 指标 目标 CQ或ICQ 得分 估算字节 成片字节 节省百分比 状态 输出 目标编码 参数上限 音频kbps 样本数 试压明细 整片转码秒数 封装 目标成片 试压最低分 复核模式 执行方式 复核秒数 得分来源 抽查片段 升级原因 原片SAR 原片DAR 成片SAR 成片DAR 原视频起点秒 统一平移秒 成片视频起点秒 原轨道相对视频起点 首尾最大变化毫秒 操作 指定区间 实际起点 实际终点 原片时长 原文件字节 码流一致 实际区间 分段档位和得分 片段序号').split()+tr('智能模式 VMAF引擎 挑战片段起点 试压P5 试压最弱一秒 试压最弱位置秒 成片P5 成片最弱一秒 成片最弱位置秒').split()+tr('时间戳异常位置数 正式编码修复帧数 时间戳处理明细 试压补测起点').split()+tr('NVIDIA设置 人物检测 人物片段起点 纹理门槛 试压纹理 成片纹理 回退智能').split())
        for index,(src,folder,trim,k) in enumerate(tasks,1):
            check()
            row={}
            outcome='completed' if compress or not job['trial'] else 'checked'
            def record(**values):
                row.update(values)
                emit(**values)
            send=record
            if compress and codec.endswith('_nvenc'):
                send(nv_settings='NVENC '+preset.upper()+' · '+tr('时间 AQ')+' '+(tr('开') if temporal else tr('关')))
            review=job.get('review','standard')
            if smart and review=='fast':review='standard'
            send(file=str(src),index=index,stream_copy=not compress,fast_review=compress and not trims and review=='fast',segment_index=(f'{k}/{len(trims)}' if not joined and len(trims)>1 else ''))
            try:
                if joined:state=joined_job(src,folder,trims,job)
                elif compress:
                    send(review_mode=tr('仅试压') if job['trial'] else (tr('选段全检') if trim else tr(REVIEWS[review])),
                         metric='VMAF' if ff else 'SSIM',target=target,operation=tr('剪辑并压缩') if trim else tr('压缩'))
                    state=handle(src,folder,job['trial'],target,job['minimum'],job.get('cap',44),job.get('force',False),
                                 job.get('container','auto'),job.get('naming','codec'),job.get('number',False),review,trim)
                else:
                    state=copy_clip(src,folder,trim,job.get('number',False),job['trial'])
            except Skip as e:
                outcome='skipped'
                state=tr('跳过 · ')+str(e)
            except Stop:
                send(state=tr('已停止'))
                raise
            except Exception as e:
                outcome='failed'
                state=tr('失败 · ')+str(e)[:400]
            finally: send=emit
            row['state']=state.replace('\n',' ')
            def safe(v): return "'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v
            writer.writerow([safe(row.get(k,'')) for k in keys])
            stream.flush()
            send(state=row['state'],outcome=outcome,done=True)
    send(finish=True)

if __name__=='__main__':
    try: main(json.loads(sys.stdin.buffer.readline()))
    except Stop: send(stopped=True)
    except Exception as e: send(error=str(e))
