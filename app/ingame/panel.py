"""A stable 760 x 560 control panel drawn after BL2's own viewport each frame."""
from functools import lru_cache
from math import isfinite
from time import monotonic

from .version import VERSION

_GOLD = (255,199,83)
_TEXT = (240,245,251)
_DIM = (193,208,225)
_MINT = (96,234,186)
_DARK = (14,21,31)
_ROW = (25,36,50)
_SELECTED = (41,61,82)
_LINE = (49,65,84)
# The UE3 console fonts lack a number of typographical characters.
_GLYPHS = str.maketrans({"·":"/","←":"<-","→":"->","×":"x","…":"...","✓":"OK",
                        "’":"'","‘":"'","—":"-","–":"-","«":'"',"»":'"',"•":"/",
                        "\u00a0":" ","\u202f":" "})


def _clean(text):
    return str(text).translate(_GLYPHS)


def _placement(width,height):
    # Keep a readable minimum at 720p. Leave more of the world visible at 900p+.
    scale = min(width/840,height/648,max(1.,min(width/1400,height/790)),1.6)
    return (width-760*scale)/2,(height-560*scale)/2,scale


@lru_cache(maxsize=8)
def _arrow(size):
    """Pixel-aligned arrowhead and slanted stem, relative to the click tip."""
    layers = []
    stem = round(5*size/14)
    for inset,color in ((0,(8,9,12)),(round(size/14),(255,255,255))):
        boxes = []
        # A vertical strip per column keeps the diagonal smooth at every size.
        for x in range(inset,size-2*inset):
            top = x+inset
            bottom = max(size,round(18*size/14)-x)-inset
            boxes.append((x,top,1,bottom-top))
        end = size//2-inset
        for y in range(-2,end,2):
            boxes.append((stem+y//2+inset,size+y,stem-2*inset,min(2,end-y)))
        layers.append((color,tuple(boxes)))
    return tuple(layers)


class _Layout:
    """Precompute text measurements and geometry, retaining no Unreal objects."""
    def __init__(self,canvas,width,height):
        self.ops = []
        # BL2 requires initial XL and YL even though both are output parameters.
        # Some adapters prepend a void return slot to (XL, YL).
        self.measure = lambda value: canvas.TextSize(value,0.0,0.0)[-2:]
        self.left,self.top,self.scale = _placement(width,height)
        _,self.height = self.measure("Ag09 ")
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
        s = self.scale
        # Round the target height, but never magnify a bitmap font. The
        # fallback Canvas atlas can be as small as 16 px on this build.
        factor = min(max(1,round(size*s))/self.height,width*s/length,1.)
        shift = {"left":0,"center":.5,"right":1}[align]*(width*s-length*factor)
        self.ops.append((True,(*color,255),round(self.left+x*s+shift),
                         round(self.top+y*s-self.height*factor/2),text,factor))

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

    def compose(self,page,index,shortcut=""):
        self.box(3,5,760,560,(0,0,0),108)
        self.box(0,0,760,560,_DARK)
        self.box(0,0,760,3,_GOLD)
        self.box(24,64,712,1,_LINE)
        self.text(26,34,"BL2 MOD",25,_GOLD,112)
        message = page.message
        if page.title!="BL2 Mod":
            self.box(153,23,1,22,(70,90,110))
            self.text(173,34,page.title,22,_TEXT,563)
        else:
            self.text(148,35,"v"+VERSION,16,_DIM,140)
            if len(page.buttons)==5 and "\n" in message:
                context,message = message.split("\n",1)
                self.text(300,34,context,18,_TEXT,434,"right")
        fast = getattr(page,"shortcuts",False)
        if fast:
            selected = shortcut=="quick"
            self.box(24,78,352,50,(84,66,34) if selected else (55,46,31))
            self.box(38,89,44,28,_GOLD)
            self.text(38,103,"F7",18,_DARK,44,"center")
            self.text(96,103,"Vai al rombo",22,_GOLD,255)
            self.box(384,78,352,50,_SELECTED if shortcut=="list" else (30,46,65))
            self.text(404,103,"Tutte le destinazioni",21,_TEXT,279)
            self.text(699,103,">",20,_GOLD,16,"center")
        else:
            self.paragraph(26,67,message,708,70,4,18,_DIM)
        for i,raw in enumerate(page.buttons):
            y = 142+i*62
            focus = i==index and not shortcut
            self.box(24,y,712,54,_SELECTED if focus else _ROW)
            if focus:
                self.box(24,y,3,54,_GOLD)
            self.box(39,y+13,30,28,_GOLD if focus else (36,51,70))
            self.text(39,y+27,str(i+1),18,_DARK if focus else _DIM,30,"center")
            name,sep,flag = raw.rpartition("  ·  ")
            toggle = sep and flag in ("ON","OFF")
            warning = sep and flag in ("PARZIALE","IN ATTESA")
            self.text(81,y+27,name if toggle or warning else raw,21,_TEXT,507 if toggle or warning else 602)
            if warning:
                self.box(600,y+12,119,30,(72,52,24))
                self.text(600,y+27,flag,16,_GOLD,119,"center")
            elif toggle:
                on = flag=="ON"
                self.text(611,y+27,flag,17,_MINT if on else _DIM,52,"right")
                self.box(678,y+19,38,16,(33,123,101) if on else (64,81,101))
                self.box(700 if on else 680,y+21,14,12,_MINT if on else _DIM)
            else:
                self.text(699,y+26,">",20,_GOLD if focus else _DIM,16,"center")
        tips = getattr(page,"tips",())
        note = tips[index] if index<len(tips) else ""
        if shortcut=="quick":
            note = "F7 raggiunge il rombo. Se ci sono più rombi, scegli tu. Se rileva un passaggio di missione, chiede conferma."
        elif shortcut=="list":
            note = "Scegli un obiettivo, un’uscita, una stazione o una registrazione ECHO. Sulla mappa puoi anche usare T."
        if note:
            self.paragraph(26,451,note,708,54,3,17,_DIM)
        self.box(24,511,712,1,_LINE)
        for x,key,label in ((25,"1-5","Voce"),(170,"INVIO","Seleziona"),
                            (397,"ESC","Indietro"),(596,"F8","Chiudi")):
            w = 67 if key=="INVIO" else 48
            self.box(x,524,w,24,_ROW)
            self.text(x,536,key,15,_TEXT,w,"center")
            self.text(x+w+10,536,label,16,_DIM,120)


_FONT_ERRORS = (RuntimeError,ValueError,AttributeError,TypeError,ReferenceError)


def _loaded_font(sdk):
    """Only use resident fonts. Short class names fail on some BL2 launches."""
    try:
        engine = sdk.find_object("WillowGame.WillowGameEngine","Transient.WillowGameEngine_0")
    except _FONT_ERRORS:
        engine = None
    # The configured 33 px subtitle atlas is sharper than the console font.
    # Query the asset separately when the engine property isn't available.
    for label,read in (
        ("sottotitoli",lambda: engine.SubtitleFont),
        ("sottotitoli",lambda: sdk.find_object("Engine.Font","UI_Fonts.Font_Willowbody_18pt")),
        ("HUD",lambda: sdk.find_object("Engine.Font","UI_Fonts.Font_Hud_Medium")),
        ("standard",lambda: engine.MediumFont),
    ):
        try:
            font = read()
            if font is not None:
                return font,sdk.weak(font),label
        except _FONT_ERRORS:
            continue
    return None,None,"Canvas"


class Panel:
    def __init__(self,sdk=None):
        self._sdk = sdk
        self._key = self._plan = self._font = None
        self.shortcut = ""
        self._font_view = None
        self._retry_font = 0.
        self.face_name = "Canvas"

    @staticmethod
    def point(width,height,u,v):
        """Invert the exact drawing transform, including client/canvas scaling."""
        if width<100 or height<100:
            return ()
        left,top,scale = _placement(width,height)
        return (u*width-left)/scale,(v*height-top)/scale

    def _face(self,canvas):
        if self._sdk is None:
            return canvas.Font or canvas.GetDefaultCanvasFont()
        view = canvas.SizeX,canvas.SizeY
        now = monotonic()
        font = self._font() if self._font is not None else None
        if self._font is not None and font is None:
            self._key = None
            self._retry_font = 0.
        if self._font_view!=view or now>=self._retry_font:
            font,self._font,self.face_name = _loaded_font(self._sdk)
            self._font_view = view
            # A fallback can be temporary during a level transition.
            self._retry_font = float("inf") if self.face_name=="sottotitoli" else now+2.
        return font or canvas.Font or canvas.GetDefaultCanvasFont()

    def draw(self,c,page,index,cursor):
        w,h = c.SizeX,c.SizeY
        if w<100 or h<100:
            return
        prev = c.Font,c.bCenter,c.CurX,c.CurY,c.CurZ,c.CurYL
        no_smooth = getattr(c,"bNoSmooth",False)
        color = c.DrawColor
        rgba = color.R,color.G,color.B,color.A
        try:
            font = self._face(c)
            c.Font = font
            c.bCenter = False
            if no_smooth:
                c.bNoSmooth = False
            # SDK wrappers may change between frames for the same UFont.
            face_id = font._get_address() if hasattr(font,"_get_address") else id(font)
            shortcut = self.shortcut if getattr(page,"shortcuts",False) else ""
            key = page,index,w,h,face_id,shortcut
            if key!=self._key:
                layout = _Layout(c,w,h)
                layout.compose(page,index,shortcut)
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
                x = min(w-1,max(0,round(left+cursor[0]*scale)))
                y = min(h-1,max(0,round(top+cursor[1]*scale)))
                size = max(13,round(14*scale))
                # At an edge mirror the body, keeping the tip on the clicked pixel.
                leftward,upward = x+size>w,y+size+size//2>h
                for ink,boxes in _arrow(size):
                    set_color(*ink,255)
                    for dx,dy,a,b in boxes:
                        set_pos(x-dx-a+1 if leftward else x+dx,
                                y-dy-b+1 if upward else y+dy,1.)
                        rect(a,b,texture)
        finally:
            if no_smooth:
                c.bNoSmooth = no_smooth
            c.Font,c.bCenter = prev[:2]
            c.SetPos(*prev[2:5])
            c.CurYL = prev[5]
            c.SetDrawColor(*rgba)
