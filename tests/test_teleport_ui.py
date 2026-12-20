"""Headless objective picker tests. No game, active window or travel action."""
from dataclasses import dataclass, replace
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import teleport_ui as ui


@dataclass(frozen=True)
class Point:
    key: str
    position: tuple
    label: str = "Trova Flynt"
    kind: str = "Punto fisso"
    distance: int = 10203
    allowed: bool = True
    reason: str = ""


@dataclass(frozen=True)
class Map:
    points: tuple
    status: str = "Obiettivi della missione"
    origin: tuple = (10, 20, 0)
    can_return: bool = False


class Panel(ui.TeleportPanel):
    def __init__(self):
        self.page = 8
        self.busy = self.confirming = self.escaping = self.action_pending = False
        self.w, self.h = 968, 650
        self.request_travel, self.refresh_now, self.title = Mock(), Mock(), Mock()
        self.poly, self.line, self.oval = Mock(), Mock(), Mock()
        self.init_teleport()

    def draw(self):
        self.buttons, self.zones, self.shapes, self.labels = {}, [], [], []
        self.teleport_view()

    def hot(self, x, y, width, height, fn):
        self.zones.append((x, y, width, height, fn))

    def button(self, x, y, w, label, fn, *args, h=36):
        self.buttons[label] = fn
        self.shapes.append((x, y, w, h))

    def box(self, x, y, w, h, *args):
        self.shapes.append((x, y, w, h))

    def txt(self, x, y, label, *args, **kwargs):
        self.labels.append(label)


class TeleportTests(unittest.TestCase):
    def setUp(self):
        self.panel = Panel()
        self.a = Point("alpha", (-200., 5., 8.))
        self.b = Point("beta", (700., 300., 200.))
        self.panel.travel = Map((self.a, self.b))

    def test_select_diamond_then_row_only_button_can_request(self):
        p = self.panel
        p.draw()
        self.assertIsNone(p.travel_key)
        self.assertIsNone(p.buttons["Teletrasporto"])
        self.assertIn("TU", p.labels)
        self.assertEqual(len(p.zones), 4)
        p.zones[1][-1]()
        self.assertEqual(p.travel_key, self.b.key)
        earlier = p.buttons["Teletrasporto"]
        p.zones[2][-1]()
        self.assertEqual(p.travel_key, self.a.key)
        earlier()
        p.request_travel.assert_not_called()
        p.buttons["Teletrasporto"]()
        p.request_travel.assert_called_once_with(self.a)
        self.assertTrue(any("10 203 unità" in label for label in p.labels))

    def test_refresh_keeps_key_and_only_uses_latest_position(self):
        p = self.panel
        p.draw()
        p.zones[1][-1]()
        old_button = p.buttons["Teletrasporto"]
        moved = replace(self.b, position=(-500., 42., 0.))
        p.travel = Map((moved, self.a))
        p.draw()
        self.assertEqual(p.travel_key, self.b.key)
        old_button()
        p.request_travel.assert_not_called()
        p.buttons["Teletrasporto"]()
        p.request_travel.assert_called_once_with(moved)
        p.travel = Map((self.a,replace(self.b,key="gamma")))
        p.draw()
        self.assertIsNone(p.travel_key)
        self.assertIsNone(p.buttons["Teletrasporto"])

    def test_blocked_marker_displays_reason_and_disables_action(self):
        p = self.panel
        blocked = replace(self.b,allowed=False,reason="Fuori dalla mappa")
        p.travel = Map((self.a, blocked))
        p.draw()
        p.zones[-1][-1]()
        self.assertIn(blocked.reason,p.labels)
        self.assertIsNone(p.buttons["Teletrasporto"])
        p._travel_submit(p.travel,blocked.key)
        p.request_travel.assert_not_called()

    def test_missing_data_or_invalid_positions_cannot_move(self):
        p = self.panel
        for data in (None, Map(()), Map((self.a,),origin=None,can_return=True),
                     Map((self.b,self.b)), Map((replace(self.a,position=(0.,float("nan"),1.)),))):
            with self.subTest(data=data):
                p.travel = data
                p.draw()
                self.assertEqual(p.zones, [])
                self.assertIsNone(p.buttons["Teletrasporto"])
                self.assertIsNone(p.buttons.get("Torna alla partenza"))
        p.request_travel.assert_not_called()

    def test_busy_or_wrong_page_guards_existing_callbacks(self):
        p = self.panel
        p.travel = Map((self.a,self.b),can_return=True)
        p.draw()
        p.zones[0][-1]()
        select = p.zones[1][-1]
        move, back = p.buttons["Teletrasporto"], p.buttons["Torna alla partenza"]
        for attr, value in (("page",0),("busy",True),("confirming",True),("escaping",True),
                            ("action_pending",True)):
            with self.subTest(attr=attr), patch.object(p,attr,value):
                select()
                move()
                back()
                self.assertEqual(p.travel_key, self.a.key)
                p.draw()
                self.assertTrue(all(not fn for fn in p.buttons.values()))
                self.assertEqual(p.zones,[])
        p.request_travel.assert_not_called()
        back()
        p.request_travel.assert_called_once_with(None)
        p.travel = Map((self.a,))
        p.draw()
        self.assertNotIn("Torna alla partenza", p.buttons)
        back()
        p.request_travel.assert_called_once()

    def test_coincident_diamonds_fit_and_do_not_overlap_at_both_sizes(self):
        p = self.panel
        for w,h in ((968,650),(1120,798)):
            for count in range(1,7):
                with self.subTest(w=w,h=h,count=count):
                    p.w, p.h = w,h
                    p.travel = Map(tuple(Point(str(i),(10,20,i)) for i in range(count)),can_return=True)
                    p.draw()
                    self.assertEqual(len(p.zones), 2*count)
                    for x,y,dx,dy in p.shapes+[z[:4] for z in p.zones]:
                        self.assertTrue(232 <= x < x+dx <= w-28)
                        self.assertTrue(168 <= y < y+dy <= h)
                    for i,(x,y,dx,dy,_) in enumerate(p.zones):
                        for u,v,du,dv,_ in p.zones[:i]:
                            self.assertTrue(x+dx <= u or u+du <= x or y+dy <= v or v+dv <= y)
        p.request_travel.assert_not_called()
