"""Exercise BL2 Mod's renderer without starting the game or loading the SDK."""
from dataclasses import dataclass, replace
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch
from weakref import ref


@dataclass(frozen=True)
class Page:
    title: str
    message: str
    buttons: tuple[str, ...]
    tips: tuple[str, ...] = ()
    busy: bool = False
    shortcuts: bool = False


def load_panel():
    root = "_panel_test"
    package = ModuleType(root)
    version = ModuleType(root+".version")
    version.VERSION = "1.2.3"
    path = Path(__file__).resolve().parents[1]/"app"/"ingame"/"panel.py"
    spec = spec_from_file_location(root+".panel",path)
    module = module_from_spec(spec)
    with patch.dict(sys.modules,{root:package,version.__name__:version,spec.name:module}):
        spec.loader.exec_module(module)
    return module


@dataclass(frozen=True)
class Draw:
    x: int
    y: int
    w: float
    h: float
    rgba: tuple[int, ...]
    text: str = ""


class Font:
    height = 18

    def measure(self,text):
        return sum(5 if ch in " iIl" else 10 for ch in text),self.height


class Canvas:
    def __init__(self,width=1600,height=900):
        self.SizeX,self.SizeY = width,height
        self.Font = Font()
        self.bCenter = True
        self.CurX,self.CurY,self.CurZ,self.CurYL = 19.,27.,.25,8.
        self.DrawColor = SimpleNamespace(R=1,G=2,B=3,A=4)
        self.DefaultTexture = object()
        self.measures = 0
        self.calls = []

    @property
    def rgba(self):
        c = self.DrawColor
        return c.R,c.G,c.B,c.A

    @property
    def state(self):
        return self.Font,self.bCenter,self.CurX,self.CurY,self.CurZ,self.CurYL,self.rgba

    def SetDrawColor(self,r,g,b,a):
        # UE3 exposes a mutable view, so saving just DrawColor is insufficient.
        c = self.DrawColor
        c.R,c.G,c.B,c.A = r,g,b,a

    def SetPos(self,x,y,z):
        self.CurX,self.CurY,self.CurZ = x,y,z
        self.CurYL = 0

    def TextSize(self,text,XL,YL):
        assert XL==YL==0.0
        self.measures += 1
        return (Ellipsis,*self.Font.measure(text))

    def DrawRect(self,w,h,texture):
        assert texture is self.DefaultTexture
        self.calls.append(Draw(self.CurX,self.CurY,w,h,self.rgba))

    def DrawTextClipped(self,text,hotkey,sx,sy):
        assert not hotkey and not self.bCenter and sx==sy
        w,h = self.Font.measure(text)
        self.calls.append(Draw(self.CurX,self.CurY,w*sx,h*sy,self.rgba,text))
        self.CurX += w*sx
        self.CurYL = h*sy


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.module = load_panel()
        self.face = Font()
        self.fonts = SimpleNamespace(weak=ref,
                                     find_object=lambda *_:SimpleNamespace(MediumFont=self.face))
        self.panel = self.module.Panel(self.fonts)
        self.page = Page("BL2 Mod","Giocatore singolo\nSeleziona una voce.",
                         ("Nemici e bottino  ·  ON","Raduno con un giocatore  ·  OFF",
                          "Deathtrap","Teletrasporto","Missioni secondarie"),
                         ("Raccolta automatica","Avvisa il gruppo","Solo con Gaige",
                          "Scegli una destinazione","Controlla il diario"))

    def test_measurement_without_void_slot_and_reloaded_font(self):
        c = Canvas()
        def sdk_measure(text,XL,YL):
            self.assertEqual((XL,YL),(0.0,0.0))
            return c.Font.measure(text)
        with patch.object(c,"TextSize",side_effect=sdk_measure) as measure:
            self.panel.draw(c,self.page,0,None)
            self.assertIn("ON",[d.text for d in c.calls])
            before = measure.call_count
            self.face = Font()
            self.face.height = 24
            self.panel.draw(c,self.page,0,None)
            self.assertGreater(measure.call_count,before)

    def test_scaled_geometry_and_pointer_match_across_viewports(self):
        for w,h in ((800,600),(1600,900),(1920,1080),(3440,1440),(5120,2160)):
            with self.subTest(width=w,height=h):
                c = Canvas(w,h)
                state = c.state
                self.panel.draw(c,self.page,3,(380,142+3*62+27))
                self.assertEqual(c.state,state)
                scale = min(w/840,h/648,max(1.,min(w/1400,h/790)),1.6)
                left,top = (w-760*scale)/2,(h-560*scale)/2
                main = max((d for d in c.calls if not d.text and d.rgba[3]==255),
                           key=lambda d:d.w*d.h)
                self.assertEqual((main.x,main.y,main.w,main.h),
                                 tuple(map(round,(left,top,760*scale,560*scale))))
                for d in c.calls:
                    self.assertGreater(min(d.w,d.h),0)
                    self.assertGreaterEqual(min(d.x,d.y),0)
                    self.assertLessEqual(d.x+d.w,w)
                    self.assertLessEqual(d.y+d.h,h)
                    if d.text:
                        self.assertGreaterEqual(d.x,main.x)
                        self.assertGreaterEqual(d.y,main.y)
                        self.assertLessEqual(d.x+d.w,main.x+main.w+1)
                        self.assertLessEqual(d.y+d.h,main.y+main.h+1)
                labels = {d.text:d for d in c.calls if d.text}
                for text in ("BL2 MOD","v1.2.3","ON","OFF","1","5","Scegli una destinazione"):
                    self.assertIn(text,labels)
                self.assertNotIn("Solo con Gaige",labels)
                selected = labels["Teletrasporto"]
                arrow = c.calls[len(self.panel._plan[0]):]
                self.assertEqual(min(d.x for d in arrow),w/2)
                self.assertAlmostEqual(min(d.y for d in arrow),selected.y+selected.h/2,delta=1)
                self.assertEqual(max(d.x+d.w for d in arrow)-w/2,round(14*scale))
                x,y = self.panel.point(w,h,.5,(selected.y+selected.h/2)/h)
                self.assertAlmostEqual(x,380)
                self.assertAlmostEqual(y,142+3*62+27,delta=1)

    def test_arrow_has_white_body_dark_edge_and_click_tip(self):
        c = Canvas(1280,720)
        self.panel.draw(c,self.page,0,None)
        base = c.calls[:]
        self.assertEqual(self.module._arrow.cache_info().misses,0)
        c.calls.clear()
        self.panel.draw(c,self.page,0,(380,280))
        self.assertEqual(c.calls[:len(base)],base)
        arrow = c.calls[len(base):]
        self.assertLessEqual(len(arrow),36)
        pixels = {}
        for d in arrow:
            self.assertFalse(d.text)
            for x in range(d.x,d.x+d.w):
                for y in range(d.y,d.y+d.h):
                    pixels[x-640,y-360] = d.rgba
        edge,white = pixels[0,0],(255,255,255,255)
        self.assertLess(max(edge[:3]),25)
        self.assertEqual(set(pixels.values()),{edge,white})
        self.assertEqual([x for x,y in pixels if y==0],[0])
        self.assertEqual(pixels[3,7],white)
        self.assertEqual(pixels[7,7],edge)
        self.assertNotIn((8,7),pixels)
        self.assertEqual(pixels[8,17],white)
        self.assertNotIn((3,17),pixels)
        self.assertEqual(pixels[0,17],edge)
        # A visible Windows cursor suppresses the entire drawn arrow on the next frame.
        c.calls.clear()
        self.panel.draw(c,self.page,0,None)
        self.assertEqual(c.calls,base)

    def test_full_arrow_fits_canvas_corners_without_moving_the_tip(self):
        for w,h in ((100,100),(800,600),(1600,896),(3840,2160)):
            c = Canvas(w,h)
            for x,y in ((0,0),(w-1,0),(0,h-1),(w-1,h-1)):
                with self.subTest(w=w,h=h,x=x,y=y):
                    c.calls.clear()
                    state = c.state
                    self.panel.draw(c,self.page,0,self.panel.point(w,h,x/w,y/h))
                    self.assertEqual(c.state,state)
                    arrow = c.calls[len(self.panel._plan[0]):]
                    self.assertTrue(any(d.x<=x<d.x+d.w and d.y<=y<d.y+d.h for d in arrow))
                    for d in arrow:
                        self.assertTrue(0<=d.x<d.x+d.w<=w and 0<=d.y<d.y+d.h<=h)
                        self.assertTrue(all(type(v) is int for v in (d.x,d.y,d.w,d.h)))

    def test_subtitle_font_smaller_sizes_and_compact_home_at_bl2_window_size(self):
        body = Font()
        body.height = 33
        engine = SimpleNamespace(SubtitleFont=body,MediumFont=self.face)
        with patch.object(self.fonts,"find_object",return_value=engine):
            c = Canvas(1600,896)
            before = c.state
            self.panel.draw(c,self.page,0,None)
            self.assertEqual(c.state,before)
            self.assertIs(self.panel._font(),body)
            self.assertEqual(self.panel.face_name,"sottotitoli")
            labels = {d.text:d for d in c.calls if d.text}
            self.assertLessEqual(max(d.w for d in c.calls),865)
            self.assertEqual(labels["Nemici e bottino"].h,24)
            self.assertEqual(labels["Seleziona una voce."].h,20)
            self.assertLess(labels["Giocatore singolo"].y,labels["Seleziona una voce."].y)
            self.assertNotIn("/   MOD E STRUMENTI",labels)
            c = Canvas(3840,2160)
            self.panel.draw(c,self.page,0,None)
            self.assertLessEqual(max(d.h for d in c.calls if d.text),33)

    def test_shortcut_bar_is_separate_from_numbered_mod_rows(self):
        for w,h in ((800,600),(1600,896),(1920,1080)):
            c = Canvas(w,h)
            page = replace(self.page,shortcuts=True)
            self.panel.draw(c,page,0,None)
            labels = {d.text:d for d in c.calls if d.text}
            a,b = labels["Vai al rombo"],labels["Tutte le destinazioni"]
            self.assertLess(a.x+a.w,b.x)
            self.assertLess(labels["F7"].x+labels["F7"].w,a.x)
            self.assertLess(b.y+b.h,labels["Nemici e bottino"].y)
            self.assertIn("Giocatore singolo",labels)
            self.assertNotIn("Seleziona una voce.",labels)

    def test_narrow_viewport_preserves_long_subpage_message_and_warning(self):
        c = Canvas(1024,600)
        page = replace(self.page,title="Stato delle mod",
                       message="In singolo\nBottoni 1 e 2\nAttendi il caricamento.\nUltima riga",
                       buttons=("Nemici e bottino ×3  ·  PARZIALE","Indietro"))
        self.panel.draw(c,page,0,None)
        labels = {d.text:d for d in c.calls if d.text}
        self.assertIn("Ultima riga",labels)
        self.assertLess(labels["Ultima riga"].y+labels["Ultima riga"].h,labels["PARZIALE"].y)
        self.assertLess(labels["Nemici e bottino x3"].x+labels["Nemici e bottino x3"].w,
                        labels["PARZIALE"].x)

    def test_repeated_frame_redraws_every_operation_and_moves_cursor_without_remeasuring(self):
        c = Canvas()
        self.panel.draw(c,self.page,0,None)
        first = c.calls[:]
        measured = c.measures
        self.assertTrue(first)
        self.assertGreater(measured,0)
        self.panel.draw(c,self.page,0,None)
        self.assertEqual(c.calls,first+first)
        c.calls.clear()
        self.panel.draw(c,replace(self.page),0,(17,39))
        self.assertEqual(c.calls[:len(first)],first)
        self.assertEqual(self.module._arrow.cache_info().misses,1)
        old = c.calls[-1]
        c.calls.clear()
        self.panel.draw(c,self.page,0,(717,489))
        self.assertEqual(c.calls[:len(first)],first)
        self.assertEqual(self.module._arrow.cache_info().hits,1)
        self.assertGreater(c.calls[-1].x,old.x)
        self.assertGreater(c.calls[-1].y,old.y)
        self.assertEqual(c.measures,measured)
        self.panel.draw(c,self.page,1,None)
        self.assertGreater(c.measures,measured)
        self.assertIn("Avvisa il gruppo",[d.text for d in c.calls])
        measured = c.measures
        self.panel.draw(c,replace(self.page,title="Dettagli"),1,None)
        self.assertGreater(c.measures,measured)
        self.assertIn("Dettagli",[d.text for d in c.calls])

    def test_cached_geometry_does_not_hold_or_reuse_previous_canvas(self):
        previous = Canvas()
        self.panel.draw(previous,self.page,0,None)
        weak = ref(previous)
        del previous
        self.assertIsNone(weak())
        fresh = Canvas()
        self.panel.draw(fresh,self.page,0,None)
        self.assertTrue(fresh.calls)
        self.assertEqual(fresh.measures,0)

    def test_font_fallback_and_console_glyph_replacements_on_every_text_path(self):
        c = Canvas()
        page = Page("Obiettivi → mappa","×3 · «Armi» ✓\nL’uscita…",
                    ("← Indietro",),("A–B — C • D\u00a0E\u202fF",))
        panel = self.module.Panel()
        panel.draw(c,page,0,None)
        self.assertEqual(panel.face_name,"Canvas")
        labels = [d.text for d in c.calls if d.text]
        for expected in ("Obiettivi -> mappa",'x3 / "Armi" OK',"L'uscita...",
                         "<- Indietro","A-B - C / D E F"):
            self.assertIn(expected,labels)

    def test_canvas_without_current_font_uses_default_and_restores_state(self):
        c = Canvas()
        c.Font = None
        before = c.state
        panel = self.module.Panel()
        with patch.object(c,"GetDefaultCanvasFont",create=True,return_value=Font()) as default:
            panel.draw(c,self.page,0,None)
        default.assert_called_once_with()
        self.assertEqual(c.state,before)
        self.assertIn("BL2 MOD",[d.text for d in c.calls])

    def test_restore_even_when_measuring_drawing_or_printing_fails(self):
        for method in ("TextSize","DrawRect","DrawTextClipped"):
            with self.subTest(method=method):
                c = Canvas()
                state = c.state
                panel = self.module.Panel()
                with patch.object(c,method,side_effect=RuntimeError("test")):
                    with self.assertRaises(RuntimeError):
                        panel.draw(c,self.page,2,None)
                self.assertEqual(c.state,state)
                c.calls.clear()
                panel.draw(c,self.page,2,None)
                self.assertIn("Deathtrap",[d.text for d in c.calls])
                self.assertEqual(c.state,state)

    def test_unavailable_viewport_or_invalid_measurement(self):
        c = Canvas(0,0)
        state = c.state
        self.panel.draw(c,self.page,0,None)
        self.assertFalse(c.calls)
        self.assertEqual(c.measures,0)
        c.SizeX,c.SizeY = 800,600
        with patch.object(c,"TextSize",return_value=(0,float("nan"))):
            with self.assertRaises(ValueError):
                self.panel.draw(c,self.page,0,None)
        self.assertEqual(c.state,state)
