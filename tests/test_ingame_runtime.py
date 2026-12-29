"""Synthetic in-game requests. No game, SDK, files, windows or keyboard input."""
from dataclasses import FrozenInstanceError, replace
import os
from pathlib import Path
import sys
from threading import Event, get_ident
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from ingame import runtime as rt


class Core:
    collection_identity = None

    def __init__(self):
        self.farm_active = self.gate_active = self.missions_active = self.single_active = False
        self.mission_status = SimpleNamespace(last="",note="")
        self.single = SimpleNamespace(stop=self.cancel)
        self.travel = Mock()
        self.changes = []
        self.threads = set()
        self.tick = Event()
        self.stopped = Event()
        self.notes = {}

    @property
    def active(self):
        return self.farm_active or self.gate_active or self.missions_active

    def report(self,message="",travel=None):
        self.threads.add(get_ident())
        return rt.engine.Report(self.notes,"",message=message,travel=travel)

    def farm(self,data,choice):
        self.changes.append(("farm",choice))
        self.farm_active = choice is not None
        return self.report("Bottino")

    def gate(self,data,enable):
        self.changes.append(("gate",enable))
        self.gate_active = enable
        return self.report("Gruppo")

    def jump(self,data,point):
        self.changes.append(("jump",point))
        return self.report("Posizione",self.travel.inspect(data))

    def choose_one(self,data,quest):
        self.changes.append(("choose",quest))
        self.missions_active = self.single_active = True
        return self.report("Missione")

    def set_missions(self,data,enable):
        self.changes.append(("missions",enable))
        self.missions_active = enable
        return self.report("Dialogo")

    def cancel(self):
        self.missions_active = self.single_active = False
        return "Annullata"

    def poll(self,data):
        self.tick.set()
        return self.report()

    def stop(self):
        self.farm_active = self.gate_active = False
        self.cancel()
        self.stopped.set()
        return self.report()


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        self.game = dict(status="running",pid=os.getpid(),folder="fixture",build="9218157")
        self.probe = Mock(return_value=self.game)
        def fake(module,method,result=None):
            return self.enterContext(patch.object(module,method,return_value=result))
        self.info = fake(rt.bl2_sdk,"session_info",("solo","Gaige"))
        self.menu = fake(rt.bl2_sdk,"menu")
        self.robot = fake(rt.live,"inspect",(rt.deathtrap.State(rt.deathtrap.DEFAULT,"ok","a"),"",True))
        self.disk = fake(rt.deathtrap,"inspect_game")
        self.apply = fake(rt.live,"apply_robot")
        self.ghost = fake(rt.live,"ghost_for_escape")
        self.narrow = fake(rt.live,"narrow_for_escape")
        self.preview = fake(rt.party_exit,"inspect",("Uscita",object()))
        self.travel = fake(rt.party_exit,"attempt","Viaggio")
        self.capture = fake(rt.party_exit,"capture_key",SimpleNamespace(menus=((1,2),)))
        self.assist = fake(rt.party_exit,"intercepted","Uscita assistita")
        self.backup = fake(rt.engine,"_backup","synthetic backup")
        self.remote = rt.mission_remote
        fake(self.remote,"prepare")
        fake(self.remote,"accept")
        fake(self.remote,"confirmed",False)
        self.remote.prepare.side_effect = rt.PatchError("Offerta non disponibile.")
        self.core = Core()
        self.app = rt.Runtime(self.probe,core=self.core)
        self.addCleanup(self.app.close,2)
        self.received = []

    def test_vendor_rules_require_host_and_current_loot_session(self):
        self.host()
        self.core.farm_active = True
        self.core.vendor_rules = rules = ((1,2,3,4),2,frozenset(),frozenset({5}))
        self.send("status")
        self.assertIsNone(self.app._active_drops())
        self.assertIsNone(self.app.vendor_rules())
        with patch.object(self.app,"_hosting",SimpleNamespace(waiting_until=0)):
            self.assertIs(self.app.vendor_rules(),rules)
            for busy in ("farm","repair_farm"):
                with patch.object(self.app,"_busy",busy):
                    self.assertIsNone(self.app.vendor_rules())
            self.app._hosting.waiting_until = 1.
            self.assertIsNone(self.app.vendor_rules())
            self.app._hosting.waiting_until = 0
            self.core.farm_active = False
            self.assertIsNone(self.app.vendor_rules())
            self.core.farm_active = True
            self.app._interrupt.set()
            self.assertIsNone(self.app.vendor_rules())

    def test_vendor_snapshot_is_replaced_on_map_change_and_revoked_for_guest(self):
        self.host()
        self.core.farm_active = True
        self.core.vendor_candidates = ((10,"Map.TheWorld:PersistentLevel.WillowVendingMachine_0"),)
        self.core.enemy_drop_rules = ((1,2,3,4),2,frozenset({"money"}),frozenset({5}))
        self.send("status")
        self.assertEqual(self.app.vendor_index,((1,2,3,4),self.core.vendor_candidates))
        with patch.object(self.app,"_hosting",SimpleNamespace(waiting_until=0)):
            self.assertIs(self.app.vendor_rules(),self.core.enemy_drop_rules)
        self.core.enemy_drop_rules = None
        self.core.vendor_rules = ((1,6,3,7),2,frozenset(),frozenset({8}))
        self.send("status")
        with patch.object(self.app,"_hosting",SimpleNamespace(waiting_until=0)):
            self.assertIs(self.app.vendor_rules(),self.core.vendor_rules)
            self.assertIsNone(self.app._active_drops())
        self.info.return_value = ("guest","Maya")
        self.send("status")
        self.assertIsNone(self.app._vendor_rules)
        self.assertIsNone(self.app.vendor_index)

    def test_monitor_diagnostics_order_and_inactive_enemies(self):
        self.assertEqual(self.app.diagnostics(),(0,)*6)
        class Groups:
            def diagnostics(self):
                return 3,2,1
        self.core._mods = {"enemies":Groups()}
        with patch.object(self.app._host_menu,"diagnostics",return_value=(5,4,6)):
            self.assertEqual(self.app.diagnostics(),(3,2,1,5,4,6))

    def wait(self,action):
        until = monotonic()+2
        while monotonic()<until:
            self.received.extend(self.app.drain())
            for i,reply in enumerate(self.received):
                if reply.action==action:
                    return self.received.pop(i)
            sleep(.002)
        self.fail(f"Nessuna risposta {action!r} in {self.received!r}")

    def send(self,action,value=None):
        self.assertTrue(self.app.request(action,value))
        return self.wait(action)

    def host(self):
        self.info.return_value = ("host","Axton")

    def test_combat_sample_requires_active_coop_host_and_farm(self):
        pc = Mock()
        with patch.object(self.app._combat,"sample") as sample:
            for host,role,farm in ((None,"host",True),(True,"solo",True),(True,"host",False),
                                   (True,"guest",True),(True,"host",True)):
                with patch.object(self.app,"_hosting",host), patch.object(self.app,"_role",role), \
                        patch.object(self.core,"farm_active",farm):
                    self.app.sample_combat(pc)
            sample.assert_called_once_with(pc)

    def test_reset_after_command_is_not_deduplicated_against_previous_poll(self):
        self.app._emit("tick","")
        self.app._emit("tick","")
        first, = self.app.drain()
        self.core.farm_active = True
        self.app._emit("farm","Bottino")
        self.core.farm_active = False
        self.app._emit("tick","")
        self.assertEqual(self.app.drain(), (first,))

    def test_unavailable_pacing_does_not_stop_normal_poll(self):
        class Broken:
            def set_pressure(self,level):
                raise RuntimeError
            def metrics(self):
                raise RuntimeError
        self.core._mods = dict(enemies=Broken())
        self.core.farm_active = True
        self.app._monitor()
        result = self.wait("tick")
        self.assertTrue(result.farm)
        self.assertTrue(self.core.tick.is_set())
        self.assertFalse(self.core.stopped.is_set())
        self.assertTrue(any("Ritmo" in row for row in result.notes))

    def test_worker_peak_limits_discovery_only_and_recovers_on_recent_polls(self):
        class Enemies:
            def set_pressure(self,level):
                self.pressure = level
            def set_discovery(self,level,empty):
                self.scan,self.empty = level,empty
        app = self.app
        self.core._mods = dict(enemies=Enemies())
        self.core.farm_active = True
        now = monotonic()
        app._cycles.append((now-3.5,255.))
        self.assertEqual(app._discovery_pressure(now),1)
        app._cycles.append((now-1.7,275.))
        app._monitor()
        enemy = self.core._mods["enemies"]
        self.assertTrue(enemy.empty())
        self.assertEqual((enemy.scan,enemy.pressure,app.loot_pressure),(2,0,0))
        self.assertTrue(self.core.tick.is_set())
        self.assertFalse(self.core.stopped.is_set())
        self.assertEqual(app._discovery_pressure(now+7.),0)
        app._cycles.clear()
        app._cycles.extend(((now-5.,275.),(now-3.,140.),(now-1.5,140.),(now,140.)))
        self.assertEqual(app._discovery_pressure(now),0)

    def test_loot_burst_keeps_collection_live_without_changing_frame_pressure(self):
        pc = Mock()
        app = self.app
        app._containers = Mock()
        app.loot_pressure = 1
        app.service_loot(pc)
        self.assertEqual((app.pressure,app._containers.pressure),(0,1))
        app._containers.update.assert_called_once_with(pc,app._collect_for)
        app.pressure = 2
        app.service_loot(pc)
        self.assertEqual(app._containers.pressure,2)

    def test_idle_until_requested_and_replies_are_frozen(self):
        self.probe.assert_not_called()
        self.assertEqual(self.app.drain(),())
        self.info.return_value = ("waiting","")
        self.core.notes["loot"] = "Pronto"
        result = self.send("status")
        self.core.notes.clear()
        self.assertEqual(result.notes,("Pronto",))
        self.assertEqual(result.role,"waiting")
        self.assertFalse(result.farm or result.missions or result.gate or result.exit_key or result.dialog_skip)
        self.assertEqual(self.core.changes,[])
        self.robot.assert_not_called()
        with self.assertRaises(FrozenInstanceError):
            result.farm = True
        self.assertTrue(self.app.close(timeout=2))
        self.assertTrue(self.app.close(timeout=0))
        self.assertFalse(self.app.request("farm",rt.engine.FarmSettings()))

    def test_sharing_diagnostic_counts_each_teammate_once_and_never_grants_a_copy(self):
        host,guest,third = Mock(),Mock(),Mock()
        group = [SimpleNamespace(Owner=c) for c in (host,guest,third)]
        pack = Mock(bIsMissionItem=False,bIsMissionDirector=False,bCostsToPickUp=False,
                    WorldInfo=host.WorldInfo)
        pack.Class.Name = "WillowPickup"
        item = pack.Inventory
        item.Class.Name = "WillowUsableItem"
        name = item.DefinitionData.ItemDefinition._path_name
        args = SimpleNamespace(Pickup=SimpleNamespace(Object=pack),CoopPawns=[guest.Pawn,host.Pawn,host.Pawn])
        self.app._role = "host"
        note = lambda: self.app.sharing_note(lambda:host,guest,args)
        self.assertIsNone(note())
        self.app._collect_for = (1,2,3,4)
        with patch.object(rt.container_loot,"_current",return_value=True), \
                patch.object(rt.container_loot,"_roster",return_value=group):
            for name.return_value,category in (("GD_Currency.A_Item.Currency","valute"),
                                               ("GD_Currency.A_Item.EridiumBar","eridio"),
                                               ("GD_Ammodrops.Pickups.AmmoDrop_Rocket_Launcher","munizioni"),
                                               ("GD_BuffDrinks.A_Item.BuffDrink_HealingRegen","cure")):
                self.assertEqual(note(),f"Condivisione {category} · compagni nella richiesta di BL2 1/2.")
                self.assertIsNone(note())
            args.CoopPawns = [host.Pawn,third.Pawn]
            self.assertIn("2/2",note())
            name.return_value = "unknown"
            args.CoopPawns = []
            self.assertIsNone(note())
            name.return_value = "GD_Currency.A_Item.Currency"
            pack.bIsMissionItem = True
            self.assertIsNone(note())
            pack.bIsMissionItem = False
            self.assertIn("0/2",note())
            args.Pickup = None
            self.assertIsNone(note())
        for pc in (host,guest,third):
            pc.PickupPickupable.assert_not_called()
            pc.CloneAndGiveToCoopPawns.assert_not_called()

    def test_immediate_credit_samples_are_bounded_and_ignore_unavailable_peers(self):
        self.app._role = "host"
        self.app._collect_for = (1,2,3,4)
        host,source,other = Mock(),Mock(),Mock()
        for i,owner in enumerate((host,source,other),1):
            pri = owner.PlayerReplicationInfo
            pri.Owner,pri.bIsSpectator,pri.bIsInactive,pri.bSaveGameLoaded = owner,False,False,True
            pri._get_address.return_value = i
            owner._get_address.return_value = i+10
            pawn = owner.Pawn
            pawn._get_address.return_value = i+20
            pawn.Class.Name,pawn.WorldInfo,pawn.PlayerReplicationInfo = "WillowPlayerPawn",host.WorldInfo,pri
            pawn.bDeleteMe = False
            pri.Currency = [SimpleNamespace(FormOfCurrency=j,CurrentAmount=500) for j in range(2)]
        pack = Mock(bIsMissionItem=False,bIsMissionDirector=False,bCostsToPickUp=False,
                    WorldInfo=host.WorldInfo)
        pack.Class.Name = "WillowPickup"
        pack.Inventory.Class.Name = "WillowUsableItem"
        path = pack.Inventory.DefinitionData.ItemDefinition._path_name
        path.return_value = "GD_Currency.A_Item.Currency"
        self.enterContext(patch.object(rt.container_loot,"_current",return_value=True))
        self.enterContext(patch.object(rt.container_loot,"_roster",
            return_value=[p.PlayerReplicationInfo for p in (host,source,other)]))
        before = lambda: self.app.before_sharing(lambda:host,source,pack)
        after = lambda sample: self.app.after_sharing(lambda:host,source,sample)
        sample = before()
        self.assertIsNone(before())
        host.PlayerReplicationInfo.Currency[0].CurrentAmount += 10
        source.PlayerReplicationInfo.Currency[0].CurrentAmount += 10
        self.assertEqual(after(sample),"Condivisione denaro · aumento immediato osservato su 1/2 compagni misurabili.")
        self.assertIsNone(after(sample))
        path.return_value = "GD_Currency.A_Item.EridiumBar"
        other.PlayerReplicationInfo.Currency[1].FormOfCurrency = 0
        sample = before()
        self.assertIn("0/1",after(sample))
        path.return_value = "GD_BuffDrinks.A_Item.BuffDrink_HealingInstant"
        host.Pawn.GetHealth.return_value = 125.
        sample = before()
        self.assertIsNotNone(sample)
        host.Pawn.GetHealth.return_value = 145.
        host.Pawn._get_address.return_value += 1
        self.assertIsNone(after(sample))
        pack.bIsMissionItem = True
        self.assertIsNone(before())
        for owner in (host,source,other):
            owner.PickupPickupable.assert_not_called()
            owner.CloneAndGiveToCoopPawns.assert_not_called()

    def test_counter_only_reads_the_matching_ammo_pool_and_known_currencies(self):
        owner,pool = Mock(),Mock()
        owner.ResourcePoolManager.ResourcePools = [None,pool]
        pool.Class.Name = "AmmoResourcePool"
        pool.Definition._path_name.return_value = "D_Resourcepools.AmmoPools.Ammo_Rocket_Launcher_Pool"
        pool.CurrentValue = 4.
        category,resource = rt._resource_counter("gd_ammodrops.pickups.ammodrop_rocket_launcher")
        self.assertEqual(category,"munizioni")
        self.assertEqual(rt._counter_value(owner,resource),4.)
        pool.CurrentValue = float("nan")
        self.assertIsNone(rt._counter_value(owner,resource))
        pool.CurrentValue = 1.
        pool.Definition._path_name.return_value = "unrelated"
        self.assertIsNone(rt._counter_value(owner,resource))
        self.assertIsNone(rt._resource_counter("gd_currency.a_item.currency_crystal"))

    def test_dialog_skip_only_on_game_thread_and_cancelled_by_off_stop_and_close(self):
        pc = Mock()
        dialog = self.app._dialog = Mock()
        main_thread = get_ident()
        dialog.tick.side_effect = lambda _: self.assertEqual(get_ident(), main_thread)
        self.app.service_dialog_skip(pc)
        pc.assert_not_called()
        for action,args in (("dialog_skip",(False,)),("stop",()),("close",())):
            with self.subTest(action=action):
                dialog.reset_mock()
                self.assertTrue(self.send("dialog_skip",True).dialog_skip)
                self.assertTrue(self.app._monitoring())
                dialog.tick.assert_not_called()
                self.app.service_dialog_skip(pc)
                dialog.tick.assert_called_once_with(pc.return_value)
                if action=="close":
                    self.assertTrue(self.app.close(timeout=2))
                    reply = self.wait("close")
                else:
                    reply = self.send(action,*args)
                self.assertFalse(reply.dialog_skip)
                dialog.cancel.assert_called_once_with()
                self.app.service_dialog_skip(pc)
                dialog.tick.assert_called_once()
        self.assertEqual(self.core.changes,[])

    def test_dialog_skip_report_counts_requests_only_while_active(self):
        self.send("dialog_skip",True)
        self.app._dialog.requests = 3
        self.assertIn("Richieste inviate a BL2 dall’attivazione · 3", self.send("status").notes[-1])
        self.assertFalse(any("Richieste inviate" in item for item in self.send("dialog_skip",False).notes))
        self.assertEqual(self.app._dialog.requests, 0)

    def test_dialog_skip_revokes_authority_on_role_or_session_loss(self):
        pc = Mock()
        dialog = self.app._dialog = Mock()
        self.host()
        for role in ("guest","waiting","solo"):
            self.assertTrue(self.send("dialog_skip",True).dialog_skip)
            self.info.return_value = (role,"")
            self.assertFalse(self.send("status").dialog_skip)
            self.host()
            self.assertFalse(self.send("status").dialog_skip)
            self.app.service_dialog_skip(pc)
        self.assertTrue(self.send("dialog_skip",True).dialog_skip)
        self.probe.return_value = {**self.game,"build":"stale"}
        self.assertFalse(self.send("status").dialog_skip)
        pc.assert_not_called()
        dialog.tick.assert_not_called()

    def test_dialog_skip_survives_friends_joining_only_under_verified_permanent_host(self):
        host = Mock(note="Host permanente",waiting_until=1.)
        self.app._hosting = host
        self.assertTrue(self.send("dialog_skip",True).dialog_skip)
        self.host()
        self.assertTrue(self.send("status").dialog_skip)
        host.verify.side_effect = rt.PatchError("Partita cambiata.")
        changed = self.send("status")
        self.assertFalse(changed.ok or changed.dialog_skip or changed.hosting)

    def test_dialog_skip_only_accepts_manual_requests(self):
        stamp = (1,2,3,4)
        self.assertFalse(self.app.request("dialog_skip",True,server_session=stamp))
        self.assertFalse(self.send("status").dialog_skip)
        self.assertTrue(self.send("dialog_skip",True).dialog_skip)
        self.assertFalse(self.app.request("dialog_skip",False,server_session=stamp))
        self.assertTrue(self.send("status").dialog_skip)
        self.assertFalse(self.send("dialog_skip",False).dialog_skip)

    def test_party_tp_standalone_requires_manual_opt_in_chat_and_a_loaded_session(self):
        stamp = (1,2,3,4)
        pc = Mock()
        self.assertFalse(self.send("status").party_tp)
        with patch.object(self.app.guest_tp,"note") as note:
            self.assertFalse(self.app.guest_command(pc,object(),"!tpfoo"))
            note.assert_not_called()
            self.assertFalse(self.app.guest_command(pc,object(),"!tp"))
            self.assertFalse(self.app.guest_command(pc,object(),"!tp list"))
            note.assert_called_once_with("off")
        pc.assert_not_called()
        self.assertFalse(self.app.request("party_tp",False,server_session=stamp))
        self.assertFalse(self.app.request("guest_tp"))
        with patch.object(rt.hosting,"_identity",return_value=(stamp,False)) as identity:
            self.assertFalse(self.send("party_tp",True).ok)
            identity.assert_not_called()
            self.app.guest_tp.available = True
            self.assertFalse(self.send("party_tp",True).ok)
            self.assertFalse(self.send("status").party_tp)
            identity.return_value = stamp,True
            self.assertTrue(self.send("party_tp",True).party_tp)
            self.host()
            self.assertTrue(self.send("status").party_tp)
            self.info.return_value = ("guest","Maya")
            self.assertFalse(self.send("status").party_tp)
            self.host()
            self.assertFalse(self.send("status").party_tp)

    def test_server_party_tp_requires_bound_permanent_host_and_working_chat(self):
        self.app._next_tick = monotonic()+120.
        stamp = (10,30,50,90,110,120)
        identity = self.enterContext(patch.object(rt.hosting,"_identity",return_value=(stamp,True)))
        def enable(session=stamp[:4]):
            self.assertTrue(self.app.request("party_tp",True,server_session=session))
            return self.wait("party_tp")
        for value in (False,None,1,"on"):
            self.assertFalse(self.app.request("party_tp",value,server_session=stamp[:4]))
        for bad in ((0,2,3,4),(True,2,3,4),stamp,stamp[:3],list(stamp[:4])):
            self.assertFalse(self.app.request("party_tp",True,server_session=bad))
        self.app.guest_tp.available = True
        self.assertFalse(enable().ok)
        self.assertTrue(self.send("hosting",True).hosting)
        self.assertFalse(enable((1,2,3,4)).ok)
        # The address tuple could be reused between _context and dispatch.
        identity.side_effect = [(stamp,True),((*stamp[:5],999),True)]
        self.assertFalse(enable().ok)
        identity.side_effect = None
        self.app.guest_tp.available = False
        failed = enable()
        self.assertFalse(failed.ok or failed.party_tp)
        self.assertIn("Chat",failed.message)
        self.assertTrue(failed.hosting)
        self.app.guest_tp.available = True
        active = enable()
        self.assertTrue(active.ok and active.party_tp)
        self.assertEqual(active.role,"solo")
        self.assertEqual(self.app._party_session,(stamp[:4],stamp))
        self.host()
        self.assertTrue(self.send("status").party_tp)
        self.assertFalse(self.send("party_tp",False).party_tp)
        self.assertTrue(enable().party_tp)
        self.assertFalse(self.send("stop").party_tp)

    def test_commands_only_standalone_requires_working_filter_and_the_same_authority(self):
        self.app._next_tick = monotonic()+120.
        self.assertFalse(self.app.chat_filter_available or self.app.commands_only)
        self.assertFalse(self.send("commands_only",True).ok)
        stamp = (10,30,50,90,110,120)
        self.app.chat_filter_available = True
        identity = self.enterContext(patch.object(rt.hosting,"_identity",return_value=(stamp,False)))
        self.assertFalse(self.send("commands_only",True).ok)
        identity.return_value = stamp,True
        self.assertTrue(self.send("commands_only",True).commands_only)
        self.assertTrue(self.app.commands_only and self.app._monitoring())
        self.host()
        self.assertTrue(self.send("status").commands_only)
        identity.return_value = (*stamp[:5],999),True
        self.assertFalse(self.send("status").commands_only)
        self.assertFalse(self.app._monitoring())
        self.assertTrue(self.send("commands_only",True).commands_only)
        self.info.return_value = ("guest","Maya")
        self.assertFalse(self.send("status").commands_only)
        self.host()
        self.assertFalse(self.send("status").commands_only)

    def test_server_commands_only_binds_to_permanent_host_and_travels_independently_of_tp(self):
        self.app._next_tick = monotonic()+120.
        stamp = (10,30,50,90,110,120)
        identity = self.enterContext(patch.object(rt.hosting,"_identity",return_value=(stamp,True)))
        def enable(session=stamp[:4]):
            self.assertTrue(self.app.request("commands_only",True,server_session=session))
            return self.wait("commands_only")
        self.app.chat_filter_available = True
        self.assertFalse(enable().ok)
        self.assertTrue(self.send("hosting",True).hosting)
        self.assertFalse(enable((1,2,3,4)).ok)
        self.assertFalse(self.app.request("commands_only",False,server_session=stamp[:4]))
        identity.side_effect = [(stamp,True),((*stamp[:5],999),True)]
        self.assertFalse(enable().ok)
        identity.side_effect = None
        self.app.chat_filter_available = False
        unavailable = enable()
        self.assertFalse(unavailable.ok or unavailable.commands_only)
        self.assertTrue(unavailable.hosting)
        self.app.chat_filter_available = True
        active = enable()
        self.assertTrue(active.ok and active.commands_only)
        self.assertFalse(active.party_tp)
        self.host()
        self.app.guest_tp.available = True
        self.assertTrue(self.send("party_tp",True).commands_only)
        self.assertTrue(self.send("party_tp",False).commands_only)
        self.info.return_value = ("waiting","")
        self.assertTrue(self.send("status").commands_only)
        self.host()
        self.assertTrue(self.send("status").commands_only)
        self.assertFalse(self.send("commands_only",False).commands_only)
        self.assertTrue(enable().commands_only)
        self.assertFalse(self.send("hosting",False).commands_only)

    def test_voice_mute_is_bound_independent_of_text_and_follows_verified_travel(self):
        self.app._next_tick = monotonic()+120.
        stamp = (10,30,50,90,110,120)
        self.enterContext(patch.object(rt.hosting,"_identity",return_value=(stamp,True)))
        self.assertFalse(self.send("status").voice_muted)
        self.assertFalse(self.app.request("voice_muted",False,server_session=stamp[:4]))
        self.assertTrue(self.app.request("voice_muted",True,server_session=stamp[:4]))
        self.assertFalse(self.wait("voice_muted").ok)
        self.assertTrue(self.send("hosting",True).hosting)
        self.assertTrue(self.app.request("voice_muted",True,server_session=(1,2,3,4)))
        self.assertFalse(self.wait("voice_muted").ok)
        self.assertTrue(self.app.request("voice_muted",True,server_session=stamp[:4]))
        self.assertTrue(self.wait("voice_muted").voice_muted)
        self.assertFalse(self.app.commands_only)
        self.assertTrue(self.app.voice_muted)
        self.info.return_value = ("waiting","")
        self.assertTrue(self.send("status").voice_muted)
        self.host()
        self.assertTrue(self.send("status").voice_muted)
        self.app.chat_filter_available = True
        self.assertTrue(self.send("commands_only",True).voice_muted)
        manual = self.send("voice_muted",False)
        self.assertFalse(manual.voice_muted)
        self.assertTrue(manual.commands_only)
        self.assertTrue(self.send("voice_muted",True).voice_muted)
        self.info.return_value = ("guest","Maya")
        self.assertFalse(self.send("status").voice_muted)
        self.assertFalse(self.app.commands_only or self.app.voice_muted)

    def test_rank50_requires_verified_host_for_automatic_start_and_tracks_travel(self):
        self.app._next_tick = monotonic()+120.
        stamp = (10,30,50,90,110,120)
        self.enterContext(patch.object(rt.hosting,"_identity",return_value=(stamp,True)))
        def enable(session=stamp[:4]):
            self.assertTrue(self.app.request("rank50",True,server_session=session))
            return self.wait("rank50")
        self.assertFalse(self.send("status").rank50)
        self.assertFalse(self.app.request("rank50",False,server_session=stamp[:4]))
        self.assertFalse(enable().ok)
        self.assertTrue(self.send("hosting",True).hosting)
        self.assertFalse(enable((1,2,3,4)).ok)
        self.assertTrue(enable().rank50)
        self.assertTrue(self.app.rank50)
        self.assertFalse(self.app.commands_only or self.app.voice_muted)
        self.info.return_value = ("waiting","")
        self.assertTrue(self.send("status").rank50)
        self.host()
        self.assertTrue(self.send("voice_muted",True).rank50)
        manual = self.send("rank50",False)
        self.assertFalse(manual.rank50 or self.app.rank50)
        self.assertTrue(manual.voice_muted and manual.hosting)
        self.assertTrue(enable().rank50)
        self.assertFalse(self.send("hosting",False).rank50)

    def test_rank50_manual_session_needs_a_loaded_game_and_cannot_follow_a_guest(self):
        self.app._next_tick = monotonic()+120.
        stamp = (10,30,50,90,110,120)
        identity = self.enterContext(patch.object(rt.hosting,"_identity",return_value=(stamp,False)))
        self.assertFalse(self.send("rank50",True).ok)
        identity.return_value = stamp,True
        self.assertTrue(self.send("rank50",True).rank50)
        self.assertTrue(self.app._monitoring())
        self.info.return_value = ("waiting","")
        self.assertFalse(self.send("status").rank50)
        self.host()
        self.assertTrue(self.send("rank50",True).rank50)
        self.info.return_value = ("guest","Maya")
        self.assertFalse(self.send("status").rank50)
        self.host()
        self.assertFalse(self.send("status").rank50)

    def test_session_options_drop_on_stop_close_lost_probe_and_replaced_session(self):
        stamp = (10,30,50,90,110,120)
        identity = self.enterContext(patch.object(rt.hosting,"_identity",return_value=(stamp,True)))
        self.app.chat_filter_available = True
        self.app._next_tick = monotonic()+120.
        for reason in ("probe","stop","lost","close"):
            with self.subTest(reason=reason):
                if not self.app._hosting:
                    self.assertTrue(self.send("hosting",True).hosting)
                self.assertTrue(self.send("commands_only",True).commands_only)
                self.assertTrue(self.send("voice_muted",True).voice_muted)
                self.assertTrue(self.send("rank50",True).rank50)
                if reason=="probe":
                    with patch.object(self.app,"_probe",side_effect=OSError):
                        self.assertFalse(self.send("status").commands_only)
                elif reason=="lost":
                    identity.return_value = (*stamp[:5],999),True
                    self.assertFalse(self.send("status").commands_only)
                elif reason=="stop":
                    self.assertFalse(self.send("stop").commands_only)
                else:
                    self.assertTrue(self.app.close(2.))
                self.assertFalse(self.app.commands_only or self.app.voice_muted or self.app.rank50)

    def guest_chat(self):
        self.host()
        self.app.guest_tp.available = True
        world = SimpleNamespace(NetMode=2)
        self.get_pc = Mock(return_value=SimpleNamespace(WorldInfo=world,bKismetEnabledCinematicMode=False))
        self.sender = SimpleNamespace(WorldInfo=world,_get_address=lambda:70,ClientMessage=Mock(),
                                      Pawn=SimpleNamespace(bIsAwaitingRespawn=False),
                                      PlayerReplicationInfo=SimpleNamespace(InjuredState=0,InjuredDeadState=0),
                                      bKismetEnabledCinematicMode=False)
        self.snapshot = ((10,20,30,40,50),(60,70,80),(1.,2.,3.))
        self.identity = self.enterContext(patch.object(rt.hosting,"_identity",
                                                     return_value=((10,30,50,90,110,120),True)))
        self.enterContext(patch.object(rt.guest_teleport,"_check",return_value=self.snapshot))
        self.guest_role = self.enterContext(patch.object(rt.bl2_sdk,"role",return_value="host"))
        self.scan = self.enterContext(patch.object(rt.teleport,"guest_points",return_value=(object(),)))
        self.finish = self.enterContext(patch.object(self.app.guest_tp,"finish"))
        self.addCleanup(self.app.close,2)
        self.assertTrue(self.send("party_tp",True).party_tp)

    def test_only_side_and_hidden_requests_need_the_extra_sources(self):
        self.guest_chat()
        for text in ("!tp side","!tp hidden","!tp go"):
            with self.subTest(command=text):
                self.app.guest_tp._last.clear()
                self.app.guest_tp._next = 0.
                self.guest_scan(text)
                self.assertEqual(self.scan.call_args.kwargs,{} if text=="!tp go" else {"sources":text.split()[1]})
                self.app.service_guests(self.get_pc)

    def test_team_roster_is_independent_of_map_scan(self):
        self.guest_chat()
        job,points = self.guest_scan("! tp team")
        self.assertEqual(job.action,"team")
        self.assertEqual(points,())
        self.scan.assert_not_called()

    def guest_scan(self,text="!tp list"):
        self.assertTrue(self.app.guest_command(self.get_pc,self.sender,text))
        until = monotonic()+2
        while monotonic()<until:
            with self.app._lock:
                if not self.app._busy and self.app._guest_result is not None:
                    return self.app._guest_result
            sleep(.002)
        self.fail("Scansione dell’ospite non completata.")

    def permanent_guest_chat(self):
        # Drive Hosting.verify with explicit status requests at each map phase.
        self.app._next_tick = monotonic()+120.
        self.guest_chat()
        self.assertTrue(self.send("hosting",True).hosting)

    def test_party_tp_keeps_only_opt_in_across_verified_host_travel(self):
        self.permanent_guest_chat()
        job,_ = self.guest_scan()
        self.app.guest_tp._lists[job.guest] = rt.guest_teleport._Page(
            monotonic()+35.,job.host,{1:("old",)},"list",1,1)
        self.info.return_value = ("waiting","")
        waiting = self.send("status")
        self.assertTrue(waiting.party_tp and waiting.hosting)
        self.assertFalse(self.app.guest_command(self.get_pc,self.sender,"!tp"))
        deadline = self.app._hosting.waiting_until
        self.host()
        stamp = self.identity.return_value[0]
        self.identity.return_value = stamp,False
        self.assertTrue(self.send("status").party_tp)
        self.assertEqual(self.app._hosting.waiting_until,deadline)
        self.assertFalse(self.app.guest_command(self.get_pc,self.sender,"!tp"))
        self.identity.return_value = stamp,True
        self.assertTrue(self.send("status").party_tp)
        self.app.service_guests(self.get_pc)
        self.finish.assert_not_called()
        self.assertTrue(self.app.guest_command(self.get_pc,self.sender,"!tp 1"))
        self.assertIn(rt.guest_teleport._REPLIES["selection"],self.sender.ClientMessage.call_args.args[0])
        self.assertFalse(self.app.guest_tp._lists)
        self.scan.assert_called_once()

    def test_party_tp_fresh_requests_after_travel_use_a_new_session(self):
        self.permanent_guest_chat()
        old,_ = self.guest_scan()
        self.info.return_value = ("waiting","")
        self.assertTrue(self.send("status").party_tp)
        self.app.service_guests(self.get_pc)
        self.finish.assert_not_called()
        self.host()
        self.assertTrue(self.send("status").party_tp)
        fresh,points = self.guest_scan()
        self.assertIsNot(old.session,fresh.session)
        self.app.service_guests(self.get_pc)
        self.finish.assert_called_once_with(self.get_pc,fresh,points)

    def test_party_tp_cannot_resume_after_ownership_change_even_if_addresses_match(self):
        self.permanent_guest_chat()
        self.info.return_value = ("waiting","")
        self.assertTrue(self.send("status").party_tp)
        self.host()
        stamp = self.identity.return_value[0]
        self.identity.return_value = (*stamp[:-1],999),True
        result = self.send("status")
        self.assertFalse(result.ok or result.hosting or result.party_tp)
        self.identity.return_value = stamp,True
        self.assertFalse(self.send("status").party_tp)

    def test_party_tp_cannot_return_after_wait_deadline_even_if_next_poll_is_ready(self):
        self.permanent_guest_chat()
        self.info.return_value = ("waiting","")
        self.assertTrue(self.send("status").party_tp)
        self.host()
        with patch.object(rt,"monotonic",return_value=self.app._hosting.waiting_until+1):
            self.assertFalse(self.send("status").party_tp)
        self.assertFalse(self.send("status").party_tp)

    def test_party_tp_wait_cannot_outlive_disable_stop_or_session_loss(self):
        self.permanent_guest_chat()
        for reason in ("party_tp","hosting","stop","guest","probe"):
            with self.subTest(reason=reason):
                if self.app._hosting is None:
                    self.assertTrue(self.send("hosting",True).hosting)
                self.assertTrue(self.send("party_tp",True).party_tp)
                self.info.return_value = ("waiting","")
                self.assertTrue(self.send("status").party_tp)
                if reason=="probe":
                    with patch.object(self.probe,"return_value",dict(self.game,pid=0)):
                        self.assertFalse(self.send("status").party_tp)
                elif reason=="guest":
                    self.info.return_value = ("guest","Maya")
                    self.assertFalse(self.send("status").party_tp)
                else:
                    self.assertFalse(self.send(reason,None if reason=="stop" else False).party_tp)
                self.host()
                self.assertFalse(self.send("status").party_tp)
                self.assertFalse(self.app.guest_command(self.get_pc,self.sender,"!tp"))

    def test_party_tp_without_permanent_host_loses_opt_in_on_waiting(self):
        self.guest_chat()
        self.info.return_value = ("waiting","")
        self.assertFalse(self.send("status").party_tp)
        self.host()
        self.assertFalse(self.send("status").party_tp)

    def test_guest_chat_scans_on_worker_and_delivers_once_on_game_thread(self):
        self.guest_chat()
        threads = []
        self.scan.side_effect = lambda *_: threads.append(get_ident()) or self.scan.return_value
        self.finish.side_effect = lambda *_: threads.append(get_ident())
        self.assertFalse(self.app.guest_command(self.get_pc,self.sender,"ciao"))
        self.get_pc.assert_not_called()
        job,points = self.guest_scan()
        self.assertEqual(threads,[self.app._worker.ident])
        self.scan.assert_called_once_with(dict(self.game,role="host"),*self.snapshot)
        self.assertEqual(job.action,"list")
        self.assertIs(points,self.scan.return_value)
        self.assertEqual(self.app.drain(),())
        self.finish.assert_not_called()
        self.app.service_guests(self.get_pc)
        self.app.service_guests(self.get_pc)
        self.finish.assert_called_once_with(self.get_pc,job,points)
        self.assertEqual(threads,[self.app._worker.ident,get_ident()])
        self.assertEqual(self.core.changes,[])

    def test_marker_continuation_reuses_points_until_final_worker_check(self):
        self.guest_chat()
        job,points = self.guest_scan("!tp go")
        search = rt.guest_teleport._Search((),(80.,40.),job.origin,cursor=8)
        pending = replace(job,search=search)
        verify = replace(job,search=replace(search,proposal=(500.,400.,80.),rescans=1))
        self.finish.side_effect = [pending,verify,None]
        self.app.service_guests(self.get_pc)
        self.assertEqual(self.app._guest_result,(pending,points))
        self.assertEqual(self.scan.call_count,1)
        fresh = self.scan.return_value = (object(),)
        self.app.service_guests(self.get_pc)
        until = monotonic()+2.
        while self.app._busy and monotonic()<until:
            sleep(.002)
        self.assertEqual(self.scan.call_count,2)
        self.app.service_guests(self.get_pc)
        self.app.service_guests(self.get_pc)
        self.assertEqual(self.finish.call_count,3)
        self.finish.assert_called_with(self.get_pc,verify,fresh)
        self.assertIsNone(self.app._guest_result)

    def test_finished_guest_scan_survives_a_briefly_busy_host(self):
        self.guest_chat()
        job,points = self.guest_scan()
        with patch.object(self.app,"_busy","status"):
            self.app.service_guests(self.get_pc)
            self.finish.assert_not_called()
        self.app.service_guests(self.get_pc)
        self.app.service_guests(self.get_pc)
        self.finish.assert_called_once_with(self.get_pc,job,points)

    def test_guest_scan_rechecks_host_and_drops_pending_reply_on_role_loss(self):
        self.guest_chat()
        self.guest_role.return_value = "guest"
        # An unverified scan must not look like a successful one with no
        # map destinations. A valid empty result still permits joining allies.
        self.assertIsNone(self.guest_scan()[1])
        self.scan.assert_not_called()
        self.info.return_value = ("guest","Maya")
        self.assertFalse(self.send("status").party_tp)
        self.app.service_guests(self.get_pc)
        self.finish.assert_not_called()

    def test_party_tp_off_and_on_cannot_revive_a_previous_request(self):
        self.guest_chat()
        self.guest_scan()
        self.assertFalse(self.send("party_tp",False).party_tp)
        self.assertFalse(self.app.guest_command(self.get_pc,self.sender,"!tp"))
        self.assertTrue(self.send("party_tp",True).party_tp)
        self.app.service_guests(self.get_pc)
        self.finish.assert_not_called()
        job,points = self.guest_scan()
        self.app.service_guests(self.get_pc)
        self.finish.assert_called_once_with(self.get_pc,job,points)

    def test_global_stop_discards_inflight_guest_scan(self):
        self.guest_chat()
        started,release = Event(),Event()
        def blocked(*args):
            started.set()
            release.wait(3)
            return self.scan.return_value
        self.scan.side_effect = blocked
        try:
            self.assertTrue(self.app.guest_command(self.get_pc,self.sender,"!tp go"))
            self.assertTrue(started.wait(2))
            self.assertTrue(self.app.request("stop"))
            self.assertFalse(self.app.guest_command(self.get_pc,self.sender,"!tp"))
        finally:
            release.set()
        self.assertFalse(self.wait("stop").party_tp)
        self.app.service_guests(self.get_pc)
        self.finish.assert_not_called()
        self.scan.assert_called_once()

    def test_only_publish_the_collectors_live_host_or_solo_identity(self):
        pc = Mock()
        self.app._containers = Mock()
        self.core.collection_identity = (100,110,120,130)
        self.send("status")
        self.app.service_loot(pc)
        self.app._containers.update.assert_called_once_with(pc,self.core.collection_identity)
        self.info.return_value = ("guest","Maya")
        self.send("status")
        self.app.service_loot(pc)
        self.app._containers.update.assert_called_with(pc,None)

    def test_idle_cleanup_is_periodic_and_defers_during_worker_actions(self):
        app = self.app
        drops = app._enemy_drops = Mock()
        boxes = app._containers = Mock()
        app._next_credit = {"expired":12.,"current":15.}
        app._role = "host"
        app._drop_rules = rules = ((1,2,3,4),2,{"stock"},set())
        pc = Mock()
        with patch.object(rt,"monotonic",return_value=12.) as clock:
            app.service_loot(pc)
            self.assertEqual(app._next_credit,{"current":15.})
            clock.return_value = 15.999
            app.service_loot(pc)
            clock.return_value = 16.
            with patch.object(app,"_busy","farm"):
                app.service_loot(pc)
            drops.prune.assert_called_once_with(rules)
            boxes.prune.assert_called_once_with(12.)
            app._drop_rules = None
            app.service_loot(pc)
            drops.prune.assert_called_with(None)
            self.assertEqual(drops.prune.call_count,2)
            self.assertFalse(app._next_credit)
            pc.assert_not_called()

    def test_drops_work_without_collection_but_stop_on_host_loss(self):
        pc,sdk,pawn = Mock(),object(),object()
        self.app._enemy_drops = drops = Mock()
        self.core.enemy_drop_rules = rules = ((100,110,120,130),3,{"stock"},set())
        self.send("status")
        self.assertIsNone(self.core.collection_identity)
        self.app.prepare_drops(pawn,pc,sdk)
        drops.before.assert_called_once_with(pawn,pc.return_value,sdk,rules)
        self.app.finish_drops(pawn,pc,sdk)
        drops.after.assert_called_once_with(pawn,pc.return_value,sdk,rules)
        pc.side_effect = ValueError("loading")
        with self.assertRaises(ValueError):
            self.app.finish_drops(pawn,pc,sdk)
        drops.after.assert_called_with(pawn)
        self.info.return_value = ("guest","Maya")
        self.send("status")
        self.app.prepare_drops(pawn,pc,sdk)
        drops.before.assert_called_once()
        self.app.finish_drops(pawn,pc,sdk)
        drops.after.assert_called_with(pawn,None,sdk,None)

    def test_only_local_build_and_typed_requests(self):
        for action,value in (("inject",None),("farm",True),("missions",1),("gate",None),
                             ("dialog_skip",1),("dialog_skip",None),("dialog_skip","on"),
                             ("party_tp",1),("party_tp",None),("party_tp","on"),
                             ("commands_only",1),("commands_only",None),("commands_only","on"),
                             ("voice_muted",1),("voice_muted",None),("voice_muted","on"),
                             ("rank50",1),("rank50",None),("rank50","on"),
                             ("jump",None),("robot",{}),("back","x"),("choose","quest"),
                             ("confirm_exit",2),("status",1),("stop_escape",None)):
            self.assertFalse(self.app.request(action,value))
        self.probe.assert_not_called()
        for fields in ({"pid":os.getpid()+1},{"build":"stale"},{"folder":""},{"status":"installed"}):
            self.probe.return_value = {**self.game,**fields}
            self.assertFalse(self.send("farm",rt.engine.FarmSettings()).ok)
        self.info.assert_not_called()
        self.assertEqual(self.core.changes,[])

    def test_guest_after_status_cannot_activate_any_mod(self):
        self.assertEqual(self.send("status").character,"Gaige")
        self.info.return_value = ("guest","Maya")
        for action,value in (("farm",rt.engine.FarmSettings()),("gate",True),("robot",None),
                             ("dialog_skip",True),("party_tp",True),("commands_only",True),("voice_muted",True),
                             ("robot",rt.deathtrap.Tuning(100,100,10)),("hosting",True),("fifth",True),
                             ("rank50",True),("missions",True),("back",None),("ghost",None),("narrow",None),
                             ("exit",None),("exit_key",True),("confirm_exit","1"),("quests",None)):
            with self.subTest(action=action):
                result = self.send(action,value)
                self.assertFalse(result.ok)
                self.assertEqual(result.role,"guest")
        self.assertEqual(self.core.changes,[])
        for guard in (self.ghost,self.narrow,self.apply,self.preview,self.travel,self.backup,self.menu):
            guard.assert_not_called()

    def test_guest_cannot_scan_or_reuse_a_host_destination_from_f7_f8_or_map_t(self):
        point = rt.teleport.Point("k",(1,2,3),"Uscita","Porta",42,True,"ok",(1,2,4))
        self.core.travel.inspect.return_value = rt.teleport.View("Punti",(0,0,0),(point,),True)
        # F7 and the shortcuts use quick_travel. The F8 list and T use travel.
        for action in ("quick_travel","travel"):
            with self.subTest(action=action):
                self.host()
                selected = self.send(action).travel.points[0]
                self.core.travel.inspect.reset_mock()
                self.info.return_value = ("guest","Maya")
                for name,value in (("jump",selected),("back",None),(action,None)):
                    result = self.send(name,value)
                    self.assertFalse(result.ok)
                    self.assertEqual(result.role,"guest")
                    self.assertIsNone(result.travel)
                self.host()
                self.assertFalse(self.send("jump",selected).ok)
                self.core.travel.inspect.assert_not_called()
        self.assertEqual(self.core.changes,[])

    def test_farm_and_gate_delegate_to_one_worker_and_stop(self):
        values = rt.engine.FarmSettings(2,3,True,False,True)
        self.assertTrue(self.send("farm",values).farm)
        self.assertTrue(self.core.tick.wait(2))
        self.assertFalse(self.send("gate",True).ok)
        self.host()
        self.assertTrue(self.send("gate",True).gate)
        self.assertFalse(self.send("gate",False).gate)
        self.assertFalse(self.send("farm").farm)
        self.assertEqual(self.core.changes,[("farm",values),("gate",True),("gate",False),("farm",None)])
        self.assertTrue(self.send("stop").ok)
        self.assertTrue(self.core.stopped.is_set())
        self.assertEqual(len(self.core.threads),1)
        self.assertNotIn(get_ident(),self.core.threads)

    def robot_host(self):
        self.app._next_tick = monotonic()+120.
        stamp = (10,30,50,90,110,120)
        self.enterContext(patch.object(rt.hosting,"_identity",return_value=(stamp,True)))
        def enable(session=stamp[:4]):
            self.assertTrue(self.app.request("robot",rt.deathtrap.SERVER_TUNING,server_session=session))
            return self.wait("robot")
        return enable

    def test_server_robot_accepts_only_the_verified_host_preset(self):
        enable = self.robot_host()
        dt = rt.deathtrap
        self.assertEqual(dt.SERVER_TUNING.values(),(50.,45.,1560.))
        for target in (None,True,dt.DEFAULT,dt.Tuning(2,3,13),dt.Tuning(100,100,10)):
            self.assertFalse(self.app.request("robot",target,server_session=(10,30,50,90)))
        self.assertFalse(enable().ok)
        self.assertTrue(self.send("hosting",True).hosting)
        self.assertFalse(enable((1,2,3,4)).ok)
        self.apply.assert_not_called()
        self.apply.return_value = dt.State(dt.SERVER_TUNING,"ok","b",(1,2,3,4))
        self.assertEqual(enable().robot,dt.Tuning(5,10,13))
        self.apply.assert_called_once_with("fixture",dt.SERVER_TUNING,"a")
        self.robot.return_value = dt.State(dt.SERVER_TUNING,"ok","new",(1,2,3,4)),"",True
        self.assertTrue(enable().ok)
        self.assertEqual(self.apply.call_count,1)
        self.apply.return_value = dt.State(dt.DEFAULT,"ok","c")
        self.assertTrue(self.send("stop").ok)
        self.apply.assert_called_with("fixture",dt.DEFAULT,"new")

    def test_server_robot_does_not_adopt_a_replaced_class_on_travel(self):
        enable = self.robot_host()
        self.assertTrue(self.send("hosting",True).hosting)
        dt = rt.deathtrap
        self.apply.return_value = dt.State(dt.SERVER_TUNING,"ok","b",(1,2,3,4))
        self.assertTrue(enable().ok)
        self.robot.return_value = dt.State(dt.SERVER_TUNING,"ok","new",(1,2,5,6)),"",True
        self.assertTrue(enable().ok)
        self.assertTrue(self.send("stop").ok)
        self.apply.assert_called_once_with("fixture",dt.SERVER_TUNING,"a")

    def test_server_robot_waits_for_gaige_and_preserves_manual_tuning(self):
        enable = self.robot_host()
        self.assertTrue(self.send("hosting",True).hosting)
        dt = rt.deathtrap
        self.robot.return_value = dt.State(None,rt.live.NO_GAIGE),"",False
        reply = enable()
        self.assertTrue(reply.ok and reply.hosting)
        self.assertIsNone(reply.robot)
        self.robot.return_value = dt.State(None,"File incompatibile"),"",False
        self.assertFalse(enable().ok)
        custom = dt.Tuning(7,9,15)
        self.robot.return_value = dt.State(custom,"ok","custom"),"",True
        reply = enable()
        self.assertEqual(reply.robot,custom)
        self.assertFalse(reply.ok)
        self.assertTrue(self.send("stop").ok)
        self.apply.assert_not_called()

    def test_tuning_reset_and_verified_rollback_on_close(self):
        choice = rt.deathtrap.Tuning(100,50,12)
        default = rt.deathtrap.DEFAULT
        def apply(folder,value,digest):
            state = rt.deathtrap.State(value,"ok",digest+"x")
            self.robot.return_value = (state,"",True)
            return state
        self.apply.side_effect = apply
        self.assertEqual(self.send("robot",choice).robot,choice)
        self.apply.assert_called_once_with("fixture",choice,"a")
        self.assertEqual(self.send("robot").robot,default)
        self.apply.assert_called_with("fixture",default,"ax")
        self.send("robot",choice)
        self.assertTrue(self.app.close(timeout=2))
        self.apply.assert_called_with("fixture",default,"axxx")
        self.assertTrue(self.core.stopped.is_set())

    def test_unknown_robot_or_new_session_prevents_write(self):
        self.robot.return_value = rt.deathtrap.State(None,"Non disponibile"),"",False
        self.assertFalse(self.send("robot",rt.deathtrap.Tuning(2,2,10)).ok)
        self.apply.assert_not_called()
        self.robot.return_value = rt.deathtrap.State(rt.deathtrap.DEFAULT,"ok","old"),"",True
        self.apply.return_value = rt.deathtrap.State(rt.deathtrap.Tuning(2,2,10),"ok","new")
        self.send("robot",self.apply.return_value.tuning)
        self.probe.return_value = {**self.game,"pid":os.getpid()+1}
        self.assertFalse(self.send("stop").ok)
        self.assertEqual(self.apply.call_count,1)

    def test_travel_selection_and_return_only_use_verified_points(self):
        point = rt.teleport.Point("k",(1,2,3),"Uscita","Porta",42,True,"ok",(1,2,4))
        other = replace(point,key="b",allowed=False)
        self.core.travel.inspect.return_value = rt.teleport.View("Punti",(0,0,0),(point,other),True)
        self.assertFalse(self.send("jump",point).ok)
        self.send("travel")
        self.assertFalse(self.send("jump",replace(point)).ok)
        self.send("travel")
        self.assertFalse(self.send("jump",other).ok)
        stored = self.send("travel").travel.points[0]
        self.assertTrue(self.send("jump",stored).ok)
        self.assertTrue(self.send("back").ok)
        self.assertEqual(self.core.changes,[("jump",point),("jump",None)])

    def test_quick_travel_does_not_move_until_same_verified_point_is_requested(self):
        point = rt.teleport.Point("k",(1,2,3),"Rombo","Area",42,True,"ok",(1,2,4))
        self.core.travel.inspect.return_value = rt.teleport.View("Punti",(0,0,0),(point,))
        result = self.send("quick_travel")
        self.assertEqual(result.travel.points,(point,))
        self.assertFalse(self.core.changes)
        self.assertTrue(self.send("jump",result.travel.points[0]).ok)
        self.assertEqual(self.core.changes,[("jump",point)])

    def test_mission_must_be_offered_and_selected_then_can_cancel(self):
        quest = rt.bl2_sdk.Quest("a","A","B",10,False,42,True)
        unavailable = replace(quest,key="b",dialog=False)
        self.menu.return_value = rt.bl2_sdk.Menu((quest,unavailable),"Offerte")
        self.assertFalse(self.send("choose",quest).ok)
        self.send("quests")
        self.assertFalse(self.send("choose",unavailable).ok)
        stored = self.send("quests").quests.quests[0]
        self.assertTrue(self.send("choose",stored).single)
        self.assertFalse(self.send("missions",False).single)
        self.assertTrue(self.send("missions",True).missions)
        self.assertFalse(self.send("missions",False).missions)
        self.assertEqual(self.core.changes,[("choose",quest),("missions",True),("missions",False)])
        self.remote.accept.assert_not_called()

    def remote_offer(self):
        quest = rt.bl2_sdk.Quest("a","A","Bacheca",2500,False,42,False)
        self.menu.return_value = rt.bl2_sdk.Menu((quest,),"Offerte")
        self.ticket = self.remote.Ticket(quest,("map",1,2,3,4),5,"WillowInteractiveObject",
                                         6,(11,13,14,16,42))
        self.remote.prepare.side_effect = None
        self.remote.prepare.return_value = self.ticket
        self.remote.accept.return_value = None
        self.remote.confirmed.return_value = True
        self.get_pc = Mock(return_value=object())
        self.sdk = object()
        return quest

    def service_offer(self):
        until = monotonic()+2
        while monotonic()<until:
            self.app.service_quest(self.get_pc,self.sdk)
            if self.remote.accept.called:
                return
            sleep(.002)
        self.fail("Nessuna richiesta di accettazione sul thread principale.")

    def test_remote_requires_exact_offer_and_role_before_preparing(self):
        quest = self.remote_offer()
        self.assertFalse(self.send("choose",quest).ok)
        stored = self.send("quests").quests.quests[0]
        self.app.service_quest(self.get_pc,self.sdk)
        self.assertFalse(self.send("choose",replace(stored)).ok)
        self.host()
        stored = self.send("quests").quests.quests[0]
        self.info.return_value = ("guest","Maya")
        self.assertFalse(self.send("choose",stored).ok)
        self.app.service_quest(self.get_pc,self.sdk)
        self.remote.prepare.assert_not_called()
        self.backup.assert_not_called()
        self.get_pc.assert_not_called()
        self.remote.accept.assert_not_called()
        self.remote.confirmed.assert_not_called()
        self.assertEqual(self.core.changes,[])

    def test_remote_main_thread_accepts_once_then_worker_checks_journal(self):
        self.host()
        quest = self.remote_offer()
        events = []
        backed_up = Event()
        def prepare(data,selection):
            events.append(("prepare",get_ident()))
            return self.ticket
        def backup():
            events.append(("backup",get_ident()))
            backed_up.set()
            return "synthetic backup"
        def accept(data,ticket,pc,sdk):
            events.append(("accept",get_ident()))
        def confirm(data,ticket):
            events.append(("confirm",get_ident()))
            return self.remote.confirmed.call_count>=2
        self.remote.prepare.side_effect = prepare
        self.backup.side_effect = backup
        self.remote.accept.side_effect = accept
        self.remote.confirmed.side_effect = confirm
        stored = self.send("quests").quests.quests[0]
        self.assertIs(stored,quest)
        self.backup.assert_not_called()
        self.assertTrue(self.app.request("choose",stored))
        self.assertTrue(backed_up.wait(2))
        self.remote.accept.assert_not_called()
        self.remote.confirmed.assert_not_called()
        self.assertFalse(self.app.request("choose",stored))
        self.service_offer()
        self.app.service_quest(self.get_pc,self.sdk)
        result = self.wait("choose")
        self.assertTrue(result.ok,result.message)
        self.app.service_quest(self.get_pc,self.sdk)
        self.assertEqual([name for name,_ in events],["prepare","backup","accept","confirm","confirm"])
        self.assertEqual(events[2][1],get_ident())
        self.assertEqual({tid for name,tid in events if name!="accept"},self.core.threads)
        self.assertNotIn(get_ident(),self.core.threads)
        self.assertIs(self.remote.prepare.call_args.args[1],quest)
        self.get_pc.assert_called_once_with()
        self.remote.accept.assert_called_once()
        data,ticket,pc,sdk = self.remote.accept.call_args.args
        self.assertEqual(data["role"],"host")
        self.assertIs(ticket,self.ticket)
        self.assertIs(pc,self.get_pc.return_value)
        self.assertIs(sdk,self.sdk)
        self.assertIs(self.remote.confirmed.call_args.args[1],self.ticket)
        self.assertEqual(self.core.changes,[])
        self.assertFalse(self.send("choose",stored).ok)
        self.remote.accept.assert_called_once()

    def test_remote_backup_failure_blocks_handoff(self):
        self.remote_offer()
        self.backup.side_effect = OSError("Backup non disponibile.")
        stored = self.send("quests").quests.quests[0]
        self.assertFalse(self.send("choose",stored).ok)
        self.app.service_quest(self.get_pc,self.sdk)
        self.remote.prepare.assert_called_once()
        self.backup.assert_called_once_with()
        self.get_pc.assert_not_called()
        self.remote.accept.assert_not_called()
        self.remote.confirmed.assert_not_called()

    def test_remote_does_not_run_while_dialog_automation_is_active(self):
        self.remote_offer()
        self.assertTrue(self.send("missions",True).missions)
        stored = self.send("quests").quests.quests[0]
        self.assertFalse(self.send("choose",stored).ok)
        self.app.service_quest(self.get_pc,self.sdk)
        self.remote.prepare.assert_not_called()
        self.backup.assert_not_called()
        self.remote.accept.assert_not_called()

    def test_remote_not_confirmed_before_deadline_reports_failure_without_replaying(self):
        self.remote_offer()
        stored = self.send("quests").quests.quests[0]
        elapsed = 0.
        def missing(data,ticket):
            nonlocal elapsed
            elapsed = 10.
            return False
        self.remote.confirmed.side_effect = missing
        with patch.object(rt,"monotonic",side_effect=lambda: monotonic()+elapsed):
            self.assertTrue(self.app.request("choose",stored))
            self.service_offer()
            result = self.wait("choose")
        self.assertFalse(result.ok)
        self.assertIn("diario",result.message.lower())
        self.app.service_quest(self.get_pc,self.sdk)
        self.remote.confirmed.assert_called_once()
        self.remote.accept.assert_called_once()

    def test_remote_global_stop_discards_unserviced_handoff(self):
        self.remote_offer()
        prepared = Event()
        self.backup.side_effect = lambda: prepared.set() or "synthetic backup"
        stored = self.send("quests").quests.quests[0]
        self.assertTrue(self.app.request("choose",stored))
        self.assertTrue(prepared.wait(2))
        self.assertTrue(self.app.request("stop"))
        self.app.service_quest(self.get_pc,self.sdk)
        self.assertTrue(self.wait("stop").ok)
        self.app.service_quest(self.get_pc,self.sdk)
        self.get_pc.assert_not_called()
        self.remote.accept.assert_not_called()
        self.remote.confirmed.assert_not_called()
        self.assertEqual(self.core.changes,[])

    def test_remote_rejection_is_reported_without_retry_or_dialog(self):
        self.remote_offer()
        self.remote.accept.side_effect = rt.PatchError("Offerta cambiata.")
        stored = self.send("quests").quests.quests[0]
        self.assertTrue(self.app.request("choose",stored))
        self.service_offer()
        self.assertFalse(self.wait("choose").ok)
        self.app.service_quest(self.get_pc,self.sdk)
        self.remote.accept.assert_called_once()
        self.remote.confirmed.assert_not_called()
        self.assertEqual(self.core.changes,[])

    def test_ghost_keeps_monitoring_on_same_thread_and_allows_stop(self):
        def flight(folder,stop,pid,on_active):
            self.core.tick.clear()
            on_active()
            while not stop.wait(.025):
                pass
        self.ghost.side_effect = flight
        self.send("farm",rt.engine.FarmSettings())
        self.assertEqual(self.send("ghost").escape,"ghost")
        self.assertFalse(self.app.request("back"))
        self.assertTrue(self.core.tick.wait(2.5))
        self.assertEqual(self.send("stop_escape").escape,"")
        self.assertTrue(self.send("status").farm)
        self.assertEqual(len(self.core.threads),1)

    def test_narrow_can_be_interrupted_by_global_stop(self):
        def narrow(folder,stop,pid):
            stop.wait(10)
        self.narrow.side_effect = narrow
        self.assertEqual(self.send("narrow").escape,"narrow")
        self.assertTrue(self.send("stop").ok)
        self.assertTrue(self.core.stopped.is_set())
        self.assertFalse(self.app.request("stop_escape"))

    def test_close_cancels_pending_work_and_does_not_block_sdk(self):
        started = Event()
        release = Event()
        def delayed():
            started.set()
            release.wait(2)
            return self.game
        self.probe.side_effect = delayed
        self.assertTrue(self.app.request("farm",rt.engine.FarmSettings()))
        self.assertTrue(started.wait(1))
        self.assertFalse(self.app.request("status"))
        self.assertFalse(self.app.close(timeout=0))
        release.set()
        self.assertTrue(self.app.close(timeout=2))
        self.assertEqual(self.core.changes,[])
        self.assertTrue(self.core.stopped.is_set())

    def test_exit_confirmation_is_one_time_fresh_and_bound_to_the_same_group(self):
        self.host()
        token = self.send("exit").ticket
        self.assertTrue(token)
        self.travel.assert_not_called()
        self.preview.return_value = "Altra uscita",object()
        self.assertFalse(self.send("confirm_exit",token).ok)
        self.travel.assert_not_called()
        token = self.send("exit").ticket
        with patch.object(rt,"_EXIT_TIME",-1):
            self.assertFalse(self.send("confirm_exit",token).ok)
        self.travel.assert_not_called()
        token = self.send("exit").ticket
        self.assertTrue(self.send("confirm_exit",token).ok)
        self.assertFalse(self.send("confirm_exit",token).ok)
        self.travel.assert_called_once()

    def test_e_requires_separate_opt_in_and_verified_host(self):
        self.host()
        self.assertFalse(self.app.intercept_exit(123)[0])
        self.assertTrue(self.send("exit_key",True).exit_key)
        before = monotonic()
        self.assertFalse(self.app.request("assist_exit"))
        self.assertTrue(self.app.intercept_exit(123)[0])
        self.assertTrue(self.wait("assist_exit").ok)
        self.assist.assert_called_once()
        data,ticket,_,when,arm = self.assist.call_args.args
        self.assertEqual(arm,self.app._fast_travel.arm)
        self.assertIs(ticket,self.capture.return_value)
        self.assertEqual(data["role"],"host")
        self.assertGreaterEqual(when,before)
        self.info.return_value = ("guest","Maya")
        self.assertFalse(self.send("status").exit_key)
        self.assertFalse(self.app.intercept_exit(123)[0])
        self.capture.assert_called_once()
        self.assertFalse(self.send("exit_key",True).ok)
        self.assist.assert_called_once()

    def test_no_second_attempt_when_game_receives_the_assisted_use(self):
        self.host()
        self.send("missions",True)
        self.send("exit_key",True)
        def reenter(*args):
            self.assertEqual(self.app.intercept_exit(123),(False,""))
            return "OK"
        self.assist.side_effect = reenter
        self.assertEqual(self.app.intercept_exit(123),(True,""))
        self.assertTrue(self.wait("assist_exit").ok)
        self.assist.assert_called_once()
        self.capture.assert_called_once()

    def test_exit_with_no_guest_menu_passes_physical_e_and_monitors_countdown(self):
        self.host()
        self.send("exit_key",True)
        self.capture.return_value = SimpleNamespace(menus=())
        self.assertEqual(self.app.intercept_exit(123),(False,""))
        self.assertTrue(self.wait("assist_exit").ok)
        self.assist.assert_called_once()
        self.assertEqual(self.assist.call_args.args[-1],self.app._fast_travel.arm)

    def test_ordinary_interaction_and_invalid_exit_pass_through(self):
        self.host()
        self.send("exit_key",True)
        self.capture.return_value = None
        self.assertEqual(self.app.intercept_exit(123),(False,""))
        self.capture.side_effect = rt.PatchError("Scambio")
        self.assertEqual(self.app.intercept_exit(123),(False,"Scambio"))
        self.core.single_active = True
        self.assertEqual(self.app.intercept_exit(123),(False,""))
        self.assist.assert_not_called()

    def station_hooks(self):
        self.selection = (0x11000,0x22000,2,0x33000)
        self.station_ticket = SimpleNamespace(menus=((1,2),))
        def hook(name,value=None):
            return self.enterContext(patch.object(rt.party_exit,name,return_value=value))
        self.prepare_station = hook("prepare_station",self.station_ticket)
        self.watch_station = hook("watch_station","Caricamento rilevato.")
        self.restore_station = hook("restore_station")
        # Stop any blocked watcher before the mocks are removed on failure.
        self.addCleanup(self.app.close,2)
        self.host()

    def assert_station_restored(self):
        self.restore_station.assert_called_once()
        data,ticket = self.restore_station.call_args.args
        self.assertIs(ticket,self.station_ticket)
        self.assertEqual((data["role"],data["pid"],data["folder"]),("host",os.getpid(),"fixture"))
        self.assertFalse(self.assist.called or self.capture.called or self.travel.called)

    def test_station_only_from_native_confirmation_and_opted_in_host(self):
        self.station_hooks()
        self.assertFalse(self.app.request("station_exit"))
        self.assertFalse(self.app.request("station_exit",self.station_ticket))
        self.assertEqual(self.send("status").role,"host")
        self.assertFalse(self.app.intercept_station(*self.selection)[0])
        self.assertTrue(self.send("exit_key",True).exit_key)
        self.core.single_active = True
        self.assertFalse(self.app.intercept_station(*self.selection)[0])
        self.core.single_active = False
        self.info.return_value = ("guest","Maya")
        self.assertFalse(self.send("status").exit_key)
        self.assertFalse(self.app.intercept_station(*self.selection)[0])
        self.host()
        self.assertTrue(self.send("exit_key",True).exit_key)
        self.probe.return_value = {**self.game,"pid":os.getpid()+1}
        self.assertFalse(self.app.intercept_station(*self.selection)[0])
        self.prepare_station.assert_not_called()
        self.watch_station.assert_not_called()
        self.restore_station.assert_not_called()

    def test_station_prepares_on_caller_and_watches_one_native_countdown_on_worker(self):
        self.station_hooks()
        self.send("exit_key",True)
        events = []
        def prepare(data,*selection):
            events.append(("prepare",get_ident()))
            return self.station_ticket
        def watch(data,ticket,stop,on_countdown):
            events.append(("watch",get_ident()))
            return "Caricamento rilevato."
        self.prepare_station.side_effect = prepare
        self.watch_station.side_effect = watch
        self.restore_station.side_effect = lambda *_: events.append(("restore",get_ident()))
        self.assertEqual(self.app.intercept_station(*self.selection),(True,""))
        result = self.wait("station_exit")
        self.assertTrue(result.ok,result.message)
        self.assertEqual(result.message,"Caricamento rilevato.")
        self.assertEqual([name for name,_ in events],["prepare","watch","restore"])
        self.assertEqual(events[0][1],get_ident())
        self.assertNotEqual(events[1][1],get_ident())
        self.prepare_station.assert_called_once()
        data,*selection = self.prepare_station.call_args.args
        self.assertEqual(data["role"],"host")
        self.assertEqual(tuple(selection),self.selection)
        self.watch_station.assert_called_once()
        data,ticket,stop,arm = self.watch_station.call_args.args
        self.assertIs(ticket,self.station_ticket)
        self.assertIs(stop,self.app._interrupt)
        self.assertEqual(arm,self.app._fast_travel.arm)
        self.assert_station_restored()

    def test_station_preflight_failure_releases_busy_slot_and_never_arms(self):
        self.station_hooks()
        self.send("exit_key",True)
        self.prepare_station.side_effect = rt.PatchError("Scambio in corso.")
        self.assertEqual(self.app.intercept_station(*self.selection),(False,"Scambio in corso."))
        self.assertTrue(self.send("status").ok)
        self.watch_station.assert_not_called()
        self.restore_station.assert_not_called()

    def test_station_watch_exception_restores_once_without_replay(self):
        self.station_hooks()
        self.send("exit_key",True)
        self.watch_station.side_effect = rt.PatchError("Gruppo cambiato.")
        self.assertTrue(self.app.intercept_station(*self.selection)[0])
        result = self.wait("station_exit")
        self.assertFalse(result.ok)
        self.assertIn("Gruppo",result.message)
        self.assertTrue(self.send("status").ok)
        self.watch_station.assert_called_once()
        self.assert_station_restored()

    def blocked_station(self):
        self.station_hooks()
        self.send("exit_key",True)
        started = Event()
        def watch(data,ticket,stop,on_countdown):
            started.set()
            stop.wait(3)
            return "Monitoraggio interrotto."
        self.watch_station.side_effect = watch
        self.assertTrue(self.app.intercept_station(*self.selection)[0])
        self.assertTrue(started.wait(2))
        self.assertFalse(self.app.intercept_station(*self.selection)[0])
        self.assertFalse(self.app.intercept_exit(self.selection[0])[0])
        self.assertFalse(self.app.request("status"))
        self.prepare_station.assert_called_once()
        self.restore_station.assert_not_called()

    def test_station_global_stop_restores_once_and_turns_off_opt_in(self):
        self.blocked_station()
        self.assertFalse(self.send("stop").exit_key)
        self.assertFalse(self.app.intercept_station(*self.selection)[0])
        self.assertTrue(self.app.close(timeout=2))
        self.assert_station_restored()

    def test_station_shutdown_interrupts_watcher_and_restores_once(self):
        self.blocked_station()
        self.assertTrue(self.app.close(timeout=2))
        self.assertTrue(self.app.close(timeout=0))
        self.assertFalse(self.app.intercept_station(*self.selection)[0])
        self.assert_station_restored()

    def test_station_shutdown_before_worker_receives_ticket_still_restores(self):
        self.station_hooks()
        started,release = Event(),Event()
        def delayed_poll(data):
            started.set()
            release.wait(3)
            return self.core.report()
        self.core.gate_active = True
        self.core.poll = delayed_poll
        self.send("exit_key",True)
        try:
            self.assertTrue(started.wait(2))
            self.assertTrue(self.app.intercept_station(*self.selection)[0])
            self.assertFalse(self.app.close(timeout=0))
        finally:
            release.set()
        self.assertTrue(self.app.close(timeout=2))
        self.watch_station.assert_not_called()
        self.assert_station_restored()

    def test_failed_probe_revokes_exit_ticket_and_key_opt_in(self):
        self.host()
        self.send("exit_key",True)
        ticket = self.send("exit").ticket
        self.probe.side_effect = OSError("private path")
        status = self.send("status")
        self.assertEqual(status.role,"waiting")
        self.assertFalse(status.ok or status.exit_key)
        self.assertNotIn("private",status.message)
        self.probe.side_effect = None
        self.assertFalse(self.app.intercept_exit(123)[0])
        self.assertFalse(self.send("confirm_exit",ticket).ok)
        self.travel.assert_not_called()

    def test_closed_quest_and_unavailable_arrival_never_trigger_game_actions(self):
        self.menu.return_value = rt.bl2_sdk.Menu()
        self.assertEqual(self.send("quests").quests.quests,())
        self.core.travel.inspect.return_value = rt.teleport.View("Nessuna destinazione")
        self.assertEqual(self.send("travel").travel.points,())
        self.assertEqual(self.core.changes,[])

    def test_failed_monitor_stops_core_without_leaking_exceptions(self):
        self.core.poll = Mock(side_effect=RuntimeError("private path"))
        self.send("farm",rt.engine.FarmSettings())
        failure = self.wait("tick")
        self.assertFalse(failure.ok or failure.farm)
        self.assertNotIn("private",failure.message)
        self.assertTrue(self.core.stopped.is_set())
