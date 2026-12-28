"""Set display dimensions in a new, closed MKV before publishing it.
Only the Tracks payload may change. Keep the size, offsets and media packets fixed.
"""
from i18n import tr
from fractions import Fraction
from zlib import crc32

class LayoutError(ValueError): pass

def vint(buf,pos,limit,tag=False):
    if pos>=limit or not buf[pos]:raise LayoutError(tr('无效的 EBML 字段'))
    size=9-buf[pos].bit_length()
    if pos+size>limit or (tag and size>4):raise LayoutError(tr('EBML 字段越界'))
    x=int.from_bytes(buf[pos:pos+size],'big')
    if not tag:x&=(1<<(7*size))-1
    return x,pos+size

def fields(buf,begin,end):
    pos=begin
    while pos<end:
        tag,k=vint(buf,pos,end,True)
        size,start=vint(buf,k,end)
        if start+size>end:raise LayoutError(tr('轨道字段超出头部'))
        yield tag,pos,start,start+size
        pos=start+size

def size_bytes(size):
    for n in range(1,9):
        if 0<=size<(1<<(7*n))-1:
            return ((1<<(7*n))+size).to_bytes(n,'big')
    raise LayoutError(tr('无效的头部长度'))

def field(tag,content):
    return tag.to_bytes((tag.bit_length()+7)//8,'big')+size_bytes(len(content))+content

def uint(tag,x):
    return field(tag,x.to_bytes(max(1,(x.bit_length()+7)//8),'big'))

def pad(size):
    if not size:return b''
    for n in range(1,9):
        k=size-1-n
        if 0<=k<(1<<(7*n))-1:
            return b'\xec'+((1<<(7*n))+k).to_bytes(n,'big')+bytes(k)
    raise LayoutError(tr('MKV 头部没有足够的保留空间'))

def dimensions(w,h,sar):
    # Prefer ordinary pixel display dimensions; otherwise store the exact DAR.
    if (w*sar).denominator==1:
        x,y,unit=int(w*sar),h,0
    elif (h/sar).denominator==1:
        x,y,unit=w,int(h/sar),0
    else:
        dar=Fraction(w,h)*sar
        x,y,unit=dar.numerator,dar.denominator,3
    return uint(0x54b0,x)+uint(0x54ba,y)+uint(0x54b2,unit)

def rewrite(data,w,h,sar):
    tracks=list(fields(data,0,len(data)))
    replacements=[]
    for t,_,start,end in tracks:
        if t!=0xae:continue
        entry=list(fields(data,start,end))
        if not any(x[0]==0xe0 for x in entry):continue
        chunks=[]
        for tag,p,a,b in entry:
            if tag==0xbf:raise LayoutError(tr('不支持的嵌套校验'))
            if tag==0xec:continue
            if tag!=0xe0:
                chunks.append(data[p:b])
                continue
            video=list(fields(data,a,b))
            if any(v[0]==0xbf for v in video):raise LayoutError(tr('不支持的嵌套校验'))
            attrs={k:int.from_bytes(data[l:r],'big') for k,_,l,r in video if k in (0xb0,0xba)}
            if attrs!={0xb0:w,0xba:h}:raise LayoutError(tr('MKV 像素尺寸不符'))
            body=b''.join(data[i:j] for k,i,_,j in video if k not in (0x54b0,0x54ba,0x54b2,0xec))
            chunks.append(field(0xe0,body+dimensions(w,h,sar)))
        body=b''.join(chunks)
        if end-start-len(body)==1:
            # Use a two-byte EBML size for a small Video element, absorbing the last byte.
            ix=next(i for i,c in enumerate(chunks) if c[:1]==b'\xe0')
            raw=chunks[ix]
            _,ofs=vint(raw,1,len(raw))
            extra=ofs
            chunks[ix]=raw[:1]+((1<<(7*extra))+len(raw)-ofs).to_bytes(extra,'big')+raw[ofs:]
            body=b''.join(chunks)
        replacements.append((start,end,body+pad(end-start-len(body))))
    if len(replacements)!=1:raise LayoutError(tr('视频轨数量不符'))
    i,j,new=replacements[0]
    result=data[:i]+new+data[j:]
    for t,p,a,b in tracks:
        if t==0xbf:
            if p or b-a!=4 or crc32(data[b:])!=int.from_bytes(data[a:b],'little'):
                raise LayoutError(tr('原轨道校验码不匹配'))
            result=result[:a]+crc32(result[b:]).to_bytes(4,'little')+result[b:]
    if len(result)!=len(data):raise LayoutError(tr('头部长度变化'))
    return result

def set_display(path,w,h,sar):
    # Only call on this job's own scratch file, never the source or a finished copy.
    with path.open('r+b') as f:
        prefix=f.read(256*1024)
        limit=len(prefix)
        pos=0
        segment=False
        while pos<limit:
            tag,k=vint(prefix,pos,limit,True)
            size,a=vint(prefix,k,limit)
            if tag==0x18538067:
                segment=True
                pos=a
                continue
            if segment and tag==0x1654ae6b:
                if size>16*1024*1024:raise LayoutError(tr('轨道头部过大'))
                f.seek(a)
                data=f.read(size)
                if len(data)!=size:raise LayoutError(tr('轨道区截断'))
                updated=rewrite(data,w,h,sar)
                f.seek(a)
                if f.write(updated)!=size:raise LayoutError(tr('轨道区写入不完整'))
                return
            if tag in (0x1f43b675,0xbf):break
            pos=a+size
        raise LayoutError(tr('找不到可用的 MKV 轨道区'))
