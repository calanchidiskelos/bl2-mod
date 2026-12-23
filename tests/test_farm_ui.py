"""The combined settings screen stays passive until its main action is invoked."""
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import farm_ui


class Panel(farm_ui.FarmPanel):
    def __init__(self):
        self.page = 0
        self.pack = SimpleNamespace(kind="farm")
        self.busy = self.confirming = self.escaping = self.action_pending = False
        self.steam = {"pid": 88}
        self.engine = SimpleNamespace(farm_active=False)
        self.w, self.h = 968, 650
        self.request_farm, self.nav, self.draw = Mock(), Mock(), Mock()
        self.reset()

    def reset(self):
        self.zones, self.shapes, self.switches, self.buttons, self.labels = [], [], [], {}, []

    def hot(self, x, y, w, h, fn):
        if fn is not None:
            self.zones.append((x, y, w, h, fn))

    def switch(self, x, y, on, fn):
        self.switches.append((on,fn))
        self.hot(x-6, y-19, 56, 38, fn)

    def button(self, x, y, w, label, fn, *args, h=36):
        self.buttons[label] = fn
        self.hot(x, y, w, h, fn)

    def box(self, x, y, w, h, *args):
        self.shapes.append((x,y,w,h))

    def txt(self, x, y, label, *args, **kwargs):
        self.labels.append(label)

    def size(self, text, *args):
        return len(text)*12

    def tag(self, *args):
        pass

    def oval(self, *args):
        pass


class FarmPanelTests(unittest.TestCase):
    def setUp(self):
        self.panel = Panel()
        self.enterContext(patch.object(farm_ui, "icon"))
        self.saved = farm_ui.FarmSettings()
        self.read = self.enterContext(patch.object(farm_ui.engine, "read_farm", return_value=self.saved))
        self.panel.init_farm()

    def test_bad_preferences_warn_without_submitting(self):
        self.read.side_effect = ValueError()
        self.panel.init_farm()
        self.panel.farm_view()
        self.assertIn(self.panel.farm_error, self.panel.labels)
        self.assertTrue(self.panel.farm_error)
        self.assertEqual(self.panel.farm_draft, farm_ui.FarmSettings())
        self.panel.request_farm.assert_not_called()

    def test_independent_edits_and_single_submission(self):
        p = self.panel
        p.farm_view()
        # Guida, three enemy counts, variants, three loot counts, loot filter,
        # auto-collection, then the main action.
        p.zones[2][-1]()
        p.zones[5][-1]()
        self.assertEqual(p.farm_draft.enemies, 2)
        self.assertEqual(p.farm_draft.loot, 1)
        for _, fn in p.switches:
            fn()
        self.assertEqual(p.farm_draft, replace(self.saved, enemies=2, loot=1, variants=False,
                                              randomize=False, collect=False))
        p.request_farm.assert_not_called()
        p.buttons["Applica"]()
        p.request_farm.assert_called_once_with(p.farm_draft)

    def test_running_session_requires_stop_before_another_change(self):
        p = self.panel
        p.engine.farm_active = True
        p.farm_view()
        self.assertEqual(set(p.buttons), {"Guida", "Disattiva"})
        self.assertTrue(all(not fn for _, fn in p.switches))
        p._farm_change(enemies=1)
        self.assertEqual(p.farm_draft, self.saved)
        p.buttons["Disattiva"]()
        p.request_farm.assert_called_once_with(None)

    def test_no_action_if_unavailable_or_screen_changed(self):
        p = self.panel
        for key, value in (("busy",True), ("confirming",True), ("escaping",True),
                           ("action_pending",True), ("steam",{}), ("page",1),
                           ("pack",SimpleNamespace(kind="deathtrap"))):
            with self.subTest(key=key), patch.object(p,key,value):
                p.farm_view()
                self.assertIsNone(p.buttons["Applica"])
                p._farm_submit(False)
                p.request_farm.assert_not_called()

    def test_expired_stop_button_cannot_restart_a_session(self):
        p = self.panel
        p.engine.farm_active = True
        p.farm_view()
        p.engine.farm_active = False
        p.buttons["Disattiva"]()
        p.request_farm.assert_not_called()

    def test_component_feedback_and_stats(self):
        p = self.panel
        p.farm_notes = {"enemies":"Solo aree compatibili", "loot":"Livello del gioco",
                        "collect":"Eridio incluso"}
        p.farm_stats = "5 nemici comuni"
        p.farm_view()
        for text in [p.farm_stats, *p.farm_notes.values()]:
            self.assertIn(text, p.labels)
        self.assertEqual(p.farm_report()["stato"], p.farm_notes)
        self.assertFalse(p.farm_report()["attiva"])

    def test_loot_guide_limits_blue_filter_to_non_weapon_gear(self):
        p = self.panel
        p.farm_view()
        self.assertIn("Armi casuali e altri equipaggiamenti dal blu in su", p.labels)
        p.reset()
        p.farm_guide()
        guide = " ".join(p.labels)
        self.assertIn("casse e i bonus possono dare armi bianche o verdi", guide)
        self.assertIn("scudi, mod granata, mod di classe e reliquie", guide)

    def test_views_fit_the_supported_sizes(self):
        p = self.panel
        for p.w, p.h in ((968,650), (1000,700), (1120,798), (968,798)):
            for view in (p.farm_view,p.farm_guide):
                with self.subTest(size=(p.w,p.h), view=view.__name__):
                    p.reset()
                    view()
                    for x, y, w, h, *_ in [*p.zones, *p.shapes]:
                        self.assertGreaterEqual(x, 232)
                        self.assertGreaterEqual(y, 168)
                        self.assertLessEqual(x+w, p.w-28)
                        self.assertLessEqual(y+h, p.h)
                    for i,(x,y,w,h,_) in enumerate(p.zones):
                        for a,b,c,d,_ in p.zones[i+1:]:
                            self.assertTrue(x+w<=a or a+c<=x or y+h<=b or b+d<=y)
        p.request_farm.assert_not_called()
