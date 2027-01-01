"""Shared Tk styles. Keep native ttk controls, keyboard navigation and focus states."""
import math
import tkinter as tk
from tkinter import ttk

BG = '#f2f4f9'
WHITE = '#ffffff'
INK = '#19243a'
MUTED = '#596981'
LINE = '#dfe5ef'
ACCENT = '#5157d9'
GREEN = '#087965'
NIGHT = '#141b2a'
PANEL = '#1e2739'
BRIGHT = '#eef2ff'
DIM = '#afbed5'
MINT = '#65e6ca'
FONT = 'Microsoft YaHei UI'
MONO = 'Consolas'


def _tile(root, fill, border, radius=7, center=(1, 1)):
    # ttk tiles the center rather than stretching it. A 1px center on a wide
    # control triggers thousands of GDI blits. Keep only the corners small.
    w, h = (radius*2 + n for n in center)
    tile = tk.PhotoImage(master=root, width=w, height=h)
    for y in range(h):
        dy = max(0, radius-min(y,h-1-y))
        outer = radius - int(math.sqrt((radius+.4)**2 - dy**2))
        tile.put(border, (outer, y, w-outer, y+1))
        if dy < radius:
            inner = radius - int(math.sqrt((radius-.6)**2 - dy**2))
            tile.put(fill, (inner, y, w-inner, y+1))
    root._ui_tiles.append(tile)
    return tile


def _element(root, style, name, colors):
    tiles = [(state, _tile(root, fill, edge, center=(128, 24))) for state, fill, edge in colors]
    style.element_create(name, 'image', tiles[0][1], *tiles[1:],
                         border=7, width=15, height=15, padding=0, sticky='nsew')


def scale(root):
    # Follow system DPI, keeping the smallest workspace inside the usable screen.
    dpi = root.winfo_fpixels('1i')
    limit = min((root.winfo_screenwidth()-32)/960, (root.winfo_screenheight()-86)/650)
    if dpi/96 > max(1,limit) + .02:
        root.tk.call('tk','scaling',max(1,limit)*96/72)
        dpi = root.winfo_fpixels('1i')
    return max(1,round(dpi/96, 2))


def setup(root):
    if hasattr(root, '_ui_tiles'):
        return
    root._ui_tiles = []
    root.iconphoto(True, logo(root, 32), logo(root, 16))
    style = ttk.Style(root)
    style.theme_use('clam')
    root.option_add('*Font', (FONT, 10))
    root.option_add('*TCombobox*Listbox.font', (FONT, 10))
    root.option_add('*TCombobox*Listbox.selectBackground', ACCENT)
    root.option_add('*TCombobox*Listbox.selectForeground', WHITE)
    # The named state images survive language changes and reopening the editor.
    buttons = {
        'Primary': (ACCENT, WHITE, ACCENT, '#4147c6', '#373db2'),
        'Soft': ('#ebedff', '#414bc6', '#ebedff', '#dce1ff', '#ced5ff'),
        'Plain': (WHITE, INK, '#d7dfeb', '#f2f5ff', '#e3e8fb'),
        'Quiet': (WHITE, MUTED, WHITE, '#f1f4f9', '#e7ebf3'),
        'Stop': ('#fff0ef', '#b43e3e', '#ffcfc9', '#ffe3e0', '#ffd6d2'),
        'Editor': ('#2c374d', BRIGHT, '#3b4860', '#384760', '#435574'),
        'Play': (MINT, '#0e302e', MINT, '#90f4de', '#46c7ae'),
        'Apply': ('#6268eb', WHITE, '#767bff', '#7379ff', ACCENT),
    }
    for name, (base, text, edge, hover, down) in buttons.items():
        dark = name in ('Editor', 'Play', 'Apply')
        off = '#253044' if dark else '#f1f3f8'
        focus = '#b5bfff' if dark or name == 'Primary' else ACCENT
        element = name + '.surface'
        _element(root, style, element, [
            ('', base, edge), ('disabled', off, off), ('pressed', down, down),
            ('focus', base, focus), ('active', hover, hover)])
        key = name + '.TButton'
        style.layout(key, [(element, {'sticky': 'nsew', 'children': [
            ('Button.padding', {'sticky': 'nsew', 'children': [
                ('Button.label', {'sticky': 'nsew'})]})]})])
        style.configure(key, background=NIGHT if dark else WHITE, font=(FONT, 10, 'bold' if name != 'Quiet' else 'normal'),
                        foreground=text, anchor='center', width=0, padding=(10 if dark else 13, 7))
        style.map(key, foreground=[('disabled', '#8999b1' if dark else '#8794aa')])
    for dark in (False, True):
        prefix = 'Dark.' if dark else ''
        bg, ink, edge = ('#141d2e', BRIGHT, '#39465f') if dark else ('#f9faff', INK, '#d9e0ec')
        focus = '#98aaff' if dark else ACCENT
        arrow = tk.PhotoImage(master=root, width=23, height=10)
        root._ui_tiles.append(arrow)
        for i in range(4):
            for x in (3+i, 11-i):
                arrow.put(DIM if dark else MUTED, (x,3+i,x+2,5+i))
        style.element_create(prefix+'Rounded.downarrow','image',arrow,sticky='')
        for kind in ('TCombobox', 'TEntry'):
            key = prefix + kind
            element = key + '.box'
            _element(root, style, element, [
                ('', bg, edge), ('disabled', bg, edge), ('focus', bg, focus),
                ('active', bg, '#8797d0')])
            field = 'Combobox' if kind == 'TCombobox' else 'Entry'
            children = [(field+'.padding', {'sticky':'nswe', 'children':[
                (field+'.textarea', {'sticky':'nswe'})]})]
            if field == 'Combobox':
                children.insert(0, (prefix+'Rounded.downarrow', {'side':'right','sticky':'ns'}))
            style.layout(key, [(element, {'sticky':'nswe','children':children})])
            style.configure(key, padding=(10,7), arrowsize=14, arrowcolor=DIM if dark else MUTED,
                            foreground=ink, background=bg, fieldbackground=bg, insertcolor=ink,
                            bordercolor=bg, lightcolor=bg, darkcolor=bg, selectbackground=ACCENT,
                            selectforeground=WHITE)
            style.map(key, foreground=[('disabled', '#8594ac'), ('readonly', ink)],
                      selectbackground=[('readonly', bg)], selectforeground=[('readonly', ink)],
                      background=[('active',bg)], fieldbackground=[('readonly',bg)])
        tree = prefix + 'Treeview'
        body, head = (PANEL, '#263248') if dark else (WHITE, '#f4f6fb')
        style.configure(tree, font=(FONT,10), rowheight=max(40,round(root.winfo_fpixels('.37i'))),
                        background=body, fieldbackground=body, foreground=ink, borderwidth=0,
                        bordercolor=body, lightcolor=body, darkcolor=body)
        style.layout(tree, [('Treeview.treearea', {'sticky':'nswe'})])
        style.configure(tree+'.Heading',font=(FONT,9,'bold'), background=head,
                        foreground=DIM if dark else MUTED, relief='flat', padding=(6,8), borderwidth=0)
        style.map(tree+'.Heading',background=[('active',head)])
        style.map(tree,background=[('selected','#39466f' if dark else '#e8ecff')],
                  foreground=[('selected',WHITE if dark else '#3540b6')])
        for orient in ('Vertical', 'Horizontal'):
            style.configure(prefix+orient+'.TScrollbar',arrowsize=11, borderwidth=0, gripcount=0,
                            background='#445370' if dark else '#cad4e4', troughcolor=body,
                            bordercolor=body, arrowcolor=DIM if dark else MUTED)
    style.configure('Horizontal.TProgressbar', background=ACCENT, troughcolor=LINE,
                    borderwidth=0, lightcolor=ACCENT, darkcolor=ACCENT, thickness=3)
    off = _tile(root,WHITE,'#a4b1c6')
    on = _tile(root,ACCENT,ACCENT)
    for x,y in enumerate((7,8,9,10,9,8,7,6,5),3):
        on.put(WHITE,(x,y-1,x+1,y+1))
    style.element_create('tick','image',off,('selected',on),sticky='')
    style.layout('TCheckbutton', [('Checkbutton.padding',{'sticky':'nsew','children':[
        ('tick',{'side':'left'}),('Checkbutton.focus',{'side':'left','children':[
        ('Checkbutton.label',{'side':'left'})]})]})])
    style.configure('TCheckbutton',font=(FONT,9), background=WHITE, foreground=MUTED,
                    indicatorbackground=WHITE, indicatorforeground=WHITE)
    style.map('TCheckbutton',background=[('active',WHITE)],indicatorbackground=[('selected',ACCENT)])
    style.configure('Dark.TCheckbutton',background=NIGHT,foreground=BRIGHT)
    style.map('Dark.TCheckbutton',background=[('active',NIGHT)],foreground=[('disabled', DIM)])
    _element(root, style, 'mode.box', [
        ('', WHITE, LINE), ('disabled', '#f3f5fa', LINE), ('focus', '#eef0ff', ACCENT),
        ('selected', '#eef0ff', '#c3caff'), ('active','#f2f4fd','#d1d8f2')])
    style.layout('Mode.TCheckbutton', [('mode.box', {'sticky':'nsew', 'children':[
        ('Checkbutton.padding',{'sticky':'nsew','children':[
            ('tick',{'side':'left','sticky':''}),('Checkbutton.label',{'side':'left'})]})]})])
    style.configure('Mode.TCheckbutton',font=(FONT,10,'bold'),padding=(10,7),background=WHITE)
    style.map('Mode.TCheckbutton',foreground=[('disabled', MUTED),('selected', '#4049c0')],
              indicatorbackground=[('selected',ACCENT)])


def logo(parent, size):
    """Generate the app mark at the requested display size."""
    image = tk.PhotoImage(master=parent, width=size, height=size)
    for row in range(size):
        for col in range(size):
            x, y = (col+.5)*36/size, (row+.5)*36/size
            if math.hypot(max(0,abs(x-18)-10), max(0,abs(y-18)-10))>8:
                continue
            color = ACCENT
            if abs(y-18) < 10 and 10 <= abs(x-18) <= 12:
                color = MINT if x>18 else '#dbe0ff'
            if 8 <= abs(y-18) < 10 and 5 <= abs(x-18) <= 12:
                color = MINT if x>18 else '#dbe0ff'
            if 14 <= x <= 24 and abs(y-18) <= (24-x)*.65:
                color = WHITE
            image.put(color,(col,row))
    return image


def mark(parent, size=34):
    size = round(size * max(1,parent.winfo_fpixels('1i')/96))
    icon = logo(parent, size)
    label = tk.Label(parent, bg=parent['bg'], image=icon, bd=0)
    label.icon = icon
    return label


def glyph(parent, name, color):
    """Small symbols for actions which also have full text labels."""
    scale = max(1, parent.winfo_fpixels('1i')/96)
    icon = tk.PhotoImage(master=parent,width=round(22*scale),height=round(16*scale))
    def rect(x,y,w,h):
        icon.put(color,tuple(round(n*scale) for n in (x,y,x+w,y+h)))
    if name=='folder':
        rect(1,3,6,1.5)
        rect(6,4,9,1.5)
        rect(1,4,1.5,10)
        rect(13.5,5,1.5,9)
        rect(1,13,14,1.5)
        rect(2,7,12,1)
    elif name=='play':
        for i in range(10):
            rect(3+i,2+i*.6,1,12-i*1.2)
    elif name=='settings':
        for y, x in ((4,5),(11,10)):
            rect(1,y,14,1.5)
            rect(x,y-2,2,5.5)
    elif name=='sample':
        rect(1,2,14,1.5)
        rect(1,12.5,14,1.5)
        for x in (1,7.5,13.5):
            rect(x,3,1.5,10)
    return icon


def button(parent, title, command, kind='Plain', symbol=None, **kw):
    b = ttk.Button(parent, text=title, command=command, style=kind+'.TButton', cursor='hand2', **kw)
    if symbol:
        color = ttk.Style(parent).lookup(kind+'.TButton','foreground')
        b.icon = glyph(b,symbol,color)
        b.muted = glyph(b,symbol,'#8794aa')
        b.configure(image=(b.icon,'disabled',b.muted),compound='left')
    return b


def scrollable(tree, dark=False, horizontal=True):
    """Only show scrollbars when there is content outside the viewport."""
    area = tree.master
    area.rowconfigure(0, weight=1)
    area.columnconfigure(0, weight=1)
    tree.grid(row=0, column=0, sticky='nsew')
    def attach(axis, orient, row, column):
        style = ('Dark.' if dark else '') + orient + '.TScrollbar'
        bar = ttk.Scrollbar(area, orient=orient.lower(), style=style, command=getattr(tree,axis+'view'))
        bar.grid(row=row,column=column,sticky='nsew')
        shown = True
        def update(first,last):
            nonlocal shown
            bar.set(first,last)
            needed = float(first)>0 or float(last)<1
            if needed == shown:return
            shown = needed
            if shown:bar.grid()
            else:bar.grid_remove()
        tree.configure(**{axis+'scrollcommand':update})
    attach('y','Vertical',0,1)
    if horizontal:
        attach('x','Horizontal',1,0)
