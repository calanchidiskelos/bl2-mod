"""Offline side mission panel tests. No windows, key events or game access."""
from dataclasses import dataclass, field, replace
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from mission_ui import MissionPanel
import engine


@dataclass(frozen=True)
class Quest:
    key: str
    title: str
    source: str = "Personaggio"
    distance: int = 10203
    more: bool = False
    mission: int = 0
    dialog: bool = field(default=False,compare=False)


@dataclass(frozen=True)
class Unknown:
    title: str
    area: str
    mission: int = 0


class MissionPickerTests(unittest.TestCase):
    def setUp(self):
        p = self.panel = MissionPanel()
        p.page, p.revision, p.w, p.h = 9, 1, 968, 650
        p.busy = p.confirming = p.escaping = p.closing = p.action_pending = False
        p.steam = {"pid":42,"role":"solo"}
        p.engine = Mock(missions_active=False,single_active=False)
        p.missions_note = p.missions_offer = p.missions_last = ""
        p.quest_status, p.unknown_status = "Offerte a Sanctuary","Dal diario"
        self.a = Quest("a","Una seconda occasione",dialog=True)
        self.b = Quest("b","Un lavoro","Bacheca",dialog=True)
        p.quest_list = self.a,self.b
        for name in ("request_missions","request_single","cancel_single","refresh_now","switch",
                     "title","txt","box","line","oval","rect"):
            setattr(p,name,Mock())
        p.draw = self.draw
        p.button = self.button
        p.hot = self.hot
        self.draw()

    def draw(self):
        self.buttons, self.rows, self.bounds = {},[],[]
        p = self.panel
        for member in (p.txt,p.box,p.switch):
            member.reset_mock()
        p.mission_view()

    def button(self, x, y, width, label, fn, *args, h=36):
        self.buttons[label] = fn
        self.bounds.append((x,y,width,h))

    def hot(self,x,y,w,h,fn):
        self.rows.append(fn)
        self.bounds.append((x,y,w,h))

    def labels(self):
        return [c.args[2] for c in self.panel.txt.call_args_list]

    def check_bounds(self):
        p = self.panel
        for x,y,w,h in self.bounds+[c.args[:4] for c in p.box.call_args_list]:
            self.assertTrue(232 <= x < x+w <= p.w-28)
            self.assertTrue(168 <= y < y+h < p.h)
        for c in p.txt.call_args_list:
            self.assertTrue(168 <= c.args[1] < p.h-15)

    def test_map_default_only_explicit_same_offer_can_start(self):
        p = self.panel
        self.assertEqual(p.quest_mode,"map")
        self.assertIsNone(self.buttons["Accetta"])
        self.assertIn("Proposta aperta  ·  Bacheca",self.labels())
        self.assertEqual(self.labels().count("!"),2)
        self.assertIn("10 203 unità",self.labels())
        self.assertIn(p.quest_status,self.labels())
        p.switch.assert_not_called()
        self.rows[0]()
        first = self.buttons["Accetta"]
        self.rows[1]()
        first()
        p.request_single.assert_not_called()
        accept = self.buttons["Accetta"]
        accept()
        accept()
        p.request_single.assert_called_once_with(self.b)
        p.request_missions.assert_not_called()

    def test_map_only_markers_remain_visible_and_selectable_without_an_accept_action(self):
        p = self.panel
        marker = Quest("remote","Quattro passi",more=True,distance=45678)
        p.quest_list = self.a,marker
        self.draw()
        self.assertEqual(len(self.rows),2)
        self.assertIn(marker.title,self.labels())
        self.assertIn("45 678 unità",self.labels())
        self.assertIn("Altre proposte", " ".join(self.labels()))
        self.rows[1]()
        self.assertIsNone(self.buttons["Accetta"])
        self.assertIn("[Invio] Accetta"," ".join(self.labels()))
        self.assertIn("F8"," ".join(self.labels()))
        p._quest_pick(p._quest_context(),marker.key,accept=True)
        p.request_single.assert_not_called()
        p.quest_list = self.a,replace(marker,dialog=True)
        self.draw()
        self.assertIsNotNone(self.buttons["Accetta"])
        p.request_single.assert_not_called()
        self.buttons["Accetta"]()
        p.request_single.assert_called_once_with(p.quest_list[1])

    def test_close_offer_or_lose_role_invalidates_click_even_before_redraw(self):
        p = self.panel
        self.rows[0]()
        stale = self.buttons["Accetta"]
        for field,value in (("quest_list",(replace(self.a,dialog=False),)),
                            ("quest_list",(replace(self.a,dialog=1),)),
                            ("steam",{"pid":42,"role":"guest"}),
                            ("steam",{"pid":42,"role":"waiting"}),("steam",{"pid":42})):
            with self.subTest(field=field,value=value),patch.object(p,field,value):
                stale()
                self.draw()
                self.assertIsNone(self.buttons["Accetta"])
        p.request_single.assert_not_called()

    def test_never_select_automatically_even_a_sole_offer(self):
        self.panel.quest_list = (self.a,)
        self.draw()
        self.assertEqual(len(self.rows),1)
        self.assertIsNone(self.buttons["Accetta"])
        self.panel.request_single.assert_not_called()

    def test_reorder_and_distance_changes_keep_identity_even_during_light_poll(self):
        p = self.panel
        p.busy = True
        self.draw()
        self.rows[0]()
        refreshed = replace(self.a,distance=423)
        p.quest_list = self.b,refreshed
        self.draw()
        self.buttons["Accetta"]()
        self.assertIs(p.request_single.call_args.args[0],refreshed)
        p.request_missions.assert_not_called()

    def test_stale_selection_rejected_before_and_after_redraw(self):
        p = self.panel
        pick = self.rows[0]
        pick()
        accept = self.buttons["Accetta"]
        for name,value in (("revision",2),("page",4),("steam",{}),("steam",{"pid":77}),
                           ("confirming",True),("closing",True),("escaping",True),("action_pending",True),
                           ("quest_list",(self.b,)),("quest_list",(self.a,self.a))):
            with self.subTest(name=name),patch.object(p,name,value):
                pick()
                accept()
        p.request_single.assert_not_called()
        p.revision += 1
        self.draw()
        self.assertIsNone(self.buttons["Accetta"])
        pick()
        self.assertIsNone(self.buttons["Accetta"])
        p.quest_list = self.a,self.a,self.b,replace(self.a,key="")
        self.draw()
        self.assertEqual(len(self.rows),1)

    def test_manual_refresh_drops_cached_callbacks(self):
        p = self.panel
        p.busy = True
        self.rows[0]()
        accept = self.buttons["Accetta"]
        self.buttons["Aggiorna"]()
        p.refresh_now.assert_called_once_with()
        self.draw()
        self.assertIsNone(self.buttons["Accetta"])
        accept()
        p.request_single.assert_not_called()

    def test_pagination_all_offers_keep_clicks_in_bounds(self):
        p = self.panel
        p.quest_list = tuple(Quest(str(i),f"Missione {i}",dialog=True) for i in range(13))
        for p.w,p.h in ((968,650),(1120,798)):
            p._quest_page = 0
            self.draw()
            self.assertIsNone(self.buttons["‹"])
            count = 0
            while True:
                self.check_bounds()
                self.assertIsNone(self.buttons["Accetta"])
                count += len(self.rows)
                self.rows[-1]()
                old = self.buttons["Accetta"]
                if not self.buttons["›"]:
                    break
                self.buttons["›"]()
                old()
                p.request_single.assert_not_called()
            self.assertEqual(count,13)
            self.buttons["‹"]()
            self.assertIsNone(self.buttons["Accetta"])

    def test_only_offer_and_journal_checks_are_shown_without_premature_success(self):
        p = self.panel
        p.engine.single_active = p.engine.missions_active = True
        for phase,name in (("dialog","Verifica della proposta"),("confirm","Verifica nel diario")):
            p.engine.single.phase = phase
            self.draw()
            self.assertTrue(any(label.startswith(name) for label in self.labels()))
            self.assertNotIn("Missione accettata"," ".join(self.labels()))
            self.assertIn("F8",p.title.call_args.args[1])
            self.assertIsNotNone(self.buttons["Interrompi"])
            self.check_bounds()

    def test_only_single_stop_is_available_while_running(self):
        p = self.panel
        dialog = self.buttons["In dialogo"]
        p.engine.single_active = p.engine.missions_active = True
        p.busy, p.steam = True,{}
        p.missions_note = "Controllo la proposta"
        p.missions_last = "Offerta aperta"
        self.draw()
        dialog()
        self.assertEqual(p.quest_mode,"map")
        self.assertIsNone(self.buttons["In dialogo"])
        self.assertIsNone(self.buttons["Ignote"])
        self.assertNotIn("Accetta",self.buttons)
        self.assertIn(p.missions_note,self.labels())
        self.assertIn(p.missions_last,self.labels())
        self.check_bounds()
        stop = self.buttons["Interrompi"]
        stop()
        p.engine.single_active = p.engine.missions_active = False
        stop()
        p.cancel_single.assert_called_once_with()
        p.request_missions.assert_not_called()

    def test_switching_modes_does_not_activate_either_or_keep_old_controls(self):
        p = self.panel
        self.rows[0]()
        single = self.buttons["Accetta"]
        self.buttons["In dialogo"]()
        single()
        toggle = p.switch.call_args.args[3]
        self.buttons["Dalla mappa"]()
        toggle()
        self.assertIsNone(self.buttons["Accetta"])
        p.request_missions.assert_not_called()
        p.request_single.assert_not_called()
        p.engine.missions_active = True
        self.draw()
        self.assertEqual(p.quest_mode,"dialog")
        self.assertIsNone(self.buttons["Dalla mappa"])
        self.assertIsNone(self.buttons["Ignote"])

    def test_unknown_diary_indicates_only_exact_unambiguous_availability_and_never_acts(self):
        p = self.panel
        entry = Unknown(self.a.title,"Zona",42)
        p.unknown_list = (entry,)
        match = replace(self.a,mission=42)
        self.buttons["Ignote"]()
        for rows in ((self.a,),(replace(match,title="Diversa"),),
                     (match,replace(match,key="dup")),(replace(match,mission=43),)):
            p.quest_list = rows
            self.draw()
            self.assertNotIn("Accetta",self.buttons)
            self.assertNotIn("! Disponibile",self.labels())
        for opened in (True,False):
            p.quest_list = (replace(match,dialog=opened),)
            self.draw()
            self.check_bounds()
            self.assertIn("! Disponibile",self.labels())
            self.assertIn("sola lettura"," ".join(self.labels()))
            self.assertNotIn("Accetta",self.buttons)
            self.assertFalse(self.rows)
            p.switch.assert_not_called()
        with patch.object(p,"steam",dict(pid=42,role="guest")):
            self.draw()
            self.assertNotIn("! Disponibile",self.labels())
        p.request_single.assert_not_called()
        p.request_missions.assert_not_called()

    def test_open_offer_displays_no_travel_hint(self):
        self.panel.quest_list = (replace(self.a,dialog=True),)
        self.draw()
        self.rows[0]()
        self.assertIn("Proposta aperta"," ".join(self.labels()))
        for term in ("avvicina","orienta","visuale","spostamento","rientro"):
            self.assertNotIn(term," ".join(self.labels()).lower())

    def test_unmatched_unknown_journal_is_read_only_even_with_map_offers(self):
        p = self.panel
        p.unknown_list = tuple(Unknown(f"Ignota {i}",f"Zona {i}") for i in range(11))
        self.rows[0]()
        accept = self.buttons["Accetta"]
        self.buttons["Ignote"]()
        self.assertEqual(p.quest_mode,"unknown")
        self.assertIn("F8",p.title.call_args.args[1])
        self.assertIn("diario",p.title.call_args.args[1])
        self.assertIn("!", " ".join(self.labels()))
        self.assertIn(p.unknown_status,self.labels())
        accept()
        for p.w,p.h in ((968,650),(1120,798)):
            p._quest_page = 0
            self.draw()
            seen = set()
            while True:
                self.check_bounds()
                self.assertNotIn("Accetta",self.buttons)
                self.assertFalse(self.rows)
                p.switch.assert_not_called()
                seen.update(self.labels())
                if not self.buttons["›"]:
                    break
                self.buttons["›"]()
            self.assertTrue(all(q.title in seen and q.area in seen for q in p.unknown_list))
            self.buttons["‹"]()
        self.buttons["Aggiorna"]()
        p.refresh_now.assert_called_once_with()
        p.unknown_list = ()
        self.draw()
        self.assertNotIn("›",self.buttons)
        self.assertIn("Nessuna missione ignota rilevata",self.labels())
        p.request_single.assert_not_called()
        p.request_missions.assert_not_called()


class ConfirmedPickerTests(unittest.TestCase):
    def setUp(self):
        p = self.panel = engine.EnginePanel()
        p.init_engine()
        p.engine = Mock(missions_active=False)
        p.page,p.quest_mode,p.revision = 9,"map",1
        p.root = object()
        p.steam = {"pid":42,"role":"host"}
        p.busy = True
        p.escaping = p.confirming = p.closing = False
        p.quest_list = (Quest("one","Tra i ghiacci",mission=22,dialog=True),)
        for name in ("after","draw","tell","engine_report","add","poll","return_to_game"):
            setattr(p,name,Mock())
        self.confirm = self.enterContext(patch.object(engine.messagebox,"askokcancel",return_value=True))
        def inline(target,daemon):
            return Mock(start=target)
        self.enterContext(patch.object(engine,"Thread",side_effect=inline))

    def test_return_to_bl2_once_after_successful_confirmation_and_start(self):
        p = self.panel
        def start(steam,quest):
            p.engine.missions_active = True
            return engine.Report({},"",message="Attivata")
        p.engine.choose_one.side_effect = start
        p.request_single(p.quest_list[0])
        self.assertIn("resta fermo",self.confirm.call_args.args[1].lower())
        self.assertNotIn("orienta",self.confirm.call_args.args[1])
        p.return_to_game.assert_not_called()
        p._receive_action()
        p.return_to_game.assert_called_once_with(42)
        p.engine.choose_one.assert_called_once_with(p.steam,p.quest_list[0])

    def test_cancelled_dialog_or_guest_never_starts_or_switches_windows(self):
        p = self.panel
        self.confirm.return_value = False
        p.request_single(p.quest_list[0])
        self.assertIn("resta fermo",self.confirm.call_args.args[1].lower())
        p.steam["role"] = "guest"
        self.confirm.return_value = True
        p.request_single(p.quest_list[0])
        self.confirm.assert_called_once()
        p.engine.choose_one.assert_not_called()
        p.return_to_game.assert_not_called()

    def test_never_confirm_from_unknown_tab_closed_or_stale_dialog(self):
        p = self.panel
        opened = p.quest_list[0]
        closed = replace(opened,dialog=False)
        self.assertEqual(opened,closed)
        p.request_single(closed)
        with patch.object(p,"quest_mode","unknown"):
            p.request_single(opened)
        with patch.object(p,"quest_list",(closed,)):
            p.request_single(opened)
        self.confirm.assert_not_called()
        p.engine.choose_one.assert_not_called()
        p.return_to_game.assert_not_called()

    def test_backup_failure_keeps_panel_visible(self):
        p = self.panel
        p.engine.choose_one.side_effect = engine.PatchError("Backup non disponibile.")
        p.engine.report.return_value = engine.Report({},"")
        p.request_single(p.quest_list[0])
        with patch.object(engine.messagebox,"showwarning") as warn:
            p._receive_action()
            warn.assert_called_once()
        p.return_to_game.assert_not_called()


class MissionPanelTests(unittest.TestCase):
    def setUp(self):
        p = self.panel = MissionPanel()
        p.page, p.w, p.h = 9, 968, 650
        p.busy = p.confirming = p.escaping = p.closing = p.action_pending = False
        p.steam = {"pid": 42}
        p.engine = Mock(missions_active=False,single_active=False)
        p.quest_mode = "dialog"
        p.missions_note = p.missions_offer = p.missions_last = ""
        for name in ("request_missions", "switch", "title", "txt", "box", "line", "oval", "rect","button"):
            setattr(p, name, Mock())

    def render(self):
        p = self.panel
        p.switch.reset_mock()
        p.txt.reset_mock()
        p.mission_view()
        p.switch.assert_called_once()
        self.assertEqual(p.switch.call_args.args[2], p.engine.missions_active)
        return p.switch.call_args.args[3]

    def labels(self):
        return [call.args[2] for call in self.panel.txt.call_args_list]

    def test_only_switch_requests_activation(self):
        p = self.panel
        for _ in range(3):
            click = self.render()
        p.request_missions.assert_not_called()
        self.assertEqual(p.title.call_args.args[0], "Missioni secondarie")
        self.assertIn("non avvia dialoghi",p.title.call_args.args[1])
        self.assertIn("Accetta secondarie", self.labels())
        self.assertIn("Nessun comando inviato", self.labels())
        for word in ("salvataggio", "primo piano", "Invio", "principali", "ricompense",
                     "cooperativa", "in sequenza", "finestra delle proposte"):
            self.assertIn(word, " ".join(self.labels()))
        click()
        p.request_missions.assert_called_once_with()
        self.assertFalse(p.engine.missions_active)

    def test_current_page_session_and_idle_state_required_to_start(self):
        p = self.panel
        click = self.render()
        for field, value in (("page", 4), ("steam", {}), ("steam", {"pid":42,"role":"guest"}), ("confirming", True),
                             ("escaping", True), ("action_pending", True), ("closing", True)):
            with self.subTest(field=field), patch.object(p, field, value):
                click()
                self.assertIsNone(self.render())
        p.steam = {"pid": 84}
        click()
        p.request_missions.assert_not_called()

    def test_background_read_does_not_disable_confirmed_activation(self):
        p = self.panel
        p.busy = True
        self.render()()
        p.request_missions.assert_called_once_with()

    def test_stop_available_even_when_busy_or_disconnected(self):
        p = self.panel
        start = self.render()
        p.engine.missions_active = True
        start()
        stop = self.render()
        p.busy = True
        p.steam = {}
        self.assertIsNotNone(self.render())
        stop()
        p.request_missions.assert_called_once_with()
        p.engine.missions_active = p.busy = False
        p.steam = {"pid": 42}
        stop()
        p.request_missions.assert_called_once_with()

    def test_no_stop_from_another_page_or_during_other_actions(self):
        p = self.panel
        p.engine.missions_active = p.busy = True
        stop = self.render()
        for field,value in (("page", 7), ("confirming", True), ("escaping", True),
                            ("action_pending", True), ("closing", True)):
            with self.subTest(field=field), patch.object(p, field, value):
                stop()
                self.assertIsNone(self.render())
        p.request_missions.assert_not_called()

    def test_readouts_update_and_remain_bounded_at_both_sizes(self):
        p = self.panel
        p.missions_note = "Lettura della proposta"
        p.missions_offer = "Una proposta\n  molto lunga " * 20
        p.missions_last = "Invio non confermato"
        for p.w,p.h in ((968,650),(1120,798)):
            p.box.reset_mock()
            self.render()
            self.assertIn(p.missions_note,self.labels())
            self.assertIn(p.missions_last,self.labels())
            offer = next(c for c in p.txt.call_args_list if c.args[2].startswith("Una proposta"))
            self.assertNotIn("\n",offer.args[2])
            self.assertLessEqual(offer.kwargs["limit"], 2*offer.kwargs["wrap"])
            for call in p.box.call_args_list:
                x,y,w,h = call.args[:4]
                self.assertTrue(232 <= x < x+w <= p.w-28)
                self.assertTrue(168 <= y < y+h < p.h)
            for call in p.txt.call_args_list:
                self.assertTrue(168 <= call.args[1] < p.h-15)
        p.missions_offer = ""
        self.render()
        self.assertIn("Nessuna proposta rilevata",self.labels())
        p.request_missions.assert_not_called()
