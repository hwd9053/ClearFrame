"""Preview the original file; only Apply changes the batch time fields."""
from i18n import tr
import i18n
import json,io,math,threading,subprocess,queue
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from PIL import Image,ImageTk
from clocktext import clock,time_range,parse_clock

NAVY='#11263d'
BG='#f2f6f9'
DARK='#081520'
TEAL='#00756b'
INK='#1a334d'
SOFT='#516a81'
MINT='#42d9c0'
GOLD='#ffbc5c'
FONT='Microsoft YaHei UI'

class Preview:
    def __init__(self,app,path):
        self.app,self.path=app,Path(path)
        self.win=w=tk.Toplevel(app.r)
        w.withdraw()
        w.title(tr('ClearFrame   /   剪辑预览   ·   ')+self.path.name)
        w.transient(app.r)
        w.configure(bg=BG)
        width=min(1230,w.winfo_screenwidth()-42)
        height=min(844,w.winfo_screenheight()-88)
        w.geometry(f'{width}x{height}+{max(0,(w.winfo_screenwidth()-width)//2)}+{max(0,(w.winfo_screenheight()-height)//2-15)}')
        w.minsize(min(890,width),min(600,height))
        self.q=queue.Queue()
        self.closed=False
        self.ready=False
        self.playing=False
        self.seq=self.pid=0
        self.pos=self.dur=self.left=self.right=0.
        self.bounds=None
        self.drag=None
        self.drag_wait=None
        self.pending=self.dragjob=self.tick=None
        self.last_image=None
        self.a=tk.StringVar(w,app.begin.get())
        self.b=tk.StringVar(w,app.until.get())
        self.parts=list(app.segments) or [(self.a.get(),self.b.get())]
        self.active=0
        self.loading=False
        self.chain=[]
        self.results=[]
        self.inputs=[]
        self.summary=tk.StringVar(w)
        self.total_label=tk.StringVar(w,tr('等待确认剪点'))
        self.audio=tk.BooleanVar(w,False)
        self.snap=app.snap.current()
        self.compressed=app.compress.get()
        self.meta=tk.StringVar(w,tr('正在读取视频…'))
        self.note=tk.StringVar(w,tr('拖动时间轴查看画面，滚轮放大时间轴。'))
        self.plan=tk.StringVar(w,tr('请标记需要保留的范围'))
        self.timer=tk.StringVar(w,'00:00:00  /  —')
        def bar(color=BG,pad=6):
            box=tk.Frame(w,bg=color)
            box.pack(fill='x',padx=0,ipady=pad)
            return box
        def label(parent,txt,fg=INK,font=(FONT,10),**kw):
            opt={'text':txt} if isinstance(txt,str) else {'textvariable':txt}
            return tk.Label(parent,**opt,font=font,fg=fg,bg=parent['bg'],**kw)
        def button(parent,text,command,primary=False,side='left',width=None):
            b=tk.Button(parent,text=text,command=command,fg='white' if primary else INK,
                        bg=TEAL if primary else 'white',activebackground='#caeae6',activeforeground=INK,
                        bd=0,relief='flat',cursor='hand2',font=(FONT,10,'bold'),padx=8,pady=5,width=width)
            b.pack(side=side,padx=(0,7),anchor='center')
            return b
        head=bar(NAVY,5)
        label(head,self.meta,MINT,(FONT,9)).pack(side='right',padx=16)
        label(head,self.path.name,'white',(FONT,11,'bold'),anchor='w').pack(side='left',padx=17,fill='x',expand=True)
        body=tk.Frame(w,bg=DARK,height=1)
        body.pack(fill='both',expand=True)
        # Leave room for both output modes and the playback control at Windows display scaling.
        panel_width=min(width//2,max(335,round(w.winfo_fpixels('3.25i'))))
        panel=tk.Frame(body,bg=BG,width=panel_width)
        panel.pack(side='right',fill='y')
        panel.pack_propagate(False)
        label(panel,self.summary,INK,(FONT,11,'bold')).pack(anchor='w',padx=12,pady=(9,4))
        bar1=tk.Frame(panel,bg=BG)
        bar1.pack(side='bottom',fill='x',padx=9,pady=(3,8))
        self.play_all_btn=button(bar1,tr('连续预览'),self.play_all,True,side='right')
        self.play_all_btn.config(state='disabled')
        self.output_mode=ttk.Combobox(bar1,values=[tr('合并为一个视频'),tr('分别导出')],width=17,font=(FONT,9),state='readonly')
        self.output_mode.current(0 if app.join else 1)
        self.output_mode.pack(side='left')
        self.output_mode.bind('<<ComboboxSelected>>',lambda e:self.display_results())
        label(panel,self.total_label,TEAL,(FONT,10,'bold')).pack(side='bottom',anchor='w',padx=12,pady=4)
        bar2=tk.Frame(panel,bg=BG)
        bar2.pack(side='bottom',fill='x',padx=9,pady=5)
        self.add_btn=button(bar2,tr('＋ 添加下一段'),self.add_part,True)
        self.remove_btn=button(bar2,tr('删除本段'),self.remove_part)
        area=tk.Frame(panel,bg='white')
        area.pack(fill='both',expand=True,padx=9,pady=3)
        self.listing=ttk.Treeview(area,columns=('n','span'),show='headings',selectmode='browse',height=1)
        self.listing.heading('n',text='#')
        self.listing.heading('span',text=tr('指定保留范围'),anchor='w')
        self.listing.column('n',width=32,minwidth=32,stretch=False,anchor='center')
        self.listing.column('span',width=236,minwidth=90,anchor='w')
        scroll=ttk.Scrollbar(area,orient='vertical',command=self.listing.yview)
        scroll.pack(side='right',fill='y')
        self.listing.configure(yscrollcommand=scroll.set)
        self.listing.pack(side='left',expand=True,fill='both')
        self.listing.bind('<<TreeviewSelect>>',self.picked)
        self.refresh_list()
        self.canvas=tk.Canvas(body,bg=DARK,highlightthickness=0,width=1,height=1)
        self.canvas.pack(side='left',fill='both',expand=True)
        self.canvas.bind('<Configure>',self.redraw)
        self.canvas.bind('<Button-1>',lambda e:self.toggle())
        self.track=tk.Canvas(w,bg=NAVY,highlightthickness=0,height=85,cursor='hand2')
        self.track.pack(fill='x')
        self.track.bind('<Configure>',self.draw_track)
        self.track.bind('<Button-1>',self.down)
        self.track.bind('<B1-Motion>',self.move)
        self.track.bind('<ButtonRelease-1>',self.up)
        self.track.bind('<MouseWheel>',lambda e:self.zoom(1.8 if e.delta>0 else 1/1.8,self.seconds(e.x)))
        row=bar()
        tk.Frame(row,bg=BG,width=16).pack(side='left')
        self.toggle_btn=button(row,tr('播放'),self.toggle,True,width=5)
        button(row,tr('上一帧'),lambda:self.step(-1))
        button(row,tr('下一帧'),lambda:self.step(1))
        label(row,self.timer,INK,('Consolas',11,'bold')).pack(side='left',padx=8)
        button(row,tr('全片'),lambda:self.zoom(0),side='right')
        button(row,'＋',lambda:self.zoom(2),side='right')
        button(row,'－',lambda:self.zoom(.5),side='right')
        self.sound=tk.Checkbutton(row,text=tr('原声'),variable=self.audio,command=self.audio_toggle,
                                  bg=BG,activebackground=BG,fg=INK,font=(FONT,10),state='disabled')
        self.sound.pack(side='right',padx=8)
        row=bar(BG,2)
        self.entries=[]
        for key,var,title in [('a',self.a,tr('设为起点  I')),('b',self.b,tr('设为终点  O'))]:
            tk.Frame(row,bg=BG,width=16).pack(side='left')
            button(row,title,lambda k=key:self.mark(k))
            field=ttk.Entry(row,textvariable=var,width=14,font=('Consolas',11))
            field.pack(side='left',ipady=5)
            field.bind('<Return>',lambda e,k=key:self.goto(k))
            self.entries.append(field)
            var.trace_add('write',self.changed)
        button(row,tr('重置本段'),self.reset,side='right')
        if not self.compressed:
            self.policy=ttk.Combobox(row,values=app.snap.cget('values'),state='readonly',width=17,font=(FONT,9))
            self.policy.current(self.snap)
            self.policy.pack(side='right',padx=10)
            self.policy.bind('<<ComboboxSelected>>',self.change_snap)
        else:label(row,tr('按视频帧剪辑并压缩'),SOFT).pack(side='right',padx=10)
        row=bar(BG,6)
        self.plan_label=label(row,self.plan,TEAL,(FONT,10,'bold'),anchor='w')
        button(row,tr('试看末尾 3 秒'),lambda:self.play_bounds(True),side='right')
        button(row,tr('播放实际选段'),self.play_bounds,side='right')
        self.plan_label.pack(side='left',padx=16,fill='x',expand=True)
        self.plan_label.bind('<Configure>',lambda e:self.plan_label.config(wraplength=max(100,e.width-6),justify='left'))
        row=bar('#e2ebf1',7)
        multi=len(app.paths)>1 or any(p.is_dir() for p in app.paths)
        self.apply_button=button(row,tr('应用到整批') if multi else tr('应用剪点'),self.apply,True,side='right')
        self.apply_button.config(state='disabled')
        button(row,tr('取消'),self.close,side='right')
        label(row,self.note,SOFT,(FONT,9),anchor='w').pack(side='left',padx=16,fill='x',expand=True)
        w.protocol('WM_DELETE_WINDOW',self.close)
        w.bind('<KeyPress>',self.key)
        w.deiconify()
        w.grab_set()
        self.canvas.focus_set()
        try:
            self.process=subprocess.Popen([app.backend,'-B','-X','utf8',str(Path(__file__).with_name('preview_worker.py')),str(self.path),i18n.language()],
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=0x08000000)
        except Exception as exc:
            self.process=None
            self.note.set(str(exc))
            return
        threading.Thread(target=self.read,daemon=True).start()
        self.tick=w.after(12,self.poll)

    def read(self):
        try:
            with self.process.stdout as stream:
                while not self.closed:
                    line=stream.readline()
                    if not line:break
                    event=json.loads(line)
                    n=event.pop('n')
                    if n:
                        data=stream.read(n)
                        if len(data)!=n:break
                        if event['seq']!=self.seq:continue
                        with Image.open(io.BytesIO(data)) as im:event['image']=im.convert('RGB')
                    self.q.put(event)
        except Exception as exc:self.q.put(dict(fatal=str(exc)))
        finally:
            if not self.closed:self.q.put(dict(disconnected=True))

    def write(self,**cmd):
        if self.closed or not self.process:return
        try:
            self.process.stdin.write((json.dumps(cmd)+'\n').encode('ascii'))
            self.process.stdin.flush()
        except (OSError,ValueError):self.note.set(tr('预览进程已退出，请重新打开。'))

    def poll(self):
        if self.closed:return
        picture=None
        try:
            while True:
                msg=self.q.get_nowait()
                if 'fatal' in msg:
                    self.meta.set(tr('无法预览'))
                    self.note.set(msg['fatal'])
                    self.failed=True
                elif msg.get('disconnected'):
                    self.ready=False
                    if not getattr(self,'failed',False):self.note.set(tr('预览已退出，请重新打开。'))
                elif msg.get('meta'):
                    self.dur=self.right=msg['duration']
                    self.fps=msg['fps']
                    self.ready=True
                    width,height=msg['dimensions']
                    self.meta.set(f"{msg['codec'].upper()}   ·   {width} × {height}   ·   {self.fps:.2f} fps")
                    if msg['audio']:self.sound.config(state='normal')
                    else:self.sound.config(text=tr('无音轨'))
                    try:t=parse_clock(self.a.get(),0)
                    except ValueError:t=0
                    self.seek(min(t,self.dur))
                    self.changed()
                elif 'plan' in msg:
                    if msg['plan']!=self.pid:continue
                    self.results=msg['results']
                    self.display_results()
                elif msg.get('seq')==self.seq:
                    if 'image' in msg:picture=msg
                    elif msg.get('ended'):
                        if self.chain:
                            picture=None
                            self.play_next()
                            continue
                        self.set_play(False)
                        self.note.set(tr('播放结束。按 I 或 O 标记起点、终点，按空格继续播放原片。'))
                    elif 'audio_error' in msg:
                        self.audio.set(False)
                        self.note.set(tr('声音不可用，继续静音预览。')+msg['audio_error'])
                    elif 'problem' in msg:
                        self.drag_wait=None
                        self.set_play(False)
                        self.note.set(msg['problem'])
        except queue.Empty:pass
        if picture and picture['seq']==self.seq:
            self.last_image=picture['image']
            self.pos=picture['time']
            self.drag_wait=None
            self.redraw()
            if self.playing and self.pos>self.right:
                span=self.right-self.left
                self.right=min(self.dur,self.pos+span*.85)
                self.left=self.right-span
            self.draw_track()
        self.tick=self.win.after(12,self.poll)

    def redraw(self,*_):
        if self.last_image is None:return
        c=self.canvas
        w,h=c.winfo_width(),c.winfo_height()
        img=self.last_image
        scale=min(w/img.width,h/img.height)
        if scale<=0:return
        if abs(scale-1)>.005:
            img=img.resize((max(1,round(img.width*scale)),max(1,round(img.height*scale))),Image.Resampling.BILINEAR)
        self.photo=ImageTk.PhotoImage(img,master=c)
        c.delete('all')
        c.create_image(w//2,h//2,image=self.photo)

    def seconds(self,x):
        return self.left+max(0,min(1,(x-22)/max(1,self.track.winfo_width()-44)))*(self.right-self.left)
    def pixel(self,t):
        return 22+(self.track.winfo_width()-44)*(t-self.left)/max(.000001,self.right-self.left)
    def visible(self,t):
        return self.left-1e-6<=t<=self.right+1e-6
    def zoom(self,amount,center=None):
        if not self.ready:return
        center=self.pos if center is None else center
        span=min(self.dur,max(.5,(self.right-self.left)/amount)) if amount else self.dur
        self.left=max(0,min(self.dur-span,center-span/2))
        self.right=self.left+span
        self.draw_track()

    def draw_track(self,*_):
        c=self.track
        c.delete('all')
        if not self.ready:return
        w=c.winfo_width()
        if w<80:return
        self.timer.set(clock(self.pos)+'  /  '+clock(self.dur))
        draw=lambda x,y,t,anchor='center':c.create_text(x,y,text=t,fill='#c1d4e4',font=('Consolas',9),anchor=anchor)
        for j in range(41):
            x=22+(w-44)*j/40
            c.create_line(x,22 if j%10==0 else 26,x,31,fill='#62819c')
            if j%10==0:draw(x,12,clock(self.seconds(x)),'w' if j==0 else 'e' if j==40 else 'center')
        c.create_rectangle(22,35,w-22,48,fill='#435c75',width=0)
        a,b=self.request()
        def band(x,y,top,bot,color):
            lo,hi=max(x,self.left),min(y,self.right)
            if hi>lo:c.create_rectangle(self.pixel(lo),top,self.pixel(hi),bot,fill=color,width=0)
        for i,(lo,hi) in enumerate(self.parts):
            if i==self.active:continue
            try:
                l,r=time_range(lo,hi)
                band(l,self.dur if r is None else r,35,48,'#237872')
            except ValueError:pass
            if self.results and not isinstance(self.results[i],str):band(*self.results[i],53,57,'#b28952')
        band(a,b,35,48,'#099c90')
        if self.bounds:band(*self.bounds,53,57,GOLD)
        for t,symbol in ((a,'I'),(b,'O')):
            if not self.visible(t):continue
            x=self.pixel(t)
            c.create_rectangle(x-6,30,x+6,52,fill=MINT,width=0)
            c.create_text(x,41,text=symbol,font=('Consolas',10,'bold'),fill=NAVY)
        if self.visible(self.pos):
            x=self.pixel(self.pos)
            c.create_line(x,23,x,62,fill='white',width=2)
            c.create_polygon(x-5,21,x+5,21,x,29,fill='white')
        for x,col,title in [(22,MINT,tr('指定区间')),(124,GOLD,tr('实际区间'))]:
            c.create_rectangle(x,70,x+18,74,fill=col,width=0)
            draw(x+23,72,title,'w')
        if w>=780:draw(w-22,72,tr('滚轮缩放    空格播放 / 暂停    ← → 逐帧    Shift + ← → 跳 5 秒'),'e')

    def request(self):
        try:return parse_clock(self.a.get(),0),parse_clock(self.b.get(),self.dur)
        except ValueError:return 0,self.dur
    def down(self,e):
        if not self.ready:return
        self.canvas.focus_set()
        a,b=self.request()
        self.drag='cursor'
        if 29<=e.y<=53:
            for key,t in [('a',a),('b',b)]:
                if self.visible(t) and abs(e.x-self.pixel(t))<=8:self.drag=key
        self.move(e)
    def move(self,e):
        if not self.drag:return
        t=self.seconds(e.x)
        if self.drag!='cursor':
            a,b=self.request()
            if self.drag=='a':
                t=max(0,min(t,b-.001))
                self.a.set(clock(t))
            else:
                t=min(self.dur,max(t,a+.001))
                self.b.set(clock(t))
        self.target=t
        if self.dragjob is None:self.dragjob=self.win.after(38,self.scrub)
    def scrub(self):
        self.dragjob=None
        if not self.drag:return
        if self.drag_wait is not None and self.drag_wait==self.seq:
            self.dragjob=self.win.after(20,self.scrub)
            return
        self.seek(self.target,'drag')
        self.drag_wait=self.seq
    def up(self,e):
        if not self.drag:return
        self.move(e)
        self.drag=None
        if self.dragjob is not None:self.win.after_cancel(self.dragjob)
        self.dragjob=None
        self.seek(self.target)
        self.changed()

    def set_play(self,on):
        self.playing=on
        self.toggle_btn.config(text=tr('暂停') if on else tr('播放'))
    def seek(self,t,op='seek',end=None,chain=False):
        if not chain:self.chain=[]
        if not self.ready:return
        self.seq+=1
        if op!='pause':self.resume_end=None
        self.set_play(op=='play')
        self.play_end=end if end is not None else self.dur
        self.write(op=op,seq=self.seq,time=max(0,min(t,self.dur)),end=self.play_end,sound=self.audio.get())
    def toggle(self):
        self.canvas.focus_set()
        if self.playing:
            self.resume_end=self.play_end
            self.seek(self.pos,'pause',chain=True)
        else:
            end=getattr(self,'resume_end',None)
            self.seek(0 if self.pos+1/self.fps>=self.dur-.00001 else self.pos,'play',end,chain=True)
    def step(self,direction):
        self.canvas.focus_set()
        self.seek(self.pos,'back' if direction<0 else 'next')
    def audio_toggle(self):
        if self.playing:self.seek(self.pos,'play',self.play_end,chain=True)
    def play_bounds(self,tail=False):
        if not self.bounds:
            self.note.set(tr('先选好范围，等实际剪点显示后再播放。'))
            return
        self.canvas.focus_set()
        a,b=self.bounds
        self.seek(max(a,b-3) if tail else a,'play',b)
        self.note.set(tr('正在试看原片的实际保留范围。终点为不包含的边界，预览不模拟压缩画质。'))
    def key(self,e):
        if e.keysym=='Escape':self.close();return 'break'
        if isinstance(e.widget,(ttk.Entry,ttk.Combobox)):return
        k=e.keysym.lower()
        if k=='space':self.toggle()
        elif k in ('left','right'):
            d=-1 if k=='left' else 1
            if e.state&1:self.seek(self.pos+5*d)
            else:self.step(d)
        elif k in ('i','o'):self.mark('a' if k=='i' else 'b')
        else:return
        return 'break'
    def goto(self,key):
        try:t=parse_clock((self.a if key=='a' else self.b).get(),0 if key=='a' else self.dur)
        except ValueError:return
        self.canvas.focus_set()
        self.seek(t)
    def mark(self,key):
        if not self.ready or self.last_image is None:return
        self.canvas.focus_set()
        if self.playing:self.seek(self.pos,'pause')
        # Round toward the side that retains a displayed fractional-ms keyframe.
        ms=self.pos*1000
        if self.compressed or (key=='a' and self.snap==1):value=math.floor(ms+1e-6)
        elif key=='a' and self.snap==0:value=math.ceil(ms-1e-6)
        else:value=round(ms)
        (self.a if key=='a' else self.b).set(clock(value/1000))
        self.note.set(tr('已标记起点，包含当前画面。') if key=='a' else tr('终点不含当前画面。要保留这一帧，请前进一帧再设终点。'))
    def reset(self):
        self.a.set('00:00:00')
        self.b.set('')
        self.zoom(0)
        self.seek(0)
    def change_snap(self,*_):
        self.snap=self.policy.current()
        self.changed()
    def changed(self,*_):
        if self.loading:return
        self.chain=[]
        self.parts[self.active]=(self.a.get(),self.b.get())
        self.refresh_list()
        self.results=[]
        self.total_label.set(tr('正在定位剪点…'))
        self.play_all_btn.config(state='disabled')
        self.resume_end=None
        self.pid+=1
        self.bounds=None
        self.apply_button.config(state='disabled')
        if self.pending is not None:self.win.after_cancel(self.pending)
        self.pending=None
        if not self.ready:return
        self.draw_track()
        self.plan_label.config(fg=SOFT)
        self.plan.set(tr('正在定位剪点…'))
        self.pending=self.win.after(200,self.calculate)
    def problem(self,s):
        self.plan_label.config(fg='#9e5117')
        self.plan.set(s)
    def refresh_list(self):
        self.summary.set(tr('{0} 段   ·   编辑第 {1} 段', len(self.parts), self.active + 1))
        rows=self.listing.get_children()
        for i,(a,b) in enumerate(self.parts):
            try:
                x,y=time_range(a,b)
                title=f'{clock(x)}  →  {clock(y)}'
            except ValueError:title=tr('待设置起止时间')
            key=str(i)
            if key in rows:self.listing.item(key,values=(i+1,title))
            else:self.listing.insert('','end',iid=key,values=(i+1,title))
        for key in rows[len(self.parts):]:self.listing.delete(key)
        key=str(self.active)
        if self.listing.selection()!=(key,):
            self.listing.selection_set(key)
            self.listing.focus(key)
            self.listing.see(key)
        self.remove_btn.config(state='normal' if len(self.parts)>1 else 'disabled')
    def picked(self,*_):
        choice=self.listing.selection()
        if choice and int(choice[0])!=self.active:self.show_part(int(choice[0]))
    def show_part(self,i,seek=True):
        self.active=i
        self.loading=True
        self.a.set(self.parts[i][0])
        self.b.set(self.parts[i][1])
        self.loading=False
        self.refresh_list()
        if self.results:self.display_results()
        if seek:
            self.zoom(0)
            self.goto('a')
        self.draw_track()
    def add_part(self):
        if not self.ready:return
        self.canvas.focus_set()
        try:
            _,end=time_range(*self.parts[-1])
            if end is None or end>=self.dur:raise ValueError
        except ValueError:
            self.note.set(tr('先为最后一段设置早于片尾的终点，再添加下一段。'))
            return
        pos=max(end,self.pos) if self.pos<self.dur-.01 else end
        self.parts.append((clock(pos),''))
        self.results=[]
        self.show_part(len(self.parts)-1)
        self.changed()
        self.note.set(tr('正在编辑新片段。按 I 标记起点，按 O 标记终点，终点留空保留到片尾。'))
    def remove_part(self):
        if len(self.parts)<=1:return
        self.parts.pop(self.active)
        self.results=[]
        self.show_part(min(self.active,len(self.parts)-1))
        self.changed()
    def display_results(self):
        if not self.results:return
        item=self.results[self.active]
        self.bounds=None if isinstance(item,str) else item
        self.apply_button.config(state='disabled')
        self.play_all_btn.config(state='disabled')
        self.total_label.set(tr('等待确认剪点'))
        error=''
        for i,r in enumerate(self.results):
            if isinstance(r,str):
                error=tr('第 {0} 段 · {1}', i + 1, r)
                break
            if i and self.output_mode.current()==0:
                if self.inputs[i-1][1] is None or self.inputs[i][0]<self.inputs[i-1][1]:
                    error=tr('第 {0} 段顺序有误或重叠，请按时间先后设置。', i + 1)
                    break
                if r[0]<self.results[i-1][1]:
                    error=tr('第 {0} 段实际范围与前段重叠。请修改起点或向后找关键帧。', i + 1)
                    break
        if error:self.problem(error)
        else:
            a,b=self.bounds
            self.plan.set(tr('第 {0} 段实际范围    {1}  →  {2}     ·     {3}', self.active + 1, clock(a), clock(b), clock(b - a)))
            self.plan_label.config(fg=TEAL)
            self.total_label.set(tr('实际总时长   ')+clock(sum(b-a for a,b in self.results)))
            self.apply_button.config(state='normal')
            self.play_all_btn.config(state='normal')
        self.draw_track()
    def play_next(self):
        if not self.chain:return
        idx=self.chain.pop(0)
        self.show_part(idx,False)
        self.canvas.focus_set()
        a,b=self.results[idx]
        self.note.set(tr('连续预览   ·   第 {0}/{1} 段    ·    换段时会重新定位原片。', idx + 1, len(self.results)))
        self.seek(a,'play',b,chain=True)
    def play_all(self):
        self.chain=list(range(len(self.parts)))
        self.zoom(0)
        self.play_next()
    def calculate(self):
        self.pending=None
        self.inputs=[]
        for a,b in self.parts:
            try:self.inputs.append([*time_range(a,b),('before','after','exact')[self.snap]])
            except ValueError as exc:self.inputs.append(str(exc))
        self.write(op='plan',id=self.pid,trims=self.inputs,compress=self.compressed)
    def apply(self):
        if not self.bounds or self.apply_button['state']=='disabled':return
        self.app.begin.set(self.parts[0][0].strip() or '00:00:00')
        self.app.until.set(self.parts[0][1].strip())
        self.app.segments=list(self.parts) if len(self.parts)>1 else []
        self.app.join=self.output_mode.current()==0
        self.app.snap.current(self.snap)
        self.app.range_view()
        if self.app.paths:self.app.add(self.app.paths.copy())
        self.app.note.set(tr('本批次共用同一份片段列表，各文件实际关键帧可能不同。'))
        self.close()
    def close(self):
        if self.closed:return
        self.closed=True
        for job in (self.tick,self.pending,self.dragjob):
            if job is not None:self.win.after_cancel(job)
        if self.process:
            proc=self.process
            def shutdown():
                try:
                    proc.stdin.write(b'{"op":"quit"}\n')
                    proc.stdin.close()
                except (OSError,ValueError):pass
                try:proc.wait(timeout=1.5)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    proc.wait()
            threading.Thread(target=shutdown,daemon=True).start()
        self.last_image=self.photo=None
        self.win.grab_release()
        self.win.destroy()
        self.app.viewer=None
