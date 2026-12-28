"""Windows front end. The media worker runs in its own Python process."""
import os,sys,threading,subprocess,queue,json,tempfile,uuid,shutil,ctypes
from pathlib import Path
from clocktext import time_range
import tkinter as tk
from tkinter import ttk,filedialog,messagebox

HOME=Path(__file__).resolve().parent
PY=Path(sys.executable).with_name('python.exe')
BACKENDS=list(dict.fromkeys([HOME/'.venv'/'Scripts'/'python.exe',PY]))
NAVY='#14283e'
TEAL='#00776e'
BG='#f2f5f8'
MUTED='#52697d'
WHITE='#ffffff'
FONT='Microsoft YaHei UI'
def size(b):
    if b is None:return '—'
    for unit in ('B','KB','MB','GB','TB'):
        if b<1024 or unit=='TB':return f'{b:.1f} {unit}'
        b/=1024

def change_text(row):
    if 'gain' not in row:return '—'
    prefix='实际' if 'actual' in row else '预计'
    gain=row['gain']
    if not gain:return prefix+'基本持平'
    return prefix+('缩小' if gain>0 else '增大')+f' {abs(gain):.1f}%'

def call(args):
    return subprocess.check_output(args,stderr=subprocess.STDOUT,creationflags=0x08000000,timeout=25).decode(errors='replace').strip()

ENCODERS=('av1_qsv','hevc_qsv','av1_nvenc','hevc_nvenc')
LABELS=('AV1 · Intel 核显','H.265 · Intel 核显','AV1 · NVIDIA 独显','H.265 · NVIDIA 独显')
PREF=HOME/'encoder.json'
def preferred():
    try:
        val=json.loads(PREF.read_text('utf8'))['encoder']
        if val in ENCODERS:return val
    except (OSError,KeyError,ValueError,TypeError):pass
    return 'av1_qsv'

def remember(value):
    try:
        with tempfile.NamedTemporaryFile(mode='w',dir=HOME,delete=False,encoding='utf8') as f:
            json.dump({'encoder':value},f)
        os.replace(f.name,PREF)
    except OSError:pass

def probe():
    err=''
    for path in BACKENDS:
        if not path.exists():continue
        try:
            setup="""import av,PIL,sys,runpy
mod=runpy.run_path(sys.argv[1])
assert 'ssim' in av.filter.filters_available
for enc in dict.fromkeys((sys.argv[2],'av1_qsv','av1_nvenc','hevc_qsv','hevc_nvenc')):
    try:mod['test'](enc)
    except Exception:continue
    print(enc)
    break
else:raise RuntimeError('No QSV / NVENC device')
"""
            gpu=call([path,'-c',setup,HOME/'engine.py',preferred()]).splitlines()[-1]
            if gpu not in ENCODERS:continue
            break
        except Exception as exc:err=str(getattr(exc,'output',exc))[-250:]
    else:
        for path in BACKENDS:
            if not path.exists():continue
            try:
                call([path,'-c','import av'])
                return dict(backend=str(path),gpu=None,ff=None)
            except Exception:pass
        return dict(problem='未找到可用的 PyAV 环境。请先运行 Install.cmd 安装依赖。\n'+err)
    ff=None
    for name in [HOME/'ffmpeg.exe',shutil.which('ffmpeg')]:
        if name and Path(name).is_file():
            try:
                if ' libvmaf ' in call([name,'-hide_banner','-filters']):
                    ff=str(name)
                    break
            except Exception:pass
    return dict(backend=str(path),gpu=gpu,ff=ff)

class Window:
    def __init__(self,r):
        self.r=r
        self.q=queue.Queue()
        self.backend=self.ff=None
        self.busy=self.closing=False
        self.paths=[]
        self.viewer=None
        self.rows={}
        self.widgets=[]
        self.out=tk.StringVar()
        self.last_mode=(True,False)
        self.status=tk.StringVar(value='正在测试硬件编码…')
        self.device=tk.StringVar(value='检测硬件编码…')
        self.summary=tk.StringVar(value='等待添加视频')
        self.note=tk.StringVar(value='双击结果可打开样片目录或成片。原文件始终保留。')
        r.title('ClearFrame 1.9   /   视频压缩与剪辑')
        r.configure(bg=BG)
        r.geometry(f'{min(1180,r.winfo_screenwidth()-60)}x{min(820,r.winfo_screenheight()-90)}')
        r.minsize(960,650)
        r.protocol('WM_DELETE_WINDOW',self.close)
        r.option_add('*Font',(FONT,10))
        style=ttk.Style()
        style.theme_use('clam')
        style.configure('Treeview',font=(FONT,10),rowheight=36,background=WHITE,fieldbackground=WHITE,borderwidth=0,foreground=NAVY)
        style.configure('Treeview.Heading',font=(FONT,9,'bold'),background='#e1e9ef',foreground=MUTED,relief='flat',padding=7)
        style.map('Treeview',background=[('selected','#d7eee9')],foreground=[('selected',NAVY)])
        style.configure('TCombobox',padding=5,arrowsize=14)
        style.map('TCombobox',fieldbackground=[('readonly',WHITE)],foreground=[('readonly',NAVY)])
        style.configure('Horizontal.TProgressbar',background=TEAL,troughcolor='#dbe4e9',borderwidth=0)
        h=tk.Frame(r,bg=NAVY)
        h.pack(fill='x')
        self.label(h,'ClearFrame',18,WHITE,True).pack(side='left',padx=(24,14),pady=16)
        self.label(h,'本地压缩与剪辑',11,'#b5cadc').pack(side='left')
        self.label(h,self.device,10,'#83e4d1',True).pack(side='right',padx=24)
        tools=self.bar()
        self.btn(tools,'＋ 添加视频',self.addfiles)
        self.btn(tools,'添加文件夹',self.addfolder)
        self.btn(tools,'清空',self.clear)
        self.btn(tools,'处理明细',self.details,lock=False)
        self.label(tools,self.summary,10,MUTED).pack(side='right')
        action=self.bar()
        self.compress=tk.BooleanVar(value=True)
        self.trim=tk.BooleanVar(value=False)
        self.segments=[]
        self.join=True
        self.begin=tk.StringVar(value='00:00:00')
        self.until=tk.StringVar()
        self.mode_hint=tk.StringVar()
        for title,var in [('压缩视频',self.compress),('剪辑视频',self.trim)]:
            w=tk.Checkbutton(action,text=title,variable=var,command=self.mode_changed,bg=BG,fg=NAVY,
                             font=(FONT,10,'bold'),activebackground=BG,selectcolor=WHITE)
            w.pack(side='left',padx=(0,16))
            self.widgets.append(w)
        self.label(action,self.mode_hint,9,TEAL).pack(side='left')
        self.trimbar=self.bar()
        self.single=tk.Frame(self.trimbar,bg=BG)
        self.single.pack(side='left')
        self.multi=tk.Frame(self.trimbar,bg=BG)
        self.multi_caption=tk.StringVar()
        self.label(self.multi,self.multi_caption,10,TEAL,True).pack(side='left',padx=(0,10))
        self.btn(self.multi,'恢复单段',self.single_mode)
        for title,var in [('保留从',self.begin),('到',self.until)]:
            self.label(self.single,title,10,NAVY).pack(side='left',padx=(0,7))
            field=ttk.Entry(self.single,textvariable=var,width=14,font=('Consolas',11))
            field.pack(side='left',padx=(0,12),ipady=4)
            self.widgets.append(field)
        self.label(self.single,'终点留空到片尾',9,MUTED).pack(side='left',padx=(0,10))
        self.snap=ttk.Combobox(self.trimbar,values=['向前找关键帧','向后找关键帧','仅精确匹配'],width=16,font=(FONT,10),state='readonly')
        self.snap.current(0)
        self.snap.pack(side='left')
        self.widgets.append(self.snap)
        self.view_button=self.btn(self.trimbar,'▶  剪辑预览',self.open_preview,TEAL,side='right')
        options=self.bar()
        self.encoderbar=options
        def combo(title,values,w,idx=0):
            self.label(options,title,9,MUTED).pack(side='left',padx=(0,6))
            b=ttk.Combobox(options,values=values,width=w,font=(FONT,9),state='readonly')
            b.current(idx)
            b.pack(side='left',padx=(0,10))
            self.widgets.append(b)
            return b
        self.codec=combo('编码',LABELS,21)
        self.codec.bind('<<ComboboxSelected>>',self.device_change)
        self.metric=combo('指标',['SSIM'],8)
        self.quality=combo('画质下限',['0.980','0.985','0.990','0.992','0.995','0.997'],8,2)
        self.minimum=combo('至少节省',['5%','10%','15%','20%','30%','40%'],6,3)
        self.metric.bind('<<ComboboxSelected>>',self.metric_change)
        self.cap=combo('参数上限',['28','36','44','48'],4,2)
        self.force=tk.BooleanVar(value=False)
        forcebox=tk.Checkbutton(tools,text='忽略预估，按成片筛选',variable=self.force,bg=BG,fg=MUTED,font=(FONT,9),activebackground=BG)
        forcebox.pack(side='left',padx=(4,0))
        self.widgets.append(forcebox)
        self.forcebox=forcebox
        options=self.bar()
        self.review=combo('成片复核',['快速','标准','严格'],7,1)
        self.review.bind('<<ComboboxSelected>>',self.show_review)
        self.container=combo('封装',['自动','MP4','MKV'],7)
        self.naming=combo('成片命名',['原名 + 编码','原名','原名 + 编码 + 设备'],20)
        self.conflict=combo('遇到同名',['跳过','自动编号'],10)
        self.example=tk.StringVar(value='旅行 [AV1].mp4 或 .mkv')
        self.label(options,self.example,9,TEAL).pack(side='left',padx=(5,0))
        for control in (self.container,self.naming):
            control.bind('<<ComboboxSelected>>',self.name_example)
        outrow=self.bar()
        self.label(outrow,'输出目录',9,MUTED).pack(side='left',padx=(0,8))
        self.entry=ttk.Entry(outrow,textvariable=self.out)
        self.entry.pack(side='left',fill='x',expand=True,ipady=5,padx=(0,8))
        self.widgets.append(self.entry)
        self.btn(outrow,'更改',self.pick)
        self.btn(outrow,'打开目录',self.openout,lock=False)
        bottom=tk.Frame(r,bg=WHITE)
        bottom.pack(side='bottom',fill='x')
        self.go=self.btn(bottom,'开始批量压缩',lambda:self.start(False),TEAL,side='right')
        self.preview=self.btn(bottom,'只试压',lambda:self.start(True),NAVY,side='right')
        self.stopbutton=self.btn(bottom,'停止',self.stop,side='right',lock=False)
        self.stopbutton.config(state='disabled')
        self.label(bottom,self.status,10,NAVY,True).pack(side='left',padx=22,pady=23)
        self.pb=ttk.Progressbar(r,mode='determinate')
        self.pb.pack(side='bottom',fill='x',ipady=0)
        self.label(r,self.note,9,MUTED).pack(side='bottom',fill='x',padx=24,pady=10)
        area=tk.Frame(r,bg=WHITE)
        area.pack(fill='both',expand=True,padx=22,pady=(15,0))
        self.table=ttk.Treeview(area,show='headings',columns=list('abcdefgh'),selectmode='browse')
        for key,title,w in zip('abcdefgh',['视频文件','原编码 / 尺寸','原大小','档位','评分','预计 / 实际','体积变化','处理状态'],[186,145,90,54,87,110,134,197]):
            self.table.heading(key,text=title,anchor='w')
            self.table.column(key,width=w,minwidth=130 if key=='g' else 40,stretch=True)
        scroll=ttk.Scrollbar(area,orient='vertical',command=self.table.yview)
        scroll.pack(side='right',fill='y')
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(fill='both',expand=True)
        self.table.tag_configure('ok',foreground=TEAL)
        self.table.tag_configure('larger',foreground='#93500c')
        self.table.tag_configure('bad',foreground='#aa5026')
        self.table.bind('<Double-1>',self.openrow)
        self.table.bind('<<TreeviewSelect>>',self.detail)
        self.empty=self.label(area,'选择几个视频，先看看能省多少空间\n\n只试压会生成短片与同帧对比图',12,MUTED)
        self.empty.place(relx=.5,rely=.53,anchor='center')
        self.mode_changed()
        self.codec.config(state='disabled')
        self.r.after(80,self.poll)
        threading.Thread(target=lambda:self.q.put(probe()),daemon=True).start()

    def label(self,bar,text,n,color,bold=False):
        data={'text':text} if isinstance(text,str) else {'textvariable':text}
        return tk.Label(bar,**data,bg=bar['bg'],fg=color,font=(FONT,n,'bold' if bold else 'normal'),anchor='w')
    def bar(self):
        b=tk.Frame(self.r,bg=BG)
        b.pack(fill='x',padx=22,pady=(14,0))
        return b
    def btn(self,bar,title,cmd,color=WHITE,side='left',lock=True):
        b=tk.Button(bar,text=title,command=cmd,bg=color,fg=NAVY if color==WHITE else WHITE,relief='flat',bd=0,
                    activebackground='#c2e8e1',activeforeground=NAVY,cursor='hand2',padx=14,pady=7,font=(FONT,10,'bold'))
        b.pack(side=side,padx=(0,10))
        if lock:self.widgets.append(b)
        return b
    def single_mode(self):
        self.segments=[]
        self.range_view()
        if self.paths:self.add(self.paths.copy())
    def range_view(self):
        merged=self.segments and self.join and self.trim.get()
        if merged and self.compress.get():
            self.forcebox.config(text='按合并后总大小筛选',state='disabled')
        else:
            self.forcebox.config(text='忽略预估，按成片筛选',state='normal' if self.compress.get() else 'disabled')
        if not self.compress.get():
            for key,text in zip('de',('片段数','总时长') if merged else ('实际起点','实际终点')):
                self.table.heading(key,text=text)
        if self.segments:
            self.single.pack_forget()
            self.multi_caption.set(f'已选 {len(self.segments)} 段   ·   '+('合并为一个视频' if self.join else '分别导出'))
            if not self.multi.winfo_manager():self.multi.pack(side='left',before=self.snap)
            self.view_button.config(text='▶  编辑片段列表')
        else:
            self.multi.pack_forget()
            if not self.single.winfo_manager():self.single.pack(side='left',before=self.snap)
            self.view_button.config(text='▶  剪辑预览 / 多段')
    def mode_changed(self):
        if self.busy:return
        compress,trim=self.compress.get(),self.trim.get()
        if self.last_mode!=(compress,trim):
            self.last_mode=(compress,trim)
            if self.paths:self.add(self.paths.copy())
        if trim:
            if not self.trimbar.winfo_manager():self.trimbar.pack(fill='x',padx=22,pady=(10,0),before=self.encoderbar)
        else:self.trimbar.pack_forget()
        self.snap.config(state='disabled' if compress else 'readonly')
        self.go.config(text=('剪辑并压缩' if trim else '开始批量压缩') if compress else '导出无损片段')
        self.preview.config(text='只试压' if compress else '检查剪点')
        for b in (self.go,self.preview):b.config(state='normal' if trim or compress else 'disabled')
        for w in (self.codec,self.metric,self.quality,self.minimum,self.cap,self.container,self.naming,self.review):
            w.config(state='readonly' if compress and not (w is self.review and trim) else 'disabled')
        self.mode_hint.set(('按画面帧取指定区间，压缩收益与原片同一段比较，成片执行选段全检。' if trim else '保留整段视频，按画质和节省门槛筛选。') if compress else
                           ('原码流直拷。起点按关键帧对齐，终点可能略提前。建议先检查剪点。' if trim else '请至少选择一项操作。'))
        self.empty.config(text='添加视频后双击预览，可保留一段或多段' if trim else '选择几个视频，先看看能省多少空间\n\n只试压会生成短片与同帧对比图')
        self.table.heading('c',text='选段大小' if compress and trim else '原大小')
        for key,name,width in zip('defg',('档位','评分','预计 / 实际','体积变化') if compress else ('实际起点','实际终点','片段大小','处理方式'),
                                  (54,87,110,134) if compress else (114,114,95,95)):
            self.table.heading(key,text=name)
            self.table.column(key,width=width,minwidth=40 if compress and key!='g' else min(130,width))
        self.range_view()
        self.device_change()
    def show_review(self,*_):
        self.note.set([
            '快速 · 仅校验封装、轨道、时长、首帧和可用帧数。成片不重新评分，表中显示试压分。',
            '标准 · 分散抽查片头、中间和片尾。短片或抽查异常时进行全片复核。',
            '严格 · 逐帧检查成片与原片的帧数和时间戳，核对附属轨道包数，全片抽帧评分。'][self.review.current()])
    def name_example(self,*_):
        if self.trim.get() and self.segments:
            self.example.set('原名 [合并 '+str(len(self.segments))+' 段]' if self.join else '原名 [剪辑 起点_终点]')
            return
        if not self.compress.get():
            self.example.set('原名 [剪辑 起点_终点] · 保留原封装')
            return
        code,hardware=ENCODERS[self.codec.current()].split('_')
        c='AV1' if code=='av1' else 'H.265'
        ending=['.mp4 或 .mkv','.mp4','.mkv'][self.container.current()]
        stem='旅行'
        if self.paths and self.paths[0].is_file():
            stem=self.paths[0].stem
            if len(stem)>14:stem=stem[:12]+'…'
        if self.trim.get():stem+=' [剪辑 …]'
        self.example.set(stem+[f' [{c}]','',f' [{c}-{hardware.upper()}]'][self.naming.current()]+ending)
    def device_change(self,*_):
        self.name_example()
        if not self.compress.get():
            self.device.set('无损剪辑  /  无需编码器' if self.trim.get() else '等待选择')
            return
        enc=ENCODERS[self.codec.current()]
        text='Intel QSV  /  ICQ' if enc.endswith('_qsv') else 'NVIDIA NVENC  /  CQ'
        self.device.set(text+('   ·   就绪' if enc==getattr(self,'probed',None) else '   ·   运行时检测'))
        self.table.heading('d',text='ICQ / CQ' if self.rows else ('ICQ' if enc.endswith('_qsv') else 'CQ'))
    def metric_change(self,*_):
        v=self.metric.current()==1
        self.quality.configure(values=['94','95','96','97','98'] if v else ['0.980','0.985','0.990','0.992','0.995','0.997'])
        self.quality.current(2)
    def addfiles(self):
        self.add(filedialog.askopenfilenames(filetypes=[('视频','*.mp4 *.mkv *.mov *.avi *.m4v *.webm *.ts *.mts *.m2ts *.flv *.wmv *.mpg *.mpeg'),('所有文件','*.*')]))
    def addfolder(self):
        p=filedialog.askdirectory()
        if p:self.add([p])
    def add(self,paths):
        if not paths:return
        for s in paths:
            p=Path(s).resolve()
            if p not in self.paths:self.paths.append(p)
        if not self.out.get():
            p=self.paths[0]
            self.out.set(str((p if p.is_dir() else p.parent)/'ClearFrame_Output'))
        self.reset()
        self.name_example()
        for p in self.paths:
            folder=p.is_dir()
            self.table.insert('','end',values=[p.name or str(p),'含子目录' if folder else '—','—' if folder else size(p.stat().st_size),'—','—','—','—','等待处理'])
        self.summary.set(f'{len(self.paths)} 个来源  ·  处理列表中全部项目')
        self.note.set('双击待处理视频打开剪辑预览。批量处理共用同一份片段列表。' if self.trim.get() else '只试压会为全部来源生成无声样片和 A/B 同帧截图。建议先选 1～3 个视频。')
    def reset(self):
        self.table.delete(*self.table.get_children())
        self.rows={}
        self.empty.place_forget()
        self.pb['value']=0
    def clear(self):
        self.reset()
        self.paths=[]
        self.out.set('')
        self.segments=[]
        self.join=True
        self.begin.set('00:00:00')
        self.until.set('')
        self.range_view()
        self.name_example()
        self.empty.place(relx=.5,rely=.53,anchor='center')
        self.summary.set('等待添加视频')
        self.note.set('原文件始终保留。')
    def pick(self):
        d=filedialog.askdirectory()
        if d:self.out.set(d)
    def openout(self):
        if self.out.get() and Path(self.out.get()).is_dir():os.startfile(str(Path(self.out.get()).resolve()))
        else:messagebox.showinfo('输出目录','开始任务后会自动创建目录。')
    def selected(self):
        return self.rows.get(self.table.focus(),{})
    def detail(self,*_):
        item=self.selected()
        if item:
            ratios=f"   SAR {item['sar']}  ·  DAR {item['dar']}" if item.get('sar') else ''
            self.note.set(item.get('state','')+ratios+'   |   '+str(item.get('result') or (item.get('file','') if item.get('done') else item.get('planned') or item.get('file',''))))
    def details(self):
        row=self.selected()
        cut=''
        if row.get('requested'):
            cut='指定范围    '+row['requested'].replace(' | ','\n                  ')+'\n实际范围    '+row.get('cut_range','无法确定').replace(' | ','\n                  ')+'\n'
            if row.get('segments'):cut+=f"共 {row['segments']} 段    实际总时长 {row.get('cut_end','')}\n"
            if row.get('part_scores'):cut+='各段档位和评分\n'+row['part_scores'].replace(' | ','\n')+'\n'
            if row.get('operation') in ('无损剪辑','多段无损剪辑'):
                cut+='直拷验证    '+('轨道数据包一致' if row.get('copy_verified') else '未导出')+'\n'
        if row and not row.get('history'):
            return messagebox.showinfo('处理明细',Path(row['file']).name+'\n\n'+cut+row.get('state','')+'\n'+row.get('result',''))
        if not row:
            return messagebox.showinfo('试压明细','请先选中一条已经试压的记录。')
        info=f"{Path(row['file']).name}\n{row.get('media','')}    {row.get('mbps')} Mbps    {row.get('seconds')} 秒\n{row.get('encoder')}    {row.get('metric')} ≥ {row.get('target')}    参数上限 {row.get('cap')}\n{row.get('samples')} 段抽样    音频约 {row.get('audio_kbps')} kbps\n\n"
        if cut:info+=cut+'\n'
        if row.get('sar'):
            info+=f"原片    像素比 SAR {row['sar']}    显示比 DAR {row['dar']}\n"
        if row.get('out_sar'):
            info+=f"成片    像素比 SAR {row['out_sar']}    显示比 DAR {row['out_dar']}    ✓ 一致\n"
        elif row.get('sar') not in (None,'1:1'):
            info+='PNG 截图保留原始像素，实际显示比例请看视频样片。\n'
        if 'video_start' in row:
            info+=f"原片视频起点 {row['video_start']:.3f} 秒    计划统一平移 {row['timeline_shift']:+.3f} 秒\n"
        if 'out_video_start' in row:
            info+=f"成片视频起点 {row['out_video_start']:.3f} 秒\n"
        if row.get('sync_error_ms') is not None:
            info+=f"原片相对视频起点    {row['sync_result']}\n首尾时间差最大变化    {row['sync_error_ms']:.3f} ms\n"
        if 'gain' in row:
            info+='体积变化    '+change_text(row)+'\n'
            if row['gain']<0:
                info+='当前画质要求下体积可能增加。建议保留原片。\n'
        if row.get('result'):
            info+='已保存    '+row['result']+'\n\n'
        elif row.get('done'):
            info+='未保存成片，原片保留。\n\n'
        else:
            info+='计划输出    '+row.get('planned','')+'\n\n'
        if row.get('review_done'):
            info+=f"成片复核    {row['review_done']}   ·   {row['review_seconds']:.2f} 秒\n"
            info+=f"{row.get('score_origin','')}    {row.get('score','—')}\n"
            if row.get('review_reason'):info+='转为严格复核    '+row['review_reason']+'\n'
            if row.get('review_samples'):info+='抽查明细    '+row['review_samples'].replace(' | ','\n                    ')+'\n'
            info+='\n'
        info+='各档最低片段均分与估计收益\n'+row['history'].replace(' | ','\n')
        info+='\n\n未达标的档位会提前停止测试。\n'+row.get('state','')
        messagebox.showinfo('试压明细',info)
    def open_preview(self):
        if self.busy:return
        if self.viewer and not self.viewer.closed:
            self.viewer.win.lift()
            return
        if not self.backend:return messagebox.showinfo('剪辑预览','请等待运行环境检测完成。')
        if not self.paths:
            self.addfiles()
            if not self.paths:return
        row=self.selected()
        if row.get('file'):path=Path(row['file'])
        elif self.table.focus() and not self.rows:path=self.paths[self.table.index(self.table.focus())]
        else:path=self.paths[0]
        if path.is_dir():
            file=filedialog.askopenfilename(title='选择文件夹中要预览的视频',initialdir=str(path),
                filetypes=[('视频','*.mp4 *.mkv *.mov *.avi *.m4v *.webm *.ts *.mts *.m2ts *.flv *.wmv *.mpg *.mpeg'),('所有文件','*.*')])
            if not file:return
            if not Path(file).resolve().is_relative_to(path.resolve()):
                return messagebox.showinfo('剪辑预览','请选择当前来源文件夹中的视频。')
            path=Path(file)
        if not path.is_file():return messagebox.showinfo('剪辑预览','找不到原片，请重新添加。')
        try:
            from preview import Preview
            self.viewer=Preview(self,path)
        except Exception as exc:messagebox.showerror('无法打开预览',str(exc))
    def openrow(self,*_):
        row=self.selected()
        if self.trim.get() and not row and not self.busy:return self.open_preview()
        if row.get('result') and Path(row['result']).exists():os.startfile(row['result'])
        elif row and (row.get('history') or row.get('requested')):self.details()
        elif row:messagebox.showinfo('处理详情',row['file']+'\n\n'+row.get('state',''))
    def lock(self,busy):
        self.busy=busy
        for b in self.widgets:b.config(state='disabled' if busy else ('readonly' if isinstance(b,ttk.Combobox) else 'normal'))
        self.stopbutton.config(state='normal' if busy else 'disabled')
        if not busy:self.mode_changed()
    def start(self,trial):
        if self.busy:return
        if not self.backend:return messagebox.showinfo('环境检测',self.status.get()+'\n'+self.note.get())
        if not self.compress.get() and not self.trim.get():return
        trims=[]
        if self.trim.get():
            try:
                mode=('before','after','exact')[self.snap.current()]
                trims=[(*time_range(a,b),mode) for a,b in (self.segments or [(self.begin.get(),self.until.get())])]
            except ValueError as exc:return messagebox.showwarning('请检查剪辑时间',str(exc))
        if not self.paths or not self.out.get().strip():return messagebox.showinfo('准备任务','请先选择视频和输出目录。')
        self.reset()
        self.device_change()
        self.lock(True)
        self.cancel=Path(tempfile.gettempdir())/('cf-'+uuid.uuid4().hex+'.stop')
        self.count=self.saved=self.complete=self.fail=self.skip=0
        self.total=1
        self.trial=trial
        self.current=None
        self.status.set('正在启动…')
        self.summary.set('正在扫描')
        self.show_review() if not trial else self.note.set('只试压会保留样片和同帧对比图，不会进行成片复核。')
        if trims:self.note.set('本批次使用同一组剪点。多段试压时会分别生成样片。')
        job=dict(trims=trims,join=self.join,compress=self.compress.get(),review=("fast","standard","strict")[self.review.current()],codec=ENCODERS[self.codec.current()],container=('auto','mp4','mkv')[self.container.current()],
                 naming=('codec','plain','device')[self.naming.current()],number=self.conflict.current()==1,target=float(self.quality.get()),minimum=int(self.minimum.get()[:-1]),
                 cap=int(self.cap.get()),force=self.force.get(),ff=self.ff if self.metric.current()==1 else None,paths=list(map(str,self.paths)),trial=trial,root=self.out.get(),cancel=str(self.cancel))
        threading.Thread(target=self.worker,args=(job,),daemon=True).start()
    def worker(self,job):
        try:
            with subprocess.Popen([self.backend,'-X','utf8',str(HOME/'engine.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT,creationflags=0x08000000) as p:
                p.stdin.write(json.dumps(job).encode()+b'\n')
                p.stdin.close()
                log=''
                for line in p.stdout:
                    try:self.q.put(json.loads(line))
                    except ValueError:log=(log+line.decode(errors='replace'))[-750:]
                if p.wait():self.q.put({'error':log or f'编码进程退出 {p.returncode}'})
        except Exception as exc:self.q.put({'error':str(exc)})
        finally:self.q.put({'end':True})
    def stop(self):
        self.cancel.touch()
        self.status.set('正在清理临时文件…')
        self.stopbutton.config(state='disabled')
    def close(self):
        if self.viewer:self.viewer.close()
        if self.busy:
            self.closing=True
            self.stop()
        else:self.r.destroy()
    def poll(self):
        try:
            for _ in range(100):self.event(self.q.get_nowait())
        except queue.Empty:pass
        if self.closing and not self.busy:self.r.destroy()
        else:self.r.after(90,self.poll)
    def event(self,d):
        if 'backend' in d:
            self.backend,self.ff=d['backend'],d['ff']
            self.codec.config(state='readonly')
            self.probed=d['gpu']
            if self.probed:self.codec.current(ENCODERS.index(self.probed))
            else:
                self.compress.set(False)
                self.trim.set(True)
            self.mode_changed()
            self.device_change()
            self.status.set('已就绪   ·   仅在本机处理')
            if self.ff:self.metric.configure(values=['SSIM','VMAF'])
            return
        if 'problem' in d:
            self.device.set('环境未就绪')
            self.status.set('编码器检测失败')
            self.note.set(d['problem'].splitlines()[0])
            messagebox.showwarning('环境检测',d['problem'])
            return
        if 'end' in d:
            self.lock(False)
            self.cancel.unlink(missing_ok=True)
            return
        if 'error' in d:
            self.status.set('任务异常')
            messagebox.showerror('任务异常',d['error'])
            return
        if 'warning' in d:
            self.note.set('无法扫描  '+d['warning'])
            return
        if 'total' in d:
            self.total=d['total']
            if self.compress.get():
                self.probed=ENCODERS[self.codec.current()]
                remember(self.probed)
            self.device_change()
        if 'finish' in d or 'stopped' in d:
            self.status.set(('已停止' if 'stopped' in d else '处理结束')+f'   ·   成功 {self.complete}    跳过 {self.skip}    失败 {self.fail}')
            self.note.set('双击查看实际范围。仅检查剪点，未写出视频。' if self.trial and not self.compress.get() else '双击打开样片或成片。处理明细及 CSV 可查看实际剪辑时间。')
            return
        if 'file' in d:
            self.current=self.table.insert('','end')
            self.rows[self.current]={}
            self.table.see(self.current)
        if 'state' in d:self.status.set(d['state'][:42])
        if not self.current:return
        row=self.rows[self.current]
        row.update(d)
        if d.get('done'):
            self.count+=1
            if row.get('result') or d['state'].startswith('已检查'):
                self.complete+=1
                if self.compress.get() and (not self.trial or row.get('gain',0)>=int(self.minimum.get()[:-1])):
                    self.saved+=max(0,row['size']-row.get('actual',row.get('estimated',0)))
            elif d['state'].startswith('跳过'):self.skip+=1
            else:self.fail+=1
            self.pb['value']=self.count/self.total*100
        tag='ok' if row.get('result') else 'bad' if row.get('done') else ''
        if row.get('gain',0)<0 and row.get('done'):tag='larger'
        self.summary.set(f'{self.count} / {self.total}    ·    '+('预计可节省  ' if self.trial else '成片比原片小  ')+size(self.saved))
        label=row.get('state','等待')
        if row.get('done') and row.get('result') and 'review_done' in row:
            label=f"完成 · {row['review_done']} {row['review_seconds']:.2f} 秒"
        if row.get('sar') not in (None,'1:1') and row.get('done') and row.get('result'):
            label+=' · 比例保留'
        vals=[Path(row['file']).name,row.get('media','—'),size(row.get('size')),row.get('cq','—'),(('试 ' if row.get('review_done')=='快速' else '')+f"{row['score']:.4f}" if 'score' in row else '—'),
              ('' if 'actual' in row else '≈ ') +size(row.get('actual',row.get('estimated'))),
              change_text(row),label]
        if row.get('segment_index'):vals[0]=f"[{row['segment_index']}] {vals[0]}"
        if not self.compress.get():
            vals[3:7]=[row.get('cut_start','—'),row.get('cut_end','—'),size(row.get('actual')),'原码流直拷']
            if row.get('segments'):
                vals[6]='无损合并'
                self.table.heading('d',text='片段数')
                self.table.heading('e',text='总时长')
            self.summary.set(f'{self.count} / {self.total}    ·    '+('检查剪点' if self.trial else '无损剪辑'))
            if label.startswith('已检查'):tag='ok'
        self.table.item(self.current,values=vals,tags=(tag,))
        if row.get('result') and d.get('done'):
            self.note.set('已保存  '+row['result'])
        elif d.get('done') and label.startswith('已检查'):
            self.note.set('实际范围  '+row['cut_range']+'  ·  本次未导出视频')
        elif d.get('done'):
            self.note.set('未保存成片，原片保留。  '+row.get('file',''))
        elif 'planned' in d:
            self.note.set('计划成片  '+d['planned'])
if __name__=='__main__':
    ctypes.windll.user32.SetProcessDPIAware()
    root=tk.Tk()
    app=Window(root)
    root.mainloop()
