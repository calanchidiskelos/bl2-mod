"""A small Tk canvas control library. All hotkeys are scoped to this window."""
import tkinter as tk
from tkinter import font
from art import BG, NAV, TILE, LINE, TEXT, DIM, QUIET, GOLD, GREEN, icon


class Surface(tk.Canvas):
    def __init__(self,root,scale):
        super().__init__(root, bg=BG, highlightthickness=0, borderwidth=0, takefocus=True)
        self.root, self.s = root,scale
        self.pack(fill="both",expand=True)
        self.fonts, self.zones = {}, []
        self.keyboard = None
        self.job = None
        self.w,self.h = 1120,760
        self.bind("<Configure>",self.resize)
        self.bind("<Motion>",self.motion)
        self.bind("<Button-1>",self.press)
        self.bind("<MouseWheel>",self.wheel)
        root.bind("<Tab>",lambda e:self.tab(-1 if e.state & 1 else 1))
        root.bind("<Return>",self.enter)
        root.bind("<space>",self.enter)
        root.bind("<Escape>",lambda e:self.back())
        root.bind("<F5>",lambda e:self.refresh_now())
        for key,d in [("Down",1),("Up",-1),("Next",4),("Prior",-4),("Home",-100),("End",100)]:
            root.bind("<"+key+">",lambda e,d=d:self.scroll(d))
        self.focus_set()

    def resize(self,e):
        self.w,self.h = round(e.width/self.s),round(e.height/self.s)
        if self.job:
            self.after_cancel(self.job)
        self.job = self.after(30,self.resized)

    def resized(self):
        self.job=None
        self.draw()

    def hot(self,x,y,w,h,callback):
        if callback is not None:
            self.zones.append((x,y,w,h,callback))

    def region(self,e):
        x,y=e.x/self.s,e.y/self.s
        for a,b,w,h,fn in reversed(self.zones):
            if a<=x<a+w and b<=y<b+h:
                return fn
        return None

    def motion(self,e):
        self.config(cursor="hand2" if self.region(e) else "arrow")

    def press(self,e):
        self.focus_set()
        self.keyboard=None
        self.delete("kbd")
        fn=self.region(e)
        if fn: fn()

    def focus_ring(self):
        self.delete("kbd")
        if self.keyboard is not None and self.keyboard<len(self.zones):
            x,y,w,h,_=self.zones[self.keyboard]
            self.create_rectangle(*self.xy(x,y,x+w,y+h),outline=GOLD,width=2,dash=(3,2),tags="kbd")

    def tab(self,step):
        if self.zones:
            n=self.keyboard if self.keyboard is not None else (-1 if step>0 else 0)
            self.keyboard=(n+step)%len(self.zones)
            self.focus_ring()
        return "break"

    def enter(self,_):
        if self.keyboard is not None and self.keyboard<len(self.zones):
            self.zones[self.keyboard][-1]()
        return "break"

    def wheel(self,e):
        if e.delta:
            self.scroll(-1 if e.delta>0 else 1)

    def xy(self,*coords):
        return [v*self.s for v in coords]

    def rect(self,x,y,w,h,fill,outline="",width=1):
        self.create_rectangle(*self.xy(x,y,x+w,y+h),fill=fill,outline=outline,width=max(1,round(width*self.s)))

    def oval(self,x,y,w,h,fill,outline="",width=1):
        self.create_oval(*self.xy(x,y,x+w,y+h),fill=fill,outline=outline,width=max(1,round(width*self.s)))

    def poly(self,points,color):
        self.create_polygon(*[v*self.s for point in points for v in point],fill=color,outline="")

    def line(self,points,color,width=1):
        self.create_line(*[v*self.s for point in points for v in point],fill=color,width=max(1,round(width*self.s)),capstyle="round",joinstyle="round")

    def box(self,x,y,w,h,fill,r=10,outline=""):
        r=min(r,h/2,w/2)
        pts=(x+r,y,x+w-r,y,x+w,y,x+w,y+r,x+w,y+h-r,x+w,y+h,x+w-r,y+h,
             x+r,y+h,x,y+h,x,y+h-r,x,y+r,x,y,x+r,y)
        self.create_polygon(*self.xy(*pts),fill=fill,outline=outline,smooth=True,splinesteps=15)

    def ft(self,size=14,weight=""):
        family={"b":"Segoe UI Semibold","h":"Segoe UI Variable Display Semib","m":"Consolas",
                "heavy":"Segoe UI Black"}.get(weight,"Segoe UI")
        key=(family,size)
        if key not in self.fonts:
            self.fonts[key]=font.Font(root=self.root,family=family,size=-round(size*self.s))
        return self.fonts[key]

    def size(self,label,sz=14,b=""):
        return self.ft(sz,b).measure(label)/self.s

    def txt(self,x,y,label,sz=14,color=TEXT,b="",anchor="w",limit=None,wrap=None):
        f=self.ft(sz,b)
        label=str(label)
        if limit is not None and f.measure(label)>limit*self.s:
            count=len(label)
            while count>0 and f.measure(label[:count]+"…")>limit*self.s:
                count-=1
            label=label[:count]+"…"
        return self.create_text(*self.xy(x,y),text=label,fill=color,font=f,anchor=anchor,width=round((wrap or 0)*self.s))

    def button(self,x,y,w,label,callback,style="soft",image=None,h=36):
        fill,fg,stroke={
            "primary":(GOLD,"#241c0d",GOLD),
            "soft":("#272c36",TEXT,"#383d48"),
            "plain":(BG,DIM,LINE),
            "muted":("#1f2229","#808895",LINE),
        }[style if callback else "muted"]
        self.box(x,y,w,h,fill,8,stroke)
        left=(w-self.size(label,14,"b")-(24 if image else 0))/2
        if image: icon(self,image,x+left,y+h/2-8,fg,.72)
        self.txt(x+w/2+(12 if image else 0),y+h/2,label,14,fg,"b","center")
        self.hot(x,y,w,h,callback)

    def tag(self,x,y,label,kind="amber",end=False):
        fg,bg={"amber":(GOLD,"#392f20"),"green":(GREEN,"#19362e"),
               "grey":(DIM,"#282d36")}[kind]
        w=self.size(label,12,"b")+22
        if end:x-=w
        self.box(x,y-12,w,24,bg,12)
        self.txt(x+w/2,y,label,12,fg,"b","center")
        return w

    def switch(self,x,y,on,fn):
        fill=GOLD if on else "#444b59"
        self.oval(x,y-12,24,24,fill)
        self.oval(x+20,y-12,24,24,fill)
        self.rect(x+11,y-12,22,24,fill)
        self.oval(x+(23 if on else 3),y-9,18,18,"#261d0e" if on else "#e2e5eb")
        self.hot(x-6,y-19,56,38,fn)
