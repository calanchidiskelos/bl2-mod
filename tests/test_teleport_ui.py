"""Headless objective picker tests. No game, active window or travel action."""
from dataclasses import dataclass, replace
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from queue import Queue
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import teleport_ui as ui
import engine

spec = spec_from_file_location("test_dashboard", Path(ui.__file__).with_name("__main__.py"))
dashboard = module_from_spec(spec)
spec.loader.exec_module(dashboard)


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
class Destination(Point):
    category: str = "objective"
    radius: int = 0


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

    def size(self, label, sz=14, b=""):
        return sum(4 if char == " " else 8 for char in label)

    def button(self, x, y, w, label, fn, *args, h=36):
        self.buttons[label] = fn
        self.shapes.append((x, y, w, h))

    def box(self, x, y, w, h, *args):
        self.shapes.append((x, y, w, h))

    def txt(self, x, y, label, *args, **kwargs):
        self.labels.append(label)


class PollPanel(Panel, dashboard.Dashboard):
    """Run only the main-thread dashboard logic. The worker never starts."""
    def __init__(self):
        Panel.__init__(self)
        self.closing = False
        self.folder = self.manual_log = self.cycle = None
        self.pack = SimpleNamespace(kind="farm")
        self.inbox = Queue()
        self.entries = []
        self.farm_notes, self.gate_note = {}, ""
        self.steam, self.area = {}, {}
        self.engine = SimpleNamespace(active=True)
        self.revision = 1
        self.after, self.after_cancel = Mock(), Mock()
        self.update_live, self.update_robot = Mock(), Mock()

    def poll(self):
        with patch.object(dashboard, "threading"):
            dashboard.Dashboard.poll(self)

    def finish(self, travel=None, *, failed=False, revision=1):
        steam = None if failed else {"pid": 42}
        report = SimpleNamespace(farm={}, gate="", info="", travel=travel, message="")
        if failed and travel is None:
            report = None
        self.inbox.put((revision, steam, {}, None, (None, "", False), None, report))
        self.receive()


class TravelPollingTests(unittest.TestCase):
    def setUp(self):
        self.panel = PollPanel()
        self.a = Point("alpha", (-200., 5., 8.))
        self.b = Point("beta", (700., 300., 200.))
        self.panel.travel = Map((self.a, self.b), can_return=True)
        self.panel.draw()

    def test_idle_watches_preserve_interactive_buttons_without_redraw(self):
        p = self.panel
        p.poll()
        self.assertTrue(p.travel_reading)
        p.finish(p.travel)
        p.zones[1][-1]()
        view = p.travel
        move = p.buttons["Teletrasporto"]
        with patch.object(p,"draw",wraps=p.draw) as draw:
            for result in (view,replace(view),view):
                p.poll()
                self.assertTrue(p.travel_checking)
                self.assertFalse(p.travel_reading)
                self.assertTrue(p._travel_idle())
                p.finish(result)
                self.assertFalse(p.travel_checking)
                self.assertIs(p.travel,view)
                self.assertIs(p.buttons["Teletrasporto"],move)
            draw.assert_not_called()
        move()
        p.request_travel.assert_called_once_with(self.b)

    def test_manual_refresh_during_watch_replaces_it_and_preserves_valid_selection(self):
        p = self.panel
        p.refresh_now = dashboard.Dashboard.refresh_now.__get__(p)
        p.notify_id = None
        echo = Destination("echo",(1,2,3),category="echo")
        other = replace(echo,key="other")
        view = Map((self.a,echo,other))
        p.poll()
        p.finish(view)
        p.buttons["ECHO  ·  2"]()
        p.zones[0][-1]()
        move = p.buttons["Teletrasporto"]
        p.poll()
        self.assertTrue(p.travel_checking)
        p.buttons["Aggiorna"]()
        move()
        p.request_travel.assert_not_called()
        p.finish(Map((self.b,)))
        self.assertTrue(p.travel_reading)
        self.assertFalse(p.travel_checking)
        self.assertIsNone(p.buttons["Teletrasporto"])
        self.assertEqual(p.travel_key,echo.key)
        fresh = replace(echo,position=(4,5,6))
        p.finish(Map((self.a,other,fresh)),revision=p.revision)
        self.assertEqual(p.travel_category,"echo")
        self.assertEqual(p.travel_key,echo.key)
        p.buttons["Teletrasporto"]()
        p.request_travel.assert_called_once_with(fresh)

    def test_cancel_reenables_buttons_after_watch_finishes_inside_confirmation(self):
        p = self.panel
        p.root, p.engine.jump = Mock(), Mock()
        p.request_travel = dashboard.Dashboard.request_travel.__get__(p)
        p.poll()
        p.finish(p.travel)
        p.zones[1][-1]()
        p.poll()
        self.assertTrue(p.travel_checking)
        fresh = replace(p.travel,origin=(0,30,1))

        def cancel(*args, **kwargs):
            self.assertTrue(p.confirming)
            p.finish(fresh)
            self.assertIsNone(p.buttons["Teletrasporto"])
            return False

        with patch.object(engine.messagebox,"askokcancel",side_effect=cancel) as confirm, \
                patch.object(engine,"Thread") as worker:
            p.buttons["Teletrasporto"]()
            confirm.assert_called_once()
            worker.assert_not_called()
        p.engine.jump.assert_not_called()
        self.assertFalse(p.action_pending or p.confirming)
        self.assertIs(p.travel,fresh)
        self.assertEqual(p.travel_key,self.b.key)
        self.assertIsNotNone(p.buttons["Teletrasporto"])
        self.assertIsNotNone(p.buttons["Aggiorna"])

    def test_zone_transition_clears_stale_actions_and_keeps_category(self):
        p = self.panel
        echo = Destination("echo1",(1,2,3),category="echo")
        p.poll()
        p.finish(Map((self.a,echo),can_return=True))
        p.buttons["ECHO  ·  1"]()
        move = p.buttons["Teletrasporto"]
        back = p.buttons["Torna alla partenza"]
        p.poll()
        p.finish(Map((),status="Cambio zona",origin=None))
        self.assertIsNone(p.travel_key)
        self.assertNotIn("Torna alla partenza",p.buttons)
        self.assertIsNone(p.buttons["Teletrasporto"])
        p.poll()
        self.assertTrue(p.travel_checking)
        p.finish(Map((self.b,replace(echo,key="echo2"),replace(echo,key="echo3"))))
        self.assertEqual(p.travel_category,"echo")
        self.assertIsNone(p.travel_key)
        move()
        back()
        p.request_travel.assert_not_called()

    def test_failed_poll_clears_previous_mission_and_return(self):
        p = self.panel
        p.zones[1][-1]()
        for stale in (None, p.travel):
            p.travel = Map((self.a,), can_return=True)
            p.poll()
            p.finish(stale, failed=True)
            self.assertIsNone(p.travel)
            self.assertIsNone(p.travel_key)
            self.assertEqual(p.zones, [])
            self.assertIsNone(p.buttons.get("Torna alla partenza"))
            self.assertIsNone(p.buttons["Teletrasporto"])
            self.assertIn("Aggiorna", p.title.call_args.args[1])

    def test_action_error_drops_previous_view_before_next_read(self):
        p = self.panel
        p.root, p.action_pending, p._actions = Mock(), True, Queue()
        p._actions.put((SimpleNamespace(farm={}, gate="", info="", travel=None, message=""),
                        "Missione cambiata"))
        with patch.object(dashboard.messagebox, "showwarning") as warn:
            p._receive_action()
        warn.assert_called_once()
        self.assertTrue(p.busy)
        self.assertIsNone(p.travel)
        self.assertEqual(p.zones, [])
        self.assertNotIn("Torna alla partenza", p.buttons)

    def test_reenter_page_ignores_stale_poll(self):
        p = self.panel
        stale = p.travel
        p.poll()
        p.nav(4)
        p.nav(8)
        self.assertIsNone(p.travel)
        p.finish(stale)
        self.assertIsNone(p.travel)
        self.assertTrue(p.busy)
        p.finish(Map((self.b,)), revision=p.revision)
        self.assertEqual(p.travel_key, self.b.key)
        self.assertNotIn("Torna alla partenza", p.buttons)

    def test_poll_accepts_local_selection_only_and_keeps_latest_point(self):
        p = self.panel
        p.zones[0][-1]()
        move, back = p.buttons["Teletrasporto"], p.buttons["Torna alla partenza"]
        p.poll()
        self.assertTrue(p.busy)
        self.assertIsNone(p.buttons["Teletrasporto"])
        self.assertIsNone(p.buttons["Torna alla partenza"])
        p.zones[1][-1]()
        p.zones[2][-1]()
        self.assertEqual(p.travel_key, self.a.key)
        p.zones[3][-1]()
        self.assertEqual(p.travel_key, self.b.key)
        move()
        back()
        moved = replace(self.b, position=(-500., 42., 0.))
        p.finish(Map((moved, self.a)))
        p.request_travel.assert_not_called()
        self.assertEqual(p.travel_key, self.b.key)
        p.buttons["Teletrasporto"]()
        p.request_travel.assert_called_once_with(moved)

    def test_mission_change_drops_selection_while_polling(self):
        p = self.panel
        p.poll()
        p.zones[1][-1]()
        c = replace(self.b, key="gamma")
        d = replace(self.a, key="delta", kind="Zona di ricerca", allowed=False, reason="Area estesa")
        p.finish(Map((c, d)))
        self.assertIsNone(p.travel_key)
        p.zones[-1][-1]()
        self.assertTrue(any("Zona di ricerca" in label for label in p.labels))
        self.assertIn(d.reason, p.labels)
        self.assertIsNone(p.buttons["Teletrasporto"])
        p.request_travel.assert_not_called()


class TeleportTests(unittest.TestCase):
    def setUp(self):
        self.panel = Panel()
        self.a = Point("alpha", (-200., 5., 8.))
        self.b = Point("beta", (700., 300., 200.))
        self.panel.travel = Map((self.a, self.b))

    def test_host_can_use_ring_and_guest_cannot_use_cached_buttons(self):
        p = self.panel
        p.steam = {"role":"host"}
        zone = Destination("area",self.a.position,kind="Zona di ricerca",radius=2824)
        p.travel = Map((zone,),can_return=True)
        p.draw()
        self.assertTrue(any(c.args[2:4]==(44,44) for c in p.oval.call_args_list))
        jump,back = p.buttons["Teletrasporto"],p.buttons["Torna alla partenza"]
        jump()
        p.request_travel.assert_called_once_with(zone)
        p.request_travel.reset_mock()
        p.steam["role"] = "guest"
        jump()
        back()
        p.request_travel.assert_not_called()
        p.draw()
        self.assertIsNone(p.buttons["Teletrasporto"])
        self.assertIsNone(p.buttons["Torna alla partenza"])

    def test_scan_modes_on_open_manual_refresh_and_navigation(self):
        p = self.panel
        view = p.travel
        self.assertIs(p._travel_begin(),True)
        self.assertTrue(p._travel_receive(view))
        self.assertEqual(p._travel_begin(),"watch")
        self.assertFalse(p._travel_receive(replace(view)))
        self.assertIs(p.travel,view)
        p._travel_refresh()
        self.assertIs(p._travel_begin(),True)
        self.assertTrue(p._travel_receive(replace(view)))
        p.page = 4
        p.init_teleport()
        self.assertIs(p._travel_begin(),False)
        self.assertTrue(p._travel_receive(None))
        p.page = 8
        self.assertIs(p._travel_begin(),True)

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
        self.assertTrue(any("Non disponibile" in label for label in p.labels))
        self.assertIsNone(p.buttons["Teletrasporto"])
        p._travel_submit(p.travel,blocked.key)
        p.request_travel.assert_not_called()

    def test_all_categories_and_all_pages_are_reachable(self):
        p = self.panel
        categories = (("exit","Uscite",10), ("fast","Viaggio rapido",7),
                      ("ride","Catch-A-Ride",11), ("echo","ECHO",12), ("objective","Obiettivi",9))
        destinations = tuple(Destination(f"{name}{i}",(i,i*10,3),category=name)
                             for name,_,count in categories for i in range(count))
        p.travel = Map(destinations,can_return=True)
        p.draw()
        self.assertEqual(p.travel_category, "objective")
        for w,h in ((968,650),(1120,798)):
            p.w,p.h = w,h
            p.draw()
            seen = set()
            for name,label,count in categories:
                p.buttons[f"{label}  ·  {count}"]()
                self.assertEqual(p.travel_category, name)
                self.assertEqual(p.travel_page, 0)
                self.assertIsNone(p.buttons["Teletrasporto"])
                self.assertIsNone(p.buttons["‹"])
                pages = 0
                while True:
                    pages += 1
                    self.assertLessEqual(pages, 3)
                    for i in range(len(p.zones)//2):
                        p.zones[i][-1]()
                        self.assertTrue(p.travel_key.startswith(name))
                        self.assertNotIn(p.travel_key, seen)
                        seen.add(p.travel_key)
                        self.assertIsNotNone(p.buttons["Teletrasporto"])
                    if not p.buttons["›"]:
                        break
                    previous = p.buttons["Teletrasporto"]
                    p.buttons["›"]()
                    previous()
                    self.assertIsNone(p.travel_key)
                p.buttons["‹"]()
                self.assertEqual(p.travel_page, pages-2)
            self.assertEqual(seen, {d.key for d in destinations})
            self.assertIsNotNone(p.buttons["Torna alla partenza"])
        p.request_travel.assert_not_called()

    def test_tab_labels_and_counts_fit_at_small_width(self):
        p = self.panel
        p.travel = Map(tuple(Destination(f"{name}{i}",(i,0,0),category=name)
                             for name in ("objective","exit","fast","ride","echo")
                             for i in range(12)))
        p.draw()
        labels = [label for label in p.buttons if "  ·  " in label]
        self.assertEqual(labels, [f"{name}  ·  12" for name in
                                  ("Obiettivi","Uscite","Viaggio rapido","Catch-A-Ride","ECHO")])
        tabs = [shape for shape in p.shapes if shape[1] == 254]
        self.assertEqual(len(tabs), 5)
        edge = 232
        for label,(left,_,width,_) in zip(labels,tabs):
            self.assertEqual(left,edge)
            self.assertGreaterEqual(width,p.size(label,14,"b")+16)
            edge = left+width+8
        self.assertEqual(edge-8,968-28)

    def test_echo_selection_requires_explicit_travel_and_drops_stale_target(self):
        p = self.panel
        echo = Destination("echo1",(1,2,3),label="Diario ECHO",category="echo")
        p.travel = Map((self.a,echo))
        p.draw()
        p.buttons["ECHO  ·  1"]()
        self.assertEqual(p.travel_key,echo.key)
        self.assertIn(echo.label,p.labels)
        p.request_travel.assert_not_called()
        move = p.buttons["Teletrasporto"]
        move()
        p.request_travel.assert_called_once_with(echo)
        p.travel = Map((self.a,))
        p.draw()
        self.assertIsNone(p.buttons["ECHO  ·  0"])
        self.assertEqual(p.travel_category,"objective")
        move()
        p.request_travel.assert_called_once()

    def test_tabs_clear_old_selection_and_handle_missing_categories(self):
        p = self.panel
        target = Destination("ride",(1,2,3),category="ride")
        p.travel = Map((target,self.a,self.b))
        p.draw()
        self.assertIsNone(p.buttons["Uscite  ·  0"])
        p.zones[1][-1]()
        old = p.buttons["Teletrasporto"]
        p.buttons["Catch-A-Ride  ·  1"]()
        self.assertEqual(p.travel_key, "ride")
        old()
        p.request_travel.assert_not_called()
        p.buttons["Teletrasporto"]()
        p.request_travel.assert_called_once_with(target)
        p.travel = Map((self.a,self.b))
        p.draw()
        self.assertEqual(p.travel_category, "objective")
        self.assertIsNone(p.travel_key)

    def test_area_hint_on_other_tabs_preserves_selection_and_does_not_hide_blockers(self):
        p = self.panel
        station = Destination("ride",(1,2,3),category="ride")
        zone = Destination("zone",(15,12,4),label="Incontra Sir Hammerlock",radius=1700)
        p.travel = Map((station,))
        p.draw()
        p.travel = Map((station,zone))
        p.draw()
        self.assertIn("Apri Obiettivi",p.title.call_args.args[1])
        self.assertIn(zone.label,p.title.call_args.args[1])
        self.assertEqual((p.travel_category,p.travel_key),("ride","ride"))
        p.travel_reading = True
        p.draw()
        self.assertIn("in corso",p.title.call_args.args[1])
        p.travel_reading = False
        p.travel = Map((station,replace(zone,allowed=False)),status="Scendi dal veicolo.")
        p.draw()
        self.assertEqual(p.title.call_args.args[1],p.travel.status)
        p.buttons["Obiettivi  ·  1"]()
        self.assertEqual(p.travel_key,zone.key)
        p.request_travel.assert_not_called()

    def test_selected_key_follows_sort_and_resize_without_using_stale_position(self):
        p = self.panel
        points = tuple(Destination(str(i),(i*100,2,3),category="fast") for i in range(13))
        p.travel = Map(points)
        p.draw()
        self.assertEqual(p.travel_category,"fast")
        p.buttons["›"]()
        p.zones[0][-1]()
        old = p.buttons["Teletrasporto"]
        self.assertEqual(p.travel_key, "4")
        fresh = replace(points[4],position=(44,5,6))
        p.travel = Map(points[:4]+points[5:]+(fresh,))
        p.draw()
        self.assertEqual(p.travel_page, 3)
        p.h = 798
        p.draw()
        self.assertEqual(p.travel_page, 2)
        old()
        p.request_travel.assert_not_called()
        p.buttons["Teletrasporto"]()
        p.request_travel.assert_called_once_with(fresh)
        p.travel = Map(points[:3])
        p.draw()
        self.assertEqual(p.travel_page, 0)
        self.assertIsNone(p.travel_key)

    def test_malformed_entries_never_hide_valid_diamonds_or_enable_duplicates(self):
        p = self.panel
        p.travel = Map((self.a,self.a,self.b,
                        Destination("unknown",(1,2,3),category="other"),
                        Destination("overflow",(1e308,-1e308,2),category="fast")))
        p.draw()
        self.assertEqual(p._travel_points(), [self.b])
        self.assertIsNone(p.buttons["Viaggio rapido  ·  0"])
        p._travel_submit(p.travel, self.a.key)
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
                    self.assertEqual(len(p.zones), 2*min(count,4 if h==650 else 6))
                    for x,y,dx,dy in p.shapes+[z[:4] for z in p.zones]:
                        self.assertTrue(232 <= x < x+dx <= w-28)
                        self.assertTrue(168 <= y < y+dy <= h)
                    for i,(x,y,dx,dy,_) in enumerate(p.zones):
                        for u,v,du,dv,_ in p.zones[:i]:
                            self.assertTrue(x+dx <= u or u+du <= x or y+dy <= v or v+dv <= y)
        p.request_travel.assert_not_called()
