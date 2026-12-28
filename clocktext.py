"""Time entry shared by the Tk window and command-line tests."""
from i18n import tr
import re

def parse_clock(text,blank=None):
    text=text.strip().replace('：',':')
    if not text:return blank
    if not re.fullmatch(r'(?:[0-9]+:){0,2}[0-9]+(?:\.[0-9]{1,3})?',text):
        raise ValueError(tr('时间格式示例：90、01:30 或 00:01:30.500'))
    parts=text.split(':')
    if any(float(t)>=60 for t in parts[1:]):raise ValueError(tr('冒号后的分、秒需小于 60。'))
    value=0.
    for t in parts:value=value*60+float(t)
    if value>36000000:raise ValueError(tr('时间超出范围。'))
    return round(value,3)

def time_range(a,b):
    start,end=parse_clock(a,0.),parse_clock(b)
    if end is None and start==0:raise ValueError(tr('请填写要保留的起点或终点。终点留空可保留到片尾。'))
    if end is not None and end<=start:raise ValueError(tr('结束时间必须晚于开始时间。'))
    return start,end

def clock(sec):
    if sec is None:return tr('片尾')
    ms=round(float(sec)*1000)
    h,ms=divmod(ms,3600000)
    m,ms=divmod(ms,60000)
    s,ms=divmod(ms,1000)
    return f'{h:02}:{m:02}:{s:02}'+(f'.{ms:03}' if ms else '')
