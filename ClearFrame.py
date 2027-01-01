"""Windows front end. The media worker runs in its own Python process."""
from i18n import tr
import os,sys,threading,subprocess,queue,json,tempfile,uuid,shutil,ctypes
from pathlib import Path
import i18n
from clocktext import time_range
import tkinter as tk
from tkinter import ttk,filedialog,messagebox

HOME=Path(__file__).resolve().parent
PY=Path(sys.executable).with_name('python.exe')
BACKENDS=list(dict.fromkeys([HOME/'.venv'/'Scripts'/'python.exe',PY]))
from ui import INK as NAVY, GREEN as TEAL, BG, MUTED, WHITE, FONT
import ui

def size(b):
    if b is None:return '—'
    for unit in ('B','KB','MB','GB','TB'):
        if b<1024 or unit=='TB':return f'{b:.1f} {unit}'
        b/=1024

def change_text(row):
    if 'gain' not in row:return '—'
    prefix=tr('实际') if 'actual' in row else tr('预计')
    gain=row['gain']
    if not gain:return prefix+tr('基本持平')
    return prefix+(tr('缩小') if gain>0 else tr('增大'))+f' {abs(gain):.1f}%'

def call(args):
    return subprocess.check_output(args,stderr=subprocess.STDOUT,creationflags=0x08000000,timeout=25).decode(errors='replace').strip()

ENCODERS=('av1_qsv','hevc_qsv','av1_nvenc','hevc_nvenc')
def encoder_labels():
    return (tr('AV1 · Intel 核显'),tr('H.265 · Intel 核显'),tr('AV1 · NVIDIA 独显'),tr('H.265 · NVIDIA 独显'))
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
    print(enc, int('libvmaf' in av.filter.filters_available))
    break
else:raise RuntimeError('No QSV / NVENC device')
"""
            gpu,native=call([path,'-c',setup,HOME/'engine.py',preferred()]).splitlines()[-1].split()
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
        return dict(problem=err)
    if native=='1':return dict(backend=str(path),gpu=gpu,ff='pyav')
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
        r.protocol('WM_DELETE_WINDOW',self.close)
        i18n.set_language(i18n.saved_language())
        self.q=queue.Queue()
        self.backend=self.ff=None
        self.busy=self.closing=False
        self.paths=[]
        self.excluded=set()
        self.viewer=None
        self.rows={}
        self.out=tk.StringVar()
        self.last_mode=(True,False)
        self.expanded=False
        self.compress=tk.BooleanVar(value=True)
        self.trim=tk.BooleanVar(value=False)
        self.force=tk.BooleanVar(value=False)
        self.segments=[]
        self.join=True
        self.begin=tk.StringVar(value='00:00:00')
        self.until=tk.StringVar()
        self.build()
        self.mode_changed()
        self.r.after(80,self.poll)
        threading.Thread(target=lambda:self.q.put(probe()),daemon=True).start()

    def build(self):
        r=self.r
        self.widgets=[]
        self.status=tk.StringVar(value=tr('正在测试硬件编码…'))
        self.device=tk.StringVar(value=tr('检测硬件编码…'))
        self.summary=tk.StringVar(value='')
        self.note=tk.StringVar(value=tr('双击结果可打开样片目录或成片。原文件始终保留。'))
        r.title(tr('ClearFrame 1.13.0   /   视频压缩与剪辑'))
        r.configure(bg=BG)
        self.scale=ui.scale(r)
        if not r.winfo_ismapped():
            width=min(round(1210*self.scale),r.winfo_screenwidth()-40)
            height=min(round(780*self.scale),r.winfo_screenheight()-86)
            r.geometry(f'{width}x{height}')
        r.minsize(round(960*self.scale),round(650*self.scale))
        ui.setup(r)
        header=tk.Frame(r,bg=WHITE)
        header.pack(fill='x')
        ui.mark(header).pack(side='left',padx=(24,11),pady=14)
        self.label(header,'ClearFrame',17,NAVY,True).pack(side='left')
        self.label(header,'1.13.0',9,MUTED).pack(side='left',padx=(8,0),pady=(5,0))
        self.languages=ttk.Combobox(header,values=i18n.LABELS,width=11,state='readonly',font=(FONT,10))
        self.languages.current(i18n.CODES.index(i18n.language()))
        self.languages.pack(side='right',padx=(16,24))
        self.languages.bind('<<ComboboxSelected>>',self.change_language)
        self.widgets.append(self.languages)
        self.label(header,self.device,10,TEAL,True).pack(side='right')
        indicator=tk.Canvas(header,width=10,height=10,bg=WHITE,highlightthickness=0)
        indicator.create_oval(1,1,9,9,fill=TEAL,outline='')
        indicator.pack(side='right',padx=7)
        tk.Frame(r,bg=ui.LINE,height=1).pack(fill='x')

        settings=self.panel()
        action=self.bar(settings)
        self.mode_hint=tk.StringVar()
        for title,var in [(tr('压缩视频'),self.compress),(tr('剪辑视频'),self.trim)]:
            w=ttk.Checkbutton(action,text='  '+title,variable=var,command=self.mode_changed,
                              style='Mode.TCheckbutton',cursor='hand2')
            w.pack(side='left',padx=(0,8))
            self.widgets.append(w)
        self.more=self.btn(action,tr('更多设置'),self.toggle_options,'Quiet',side='right',symbol='settings')
        hint=self.label(action,self.mode_hint,9,MUTED)
        hint.pack(side='left',padx=6,fill='x',expand=True)
        hint.bind('<Configure>',lambda e:hint.config(wraplength=max(100,e.width-6),justify='left'))
        self.trimbar=self.bar(settings)
        self.single=tk.Frame(self.trimbar,bg=WHITE)
        self.single.pack(side='left')
        self.multi=tk.Frame(self.trimbar,bg=WHITE)
        self.multi_caption=tk.StringVar()
        self.label(self.multi,self.multi_caption,10,TEAL,True).pack(side='left',padx=(0,10))
        self.btn(self.multi,tr('恢复单段'),self.single_mode)
        for title,var in [(tr('保留从'),self.begin),(tr('到'),self.until)]:
            self.label(self.single,title,10,NAVY).pack(side='left',padx=(0,7))
            field=ttk.Entry(self.single,textvariable=var,width=12,font=(ui.MONO,10))
            field.pack(side='left',padx=(0,12))
            self.widgets.append(field)
        self.label(self.single,tr('终点留空到片尾'),9,MUTED).pack(side='left',padx=(0,10))
        self.snap=ttk.Combobox(self.trimbar,values=[tr('向前找关键帧'),tr('向后找关键帧'),tr('仅精确匹配')],width=17,font=(FONT,10),state='readonly')
        self.snap.current(0)
        self.snap.pack(side='left')
        self.widgets.append(self.snap)
        self.view_button=self.btn(self.trimbar,tr('剪辑预览'),self.open_preview,'Soft',side='right',symbol='play')
        self.view_button.pack_configure(before=self.single)
        self.encoderbar=self.bar(settings)
        self.options=self.bar(settings)

        def field(parent,col,title,values,weight=1,idx=0):
            parent.columnconfigure(col,weight=weight,uniform='fields')
            pad=(0,12) if col<5 else 0
            caption=self.label(parent,title,9,MUTED)
            caption.grid(row=0,column=col,sticky='w',pady=(0,4))
            b=ttk.Combobox(parent,values=values,width=1,font=(FONT,10),state='readonly')
            b.caption=caption
            b.current(idx)
            b.grid(row=1,column=col,sticky='ew',padx=pad)
            self.widgets.append(b)
            return b

        enc=self.encoderbar
        self.codec=field(enc,0,tr('编码'),encoder_labels(),5)
        self.codec.bind('<<ComboboxSelected>>',self.device_change)
        self.metric=field(enc,1,tr('指标'),['SSIM'],4)
        self.quality=field(enc,2,tr('画质下限'),['0.980','0.985','0.990','0.992','0.995','0.997'],3,2)
        self.minimum=field(enc,3,tr('至少节省'),['5%','10%','15%','20%','30%','40%'],3,3)
        self.metric.bind('<<ComboboxSelected>>',self.metric_change)
        self.cap=field(enc,4,tr('参数上限'),['24','26','28','29','30','32','34','36','40','44','48'],3,9)
        self.review=field(enc,5,tr('成片复核'),[tr('快速'),tr('标准'),tr('严格')],3,1)
        self.review.bind('<<ComboboxSelected>>',self.show_review)
        self.container=field(self.options,0,tr('封装'),[tr('自动'),'MP4','MKV'],3)
        self.naming=field(self.options,1,tr('成片命名'),[tr('原名 + 编码'),tr('原名'),tr('原名 + 编码 + 设备')],5)
        self.conflict=field(self.options,2,tr('遇到同名'),[tr('跳过'),tr('自动编号')],3)
        self.example=tk.StringVar(value=tr('旅行 [AV1].mp4 或 .mkv'))
        self.example_label=self.label(self.options,self.example,9,TEAL)
        self.example_label.grid(row=0,column=3,sticky='ew')
        self.options.columnconfigure(3,weight=7,uniform='fields')
        self.forcebox=ttk.Checkbutton(self.options,variable=self.force,cursor='hand2')
        self.forcebox.grid(row=1,column=3,sticky='w')
        self.widgets.append(self.forcebox)
        self.nvbar=self.bar(settings)
        self.preset=field(self.nvbar,0,tr('NVIDIA 编码预设'),['P6','P7'],3)
        self.temporal=field(self.nvbar,1,tr('时间 AQ'),[tr('关'),tr('开')],3)
        # Keep the queue visible when trimming with advanced options on a small display.
        for col, control in enumerate((self.preset,self.temporal)):
            self.nvbar.columnconfigure(col,weight=0,uniform='')
            control.caption.grid_configure(row=0,column=col*2,pady=0,padx=(0,8))
            control.configure(width=6)
            control.grid_configure(row=0,column=col*2+1)
        self.nvbar.columnconfigure(4,weight=1)
        self.label(self.nvbar,tr('只影响 NVIDIA 编码。P7 更慢，时间 AQ 的效果因场景而异。'),9,MUTED).grid(row=0,column=4,sticky='w')
        for control in (self.container,self.naming):
            control.bind('<<ComboboxSelected>>',self.name_example)
        self.settings_end=tk.Frame(settings,bg=WHITE,height=13)
        self.settings_end.pack(fill='x')

        bottom=tk.Frame(r,bg=WHITE)
        bottom.pack(side='bottom',fill='x')
        actions=tk.Frame(bottom,bg=WHITE)
        actions.pack(side='right',padx=(8,24),pady=13)
        self.go=self.btn(actions,tr('开始批量压缩'),lambda:self.start(False),'Primary',side='right',symbol='play')
        self.preview=self.btn(actions,tr('只试压'),lambda:self.start(True),'Soft',side='right',symbol='sample')
        self.stopbutton=self.btn(actions,tr('停止'),self.stop,'Stop',side='right',lock=False)
        self.stopbutton.pack_forget()
        status=self.label(bottom,self.status,10,NAVY,True)
        status.pack(side='left',padx=24,pady=8,fill='x',expand=True)
        status.bind('<Configure>',lambda e:status.config(wraplength=max(100,e.width-6),justify='left'))
        track=tk.Frame(r,bg=ui.LINE,height=3)
        track.pack(side='bottom',fill='x')
        self.pb=ttk.Progressbar(track,mode='determinate')
        self.pb.place(relwidth=1,height=7,y=-2)
        outrow=tk.Frame(r,bg=BG)
        outrow.pack(side='bottom',fill='x',padx=22,pady=13)
        self.label(outrow,tr('输出目录'),10,MUTED,True).pack(side='left',padx=(0,12))
        self.entry=ttk.Entry(outrow,textvariable=self.out,font=(FONT,10))
        self.entry.pack(side='left',fill='x',expand=True)
        self.widgets.append(self.entry)
        self.btn(outrow,tr('打开目录'),self.openout,side='right',lock=False)
        self.btn(outrow,tr('更改'),self.pick,side='right')

        queue_panel=self.panel(expand=True)
        tools=self.bar(queue_panel)
        self.label(tools,tr('任务列表'),12,NAVY,True).pack(side='left',padx=(0,14))
        self.btn(tools,tr('＋ 添加视频'),self.addfiles,'Primary',side='right')
        self.btn(tools,tr('添加文件夹'),self.addfolder,side='right',symbol='folder')
        self.btn(tools,tr('处理明细'),self.details,'Quiet',side='right',lock=False)
        self.btn(tools,tr('清空'),self.clear,'Quiet',side='right')
        self.remove_button=self.btn(tools,tr('移除选中'),self.remove_selected,'Quiet',side='right')
        self.remove_button.state(['disabled'])
        self.label(tools,self.summary,10,TEAL,True).pack(side='left',fill='x',expand=True)
        note=self.label(queue_panel,self.note,9,MUTED)
        note.pack(side='bottom',fill='x',padx=16,pady=9)
        note.bind('<Configure>',lambda e:note.config(wraplength=max(100,e.width-6),justify='left'))
        tk.Frame(queue_panel,bg=ui.LINE,height=1).pack(side='bottom',fill='x')
        area=tk.Frame(queue_panel,bg=WHITE)
        area.pack(fill='both',expand=True,padx=10,pady=(12,0))
        self.table=ttk.Treeview(area,show='headings',columns=list('abcdefgh'),selectmode='extended',height=1)
        for key,title,w in zip('abcdefgh',[tr('视频文件'),tr('原编码 / 尺寸'),tr('原大小'),tr('档位'),tr('评分'),tr('预计 / 实际'),tr('体积变化'),tr('处理状态')],[180,148,90,76,80,115,148,225]):
            self.table.heading(key,text=title,anchor='w')
            w=round(w*self.scale)
            self.table.column(key,width=w,minwidth=w,stretch=key in 'ah')
        ui.scrollable(self.table)
        self.table.tag_configure('ok',foreground=TEAL)
        self.table.tag_configure('low',foreground='#685022')
        self.table.tag_configure('larger',foreground='#a75512',background='#fff8ed')
        self.table.tag_configure('bad',foreground='#ad4539')
        self.table.tag_configure('alt',background='#f8fafe')
        self.table.bind('<Double-1>',self.openrow)
        self.table.bind('<<TreeviewSelect>>',self.detail)
        self.table.bind('<Delete>',self.remove_selected)
        self.table.bind('<Control-a>',self.select_all)
        self.table.bind('<Control-A>',self.select_all)
        self.table.bind('<Button-3>',self.queue_menu)
        self.context_menu=tk.Menu(self.table,tearoff=False)
        self.context_menu.add_command(label=tr('移除选中'),accelerator='Del',command=self.remove_selected)
        self.empty=tk.Frame(area,bg=WHITE)
        self.empty.place(relx=.5,rely=.5,y=18,anchor='center')
        self.empty_title=self.label(self.empty,tr('添加视频开始处理'),13,NAVY,True)
        self.empty_title.pack(pady=(0,5))
        self.empty_hint=self.label(self.empty,'',10,MUTED)
        self.empty_hint.pack()
        self.empty_icon=ui.mark(self.empty,44)
        for item in (self.empty, self.empty_icon, self.empty_title, self.empty_hint):
            item.configure(cursor='hand2')
            item.bind('<Button-1>',lambda _:self.addfiles() if not self.busy else None)
        def fit_empty(event):
            if event.height>180:
                if not self.empty_icon.winfo_manager():
                    self.empty_icon.pack(before=self.empty_title,pady=(0,12))
            else:self.empty_icon.pack_forget()
            if event.height<110:self.empty_hint.pack_forget()
            elif not self.empty_hint.winfo_manager():self.empty_hint.pack()
        area.bind('<Configure>',fit_empty)

    def panel(self,expand=False):
        box=tk.Frame(self.r,bg=WHITE,highlightbackground=ui.LINE,highlightthickness=1)
        box.pack(fill='both' if expand else 'x',expand=expand,padx=20,pady=(12,0))
        return box

    @staticmethod
    def bar(panel):
        b=tk.Frame(panel,bg=WHITE)
        b.pack(fill='x',padx=16,pady=(10,0))
        return b

    def btn(self,bar,title,cmd,kind='Plain',side='left',lock=True,symbol=None):
        b=ui.button(bar,title,cmd,kind,symbol=symbol)
        b.pack(side=side,padx=(8,0) if side=='right' else (0,8))
        if lock:self.widgets.append(b)
        return b

    def toggle_options(self):
        self.expanded=not self.expanded
        self.layout_options()

    def layout_options(self):
        compress=self.compress.get()
        # Insert before the next visible row without unmapping existing controls.
        before=self.settings_end
        for bar,show in ((self.nvbar,self.expanded and compress and self.codec.current()>=2),(self.options,self.expanded),(self.encoderbar,compress),
                         (self.trimbar,self.trim.get())):
            if show:
                if not bar.winfo_manager():
                    bar.pack(fill='x',padx=16,pady=(7,0),before=before)
                before=bar
            elif bar.winfo_manager():
                bar.pack_forget()
        self.more.configure(text=tr('收起设置') if self.expanded else tr('更多设置'))
        if getattr(self.options,'compress_mode',None)==compress:return
        self.options.compress_mode=compress
        for item in (self.container, self.naming, self.container.caption,
                     self.naming.caption, self.forcebox):
            if compress:item.grid()
            else:item.grid_remove()
        self.conflict.grid_configure(column=2 if compress else 0)
        self.conflict.caption.grid_configure(column=2 if compress else 0)
        self.example_label.grid_configure(column=3 if compress else 1,
                                         columnspan=1 if compress else 3,
                                         rowspan=1 if compress else 2)

    def change_language(self,*_):
        # Rebuild only the view. Keep the job queue, input variables and completed results.
        language=i18n.CODES[self.languages.current()]
        if language==i18n.language():return
        if self.busy or (self.viewer and not self.viewer.closed):
            self.languages.current(i18n.CODES.index(i18n.language()))
            return
        names=('codec','metric','quality','minimum','cap','review','container','naming','conflict','snap','preset','temporal')
        choices={name:getattr(self,name).current() for name in names}
        focus=self.table.focus()
        selection=[self.table.index(i) for i in self.table.selection()]
        scroll=self.table.yview()[0]
        progress=self.pb['value']
        records=[(key,self.table.item(key,'values'),self.table.item(key,'tags'))
                 for key in self.table.get_children()] if self.rows else []
        i18n.set_language(language)
        for child in self.r.winfo_children():child.destroy()
        self.build()
        if self.ff:self.metric.configure(values=['SSIM','VMAF',tr('智能'),tr('人物细节优先')])
        for name,index in choices.items():
            getattr(self,name).current(index)
            if name=='metric':self.metric_change()
        self.mode_changed()
        if self.backend:self.status.set(tr('已就绪   ·   仅在本机处理'))
        elif getattr(self,'probe_failed',False):
            self.device.set(tr('环境未就绪'))
            self.status.set(tr('编码器检测失败'))
            self.note.set(tr('未找到可用的 PyAV 环境。请先运行 Install.cmd 安装依赖。'))
        if records:
            self.empty.place_forget()
            for key,values,tags in records:
                self.table.insert('','end',iid=key,values=values,tags=tags)
            self.pb['value']=progress
            self.table.yview_moveto(scroll)
            self.summary.set(self.progress_text())
            self.status.set(self.finish_text())
            self.note.set(tr('已有任务记录保留原语言，新任务将使用所选语言。'))
        elif self.paths:
            self.show_sources()
        items=self.table.get_children()
        if focus and self.table.exists(focus):self.table.focus(focus)
        if selection:self.table.selection_set([items[i] for i in selection if i<len(items)])
        try:i18n.save_language()
        except OSError:
            messagebox.showwarning(tr('语言设置'),tr('无法保存语言偏好，本次运行仍使用所选语言。'))

    def finish_text(self):
        if getattr(self,'job_error',False):return tr('任务异常')
        return (tr('已停止') if self.was_stopped else tr('处理结束'))+tr('   ·   成功 {0}    跳过 {1}    失败 {2}', self.complete, self.skip, self.fail)

    def progress_text(self):
        prefix=f'{self.count} / {self.total}    ·    '
        if not self.compress.get():return prefix+(tr('检查剪点') if self.trial else tr('无损剪辑'))
        return prefix+(tr('预计可节省  ') if self.trial else tr('成片比原片小  '))+size(self.saved)


    def label(self,bar,text,n,color,bold=False):
        data={'text':text} if isinstance(text,str) else {'textvariable':text}
        return tk.Label(bar,**data,bg=bar['bg'],fg=color,font=(FONT,n,'bold' if bold else 'normal'),anchor='w')
    def single_mode(self):
        self.segments=[]
        self.range_view()
        if self.paths:self.show_sources()
    def range_view(self):
        merged=self.segments and self.join and self.trim.get()
        if merged and self.compress.get():
            self.forcebox.config(text='  '+tr('按合并后总大小筛选'),state='disabled')
        else:
            self.forcebox.config(text='  '+tr('忽略预估，按成片筛选'),state='normal' if self.compress.get() else 'disabled')
        if not self.compress.get():
            for key,text in zip('de',(tr('片段数'),tr('总时长')) if merged else (tr('实际起点'),tr('实际终点'))):
                self.table.heading(key,text=text)
        if self.segments:
            self.single.pack_forget()
            self.multi_caption.set(tr('已选 {0} 段   ·   ', len(self.segments))+(tr('合并为一个视频') if self.join else tr('分别导出')))
            if not self.multi.winfo_manager():self.multi.pack(side='left',before=self.snap)
            self.view_button.config(text=tr('编辑片段列表'))
        else:
            self.multi.pack_forget()
            if not self.single.winfo_manager():self.single.pack(side='left',before=self.snap)
            self.view_button.config(text=tr('剪辑预览 / 多段'))
    def mode_changed(self):
        if self.busy:return
        compress,trim=self.compress.get(),self.trim.get()
        if self.last_mode!=(compress,trim):
            self.last_mode=(compress,trim)
            if self.paths:self.show_sources()
        self.layout_options()
        self.snap.config(state='disabled' if compress else 'readonly')
        self.go.config(text=(tr('剪辑并压缩') if trim else tr('开始批量压缩')) if compress else tr('导出无损片段'))
        self.preview.config(text=tr('只试压') if compress else tr('检查剪点'))
        for b in (self.go,self.preview):b.config(state='normal' if trim or compress else 'disabled')
        for w in (self.codec,self.metric,self.quality,self.minimum,self.cap,self.container,self.naming,self.review):
            w.config(state='readonly' if compress and not (w is self.review and trim) else 'disabled')
        self.mode_hint.set((tr('按画面帧取指定区间，压缩收益与原片同一段比较，成片执行选段全检。') if trim else tr('保留整段视频，按画质和节省门槛筛选。')) if compress else
                           (tr('原码流直拷。起点按关键帧对齐，终点可能略提前。建议先检查剪点。') if trim else tr('请至少选择一项操作。')))
        self.empty_hint.config(text=tr('添加视频后双击预览，可保留一段或多段') if trim else tr('先试压一小段，比较画质和预计大小。'))
        self.table.heading('c',text=tr('选段大小') if compress and trim else tr('原大小'))
        for key,name,width in zip('defg',(tr('档位'),tr('评分'),tr('预计 / 实际'),tr('体积变化')) if compress else (tr('实际起点'),tr('实际终点'),tr('片段大小'),tr('处理方式')),
                                  (76,96,110,150) if compress else (116,116,95,110)):
            self.table.heading(key,text=name)
            width=round(width*self.scale)
            self.table.column(key,width=width,minwidth=width)
        self.range_view()
        self.device_change()
        if not self.backend:self.codec.config(state='disabled')
    def show_review(self,*_):
        if self.metric.current()==3:
            if self.review.current()==0:self.review.current(1)
            self.note.set(tr('人物细节优先 · 智能评分加脸颊纹理检查。仅在本机检测，未找到合适人脸时使用智能模式。'))
            return
        if self.metric.current()==2:
            if self.review.current()==0:self.review.current(1)
            self.note.set(tr('智能 · SSIM 初筛，连续帧 VMAF 检查均分、P5 和最弱一秒。至少使用标准复核。'))
            return
        if self.metric.current()==1 and self.review.current()!=0:
            self.note.set(tr('VMAF · 连续片段评分。严格复核还会逐帧核对时间戳。'))
            return
        self.note.set([
            tr('快速 · 仅校验封装、轨道、时长、首帧和可用帧数。成片不重新评分，表中显示试压分。'),
            tr('标准 · 分散抽查片头、中间和片尾。短片或抽查异常时进行全片复核。'),
            tr('严格 · 逐帧检查成片与原片的帧数和时间戳，核对附属轨道包数，全片抽帧评分。')][self.review.current()])
    def name_example(self,*_):
        if self.trim.get() and self.segments:
            self.example.set(tr('原名 [合并 {0} 段]', len(self.segments)) if self.join else tr('原名 [剪辑 起点_终点]'))
            return
        if not self.compress.get():
            self.example.set(tr('原名 [剪辑 起点_终点] · 保留原封装'))
            return
        code,hardware=ENCODERS[self.codec.current()].split('_')
        c='AV1' if code=='av1' else 'H.265'
        ending=[tr('.mp4 或 .mkv'),'.mp4','.mkv'][self.container.current()]
        stem=tr('旅行')
        if self.paths and self.paths[0].is_file():
            stem=self.paths[0].stem
            if len(stem)>14:stem=stem[:12]+'…'
        if self.trim.get():stem+=tr(' [剪辑 …]')
        self.example.set(stem+[f' [{c}]','',f' [{c}-{hardware.upper()}]'][self.naming.current()]+ending)
    def device_change(self,*_):
        self.layout_options()
        self.name_example()
        if not self.compress.get():
            self.device.set(tr('无损剪辑  /  无需编码器') if self.trim.get() else tr('等待选择'))
            return
        enc=ENCODERS[self.codec.current()]
        text='Intel QSV  /  ICQ' if enc.endswith('_qsv') else 'NVIDIA NVENC  /  CQ'
        self.device.set(text+(tr('   ·   就绪') if enc==getattr(self,'probed',None) else tr('   ·   运行时检测')))
        self.table.heading('d',text='ICQ / CQ' if self.rows else ('ICQ' if enc.endswith('_qsv') else 'CQ'))
    def metric_change(self,*_):
        v=self.metric.current()>0
        self.quality.configure(values=['94','95','96','97','98'] if v else ['0.980','0.985','0.990','0.992','0.995','0.997'])
        self.quality.current(2)
        self.show_review()
    def addfiles(self):
        self.add(filedialog.askopenfilenames(filetypes=[(tr('视频'),'*.mp4 *.mkv *.mov *.avi *.m4v *.webm *.ts *.mts *.m2ts *.flv *.wmv *.mpg *.mpeg'),(tr('所有文件'),'*.*')]))
    def addfolder(self):
        p=filedialog.askdirectory()
        if p:self.add([p])
    def add(self,paths):
        if not paths:return
        for s in paths:
            p=Path(s).resolve()
            if p.is_dir():
                self.excluded={x for x in self.excluded if not x.is_relative_to(p)}
            self.excluded.discard(p)
            if p not in self.paths:self.paths.append(p)
        self.show_sources()

    def show_sources(self):
        if not self.out.get():
            p=self.paths[0]
            self.out.set(str((p if p.is_dir() else p.parent)/'ClearFrame_Output'))
        self.reset()
        self.name_example()
        for index,p in enumerate(self.paths):
            folder=p.is_dir()
            self.table.insert('','end',values=[p.name or str(p),tr('含子目录') if folder else '—','—' if folder else size(p.stat().st_size) if p.is_file() else '—','—','—','—','—',tr('等待处理')],tags=('alt',) if index%2 else ())
        if self.backend:self.status.set(tr('已就绪   ·   仅在本机处理'))
        self.summary.set(tr('{0} 个来源  ·  处理列表中全部项目', len(self.paths)))
        self.note.set(tr('双击待处理视频打开剪辑预览。批量处理共用同一份片段列表。') if self.trim.get() else tr('只试压会为全部来源生成无声样片和 A/B 同帧截图。建议先选 1～3 个视频。'))
    def reset(self):
        self.table.delete(*self.table.get_children())
        self.remove_button.state(['disabled'])
        self.rows={}
        self.empty.place_forget()
        self.pb['value']=0
    def clear(self):
        self.reset()
        self.paths=[]
        self.excluded.clear()
        self.out.set('')
        self.segments=[]
        self.join=True
        self.begin.set('00:00:00')
        self.until.set('')
        self.range_view()
        self.name_example()
        self.empty.place(relx=.5,rely=.5,y=18,anchor='center')
        self.summary.set('')
        if self.backend:self.status.set(tr('已就绪   ·   仅在本机处理'))
        self.note.set(tr('原文件始终保留。'))
    def select_all(self,event=None):
        self.table.selection_set(self.table.get_children())
        return 'break'

    def queue_menu(self,event):
        key=self.table.identify_row(event.y)
        if self.busy or not key:return
        if key not in self.table.selection():self.table.selection_set(key)
        self.table.focus(key)
        self.table.focus_set()
        try:self.context_menu.tk_popup(event.x_root,event.y_root)
        finally:self.context_menu.grab_release()

    def remove_selected(self,event=None):
        selected=set(self.table.selection())
        if self.busy or not selected:return 'break'
        # Result rows can represent individual clips or children of a folder.
        # Remove the selected source from future runs, never the file on disk.
        keys=self.table.get_children()
        if self.rows:
            sources={Path(self.rows[key]['file']) for key in selected}
            self.excluded.update(sources)
            self.paths=[p for p in self.paths if p not in sources]
            selected={k for k,row in self.rows.items() if Path(row['file']) in sources}
        else:
            sources={p for key,p in zip(keys,self.paths) if key in selected}
            self.paths=[p for p in self.paths if p not in sources]
            for p in sources:
                self.excluded={x for x in self.excluded if not x.is_relative_to(p)}
            self.excluded.update(p for p in sources if any(p.is_relative_to(parent) for parent in self.paths))
        if not self.paths or (len(selected)==len(keys) and not getattr(self,'was_stopped',False)):
            self.clear()
            return 'break'
        index=next(i for i,k in enumerate(keys) if k in selected)
        self.table.delete(*selected)
        for k in selected:self.rows.pop(k,None)
        if self.rows:
            self.count=sum(bool(x.get('done')) for x in self.rows.values())
            self.total=max(1,self.total-len(selected))
            self.complete=sum(bool(x.get('result')) or x.get('outcome')=='checked' for x in self.rows.values())
            self.skip=sum(x.get('outcome')=='skipped' for x in self.rows.values())
            self.fail=max(0,self.count-self.complete-self.skip)
            self.saved=sum(x.get('_saved',0) for x in self.rows.values())
            self.pb['value']=100*self.count/self.total
            self.summary.set(self.progress_text())
            self.status.set(self.finish_text())
        elif not self.table.get_children():
            self.show_sources()
        else:
            self.summary.set(tr('{0} 个来源  ·  处理列表中全部项目',len(self.paths)))
        self.name_example()
        self.note.set(tr('已从队列移除 {0} 个来源，磁盘文件未更改。',len(sources)))
        self.remove_button.state(['disabled'])
        remaining=self.table.get_children()
        if remaining:
            key=remaining[min(index,len(remaining)-1)]
            self.table.focus(key)
            self.table.see(key)
        return 'break'

    def pick(self):
        d=filedialog.askdirectory()
        if d:self.out.set(d)
    def openout(self):
        if self.out.get() and Path(self.out.get()).is_dir():os.startfile(str(Path(self.out.get()).resolve()))
        else:messagebox.showinfo(tr('输出目录'),tr('开始任务后会自动创建目录。'))
    def selected(self):
        keys=self.table.selection()
        return self.rows.get(keys[0],{}) if len(keys)==1 else {}
    def detail(self,*_):
        selected=self.table.selection()
        self.remove_button.state(['disabled'] if self.busy or not selected else ['!disabled'])
        if not selected:return
        if len(selected)>1:
            self.note.set(tr('已选 {0} 项 · Delete 从队列移除，保留磁盘文件。',len(selected)))
            return
        item=self.rows.get(selected[0],{})
        if item:
            ratios=f"   SAR {item['sar']}  ·  DAR {item['dar']}" if item.get('sar') else ''
            self.note.set(item.get('state','')+ratios+'   |   '+str(item.get('result') or (item.get('file','') if item.get('done') else item.get('planned') or item.get('file',''))))
    def details(self):
        row=self.selected()
        cut=''
        if row.get('requested'):
            cut=tr('指定范围    ')+row['requested'].replace(' | ','\n                  ')+tr('\n实际范围    ')+row.get('cut_range',tr('无法确定')).replace(' | ','\n                  ')+'\n'
            if row.get('segments'):cut+=tr('共 {0} 段    实际总时长 {1}\n', row['segments'], row.get('cut_end', ''))
            if row.get('part_scores'):cut+=tr('各段档位和评分\n')+row['part_scores'].replace(' | ','\n')+'\n'
            if row.get('stream_copy'):
                cut+=tr('直拷验证    ')+(tr('轨道数据包一致') if row.get('copy_verified') else tr('未导出'))+'\n'
        if row and row.get('nv_settings'):
            cut+=row['nv_settings']+'\n'
        if row and row.get('face_status'):
            cut+=tr('人物细节优先')+' · '+row['face_status']+'\n'
            if row.get('face_times'):cut+=tr('人物片段起点  ')+row['face_times']+'\n'
            if row.get('face_limit'):cut+=tr('纹理指标为相对误差（越低越好） / 纹理增益（下限）。\n')+tr('校准档位与门槛  ')+str(row['face_limit'])+'\n'
            for key,label in [('face_trial',tr('试压纹理')),('face_review',tr('成片纹理'))]:
                if row.get(key):cut+=label+'  '+str(row[key])+'\n'
        if row and row.get('vmaf_backend'):
            cut+=tr('智能')+' · ' if row.get('smart_mode') else ''
            cut+='VMAF · '+row['vmaf_backend']+'\n'
            if row.get('challenges'):cut+=tr('挑战片段起点  ')+row['challenges']+'\n'
            for key,title in [('trial',tr('试压评分')),('review',tr('成片评分'))]:
                if key+'_p5' in row:
                    cut+=tr('{0}    P5 {1:.2f} · 最弱一秒 {2:.2f} @ {3:.2f}s\n',title,
                            row[key+'_p5'],row[key+'_worst'],row[key+'_at'])
        if row and row.get('pts_details'):
            cut+=tr('时间戳异常位置 {0} · 正式编码修复 {1} 帧\n',row['pts_count'],row['pts_full'])
            notes=row['pts_details'].split(' | ')
            cut+='\n'.join(notes[:4])+'\n'
            if len(notes)>4:cut+=tr('更多时间戳记录见 CSV 报告。\n')
            if row.get('pts_retests'):
                cut+=tr('补测起点  ')+row['pts_retests']+'\n'+tr('补测仅用于估算，正式编码仍会检查原位置。\n')
        if row and not row.get('history'):
            return messagebox.showinfo(tr('处理明细'),Path(row['file']).name+'\n\n'+cut+row.get('state','')+'\n'+row.get('result',''))
        if not row:
            return messagebox.showinfo(tr('试压明细'),tr('请先选中一条已经试压的记录。'))
        info=tr('{0}\n{1}    {2} Mbps    {3} 秒\n{4}    {5} ≥ {6}    参数上限 {7}\n{8} 段抽样    音频约 {9} kbps\n\n', Path(row['file']).name, row.get('media', ''), row.get('mbps'), row.get('seconds'), row.get('encoder'), row.get('metric'), row.get('target'), row.get('cap'), row.get('samples'), row.get('audio_kbps'))
        if cut:info+=cut+'\n'
        if row.get('sar'):
            info+=tr('原片    像素比 SAR {0}    显示比 DAR {1}\n', row['sar'], row['dar'])
        if row.get('out_sar'):
            info+=tr('成片    像素比 SAR {0}    显示比 DAR {1}    ✓ 一致\n', row['out_sar'], row['out_dar'])
        elif row.get('sar') not in (None,'1:1'):
            info+=tr('PNG 截图保留原始像素，实际显示比例请看视频样片。\n')
        if 'video_start' in row:
            info+=tr('原片视频起点 {0:.3f} 秒    计划统一平移 {1:+.3f} 秒\n', row['video_start'], row['timeline_shift'])
        if 'out_video_start' in row:
            info+=tr('成片视频起点 {0:.3f} 秒\n', row['out_video_start'])
        if row.get('sync_error_ms') is not None:
            info+=tr('原片相对视频起点    {0}\n首尾时间差最大变化    {1:.3f} ms\n', row['sync_result'], row['sync_error_ms'])
        if 'gain' in row:
            info+=tr('体积变化    ')+change_text(row)+'\n'
            if row['gain']<0:
                info+=tr('当前画质要求下体积可能增加。建议保留原片。\n')
        if row.get('result'):
            info+=tr('已保存    ')+row['result']+'\n\n'
        elif row.get('done'):
            info+=tr('未保存成片，原片保留。\n\n')
        else:
            info+=tr('计划输出    ')+row.get('planned','')+'\n\n'
        if row.get('review_done'):
            info+=tr('成片复核    {0}   ·   {1:.2f} 秒\n', row['review_done'], row['review_seconds'])
            info+=f"{row.get('score_origin','')}    {row.get('score','—')}\n"
            if row.get('review_reason'):info+=tr('转为严格复核    ')+row['review_reason']+'\n'
            if row.get('review_samples'):
                entries=row['review_samples'].split(' | ')
                if len(entries)>7:entries=entries[:3]+['… CSV …']+entries[-3:]
                info+=tr('抽查明细    ')+'\n                    '.join(entries)+'\n'
            info+='\n'
        info+=tr('各档最低片段均分与估计收益\n')+row['history'].replace(' | ','\n')
        info+=tr('\n\n未达标的档位会提前停止测试。\n')+row.get('state','')
        if not row.get('face_status'):
            return messagebox.showinfo(tr('试压明细'),info)
        # Long texture reports should remain readable on a laptop display.
        from tkinter.scrolledtext import ScrolledText
        popup=tk.Toplevel(self.r)
        popup.title(tr('处理明细'))
        popup.transient(self.r)
        popup.configure(bg=WHITE)
        popup.geometry(f'{min(self.r.winfo_screenwidth()-80,round(800*self.scale))}x{min(self.r.winfo_screenheight()-120,round(605*self.scale))}')
        body=ScrolledText(popup,wrap='word',font=(FONT,10),bg=WHITE,fg=NAVY,
                          relief='flat',padx=16,pady=14,spacing3=4)
        body.pack(fill='both',expand=True)
        body.insert('1.0',info)
        body.configure(state='disabled')
        popup.bind('<Escape>',lambda event:popup.destroy())
        body.focus_set()
    def open_preview(self):
        if self.busy:return
        if self.viewer and not self.viewer.closed:
            self.viewer.win.lift()
            return
        if not self.backend:return messagebox.showinfo(tr('剪辑预览'),tr('请等待运行环境检测完成。'))
        if not self.paths:
            self.addfiles()
            if not self.paths:return
        row=self.selected()
        if row.get('file'):path=Path(row['file'])
        elif self.table.selection() and not self.rows:path=self.paths[self.table.index(self.table.selection()[0])]
        else:path=self.paths[0]
        if path.is_dir():
            file=filedialog.askopenfilename(title=tr('选择文件夹中要预览的视频'),initialdir=str(path),
                filetypes=[(tr('视频'),'*.mp4 *.mkv *.mov *.avi *.m4v *.webm *.ts *.mts *.m2ts *.flv *.wmv *.mpg *.mpeg'),(tr('所有文件'),'*.*')])
            if not file:return
            if not Path(file).resolve().is_relative_to(path.resolve()):
                return messagebox.showinfo(tr('剪辑预览'),tr('请选择当前来源文件夹中的视频。'))
            path=Path(file)
        if not path.is_file():return messagebox.showinfo(tr('剪辑预览'),tr('找不到原片，请重新添加。'))
        try:
            from preview import Preview
            self.viewer=Preview(self,path)
        except Exception as exc:messagebox.showerror(tr('无法打开预览'),str(exc))
    def openrow(self,*_):
        row=self.selected()
        if self.trim.get() and not row and not self.busy:return self.open_preview()
        if row.get('result') and Path(row['result']).exists():os.startfile(row['result'])
        elif row and (row.get('history') or row.get('requested') or row.get('pts_details') or row.get('face_status')):self.details()
        elif row:messagebox.showinfo(tr('处理详情'),row['file']+'\n\n'+row.get('state',''))
    def lock(self,busy):
        self.busy=busy
        for b in self.widgets:b.config(state='disabled' if busy else ('readonly' if isinstance(b,ttk.Combobox) else 'normal'))
        if busy:
            self.stopbutton.config(state='normal')
            self.stopbutton.pack(side='right',padx=(8,0))
        else:self.stopbutton.pack_forget()
        if not busy:
            self.mode_changed()
            self.remove_button.state(['!disabled'] if self.table.selection() else ['disabled'])
    def start(self,trial):
        if self.busy:return
        if not self.backend:return messagebox.showinfo(tr('环境检测'),self.status.get()+'\n'+self.note.get())
        if not self.compress.get() and not self.trim.get():return
        trims=[]
        if self.trim.get():
            try:
                mode=('before','after','exact')[self.snap.current()]
                trims=[(*time_range(a,b),mode) for a,b in (self.segments or [(self.begin.get(),self.until.get())])]
            except ValueError as exc:return messagebox.showwarning(tr('请检查剪辑时间'),str(exc))
        if not self.paths or not self.out.get().strip():return messagebox.showinfo(tr('准备任务'),tr('请先选择视频和输出目录。'))
        self.reset()
        self.device_change()
        self.lock(True)
        self.cancel=Path(tempfile.gettempdir())/('cf-'+uuid.uuid4().hex+'.stop')
        self.count=self.saved=self.complete=self.fail=self.skip=0
        self.total=1
        self.job_error=False
        self.was_stopped=False
        self.trial=trial
        self.current=None
        self.status.set(tr('正在启动…'))
        self.summary.set(tr('正在扫描'))
        self.show_review() if not trial else self.note.set(tr('只试压会保留样片和同帧对比图，不会进行成片复核。'))
        if trims:self.note.set(tr('本批次使用同一组剪点。多段试压时会分别生成样片。'))
        job=dict(language=i18n.language(),trims=trims,join=self.join,compress=self.compress.get(),review=("fast","standard","strict")[self.review.current()],codec=ENCODERS[self.codec.current()],container=('auto','mp4','mkv')[self.container.current()],
                 naming=('codec','plain','device')[self.naming.current()],number=self.conflict.current()==1,target=float(self.quality.get()),minimum=int(self.minimum.get()[:-1]),
                 cap=int(self.cap.get()),force=self.force.get(),smart=self.metric.current()>=2,portrait=self.metric.current()==3,preset=self.preset.get().lower(),temporal=self.temporal.current()==1,ff=self.ff if self.metric.current()>0 else None,paths=list(map(str,self.paths)),exclude=list(map(str,self.excluded)),trial=trial,root=self.out.get(),cancel=str(self.cancel))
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
                if p.wait():self.q.put({'error':log or tr('编码进程退出 {0}', p.returncode)})
        except Exception as exc:self.q.put({'error':str(exc)})
        finally:self.q.put({'end':True})
    def stop(self):
        self.cancel.touch()
        self.status.set(tr('正在清理临时文件…'))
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
            self.status.set(tr('已就绪   ·   仅在本机处理'))
            if self.ff:self.metric.configure(values=['SSIM','VMAF',tr('智能'),tr('人物细节优先')])
            return
        if 'problem' in d:
            self.probe_failed=True
            problem=tr('未找到可用的 PyAV 环境。请先运行 Install.cmd 安装依赖。')+'\n'+d['problem']
            self.device.set(tr('环境未就绪'))
            self.status.set(tr('编码器检测失败'))
            self.note.set(problem.splitlines()[0])
            messagebox.showwarning(tr('环境检测'),problem)
            return
        if 'end' in d:
            self.lock(False)
            self.cancel.unlink(missing_ok=True)
            return
        if 'error' in d:
            self.job_error=True
            self.status.set(tr('任务异常'))
            messagebox.showerror(tr('任务异常'),d['error'])
            return
        if 'warning' in d:
            self.note.set(tr('无法扫描  ')+d['warning'])
            return
        if 'total' in d:
            self.total=d['total']
            if self.compress.get():
                self.probed=ENCODERS[self.codec.current()]
                remember(self.probed)
            self.device_change()
        if 'finish' in d or 'stopped' in d:
            self.was_stopped='stopped' in d
            self.status.set(self.finish_text())
            if self.fail:
                failures=[x for x in self.rows.values() if x.get('outcome')=='failed']
                if failures:
                    self.note.set(failures[0].get('state','')+'  ·  '+tr('处理明细'))
                    return
            self.note.set(tr('双击查看实际范围。仅检查剪点，未写出视频。') if self.trial and not self.compress.get() else tr('双击打开样片或成片。处理明细及 CSV 可查看实际剪辑时间。'))
            return
        if 'file' in d:
            self.current=self.table.insert('','end')
            self.rows[self.current]={}
            self.table.see(self.current)
        if 'state' in d:self.status.set(d['state'][:66])
        if not self.current:return
        row=self.rows[self.current]
        row.update(d)
        if d.get('done'):
            self.count+=1
            if row.get('result') or d.get('outcome')=='checked':
                self.complete+=1
                if self.compress.get() and (not self.trial or row.get('gain',0)>=int(self.minimum.get()[:-1])):
                    row['_saved']=max(0,row['size']-row.get('actual',row.get('estimated',0)))
                    self.saved+=row['_saved']
            elif d.get('outcome')=='skipped':self.skip+=1
            else:self.fail+=1
            self.pb['value']=self.count/self.total*100
        tag='ok' if row.get('result') else 'bad' if row.get('done') else ''
        if tag=='ok' and self.trial and self.compress.get() and row.get('gain',100)<int(self.minimum.get()[:-1]):
            tag='low'
        if row.get('gain',0)<0 and row.get('done'):tag='larger'
        self.summary.set(self.progress_text())
        label=row.get('state',tr('等待'))
        if row.get('done') and row.get('result') and 'review_done' in row:
            label=tr('完成 · {0} {1:.2f} 秒', row['review_done'], row['review_seconds'])
            if row.get('pts_full'):
                label=tr('完成 · 修复 {0} 帧 · 已复核',row['pts_full'])
        if row.get('face_fallback') and row.get('done') and row.get('result'):
            label=tr('已回退智能 · ')+label
        if row.get('sar') not in (None,'1:1') and row.get('done') and row.get('result'):
            label+=tr(' · 比例保留')
        vals=[Path(row['file']).name,row.get('media','—'),size(row.get('size')),row.get('cq','—'),((tr('试 ') if row.get('fast_review') else '')+f"{row['score']:.4f}" if 'score' in row else '—'),
              ('' if 'actual' in row else '≈ ') +size(row.get('actual',row.get('estimated'))),
              change_text(row),label]
        if row.get('segment_index'):vals[0]=f"[{row['segment_index']}] {vals[0]}"
        if not self.compress.get():
            vals[3:7]=[row.get('cut_start','—'),row.get('cut_end','—'),size(row.get('actual')),tr('原码流直拷')]
            if row.get('segments'):
                vals[6]=tr('无损合并')
                self.table.heading('d',text=tr('片段数'))
                self.table.heading('e',text=tr('总时长'))
            if row.get('outcome')=='checked':tag='ok'
        self.table.item(self.current,values=vals,tags=(tag,'alt') if row.get('index',1)%2==0 else (tag,))
        if row.get('result') and d.get('done'):
            self.note.set(tr('已保存  ')+row['result'])
        elif d.get('done') and row.get('outcome')=='checked':
            self.note.set(tr('实际范围  ')+row['cut_range']+tr('  ·  本次未导出视频'))
        elif d.get('done'):
            self.note.set(tr('未保存成片，原片保留。  ')+row.get('file',''))
        elif 'planned' in d:
            self.note.set(tr('计划成片  ')+d['planned'])
if __name__=='__main__':
    ctypes.windll.user32.SetProcessDPIAware()
    root=tk.Tk()
    app=Window(root)
    root.mainloop()
