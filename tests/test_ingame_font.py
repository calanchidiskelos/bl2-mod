"""Verify BL2 font selection without a running game or SDK."""
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from weakref import ref

from test_ingame_panel import Canvas, Font, Page, load_panel


ENGINE = ("WillowGame.WillowGameEngine","Transient.WillowGameEngine_0")
BODY = ("Engine.Font","UI_Fonts.Font_Willowbody_18pt")
HUD = ("Engine.Font","UI_Fonts.Font_Hud_Medium")


class IngameFontTests(unittest.TestCase):
    def setUp(self):
        self.module = load_panel()
        self.now = 10.
        self.module.monotonic = lambda: self.now
        self.panel = self.module.Panel()
        self.page = Page("Dettagli","Scegli una voce",("Indietro",))
        self.canvas = Canvas(1600,896)
        self.canvas.Font.height = 16
        self.canvas.bNoSmooth = True
        self.body,self.hud = Font(),Font()
        self.body.height,self.hud.height = 33,25
        self.loaded = {}

        def find(cls,name):
            if (cls,name) not in self.loaded:
                raise ValueError("unavailable")
            return self.loaded[cls,name]

        self.find = Mock(side_effect=find)
        sdk = SimpleNamespace(find_object=self.find,unreal=SimpleNamespace(WeakPointer=ref))
        self.enterContext(patch.dict(sys.modules,{"unrealsdk":sdk}))

    def draw(self):
        c = self.canvas
        state = c.state
        c.calls.clear()
        self.panel.draw(c,self.page,0,None)
        self.assertEqual(c.state,state)
        self.assertTrue(c.bNoSmooth)
        return max(d.h for d in c.calls if d.text)

    def test_prefers_configured_subtitle_font_and_uses_qualified_classes(self):
        self.loaded.update({ENGINE:SimpleNamespace(SubtitleFont=self.body),HUD:self.hud})
        self.draw()
        measured = self.canvas.measures
        self.now += 60
        self.draw()
        self.assertEqual(measured,self.canvas.measures)
        self.find.assert_called_once_with(*ENGINE)
        self.assertIs(self.panel._font(),self.body)
        self.assertEqual(self.panel.face_name,"sottotitoli")

    def test_falls_back_to_hud_then_remeasures_when_subtitles_become_available(self):
        self.loaded[HUD] = self.hud
        self.assertLessEqual(self.draw(),25)
        self.assertIs(self.panel._font(),self.hud)
        measured = self.canvas.measures
        count = self.find.call_count
        self.loaded[BODY] = self.body
        self.now += .1
        self.draw()
        self.assertEqual(self.find.call_count,count)
        self.assertEqual(self.canvas.measures,measured)
        self.now += 2.
        self.draw()
        self.assertIs(self.panel._font(),self.body)
        self.assertGreater(self.canvas.measures,measured)

    def test_canvas_bitmap_not_enlarged_and_replacement_invalidates_layout(self):
        self.assertLessEqual(self.draw(),16)
        self.assertEqual(self.panel.face_name,"Canvas")
        count = self.find.call_count
        measured = self.canvas.measures
        self.canvas.Font = Font()
        self.draw()
        self.assertGreater(self.canvas.measures,measured)
        self.assertEqual(self.find.call_count,count)
        self.loaded[BODY] = self.body
        self.canvas.SizeX,self.canvas.SizeY = 3840,2160
        self.assertLessEqual(self.draw(),33)
        self.assertIs(self.panel._font(),self.body)

    def test_enables_filtering_only_during_panel_draw_even_if_text_fails(self):
        def interrupted(*args):
            self.assertFalse(self.canvas.bNoSmooth)
            raise RuntimeError("interrupted")

        with patch.object(self.canvas,"DrawTextClipped",side_effect=interrupted):
            with self.assertRaisesRegex(RuntimeError,"interrupted"):
                self.panel.draw(self.canvas,self.page,0,None)
        self.assertTrue(self.canvas.bNoSmooth)
        self.canvas.bNoSmooth = False
        self.panel.draw(self.canvas,self.page,0,None)
        self.assertFalse(self.canvas.bNoSmooth)
