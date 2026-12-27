"""F8 dialog navigation with synthetic replies. No SDK or live inputs."""
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock,call,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from ingame import menu as ui
from ingame.runtime import Reply
from admin_console import SUGGESTIONS
from bl2_sdk import Menu as Offers, Quest
from mission_unknown import Unknown
from teleport import Point, View


class NativeMenuTests(unittest.TestCase):
    def setUp(self):
        self.worker = Mock()
        self.request = self.worker.request
        self.request.return_value = True
        with patch("engine.read_farm",side_effect=AssertionError("No desktop presets")):
            self.m = ui.Menu(self.worker)
        self.request.assert_not_called()

    def display(self,page):
        self.assertIsInstance(page,ui.Page)
        self.assertIs(self.m.page,page)
        self.assertTrue(self.m.visible and not self.m.suspended)
        self.assertTrue(1<=len(page.buttons)<=5)
        self.assertTrue(all(isinstance(label,str) and label for label in page.buttons))
        return page

    def answer(self,action="status",role="host",**kwargs):
        return self.m.refresh(Reply(action,kwargs.pop("ok",True),kwargs.pop("message","OK"),
                                    role=role,**kwargs))

    def start(self,role="host",line=None,**kwargs):
        self.display(self.m.command(line) if line else self.m.home())
        self.assertEqual(self.m.awaiting,"status")
        self.request.assert_called_with("status",None)
        self.request.reset_mock()
        return self.display(self.answer(role=role,**kwargs))

    def click(self,*labels):
        for label in labels:
            page = self.display(self.m.page)
            matches = ([page.buttons.index(label)] if label in page.buttons else
                       [i for i,name in enumerate(page.buttons) if name.startswith(label)])
            self.assertEqual(len(matches),1,(label,page))
            self.m.select(matches[0])
        return self.m.page

    def test_open_never_activates_and_close_discards_pending_results(self):
        self.m.home()
        self.m.close()
        self.assertIsNone(self.answer())
        self.assertFalse(self.m.visible)
        self.assertIsNone(self.m.select(0))
        self.request.assert_called_once_with("status",None)

    def test_partial_farm_cannot_look_fully_on_and_off_is_direct(self):
        page = self.start(farm=True,farm_warning="Filtro Blu+ spento.")
        self.assertIn("PARZIALE",page.buttons[0])
        self.assertIn("Blu+",page.message)
        self.assertIn("Blu+",page.tips[0])
        self.click("Nemici ×3 e bottino")
        self.request.assert_called_once_with("farm",None)
        page = self.answer("farm",farm=False)
        self.assertIn("OFF",page.buttons[0])
        self.assertNotIn("Blu+",page.message)

    def test_loading_and_gate_reason_visible_from_home(self):
        page = self.start(farm=True,farm_warning="Caricamento della mappa.")
        self.assertIn("IN ATTESA",page.buttons[0])
        page = self.answer("tick",farm=True,gate=True,gate_note="Torna nel corridoio e rientra.")
        self.assertIn("ON",page.buttons[0])
        self.assertIn("corridoio",page.tips[1])
        page = self.answer("tick",farm=True,gate=False,gate_note="Partita cambiata.")
        self.assertIn("Partita cambiata",page.message)
        self.assertIn("OFF",page.buttons[1])

    def test_all_console_commands_require_no_implicit_mod_changes(self):
        for command,_ in SUGGESTIONS:
            with self.subTest(command=command):
                self.start(line=command.upper())
                for args in self.request.call_args_list:
                    self.assertIn(args.args[0],("travel","quests"))
                self.m.close()
                self.request.reset_mock()
        for line in ["bl2","bl2 foo","bl2 farm on;exit","bl2 stato\n","farm on",1]:
            self.assertIsNone(self.m.command(line))
        self.request.assert_not_called()

    def test_menu_and_guest_cannot_activate(self):
        for role in ("guest","waiting"):
            for name in ("bl2 farm on","bl2 basta on","bl2 teleport"):
                page = self.start(role,line=name)
                self.assertNotIn("Conferma",page.buttons)
                self.request.assert_not_called()
            self.start(role)
            for name in ("Nemici ×3 e bottino","Raduno con un giocatore","Deathtrap"):
                page = self.click(name)
                self.assertEqual(page.title,"Non disponibile")
                self.request.assert_not_called()
                self.click("Indietro")
        self.assertIn("host",self.start("solo",line="bl2 basta on").message)
        self.start("solo")
        self.assertIn("host",self.click("Raduno con un giocatore").message)
        self.request.assert_not_called()

    def test_guest_f8_disables_shortcuts_and_blocks_actions_before_submission(self):
        for route in (("Spostamenti","Teletrasporto"),
                      ("Spostamenti","Noclip e sblocco","Noclip"),
                      ("Spostamenti","Noclip e sblocco","Passaggio stretto"),
                      ("Spostamenti","Cambio mappa","Verifica"),
                      ("Spostamenti","Cambio mappa","Viaggio con E"),
                      ("Missioni e gestione","Salta dialoghi"),
                      ("Missioni e gestione","Missioni secondarie","Proposte"),
                      ("Missioni e gestione","Missioni secondarie","Accetta in dialogo")):
            with self.subTest(route=route):
                self.assertFalse(self.start("guest").shortcuts)
                page = self.click(*route)
                self.assertIn("host",page.message)
                self.assertNotIn("Conferma",page.buttons)
                self.request.assert_not_called()

    def test_dialog_skip_f8_five_five_toggles_directly_independent_of_missions(self):
        for role in ("solo","host"):
            with self.subTest(role=role):
                self.start(role,missions=True)
                more = self.display(self.m.select(4))
                self.assertEqual(more.buttons[4],"Salta dialoghi  ·  OFF")
                self.assertIn("filmati",more.tips[4])
                self.m.select(4)
                self.request.assert_called_once_with("dialog_skip",True)
                more = self.display(self.answer("dialog_skip",role,missions=True,dialog_skip=True))
                self.assertEqual(more.buttons[4],"Salta dialoghi  ·  ON")
                status = self.click("Stato delle mod")
                self.assertIn("Salta dialoghi ON",status.message)
                self.assertIn("Missioni automatiche ON",status.message)
                self.m.back()
                self.m.select(4)
                self.request.assert_called_with("dialog_skip",False)
                more = self.display(self.answer("dialog_skip",role,missions=True))
                self.assertEqual(more.buttons[4],"Salta dialoghi  ·  OFF")

    def test_party_tp_f8_five_four_four_toggles_only_on_request(self):
        for role in ("solo","host"):
            with self.subTest(role=role):
                self.start(role,hosting=True,fifth=True)
                self.display(self.m.select(4))
                coop = self.display(self.m.select(3))
                self.assertEqual(coop.buttons[2:4],("Silenzia voce  ·  OFF","Teleport per tutti  ·  OFF"))
                for text in ("chat","!tp ","!tp list","!tp quest","!tp team","!tp N","profilo server lo attiva all’avvio"):
                    self.assertIn(text,coop.tips[3])
                self.request.assert_not_called()
                self.m.select(3)
                self.request.assert_called_once_with("party_tp",True)
                coop = self.display(self.answer("party_tp",role,hosting=True,fifth=True,party_tp=True))
                self.assertEqual(coop.buttons[3],"Teleport per tutti  ·  ON")
                self.m.back()
                self.assertIn("Teleport per tutti ON",self.click("Stato delle mod").message)
                self.m.back()
                self.click("Cooperativa","Teleport per tutti")
                self.request.assert_called_with("party_tp",False)
                coop = self.display(self.answer("party_tp",role,hosting=True,fifth=True))
                self.assertEqual(coop.buttons[3],"Teleport per tutti  ·  OFF")
                self.assertEqual(coop.buttons[:2],("Host permanente  ·  ON","Posti extra  ·  ON"))

    def test_commands_only_f8_five_four_five_is_separate_from_teleport(self):
        self.start("host",party_tp=True)
        self.m.select(4)
        coop = self.display(self.m.select(3))
        self.assertEqual(coop.buttons[4],"Chat · Solo comandi  ·  OFF")
        self.assertIn("!tp",coop.tips[4])
        self.m.select(4)
        self.request.assert_called_once_with("commands_only",True)
        coop = self.display(self.answer("commands_only",commands_only=True,party_tp=True))
        self.assertEqual(coop.buttons[4],"Chat · Solo comandi  ·  ON")
        self.m.back()
        self.assertIn("Chat solo comandi ON",self.click("Stato delle mod").message)
        self.m.back()
        self.click("Cooperativa","Chat · Solo comandi")
        self.request.assert_called_with("commands_only",False)
        coop = self.display(self.answer("commands_only",commands_only=False,party_tp=True))
        self.assertEqual(coop.buttons[3],"Teleport per tutti  ·  ON")
        self.assertEqual(coop.buttons[4],"Chat · Solo comandi  ·  OFF")
        self.assertEqual(self.display(self.answer("tick",commands_only=True,party_tp=True)).title,"BL2 Mod")

    def test_voice_f8_five_four_three_is_separate_from_text_and_teleport(self):
        self.start("solo",commands_only=True)
        self.m.select(4)
        coop = self.display(self.m.select(3))
        self.assertEqual(coop.buttons[2],"Silenzia voce  ·  OFF")
        self.assertIn("chat vocale",coop.tips[2])
        self.m.select(2)
        self.request.assert_called_once_with("voice_muted",True)
        coop = self.display(self.answer("voice_muted","solo",commands_only=True,voice_muted=True))
        self.assertEqual(coop.buttons[2],"Silenzia voce  ·  ON")
        self.assertEqual(coop.buttons[4],"Chat · Solo comandi  ·  ON")
        self.m.back()
        self.assertIn("Silenzia voce ON",self.click("Stato delle mod").message)
        self.m.back()
        self.click("Cooperativa","Silenzia voce")
        self.request.assert_called_with("voice_muted",False)
        coop = self.display(self.answer("voice_muted","solo",commands_only=True))
        self.assertEqual(coop.buttons[2],"Silenzia voce  ·  OFF")

    def test_rank50_f8_five_two_five_toggles_without_changing_other_options(self):
        self.start("host",hosting=True,voice_muted=True)
        self.m.select(4)
        page = self.display(self.m.select(1))
        self.assertEqual(page.buttons[4],"Bonus Grado Duro 50%  ·  OFF")
        self.assertIn("parte disattivato",page.tips[4])
        self.assertIn("sessione",page.tips[4])
        self.m.select(4)
        self.request.assert_called_once_with("rank50",True)
        page = self.display(self.answer("rank50",hosting=True,voice_muted=True,rank50=True))
        self.assertEqual(page.buttons[4],"Bonus Grado Duro 50%  ·  ON")
        self.assertIn("Silenzia voce ON",page.message)
        self.m.select(4)
        self.request.assert_called_with("rank50",False)
        page = self.display(self.answer("rank50",hosting=True,voice_muted=True))
        self.assertEqual(page.buttons[4],"Bonus Grado Duro 50%  ·  OFF")
        self.assertEqual(self.display(self.answer("tick",hosting=True,voice_muted=True,rank50=True)).title,"BL2 Mod")

    def test_guests_and_loading_players_cannot_enable_rank50(self):
        for role in ("guest","waiting"):
            with self.subTest(role=role):
                self.start(role)
                page = self.click("Missioni e gestione","Stato delle mod","Bonus Grado Duro")
                self.assertEqual(page.title,"Non disponibile")
                self.request.assert_not_called()

    def test_guests_and_loading_players_cannot_enable_chat_or_teleport_controls(self):
        for role in ("guest","waiting"):
            for label in ("Teleport per tutti","Chat · Solo comandi","Silenzia voce"):
                with self.subTest(role=role,label=label):
                    self.start(role)
                    page = self.click("Missioni e gestione","Cooperativa",label)
                    self.assertEqual(page.title,"Non disponibile")
                    self.request.assert_not_called()

    def test_party_tp_state_change_invalidates_old_toggle(self):
        self.start(party_tp=True)
        self.click("Missioni e gestione","Cooperativa")
        self.assertEqual(self.display(self.answer("tick",party_tp=False)).title,"BL2 Mod")
        self.assertIn("Teleport per tutti  ·  OFF",self.click("Missioni e gestione","Cooperativa").buttons)
        self.request.assert_not_called()

    def test_guest_cannot_arm_permanent_host_or_fifth_slot_from_f8(self):
        for index,label in enumerate(("Host permanente","Posti extra")):
            with self.subTest(label=label):
                home = self.start("guest")
                self.assertEqual(home.buttons[4],"Missioni e gestione mod")
                more = self.display(self.m.select(4))
                self.assertEqual(more.buttons[3],"Cooperativa")
                coop = self.display(self.m.select(3))
                self.assertEqual(coop.buttons[index],label+"  ·  OFF")
                denied = self.display(self.m.select(index))
                self.assertEqual(denied.title,"Non disponibile")
                self.assertIn("host",denied.message)
                self.request.assert_not_called()

    def test_guest_f7_and_map_t_never_offer_a_jump_or_act_on_a_single_diamond(self):
        from test_ingame_bridge import load_bridge

        module = load_bridge()
        bridge = module.Bridge(self.worker,self.m,Mock(),Mock(),Mock(),Mock(),Mock())
        bridge._pc = Mock(return_value=Mock(bIsTyping=False))
        movie = Mock()
        bridge.unreal.WeakPointer.return_value = lambda:movie
        point = Point("o",(5,5,5),"Obiettivo","Area",75,True,"Arrivo",(7,5,5))
        module.map_target.capture.return_value = object()
        module.map_target.match.return_value = point
        self.worker.service_travel.return_value = self.worker.service_gate.return_value = None
        self.worker.service_loot.return_value = None
        for key,action in (("F7","quick_travel"),("T","travel")):
            with self.subTest(key=key):
                if key=="F7":
                    bridge._key(key,module.PRESS)
                else:
                    bridge._map_key(movie,Mock(ukey=key,uevent=module.PRESS))
                self.assertEqual(self.request.call_args.args[0],action)
                denied = Reply(action,False,"Solo l’host può usare il teletrasporto.",role="guest")
                self.worker.drain.return_value = (denied,)
                bridge.last_poll = 0.
                bridge._tick(None,None)
                self.assertIn("host",bridge.page.message)
                self.assertNotIn("Teletrasportami",bridge.page.buttons)
                self.assertIsNone(bridge.destination)
                module.map_target.match.assert_not_called()
                self.request.assert_called_once()
                bridge._dismiss()
                self.request.reset_mock()

    def test_farm_single_button_fixed_preset_shows_actual_state(self):
        page = self.start("solo")
        self.assertIn("armi bianche e verdi",page.tips[0])
        self.assertIn("dal blu in su",page.tips[0])
        self.assertIn("Bottino casuale extra",page.tips[0])
        self.assertEqual(page.buttons[:3],("Nemici ×3 e bottino ×2  ·  OFF","Raduno con un giocatore  ·  OFF",
                                           "Deathtrap ×100  ·  OFF"))
        self.click("Nemici ×3 e bottino")
        self.request.assert_called_once_with("farm",ui.FarmSettings(3,2,True,True,True))
        self.assertEqual(self.m.awaiting,"farm")
        self.assertNotIn("Conferma",self.m.page.buttons)
        page = self.display(self.answer("farm","solo",farm=True))
        self.assertEqual(page.buttons[0],"Nemici ×3 e bottino ×2  ·  ON")
        self.click("Nemici ×3 e bottino")
        self.request.assert_called_with("farm",None)
        page = self.display(self.answer("farm","solo",farm=False))
        self.assertTrue(page.buttons[0].endswith("OFF"))

    def test_console_presets_show_status_or_require_explicit_confirmation(self):
        for line in ("bl2 farm","bl2 deathtrap"):
            self.assertEqual(self.start(line=line).title,"Stato delle mod")
            self.request.assert_not_called()
        page = self.start(line="bl2 farm on")
        self.assertEqual(page.buttons,("Annulla","Conferma"))
        self.assertIn("armi bianche e verdi",page.message)
        self.assertIn("dal blu in su",page.message)
        self.assertIn("bottino casuale extra",page.message)
        self.assertIn("squadra",page.message)
        self.click("Annulla")
        self.request.assert_not_called()
        self.start(line="bl2 farm on")
        self.click("Conferma")
        self.request.assert_called_once_with("farm",ui.FarmSettings(loot=2))
        self.start(line="bl2 farm off",farm=True)
        self.request.assert_not_called()
        self.click("Conferma")
        self.request.assert_called_once_with("farm",None)

    def test_loss_of_authority_invalidates_pending_confirmation(self):
        self.start(line="bl2 basta on")
        self.assertEqual(self.m.page.buttons[1],"Conferma")
        page = self.display(self.answer("tick",role="guest"))
        self.assertNotIn("Conferma",page.buttons)
        self.m.select(1)
        self.request.assert_not_called()

    def test_group_gate_single_button_and_global_reset_with_confirmation(self):
        page = self.start()
        self.assertIn("squadra",page.message)
        self.click("Raduno con un giocatore")
        self.request.assert_called_once_with("gate",True)
        page = self.display(self.answer("gate",gate=True))
        self.assertTrue(page.buttons[1].endswith("ON"))
        self.click("Raduno con un giocatore")
        self.request.assert_called_with("gate",False)
        self.display(self.answer("gate",gate=False))
        self.click("Missioni e gestione","Disattiva tutto")
        self.request.assert_called_with("gate",False)
        self.click("Conferma")
        self.request.assert_called_with("stop",None)

    def test_robot_switch_uses_actual_preset_and_returns_to_main(self):
        for current in (None,ui.Tuning(),ui.Tuning(100,100,15)):
            page = self.start(robot=current)
            self.assertEqual(page.buttons[2],"Deathtrap ×100  ·  OFF")
            self.click("Deathtrap")
            self.request.assert_called_once_with("robot",ui.Tuning(100,100,10))
            page = self.display(self.answer("robot",robot=ui.Tuning(100,100,10)))
            self.assertEqual(page.buttons[2],"Deathtrap ×100  ·  ON")
            self.click("Deathtrap")
            self.request.assert_called_with("robot",None)
            page = self.display(self.answer("robot",robot=ui.Tuning()))
            self.assertEqual(page.buttons[2],"Deathtrap ×100  ·  OFF")

    def test_related_commands_share_movement_and_mission_pages(self):
        self.start()
        page = self.click("Spostamenti")
        self.assertEqual(page.buttons,("Teletrasporto","Noclip e sblocco","Cambio mappa in gruppo"))
        for name in ("Noclip e sblocco","Cambio mappa"):
            self.click(name)
            self.assertEqual(self.m.back().title,"Spostamenti")
        self.click("Teletrasporto")
        self.display(self.answer("travel",travel=View("Nessuna destinazione",origin=(1,2,3))))
        self.assertEqual(self.m.back().title,"Spostamenti")
        self.assertEqual(self.m.back().title,"BL2 Mod")
        self.assertEqual(self.click("Missioni e gestione","Missioni").title,"Missioni secondarie")
        self.assertEqual(self.m.back().title,"Missioni e gestione mod")
        self.request.assert_called_once_with("travel",None)

    def test_zone_echo_and_paging_keep_exact_destinations(self):
        base = Point("k",(10,0,0),"Hammerlock","Zona",10,True,"Arrivo valido",(10,0,0),radius=100)
        points = tuple(replace(base,key=str(i),label=f"Area {i}") for i in range(8))
        echo = replace(base,key="e",category="echo",label="ECHO",allowed=False,radius=0)
        view = View("Rilevate",points=(*points,echo),can_return=True)
        self.start(line="bl2 teleport")
        self.request.assert_called_once_with("travel",None)
        self.display(self.answer("travel",travel=view))
        self.click("Registrazioni","—","Indietro")
        self.m.back()
        self.click("Altri rombi","Successiva")
        self.assertEqual(len(self.m.page.buttons),5)
        self.click("Successiva","Rombo zona  ·  Area 7","Annulla","Rombo zona  ·  Area 7")
        self.assertIsNone(self.click("Conferma"))
        self.assertFalse(self.m.visible)
        self.assertEqual(self.request.call_args.args[0],"jump")
        self.assertIs(self.request.call_args.args[1],points[-1])

    def test_empty_echo_row_explains_loaded_area_and_refreshes(self):
        self.m.quick_travel(direct=False)
        view = View("Nessuna destinazione",origin=(1,2,3))
        page = self.display(self.answer("quick_travel",travel=view))
        self.assertIn("Registrazioni ECHO  ·  0",page.buttons)
        empty = self.display(self.click("Registrazioni ECHO"))
        self.assertIn("zone caricate",empty.message)
        self.assertEqual(empty.buttons,("Aggiorna","Indietro"))
        self.assertEqual(self.click("Indietro"),page)
        self.click("Registrazioni ECHO","Aggiorna")
        self.request.assert_called_with("travel",None)
        echo = Point("e",(10,0,0),"ECHO perduta","Registrazione",100,True,
                     "Arrivo valido",(10,0,0),"echo")
        page = self.display(self.answer("travel",travel=View("Zona",points=(echo,))))
        self.assertIn("Registrazioni ECHO  ·  1",page.buttons)
        self.click("Registrazioni ECHO","ECHO perduta","Annulla")
        self.assertEqual(self.m.back(),page)
        self.assertFalse(any(c.args[0]=="jump" for c in self.request.call_args_list))

    def test_echo_row_keeps_other_groups_paging_and_return_available(self):
        point = Point("p",(5,5,5),"Obiettivo","Punto fisso",100,True,"Arrivo valido",(6,5,5))
        diamonds = tuple(replace(point,key=str(i),label=f"Area {i}",radius=100) for i in range(8))
        station = replace(point,key="f",category="fast",label="Sanctuary")
        ride = replace(point,key="r",category="ride",label="Veicolo")
        echoes = tuple(replace(point,key=f"e{i}",category="echo",label=f"ECHO {i}",
                               distance=100+i) for i in range(7))
        view = View("Zona",points=(*diamonds,station,ride,*reversed(echoes)),can_return=True)
        self.m.quick_travel(direct=False)
        page = self.display(self.answer("quick_travel",travel=view))
        self.assertTrue(page.buttons[0].startswith("Rombo zona  ·  Area 0"))
        self.assertEqual(page.buttons[1:],("Registrazioni ECHO  ·  7","Altre destinazioni",
                                           "Torna alla partenza","Aggiorna"))
        categories = self.display(self.click("Altre destinazioni"))
        self.assertEqual(categories.buttons,("Altri rombi  ·  7","Uscite e stazioni  ·  1","Catch-A-Ride  ·  1"))
        self.click("Altri rombi","Successiva","Successiva","Rombo zona  ·  Area 7","Annulla")
        self.assertEqual(self.m.back(),categories)
        self.click("Catch-A-Ride","Veicolo","Annulla")
        self.assertEqual(self.m.back(),categories)
        self.assertEqual(self.m.back(),page)
        self.assertEqual(self.click("Torna alla partenza","Annulla"),page)
        self.click("Registrazioni ECHO","Successiva","Precedente","ECHO 0","Conferma")
        self.request.assert_called_with("jump",echoes[0])
        self.assertIs(self.request.call_args.args[1],echoes[0])

    def test_sanctuary_diamond_is_direct_without_a_map_or_category(self):
        point = Point("p",(5,5,5),"Rimuovi il nucleo energetico","Punto fisso",100,
                      True,"Arrivo a circa 311 unità",(6,5,5))
        station = replace(point,key="f",category="fast",label="Sanctuary")
        echo = replace(point,key="e",category="echo",label="ECHO")
        other = replace(point,key="bad",label="Inaccessibile",distance=10,allowed=False,
                        landing=(),reason="Nessun arrivo")
        self.start()
        self.m.select(3)
        self.m.select(0)
        self.request.assert_called_once_with("travel",None)
        page = self.display(self.answer("travel",travel=View("Zona",points=(other,station,echo,point),
                                                           can_return=True)))
        self.assertTrue(page.buttons[0].startswith("Rombo  ·  Rimuovi il nucleo"))
        self.assertIn("311",page.tips[0])
        self.assertIn("Aggiorna",page.buttons)
        self.assertIn("Torna alla partenza",page.buttons)
        self.click("Altre destinazioni","Uscite e stazioni","Sanctuary","Annulla")
        self.m.back()
        self.m.back()
        self.assertEqual(self.click("Altre destinazioni","Altri rombi","—").message,"Nessun arrivo")
        self.click("Indietro")
        self.m.back()
        self.m.back()
        self.click("Rombo","Conferma")
        self.request.assert_called_with("jump",point)

    def test_f7_jumps_to_one_verified_diamond_without_status_or_station(self):
        point = Point("o",(5,5,5),"Obiettivo","Area",75,True,"Arrivo",(7,5,5),radius=350)
        view = View("Zona",points=(replace(point,category="fast"),replace(point,allowed=False),point))
        self.m.quick_travel()
        self.request.assert_called_once_with("quick_travel",None)
        self.assertIsNone(self.answer("quick_travel",travel=view))
        self.assertFalse(self.m.visible)
        self.assertEqual(self.request.call_count,2)
        self.assertEqual(self.request.call_args.args[0],"jump")
        self.assertIs(self.request.call_args.args[1],point)

    def test_tannis_detour_always_requires_confirmation_on_f7_and_f8(self):
        point = Point("p",(5,5,5),"Trova le celle · Tannis","Passaggio di Tannis",3850,
                      True,"Segui il sentiero a piedi. Aspetta la chiamata di Tannis.",(3900,6,5))
        other = replace(point,key="q",label="Altro",kind="Punto fisso",distance=10)
        for direct,points in ((True,(point,)),(True,(other,point)),(False,(point,))):
            with self.subTest(direct=direct,count=len(points)):
                self.request.reset_mock()
                self.m.quick_travel(direct=direct)
                page = self.display(self.answer("quick_travel",travel=View("Zona",points=points)))
                if not direct or len(points)>1:
                    page = self.display(self.click("Rombo  ·  Trova le celle"))
                self.assertEqual(page.buttons,("Annulla","Conferma"))
                self.assertEqual(page.title,point.kind)
                self.assertIn("prima della porta",page.message)
                self.assertIn(point.reason,page.message)
                self.assertIn("3850",page.message)
                self.request.assert_called_once_with("quick_travel",None)
                self.assertIsNone(self.click("Conferma"))
                self.request.assert_called_with("jump",point)
                self.assertIs(self.request.call_args.args[1],point)
        self.request.reset_mock()
        self.m.quick_travel()
        self.answer("quick_travel",travel=View("Zona",points=(point,)))
        self.assertIsNone(self.click("Annulla"))
        self.request.assert_called_once_with("quick_travel",None)

    def test_mission_stop_and_warning_require_explicit_confirmation_in_both_lists(self):
        area = Point("a",(1,2,3),"Trova il campo","Zona di ricerca",2450,True,
                     "Prosegui a piedi fino al dialogo.",(8,9,10),radius=600,
                     notice="Passaggio di missione")
        marker = replace(area,key="b",label="Attiva il segnale",kind="Punto fisso",radius=0,
                         reason="Potresti saltare un evento.",notice="Verifica il percorso")
        for direct in (True,False):
            for point,badge,mode in ((area,"Tappa","Tappa intermedia"),(marker,"Avviso","Salto diretto")):
                with self.subTest(direct=direct,notice=point.notice):
                    self.request.reset_mock()
                    self.m.quick_travel(direct=direct)
                    rows = self.answer("quick_travel",travel=View("Zona",points=(area,marker)))
                    index = next(i for i,s in enumerate(rows.buttons) if point.label in s)
                    self.assertIn(badge,rows.buttons[index])
                    page = self.display(self.m.select(index))
                    self.assertEqual(page.title,point.notice)
                    self.assertIn(mode,page.message)
                    self.assertIn(point.label,page.message)
                    self.assertIn("2450",page.message)
                    self.assertIn(point.reason,page.message)
                    self.assertNotIn("prima della porta",page.message)
                    self.assertEqual(page.buttons,("Annulla","Conferma"))
                    self.request.assert_called_once_with("quick_travel",None)
                    self.assertIsNone(self.click("Conferma"))
                    self.assertIs(self.request.call_args.args[1],point)

    def test_f7_single_notice_never_jumps_on_its_own_or_after_cancel(self):
        for title in ("Passaggio di missione","Verifica il percorso"):
            with self.subTest(title=title):
                self.request.reset_mock()
                point = Point("p",(5,5,5),"Obiettivo","Punto fisso",175,True,"Avviso",(7,5,5),
                              notice=title)
                self.m.quick_travel()
                page = self.display(self.answer("quick_travel",travel=View("Zona",points=(point,))))
                self.assertEqual(page.title,title)
                self.assertIsNone(self.click("Annulla"))
                self.request.assert_called_once_with("quick_travel",None)

    def test_f7_multiple_destinations_choose_or_cancel_no_jump_on_refresh(self):
        point = Point("o",(5,5,5),"Lontano","Area",175,True,"Arrivo",(7,5,5))
        near = replace(point,key="k",label="Vicino",distance=10)
        view = View("Zona",points=(point,near))
        self.m.quick_travel()
        page = self.answer("quick_travel",travel=view)
        self.assertIn("Vicino",page.buttons[0])
        self.assertIsNone(self.m.back())
        self.m.quick_travel()
        self.answer("quick_travel",travel=view)
        self.click("Rombo  ·  Lontano")
        self.request.assert_called_with("jump",point)
        self.request.reset_mock()
        self.m.quick_travel(direct=False)
        self.answer("quick_travel",travel=View("Zona",points=(near,)))
        self.click("Aggiorna")
        self.answer("travel",travel=View("Zona",points=(near,)))
        self.assertIsNone(self.m.back())
        self.assertFalse(any(c.args[0]=="jump" for c in self.request.call_args_list))

    def test_f7_no_automatic_jump_after_delay_cancellation_or_change_to_guest(self):
        point = Point("o",(5,5,5),"Obiettivo","Area",175,True,"Arrivo",(7,5,5))
        view = View("Zona",points=(point,))
        with patch.object(ui,"monotonic",return_value=0.):
            self.m.quick_travel()
        self.assertIn("Rombo",self.answer("quick_travel",travel=view).buttons[0])
        self.m.close()
        self.m.quick_travel()
        self.m.close()
        self.assertIsNone(self.answer("quick_travel",travel=view))
        self.m.quick_travel()
        self.assertIn("ospite",self.answer("quick_travel",role="guest",travel=view).message)
        self.m.close()
        self.m.quick_travel()
        page = self.answer("quick_travel",travel=View("Zona",points=(replace(point,category="echo"),)))
        self.assertIn("Nessun rombo",page.message)
        self.assertFalse(any(c.args[0]=="jump" for c in self.request.call_args_list))

    def test_no_diamond_can_refresh_after_change_of_mission(self):
        station = Point("s",(5,5,5),"Stazione","Fast",80,True,"Arrivo",(7,5,5),"fast")
        self.start(line="bl2 teleport")
        page = self.display(self.answer("travel",travel=View("Zona",points=(station,))))
        self.assertIn("Nessun rombo",page.message)
        self.click("Aggiorna")
        point = replace(station,key="1",category="objective",radius=350,label="Hammerlock")
        page = self.display(self.answer("travel",travel=View("Zona",points=(point,))))
        self.assertIn("Rombo zona",page.buttons[0])
        self.click("Rombo zona","Conferma")
        self.request.assert_called_with("jump",point)

    def test_incomplete_scan_retries_the_list_once_and_never_teleports(self):
        point = Point("return",(100,20,10),"Consegna","Consegna",284,True,"Arrivo",(300,40,12),
                      turnin_actor=17)
        echo = replace(point,key="echo",category="echo",turnin_actor=0,label="ECHO perduta")
        for direct in (True,False):
            for first in (View("Zona in caricamento"),
                          View("Zona",origin=(10,20,30),points=(echo,),can_return=True)):
                with self.subTest(direct=direct,first=first):
                    self.m.close()
                    self.request.reset_mock()
                    self.m.quick_travel(direct=direct)
                    busy = self.display(self.answer("quick_travel",travel=first))
                    self.assertTrue(busy.busy)
                    page = self.display(self.answer("travel",travel=View("Zona",points=(point,))))
                    self.assertIn("Consegna",page.buttons[0])
                    self.assertEqual(self.request.call_args_list,[call("quick_travel",None),call("travel",None)])

    def test_two_failed_scans_show_refresh_instead_of_a_false_empty_echo_count(self):
        self.start(line="bl2 teleport")
        failed = View("Cambio zona")
        self.assertTrue(self.answer("travel",travel=failed).busy)
        page = self.display(self.answer("travel",travel=failed))
        self.assertEqual(page.buttons,("Aggiorna","Indietro"))
        self.assertIn(failed.status,page.message)
        self.assertEqual(self.request.call_args_list,[call("travel",None)]*2)

    def test_f8_turnin_remains_first_after_f7_with_full_station_and_echo_list(self):
        point = Point("return",(100,20,10),"Consegna · Salvaguardia della fauna selvatica",
                      "Consegna",284,True,"Arrivo a circa 284 unità",(300,40,12),turnin_actor=17)
        station = replace(point,key="station",category="fast",turnin_actor=0,label="Sanctuary")
        echo = replace(station,key="echo",category="echo",label="ECHO perduta")
        view = View("Zona",points=(station,echo,point),can_return=True)
        self.m.quick_travel()
        self.answer("quick_travel",travel=view)
        self.request.assert_called_with("jump",point)
        self.request.reset_mock()
        self.start()
        self.m.quick_travel(direct=False)
        page = self.display(self.answer("quick_travel",travel=view))
        self.assertIn("Consegna",page.buttons[0])
        self.assertIn(point.label,page.tips[0])
        self.assertIn("Torna alla partenza",page.buttons)
        self.assertEqual(len(page.buttons),5)
        self.assertFalse(any(c.args[0]=="jump" for c in self.request.call_args_list))

    def test_unknowns_are_informational_and_distant_offers_need_confirmation(self):
        q = Quest("A","Secondaria","Bacheca",200,False)
        other = replace(q,key="B",title="Proposta",dialog=True)
        offers = Offers((q,other),"Zona",(Unknown(1,"Ignoto","Berg"),),"Ignote")
        self.start(line="bl2 missioni")
        self.assertIsNone(self.click("Ignote"))
        self.assertTrue(self.m.suspended and self.m.visible)
        self.display(self.answer("quests",quests=offers))
        self.click("Ignoto","Indietro")
        self.m.back()
        self.click("Proposte")
        self.display(self.answer("quests",quests=offers))
        page = self.click("A distanza")
        self.assertIn("Resti fermo",page.message)
        self.assertEqual(page.buttons,("Annulla","Conferma"))
        self.click("Annulla","Accetta")
        self.assertEqual(self.request.call_args_list,[call("quests",None)]*2)
        self.assertIsNone(self.click("Conferma"))
        self.assertIs(self.request.call_args.args[1],other)

    def test_distant_quest_submits_only_the_selected_row(self):
        q = Quest("a","Assassina gli assassini","Bacheca",3910,False,99)
        self.start(line="bl2 missioni")
        self.click("Proposte")
        self.display(self.answer("quests",quests=Offers((q,),"Zona")))
        self.click("A distanza","Conferma")
        self.request.assert_called_with("choose",q)
        self.assertTrue(self.m.page.busy)
        self.assertIn("accettata", self.answer("choose",message="Missione accettata.").message)
        self.assertEqual(self.request.call_args.args[0],"choose")

    def test_dialog_automation_closes_menu_on_activation(self):
        self.start(line="bl2 missioni")
        self.assertIsNone(self.click("Accetta in"))
        self.request.assert_called_once_with("missions",True)
        self.start(line="bl2 missioni",missions=True)
        self.click("Accetta in dialogo  ·  ON")
        self.request.assert_called_once_with("missions",False)

    def test_host_exit_preview_and_shortcut_are_separate(self):
        self.start(line="bl2 sessione")
        self.assertIsNone(self.click("Verifica"))
        self.assertTrue(self.m.suspended)
        self.display(self.answer("exit",ticket="new"))
        self.assertIsNone(self.click("Conferma"))
        self.assertEqual(self.request.call_args_list,[call("exit",None),call("confirm_exit","new")])
        self.start(line="bl2 sessione")
        self.click("Viaggio con E  ·  OFF")
        self.request.assert_called_once_with("exit_key",True)

    def test_f8_can_stop_noclip_even_while_runtime_is_busy(self):
        self.start(line="bl2 sblocco")
        self.assertIsNone(self.click("Noclip"))
        self.assertIsNone(self.answer("ghost",escape="ghost"))
        self.display(self.m.home())
        self.click("Noclip  ·  ON")
        self.assertEqual(self.request.call_args_list,[call("ghost",None),call("stop_escape",None)])
        self.display(self.answer("stop_escape"))
        self.assertFalse(self.m.awaiting)

    def test_back_and_invalid_selections_do_not_submit(self):
        self.start(line="bl2 farm on")
        for value in (True,False,-1,88,"1"):
            self.assertIs(self.m.select(value),self.m.page)
        self.m.back()
        self.m.back()
        self.assertIsNone(self.m.back())
        self.request.assert_not_called()

    def test_failed_or_busy_requests_require_explicit_retry(self):
        self.start()
        self.click("Spostamenti","Teletrasporto")
        page = self.display(self.answer("travel",ok=False,message="Attendi"))
        self.assertEqual(page.message,"Attendi")
        self.request.return_value = False
        self.click("Indietro","Spostamenti","Teletrasporto")
        self.assertFalse(self.m.awaiting)
        self.assertFalse(self.m.suspended)
        self.assertIn("Attendi",self.m.page.message)
