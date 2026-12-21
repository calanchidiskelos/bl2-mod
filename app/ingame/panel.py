"""A stable 760 x 560 control panel drawn after BL2's own viewport each frame."""
from math import isfinite

from .version import VERSION

_GOLD = (255,195,73)
_TEXT = (238,244,251)
_DIM = (177,195,214)
_MINT = (106,235,190)
_DARK = (14,21,31)
_ROW = (30,43,59)
_SELECTED = (52,68,85)
# The UE3 console fonts lack a number of typographical characters.
_GLYPHS = str.maketrans({"·":"/","←":"<-","→":"->","×":"x","…":"...","✓":"OK",
                        "’":"'","‘":"'","—":"-","–":"-","«":'"',"»":'"',"•":"/",
                        "\u00a0":" ","\u202f":" "})


def _clean(text):
    return str(text).translate(_GLYPHS)


class _Layout:
    """Precompute text measurements and geometry, retaining no Unreal objects."""
    def __init__(self,canvas,width,height):
        self.ops = []
        # BL2 requires initial XL and YL even though both are output parameters.
        # pyunrealsdk returns (Ellipsis, XL, YL) for this void function.
        self.measure = lambda value: canvas.TextSize(value,0.0,0.0)[-2:]
        self.scale = min(width/840,height/648,1.8)
        self.left = (width-760*self.scale)/2
        self.top = (height-560*self.scale)/2
        _,self.height = self.measure("Ag09")
        if not isfinite(self.height) or self.height<1:
            raise ValueError("Font non disponibile")

    def box(self,x,y,w,h,color,alpha=255):
        s = self.scale
        self.ops.append((False,(*color,alpha),round(self.left+x*s),round(self.top+y*s),
                         max(1,round(w*s)),max(1,round(h*s))))

    def text(self,x,y,text,size,color,width,align="left"):
        text = _clean(text)
        if not text:
            return
        length = self.measure(text)[0]
        if length<=0:
            return
        factor = min(size/self.height,width/length)
        s = self.scale
        shift = {"left":0,"center":.5,"right":1}[align]*(width-length*factor)
        self.ops.append((True,(*color,255),round(self.left+(x+shift)*s),
                         round(self.top+(y-self.height*factor/2)*s),text,factor*s))

    def paragraph(self,x,y,text,width,height,lines,size,color):
        # Wrap by measured glyph width. Reserve room for every warning before
        # reducing text size. Hard line breaks are kept for status and help.
        text = _clean(text)
        if not text:
            return
        for font_size in range(size,11,-1):
            result = []
            for part in text.splitlines():
                line = ""
                for word in part.split():
                    run = (line+" "+word).strip()
                    if line and self.measure(run)[0]*font_size>width*self.height:
                        result.append(line)
                        line = word
                    else:
                        line = run
                if line:
                    result.append(line)
            if len(result)<=lines:
                break
        if not result:
            return
        # Extremely long localized text still fits inside the allocated block.
        leading = min(height/len(result),font_size+3)
        center = y + (height-leading*(len(result)-1))/2
        for i,line in enumerate(result):
            self.text(x,center+leading*i,line,min(font_size,leading),color,width)

    def compose(self,page,index):
        self.box(5,7,760,560,(0,0,0),120)
        self.box(0,0,760,560,_DARK)
        self.box(0,0,760,4,_GOLD)
        self.box(0,4,760,60,(21,32,46))
        # Small stepped lightning mark, kept independent of icon fonts.
        for i,(dx,w) in enumerate(((9,13),(6,13),(3,13),(0,22),(8,12),(7,9),(6,5))):
            self.box(25+dx,17+i*5,w,5,_GOLD)
        self.text(61,34,"BL2 MOD",24,_GOLD,125)
        if page.title!="BL2 Mod":
            self.box(188,20,2,28,(65,82,101))
            self.text(207,34,page.title,23,_TEXT,490)
        else:
            self.text(191,34,"/   MOD E STRUMENTI",16,_DIM,300)
            self.text(555,34,"v"+VERSION,16,_DIM,180,"right")
        self.paragraph(27,66,page.message,706,70,4,19,_DIM)
        for i,raw in enumerate(page.buttons):
            y = 142+i*62
            focus = i==index
            self.box(24,y,712,54,_SELECTED if focus else _ROW)
            if focus:
                self.box(24,y,4,54,_GOLD)
            self.box(40,y+12,30,30,_GOLD if focus else (45,61,80))
            self.text(40,y+27,str(i+1),18,_DARK if focus else _DIM,30,"center")
            name,sep,flag = raw.rpartition("  ·  ")
            toggle = sep and flag in ("ON","OFF")
            warning = sep and flag in ("PARZIALE","IN ATTESA")
            self.text(87,y+27,name if toggle or warning else raw,21,_TEXT,502 if toggle or warning else 598)
            if warning:
                self.box(600,y+12,119,30,(72,52,24))
                self.text(600,y+27,flag,16,_GOLD,119,"center")
            elif toggle:
                on = flag=="ON"
                self.box(614,y+12,105,30,(20,78,68) if on else (23,33,46))
                self.text(621,y+27,flag,17,_MINT if on else _DIM,43,"center")
                self.box(671,y+20,36,14,_MINT if on else (90,105,122))
                self.box(690 if on else 673,y+18,15,18,_TEXT if on else _DIM)
            elif focus:
                self.text(702,y+26,">",20,_GOLD,16,"center")
        tips = getattr(page,"tips",())
        note = tips[index] if index<len(tips) else ""
        if note:
            self.box(26,456,3,44,(64,94,119))
            self.paragraph(42,451,note,690,54,3,17,_TEXT)
        self.box(24,511,712,1,(54,71,91))
        for x,key,label in ((25,"1-5","Voce"),(170,"INVIO","Seleziona"),
                            (397,"ESC","Indietro"),(596,"F8","Chiudi")):
            w = 67 if key=="INVIO" else 48
            self.box(x,524,w,24,(38,51,67))
            self.text(x,536,key,14,_GOLD,w,"center")
            self.text(x+w+10,536,label,16,_DIM,120)


class Panel:
    def __init__(self):
        self._key = self._plan = self._font = None

    def _face(self,canvas):
        font = self._font() if self._font else None
        if self._font and font is None:
            self._key = self._font = None
        if font is None:
            try:
                import unrealsdk
                engine = unrealsdk.find_object("WillowGameEngine","Transient.WillowGameEngine_0")
                font = engine.MediumFont or engine.GetMediumFont()
                if font is not None:
                    self._font = unrealsdk.unreal.WeakPointer(font)
            except (ImportError,RuntimeError,ValueError,AttributeError,TypeError):
                pass
        return font or canvas.Font or canvas.GetDefaultCanvasFont()

    def draw(self,c,page,index,cursor):
        w,h = c.SizeX,c.SizeY
        if w<100 or h<100:
            return
        prev = c.Font,c.bCenter,c.CurX,c.CurY,c.CurZ,c.CurYL
        color = c.DrawColor
        rgba = color.R,color.G,color.B,color.A
        try:
            c.Font = self._face(c)
            c.bCenter = False
            key = page,index,w,h
            if key!=self._key:
                layout = _Layout(c,w,h)
                layout.compose(page,index)
                self._plan = (layout.ops,layout.left,layout.top,layout.scale)
                self._key = key
            ops,left,top,scale = self._plan
            set_color,set_pos = c.SetDrawColor,c.SetPos
            rect,text = c.DrawRect,c.DrawTextClipped
            texture = c.DefaultTexture
            for glyph,ink,x,y,a,b in ops:
                set_color(*ink)
                set_pos(x,y,1.)
                if glyph:
                    text(a,False,b,b)
                else:
                    rect(a,b,texture)
            if cursor is not None:
                x,y = round(left+cursor[0]*scale),round(top+cursor[1]*scale)
                for side,ink in ((12,_DARK),(8,_GOLD)):
                    r = max(2,round(side*scale/2))
                    set_color(*ink,255)
                    set_pos(x-r,y-r,1.)
                    rect(2*r,2*r,texture)
        finally:
            c.Font,c.bCenter = prev[:2]
            c.SetPos(*prev[2:5])
            c.CurYL = prev[5]
            c.SetDrawColor(*rgba)
