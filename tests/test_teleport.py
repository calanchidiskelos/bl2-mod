"""Entirely synthetic mission, menu and navigation data. No process or save access."""
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import engine
from deathtrap import PatchError
import teleport as tp


class Fixture:
    pid, handle = 43, object()
    pawn, world, gri = 0x10000, 0x12000, 0x14000
    tracker, mission, objective = 0x16000, 0x18000, 0x20000
    actor, node, cylinder = 0x22000, 0x24000, 0x26000
    level = 0x28000
    origin, target, floor = (10., 20., 30.), (950., 300., 200.), (1020., 310., 180.)

    def __init__(self):
        self.stamp, self.solo, self.writable = (43, 777), True, False
        self.before_write = lambda: None
        self.writes, self.opens = [], []
        self.classes = {self.pawn:"WillowPlayerPawn", self.world:"WorldInfo", self.level:"Level",
                        self.gri:"WillowGameReplicationInfo", self.tracker:"MissionTracker",
                        self.mission:"MissionDefinition", self.objective:"MissionObjectiveDefinition",
                        self.actor:"WillowAIPawn", self.node:"PathNode", self.cylinder:"CylinderComponent"}
        self.ids = dict(enumerate(self.classes,1))
        self.mem = {actor+0x20:i for i,actor in self.ids.items()}
        for actor in (self.gri, self.pawn, self.node, self.actor):
            self.mem[actor+0xE0] = self.world
        self.mem.update({
            self.world+0x420:self.level,
            self.world+0x36C:self.gri, self.world+0x3B0:self.node,
            self.pawn+0x434:self.cylinder, self.pawn+0x158:self.cylinder,
            self.cylinder+0x28:self.pawn, self.cylinder+0x210:(80.,42.),
            self.pawn+0x60:self.origin, self.pawn+0x104:(0.,0.,0.),
            self.pawn+0x9C:b"\x01", self.pawn+0x7AA:b"\x00", self.pawn+0xBF:b"\x50",
            self.gri+0x354:self.tracker, self.tracker+0x1DC:self.mission,
            self.mission+0xE0:(0x30000,1,1), 0x30000:(self.objective,),
            self.objective+0x48:(0x32000,12,12), 0x32000:"Trova Flynt\0".encode("utf-16le"),
            self.node+0x60:self.floor, self.actor+0x60:self.target,
        })
        for i in range(6):
            self.marker(i, (0.,0.,0.), objective=0)
        self.marker(0, self.target)

    def marker(self, index, pos, actor=0, objective=None):
        self.mem[self.gri+0x1EC+24*index] = (*pos,actor,self.objective if objective is None else objective,0)

    def player(self):
        if not self.solo:
            raise PatchError("Partita cambiata")
        return 12, self.pawn, self.world

    def _uint(self, address):
        return self.mem.get(address,0)

    def _object(self, i):
        return self.ids[i]

    def _class(self, obj):
        return self.classes[obj]

    def _path(self, obj):
        assert obj == self.level
        return "Ice_P.TheWorld.PersistentLevel"

    def _unpack(self, fmt, address):
        return self.mem[address]

    def _read(self, address, size):
        if address == self.gri+0x1EC and size == 224:
            markers = b"".join(struct.pack("<fffIII",*self.mem[address+i*24]) for i in range(6))
            areas = b"".join(struct.pack("<fffII",*self.mem.get(self.gri+0x27C+i*20,(0.,0.,0.,0,0)))
                             for i in range(4))
            return markers+areas
        value = self.mem[address]
        data = struct.pack("<fff",*value) if isinstance(value,tuple) else value
        assert len(data) == size
        return data

    def _put(self, handle, address, data, size, written):
        assert self.writable and handle is self.handle and address == self.pawn+0x60
        assert len(data) == size == 12
        self.mem[address] = struct.unpack("<fff",data)
        self.writes.append(self.mem[address])
        written._obj.value = 12
        return True

    @contextmanager
    def session(self, folder, change=False):
        assert folder == "fixture" and not self.writable
        self.opens.append(change)
        if change:
            self.before_write()
        self.writable = change
        try:
            yield self
        finally:
            self.writable = False


class TeleportTests(unittest.TestCase):
    def setUp(self):
        self.s = Fixture()
        self.steam = {"pid":43, "folder":"fixture", "build":"9218157", "status":"running"}
        self.nav = tp.Navigator()
        self.enterContext(patch.object(tp.live, "_session", side_effect=self.s.session))
        self.enterContext(patch.object(tp, "_process", side_effect=lambda s:s.stamp))
        self.backup = self.enterContext(patch.object(engine.save_backup,"snapshot",return_value="Backup"))

    def point(self):
        return self.nav.inspect(self.steam).points[0]

    def preserve(self):
        s = self.s
        s.stage,s.sector,s.volume,s.event,s.brush = range(0x41000,0x46000,0x1000)
        s.classes[s.actor] = "WillowInteractiveObject"
        for i,(ref,kind) in enumerate(((s.stage,"MissionObjectiveSetDefinition"),(s.sector,"Level"),
                (s.volume,"TriggerVolume"),(s.event,"SeqEvent_Touch"),(s.brush,"BrushComponent")),71):
            s.classes[ref],s.ids[i],s.mem[ref+0x20] = kind,ref,i
        paths = {s.level:tp._PRESERVE,s.sector:tp._DYNAMIC,
                 s.actor:tp._DYNAMIC+".WillowInteractiveObject",
                 s.event:tp._DYNAMIC+".Main_Sequence.Episode10.SeqEvent_Touch",
                 s.objective:tp._EPISODE+".FindHoldingCells"}
        s._path = paths.__getitem__
        s._name = Mock(return_value="FindHoldingCellsSet")
        s.marker(0,(0.,0.,0.),objective=0)
        s.marker(5,s.target,s.actor)
        s.mem.update({
            s.tracker+0x194:(0x48000,1,1),0x48000:struct.pack("<IB15xI16x",s.mission,1,s.stage),
            s.stage+0x28:s.mission,s.actor+0x28:s.sector,s.actor+0x30:578,
            s.sector+0x3C:(0x49000,1,1),0x49000:(s.volume,),
            s.volume+0x28:s.sector,s.volume+0x30:6,s.volume+0xE0:s.world,
            s.volume+0x16C:(0x4A000,1,1),0x4A000:(s.event,),s.volume+0x158:s.brush,
            s.event+0x30:8,s.event+0x98:s.volume,s.event+0xB0:11,s.brush+0x28:s.volume,
            s.volume+0x60:(-15632.,22912.,-2496.),s.brush+0x60:(-12049.,17398.,-1544.),
            s.brush+0x6C:(3420.,6082.,2152.),
        })
        self.enterContext(patch.object(tp.travel_stations,"_levels",return_value={s.level,s.sector}))
        s.entry = (-14646.,23606.,-2548.)
        s.arrivals = self.enterContext(patch.object(tp.travel_floor,"arrivals",return_value=[s.entry]))
        return s

    def test_cells_selects_path_before_tannis_then_restores_the_same_diamond(self):
        s = self.preserve()
        p = self.point()
        self.assertEqual((p.kind,p.position,p.landing),("Passaggio di Tannis",s.target,s.entry))
        self.assertTrue(p.allowed)
        self.assertIn("campioni",p.reason)
        self.assertFalse(s.writes)
        s._name.return_value = "FindCellsBreadcrumbPlusOptionalSet"
        door, = self.nav.watch(self.steam).points
        self.assertNotEqual(p.key,door.key)
        self.assertEqual(door.landing,(1020.,310.,280.))
        self.assertTrue(door.allowed)
        with self.assertRaises(PatchError):
            self.nav.move(self.steam,p)
        self.assertFalse(s.writes)

    def test_cells_rechecks_stage_after_preview_even_if_target_has_not_changed(self):
        s = self.preserve()
        route = self.point()
        s.before_write = lambda: setattr(s._name,"return_value","FindHoldingCellsPlusOptionalSet")
        with self.assertRaises(PatchError):
            self.nav.move(self.steam,route)
        self.assertIn(True,s.opens)
        self.assertFalse(s.writes)

    def test_cells_no_jump_into_trigger_no_repeat_on_approach_and_return_kept(self):
        s = self.preserve()
        s.arrivals.return_value = [(-14646.,23480.,-2548.)]
        self.assertFalse(self.point().allowed)
        s.arrivals.return_value = [s.entry]
        self.nav.move(self.steam,self.point())
        self.assertEqual(s.writes,[s.entry])
        view = self.nav.inspect(self.steam)
        self.assertTrue(view.can_return)
        self.assertFalse(view.points[0].allowed)
        self.assertIn("a piedi",view.points[0].reason)
        self.nav.move(self.steam,None)
        self.assertEqual(s.writes,[s.entry,s.origin])

    def test_cells_unverified_state_never_falls_through_to_direct_door(self):
        s = self.preserve()
        for address,changed in ((s.stage+0x28,0),(s.volume+0x28,s.level),(s.event+0x30,9),
                (s.event+0xB0,10),(s.event+0xA4,1),(s.event+0x98,s.actor),(s.brush+0x28,0),
                (s.tracker+0x194,(0x48000,2,1))):
            with self.subTest(address=hex(address)),patch.dict(s.mem,{address:changed}):
                p = self.point()
                self.assertFalse(p.allowed)
                self.assertFalse(p.landing)
        self.assertFalse(s.writes)

    def test_cells_other_buttons_keep_their_ordinary_arrival(self):
        s = self.preserve()
        s.mem[s.actor+0x30] = 23
        p = self.point()
        self.assertEqual((p.kind,p.landing),("Punto fisso",(1020.,310.,280.)))
        s.arrivals.assert_not_called()
        s._name.assert_not_called()

    def test_watch_ignores_player_motion_and_manual_inspect_always_rebuilds(self):
        s = self.s
        initial = self.nav.inspect(self.steam)
        s.mem[s.pawn+0x60] = (450.,450.,300.)
        s.mem[s.pawn+0x104] = (55.,0.,0.)
        s.mem[s.pawn+0x6C] = (1,2,3)
        s.marker(1,s.target,s.pawn)
        with patch.object(tp,"_points",wraps=tp._points) as scan:
            for _ in range(3):
                self.assertIs(self.nav.watch(self.steam),initial)
            scan.assert_not_called()
            refreshed = self.nav.inspect(self.steam)
            self.assertEqual(scan.call_count,1)
            self.assertIsNot(refreshed,initial)
            self.assertEqual(refreshed.origin,s.mem[s.pawn+0x60])
            self.assertNotEqual(refreshed.points[0].distance,initial.points[0].distance)
            self.assertIs(self.nav.watch(self.steam),refreshed)
            self.assertEqual(scan.call_count,1)
        self.assertEqual(s.opens,[False]*6)
        self.assertFalse(s.writes)
        self.backup.assert_not_called()

    def test_watch_initial_load_mission_and_empty_map(self):
        s = self.s
        with patch.object(tp,"_points",wraps=tp._points) as scan:
            first = self.nav.watch(self.steam)
            self.assertEqual(len(first.points),1)
            s.mem[s.tracker+0x1DC] = 0
            empty = self.nav.watch(self.steam)
            self.assertFalse(empty.points)
            self.assertIs(self.nav.watch(self.steam),empty)
            other = 0x38000
            s.classes[other], s.ids[71] = "MissionDefinition",other
            s.mem.update({other+0x20:71, other+0xE0:s.mem[s.mission+0xE0],
                          s.tracker+0x1DC:other})
            changed = self.nav.watch(self.steam)
            self.assertNotEqual(changed.points[0].key,first.points[0].key)
            self.assertIs(self.nav.watch(self.steam),changed)
            self.assertEqual(scan.call_count,3)

    def test_watch_refreshes_each_fixed_marker_area_and_definition_change_once(self):
        s = self.s
        previous = self.nav.inspect(self.steam)
        with patch.object(tp,"_points",wraps=tp._points) as scan:
            for step,(address,value,length) in enumerate((
                    (s.gri+0x1EC,(945.,300.,200.,0,s.objective,0),1),
                    (s.gri+0x1EC+24*5,(*s.target,s.actor,s.objective,0),2),
                    (s.gri+0x27C+20*3,(*s.target,130,s.objective),3),
                    (s.gri+0x27C+20*3,(*s.target,220,s.objective),3),
                    (0x30000,(s.actor,),0)),1):
                with self.subTest(step=step):
                    s.mem[address] = value
                    changed = self.nav.watch(self.steam)
                    self.assertIsNot(changed,previous)
                    self.assertEqual(len(changed.points),length)
                    self.assertIs(self.nav.watch(self.steam),changed)
                    self.assertEqual(scan.call_count,step)
                    previous = changed
        self.assertFalse(s.writes)

    def test_watch_new_process_and_level_with_same_player_and_map_name(self):
        s = self.s
        start = self.nav.inspect(self.steam)
        s.stamp = (43,888)
        restarted = self.nav.watch(self.steam)
        self.assertNotEqual(restarted.points[0].key,start.points[0].key)
        s.level = 0x48000
        s.classes[s.level], s.ids[71] = "Level",s.level
        s.mem.update({s.level+0x20:71, s.world+0x420:s.level})
        refreshed = self.nav.watch(self.steam)
        self.assertNotEqual(refreshed.points[0].key,restarted.points[0].key)
        self.assertIs(self.nav.watch(self.steam),refreshed)

    def test_watch_expires_markers_when_actor_or_objective_slot_is_reused(self):
        s = self.s
        s.marker(0,(0.,0.,0.),actor=s.actor)
        first = self.nav.watch(self.steam)
        s.mem[s.actor+0x60] = (920.,320.,200.)
        self.assertIs(self.nav.watch(self.steam),first)
        for obj in (s.actor,s.objective):
            with self.subTest(obj=obj), patch.dict(s.ids,{s.mem[obj+0x20]:s.node}):
                expired = self.nav.watch(self.steam)
                self.assertFalse(expired.points)
                self.assertIs(self.nav.watch(self.steam),expired)
            self.assertEqual(self.nav.watch(self.steam).points[0].position,s.mem[s.actor+0x60])

    def test_watch_vehicle_entry_exit_rebuild_permissions(self):
        s = self.s
        driver = s.player()
        original = self.nav.watch(self.steam)
        with patch.object(s,"player",side_effect=PatchError("Veicolo")), \
                patch.object(s,"vehicle_driver",return_value=driver,create=True), \
                patch.dict(s.mem,{driver[0]+0x190:0x51000}):
            seated = self.nav.watch(self.steam)
            self.assertFalse(seated.points[0].allowed)
            self.assertIs(self.nav.watch(self.steam),seated)
        walking = self.nav.watch(self.steam)
        self.assertTrue(walking.points[0].allowed)
        self.assertIsNot(walking,original)
        self.assertNotIn(True,s.opens)

    def test_watch_drops_stale_view_on_errors_and_rebuilds_after_recovery(self):
        s = self.s
        for error in ("left","wrong_pid","coop","loading","read"):
            previously = self.nav.watch(self.steam)
            steam = dict(self.steam)
            with self.subTest(error=error), patch.object(s,"solo",True), patch.dict(s.mem), \
                    patch.object(s,"_read",wraps=s._read) as read:
                if error == "left":
                    steam["pid"] = None
                elif error == "wrong_pid":
                    steam["pid"] = 99
                elif error == "coop":
                    s.solo = False
                elif error == "loading":
                    s.mem[s.world+0x418] = 1
                else:
                    read.side_effect = OSError("read")
                failed = self.nav.watch(steam)
                self.assertFalse(failed.points or failed.can_return)
            recovered = self.nav.watch(self.steam)
            self.assertIsNot(recovered,previously)
            self.assertTrue(recovered.points)

    def test_watch_discards_objective_changing_during_heavy_scan(self):
        s = self.s
        scan = tp._points
        def mutate(*args):
            points = scan(*args)
            s.marker(0,(1095.,320.,200.))
            return points
        with patch.object(tp,"_points",side_effect=mutate):
            self.assertFalse(self.nav.watch(self.steam).points)
        self.assertEqual(self.nav.watch(self.steam).points[0].position,(1095.,320.,200.))

    def test_watch_rechecks_known_echo_without_scanning_all_pickups(self):
        s = self.s
        pickup,usable,item = 0x51000,0x52000,0x53000
        s.ids[73] = pickup
        s.mem.update({pickup+0xE0:s.world, pickup+0x224:1, pickup+0x18C:usable, usable+0x8A8:item})
        echo = tp.travel_stations.Station((s.world,s.level,pickup,73,usable,item),s.target,
                                          "ECHO perduta · 1","echo",())
        with patch.object(tp.travel_echo,"recordings",return_value=(echo,)) as available:
            first = self.nav.watch(self.steam)
            self.assertEqual(first.points[-1].category,"echo")
            self.assertIs(self.nav.watch(self.steam),first)
            self.assertEqual(available.call_count,1)
            s.mem[pickup+0xB8] = 4
            available.return_value = ()
            after = self.nav.watch(self.steam)
            self.assertIs(self.nav.watch(self.steam),after)
            self.assertEqual(available.call_count,2)
            self.assertEqual([p.category for p in after.points],["objective"])
        self.assertFalse(s.writes)

    def test_move_rebuilds_even_if_preview_is_cached_and_invalidates_after_jump(self):
        s = self.s
        initial = self.nav.watch(self.steam)
        s.mem[s.node+0x60] = (1080.,320.,180.)
        self.assertIs(self.nav.watch(self.steam),initial)
        with self.assertRaises(PatchError):
            self.nav.move(self.steam,initial.points[0])
        self.assertNotIn(True,s.opens)
        refreshed = self.nav.watch(self.steam)
        self.assertNotEqual(initial.points[0].landing,refreshed.points[0].landing)
        self.nav.move(self.steam,refreshed.points[0])
        moved = self.nav.watch(self.steam)
        self.assertTrue(moved.can_return)
        self.assertEqual(moved.origin,refreshed.points[0].landing)
        self.nav.move(self.steam,None)
        self.assertFalse(self.nav.watch(self.steam).can_return)

    def test_only_active_mission_objectives_and_valid_locations(self):
        s = self.s
        s.marker(1,(0.,0.,0.),s.actor)
        s.marker(2,s.target,objective=0xFF00)
        s.marker(3,s.target,actor=s.pawn)
        s.marker(4,(float("nan"),1.,1.))
        s.marker(5,(0.,0.,0.))
        view = self.nav.inspect(self.steam)
        self.assertEqual(view.origin,s.origin)
        self.assertEqual([p.kind for p in view.points], ["Punto fisso","Personaggio"])
        self.assertTrue(all(p.label=="Trova Flynt" and p.position==s.target for p in view.points))
        self.assertNotEqual(view.points[0].key,view.points[1].key)
        self.assertEqual(s.opens,[False])
        self.assertFalse(s.writes or view.can_return)
        self.backup.assert_not_called()

    def test_no_map_without_loaded_mission(self):
        s = self.s
        for address, value in ((s.gri+0x354,0), (s.tracker+0x1DC,0), (s.mission+0xE0,(0,3,1)),
                               (s.objective+0x20,1), (s.world+0x284,0x80000)):
            with self.subTest(address=address), patch.dict(s.mem,{address:value}):
                self.assertFalse(self.nav.inspect(self.steam).points)
        self.assertFalse(s.writes)

    def test_unreachable_or_transition_points_never_move(self):
        s = self.s
        for address, value in ((s.world+0x3B0,0), (s.node+0x60,(800.,300.,890.)),
                               (s.node+0x60,(5000.,300.,190.)), (s.node+0x188,0x10)):
            with self.subTest(value=value), patch.dict(s.mem,{address:value}):
                p = self.point()
                self.assertFalse(p.allowed)
                with self.assertRaises(PatchError):
                    self.nav.move(self.steam,p)
        s.marker(0,s.target,s.actor)
        for kind in ("WillowPlayerPawn","FastTravelStation","LevelTransition"):
            s.classes[s.actor] = kind
            self.assertFalse(self.point().allowed)
        self.assertFalse(s.writes)

    def test_roundtrip_uses_nearby_floor_and_return_once(self):
        s = self.s
        p = self.point()
        self.nav.move(self.steam,p)
        self.assertEqual(s.writes,[(1020.,310.,280.)])
        self.assertNotEqual(s.writes[0],p.position)
        self.assertTrue(self.nav.inspect(self.steam).can_return)
        self.nav.move(self.steam,None)
        self.assertEqual(s.writes[-1],s.origin)
        self.assertFalse(self.nav.inspect(self.steam).can_return)
        with self.assertRaises(PatchError):
            self.nav.move(self.steam,None)
        self.assertEqual(len(s.writes),2)

    def test_return_invalidated_on_session_change_or_exit(self):
        self.nav.move(self.steam,self.point())
        self.s.stamp = (43,888)
        self.assertFalse(self.nav.inspect(self.steam).can_return)
        self.s.stamp = (43,777)
        with self.assertRaises(PatchError):
            self.nav.move(self.steam,None)
        self.assertFalse(self.nav.inspect({}).can_return)
        self.assertEqual(len(self.s.writes),1)

    def test_refuse_stale_wrong_build_or_forged_target(self):
        p = self.point()
        for changed in (dict(pid=44), dict(build="old"), dict(folder=None)):
            with self.assertRaises(PatchError):
                self.nav.move(dict(self.steam,**changed),p)
        for bad in (object(),replace(p,key="changed"),replace(p,landing=self.s.origin),
                    replace(p,position=(9000.,300.,200.)),replace(p,allowed=False)):
            with self.assertRaises(PatchError):
                self.nav.move(self.steam,bad)
        self.s.marker(0,(1400.,300.,200.))
        with self.assertRaises(PatchError):
            self.nav.move(self.steam,p)
        self.assertFalse(self.s.writes)

    def test_injury_movement_or_ambiguous_collision_prevents_move(self):
        s = self.s
        p = self.point()
        for addr, value in ((s.pawn+0x9C,b"\x02"), (s.pawn+0x7AA,b"\x01"), (s.pawn+0xBF,b"\0"),
                            (s.pawn+0x104,(8.,0.,0.)), (s.pawn+0x158,0), (s.cylinder+0x210,(1.,4.))):
            with self.subTest(addr=addr), patch.dict(s.mem,{addr:value}), self.assertRaises(PatchError):
                self.nav.move(self.steam,p)
        self.assertNotIn(True,s.opens)
        self.assertFalse(s.writes)

    def test_revalidate_player_and_objective_at_the_last_moment(self):
        for change in ("coop","session","marker","movement"):
            with self.subTest(change=change):
                s = self.s
                p = self.point()
                def mutate():
                    if change == "coop":
                        s.solo = False
                    elif change == "session":
                        s.stamp = (43,888)
                    elif change == "marker":
                        s.marker(0,(1200.,300.,200.))
                    else:
                        s.mem[s.pawn+0x104] = (50.,0.,0.)
                s.before_write = mutate
                with patch.dict(s.mem), patch.object(s,"stamp",s.stamp), patch.object(s,"solo",True):
                    with self.assertRaises(PatchError):
                        self.nav.move(self.steam,p)
                self.assertFalse(s.writes)
                self.assertFalse(self.nav.inspect(self.steam).can_return)

    def test_save_failure_or_unverified_party_host_do_not_move(self):
        app = engine.Engine()
        p = self.point()
        self.backup.side_effect = OSError("Backup non disponibile")
        with self.assertRaises(OSError):
            app.jump(self.steam,p)
        app._gate = Mock(active=True)
        with self.assertRaises(PatchError):
            app.jump(self.steam,p)
        self.backup.assert_called_once()
        self.assertFalse(self.s.writes)

    def test_denied_write_does_not_create_return(self):
        with patch.object(self.s,"_put",return_value=False), self.assertRaises(PatchError):
            self.nav.move(self.steam,self.point())
        self.assertFalse(self.s.writes)
        self.assertFalse(self.nav.inspect(self.steam).can_return)

    def test_written_but_unconfirmed_move_retains_recovery_point(self):
        put = self.s._put
        def displaced(*args):
            put(*args)
            self.s.mem[self.s.pawn+0x60] = (4500.,320.,200.)
            return True
        with patch.object(self.s,"_put",side_effect=displaced), self.assertRaises(tp._Unconfirmed):
            self.nav.move(self.steam,self.point())
        self.assertTrue(self.nav.inspect(self.steam).can_return)
        self.nav.move(self.steam,None)
        self.assertEqual(self.s.writes[-1],self.s.origin)

    def test_panel_requires_explicit_confirmation(self):
        panel = engine.EnginePanel()
        panel.init_engine()
        panel.page, panel.root, panel.steam = 8, object(), self.steam
        panel.revision = 0
        panel.closing = panel.busy = panel.escaping = panel.confirming = False
        panel.draw, panel.after = Mock(),Mock()
        panel.travel = self.nav.inspect(self.steam)
        with patch("tkinter.messagebox.askokcancel",return_value=False) as confirm, \
                patch.object(engine,"Thread") as thread:
            panel.request_travel(panel.travel.points[0])
            self.assertEqual(confirm.call_args.kwargs["default"],"cancel")
            panel.request_travel(None)
            confirm.assert_called_once()
            thread.assert_not_called()
            self.backup.assert_not_called()
            self.assertFalse(self.s.writes)
            confirm.return_value = True
            panel.request_travel(panel.travel.points[0])
            thread.return_value.start.assert_called_once()
            thread.call_args.kwargs["target"]()
            self.backup.assert_called_once()
            self.assertEqual(len(self.s.writes),1)

    def test_committed_level_change_invalidates_return_and_selection_in_same_world(self):
        s = self.s
        old = self.point()
        self.nav.move(self.steam,old)
        self.assertTrue(self.nav.inspect(self.steam).can_return)
        other = 0x48000
        s.classes[other], s.ids[71] = "Level", other
        s.mem[other+0x20] = 71
        # Same process, controller, pawn, world, GRI and even level path.
        with patch.object(s,"level",other), patch.dict(s.mem,{s.world+0x420:other}):
            view = self.nav.inspect(self.steam)
            self.assertFalse(view.can_return)
            self.assertNotEqual(view.points[0].key,old.key)
            for selection in (None,old):
                with self.assertRaises(PatchError):
                    self.nav.move(self.steam,selection)
        self.assertFalse(self.nav.inspect(self.steam).can_return)
        self.assertEqual(len(s.writes),1)

    def test_loading_or_loader_level_cannot_supply_a_destination(self):
        s = self.s
        point = self.point()
        for pending, path in ((1,"Ice_P.TheWorld.PersistentLevel"),(0,"Loader.TheWorld.PersistentLevel")):
            with self.subTest(path=path), patch.dict(s.mem,{s.world+0x418:pending}), \
                    patch.object(s,"_path",return_value=path):
                self.assertFalse(self.nav.inspect(self.steam).points)
                with self.assertRaises(PatchError):
                    self.nav.move(self.steam,point)
        self.assertNotIn(True,s.opens)
        self.assertFalse(s.writes)

    def test_search_areas_coexist_with_diamonds_and_enforce_radius(self):
        s = self.s
        for i,(radius,objective) in enumerate(((130,s.objective),(90,s.objective),
                                               (0,s.objective),(200,s.actor))):
            s.mem[s.gri+0x27C+20*i] = (*s.target,radius,objective)
        fixed,wide,narrow = self.nav.inspect(self.steam).points
        self.assertEqual([p.kind for p in (fixed,wide,narrow)],
                         ["Punto fisso","Zona di ricerca","Zona di ricerca"])
        self.assertEqual(len({fixed.key,wide.key,narrow.key}),3)
        self.assertEqual(wide.category,"objective")
        self.assertEqual((fixed.radius,wide.radius,narrow.radius),(0,130,90))
        self.assertIn("Raggio della zona 130",wide.reason)
        self.assertTrue(wide.allowed)
        self.assertFalse(narrow.allowed)
        with self.assertRaises(PatchError):
            self.nav.move(self.steam,narrow)
        self.nav.move(self.steam,wide)
        self.assertEqual(s.writes,[wide.landing])

    def _station_without_mission(self):
        s = self.s
        s.classes[s.actor] = "VehicleSpawnStationTerminal"
        s.mem.update({s.tracker+0x1DC:0, s.level+0x3C:(0x40000,1,1),
                      0x40000:(s.actor,), s.actor+0x28:s.level})

    def _transition(self,fast=True,explicit=False):
        """A last-slot transition whose diamond is offset from the station itself."""
        s = self.s
        kind = "FastTravelStation" if fast else "LevelTravelStation"
        s.classes[s.actor] = kind
        s.marker(0,(0.,0.,0.),objective=0)
        s.slot = s.gri+0x1EC+5*24
        s.diamond = (1096.,300.,200.)
        s.arrival = (1270.,300.,200.)
        s.stage,s.next_stage,s.definition,target,dest,s.walk,s.other,s.unlisted = range(0x41000,0x49000,0x1000)
        for i,(ref,cls) in enumerate(((s.stage,"MissionObjectiveSetDefinition"),
                (s.next_stage,"MissionObjectiveSetDefinition"),(s.definition,kind+"Definition"),
                (target,kind+"Definition"),(dest,"StationTeleporterDestination"),
                (s.walk,"StationTeleporterExitPoint"),(s.other,"MissionObjectiveDefinition"),
                (s.unlisted,kind)),71):
            s.classes[ref],s.ids[i],s.mem[ref+0x20] = cls,ref,i
        for actor in (s.actor,s.unlisted,dest,s.walk):
            s.mem[actor+0x28],s.mem[actor+0xE0] = s.level,s.world
        s.component = 0x50000
        s.ids[81],s.classes[s.component] = s.component,"LevelTransitionWaypointComponent"
        s.journal = 0x49000
        s.mem.update({
            s.slot:(*s.diamond,s.actor,s.objective if explicit else 0,1),
            s.tracker+0x194:(s.journal,1,1),s.journal:struct.pack("<IB15xI16x",s.mission,1,s.stage),
            s.stage+0x28:s.mission,s.next_stage+0x28:s.mission,
            s.stage+0x3C:(0x4A000,1,1),s.next_stage+0x3C:(0x4A000,1,1),0x4A000:(s.objective,),
            s.objective+0x28:s.mission,s.other+0x28:s.mission,
            s.objective+0x54:0,s.other+0x54:0,
            s.level+0x3C:(0x4B000,1,1),0x4B000:(s.actor,),
            s.actor+0x424:s.definition,s.actor+0x3BC:dest,
            s.actor+0x48:(0x51000,1,1),s.actor+0x54:(0x51000,1,1),0x51000:(s.component,),
            s.component+0x20:81,s.component+0x28:s.actor,s.component+0x50:s.actor,
            s.component+0x54:1,s.component+0x5C:1,s.component+0x60:s.mission,
            s.component+0x64:55863,s.component+0x68:0,
            s.unlisted+0x60:s.target,s.unlisted+0x424:s.definition,s.unlisted+0x3BC:dest,
            dest+0x198:1,dest+0x188:(0x4C000,1,1),0x4C000:(s.walk,),
            s.walk+0x60:s.arrival,s.definition+0x78:target,
            (s.definition+0x84 if fast else target+0x7C):(0x4D000,8,8),
            0x4D000:"Rifugio\0".encode("utf-16le"),
        })
        return s

    def test_transition_slot_without_objective_borrows_only_the_station_foot_exit(self):
        s = self._transition()
        points = self.nav.inspect(self.steam).points
        self.assertEqual(len(points),2)
        p, = [p for p in points if p.category=="objective"]
        station, = [p for p in points if p.category=="fast"]
        self.assertTrue(p.allowed and station.allowed)
        self.assertEqual((p.kind,p.station_actor,p.position),("Viaggio rapido",s.actor,s.diamond))
        self.assertEqual((p.landing,station.landing,station.position),(s.arrival,s.arrival,s.target))
        self.assertTrue(p.alternate)
        self.assertEqual((p.objective,p.station_position),(0,s.target))
        self.assertIn("Trova Flynt",p.label)
        self.assertNotEqual(p.key,station.key)
        self.assertFalse(s.writes)
        self.nav.move(self.steam,p)
        self.assertEqual(s.writes,[s.arrival])
        self.nav.move(self.steam,None)
        self.assertEqual(s.writes,[s.arrival,s.origin])

    def test_transition_multiple_or_optional_objectives_use_station_label(self):
        s = self._transition(fast=False)
        s.mem.update({s.mission+0xE0:(0x30000,2,2),0x30000:(s.objective,s.other),
                      s.stage+0x3C:(0x4A000,2,2),0x4A000:(s.objective,s.other)})
        for first,second,expected in ((0,0,"Rifugio"),(4,4,"Rifugio"),(0,4,"Trova Flynt")):
            with self.subTest(first=first,second=second):
                s.mem[s.objective+0x54],s.mem[s.other+0x54] = first,second
                p, = [p for p in self.nav.inspect(self.steam).points if p.category=="objective"]
                self.assertIn(expected,p.label)
                self.assertEqual((p.kind,p.position,p.landing),("Uscita a piedi",s.diamond,s.arrival))
                if first==second:
                    self.assertNotIn("Trova Flynt",p.label)

    def test_transition_rejects_unverified_marker_even_with_a_nearby_walkable_node(self):
        s = self._transition()
        for label,address,value in (
                ("other flag",s.slot,(*s.diamond,s.actor,0,2)),
                ("wrong actor at same position",s.slot,(*s.diamond,s.unlisted,0,1)),
                ("not a mission objective",s.slot,(*s.diamond,s.actor,s.other,1)),
                ("nonfinite marker",s.slot,(float("nan"),300.,200.,s.actor,0,1)),
                ("too far",s.slot,(1601.,300.,200.,s.actor,0,1)),
                ("no stage",s.tracker+0x194,(0,0,0)),("wrong stage owner",s.stage+0x28,s.other),
                ("mission inactive",s.journal,struct.pack("<IB15xI16x",s.mission,3,s.stage)),
                ("station hidden",s.actor+0xB8,4),("no local exit",s.walk+0x28,0),
                ("unloaded",s.level+0x3C,(0,0,0))):
            with self.subTest(case=label),patch.dict(s.mem,{address:value}):
                self.assertFalse(any(p.allowed and p.category=="objective"
                                     for p in self.nav.inspect(self.steam).points))
        self.assertFalse(s.writes)

    def test_duplicate_transition_slots_count_as_one_diamond(self):
        s = self._transition()
        s.mem[s.slot-24] = s.mem[s.slot]
        points = self.nav.inspect(self.steam).points
        self.assertCountEqual([p.category for p in points],["objective","fast"])
        self.assertTrue(all(p.allowed for p in points))
        s.marker(0,(995.,400.,200.))
        mixed = self.nav.inspect(self.steam).points
        self.assertCountEqual([p.position for p in mixed if p.category=="objective" and p.allowed],
                              [s.diamond,(995.,400.,200.)])

    def test_transition_component_must_be_live_attached_and_bound_to_the_tracked_mission(self):
        s = self._transition()
        comp = s.component
        for field in (0x48,0x54):
            with self.subTest(single_array=field),patch.dict(s.mem,{s.actor+field:(0,0,0)}):
                points = self.nav.inspect(self.steam).points
                self.assertEqual(sum(p.allowed and p.category=="objective" for p in points),1)
        for label,address,value in (
                ("stale slot",comp+0x20,71),("wrong owner",comp+0x50,s.unlisted),
                ("detached",comp+0x54,2),("inactive",comp+0x5C,2),
                ("different mission",comp+0x60,s.other),("empty mission level",comp+0x64,0),
                ("not listed",0x51000,(s.walk,))):
            with self.subTest(case=label),patch.dict(s.mem,{address:value}):
                points = self.nav.inspect(self.steam).points
                self.assertFalse(any(p.allowed and p.category=="objective" for p in points))
                self.assertTrue(any(p.allowed and p.category=="fast" for p in points))
        with patch.dict(s.classes,{comp:"WaypointComponent"}):
            self.assertFalse(any(p.allowed and p.category=="objective"
                                 for p in self.nav.inspect(self.steam).points))
        self.assertFalse(s.writes)

    def test_two_distinct_active_transition_components_are_ambiguous(self):
        s = self._transition()
        other = 0x52000
        s.ids[82],s.classes[other] = other,"LevelTransitionWaypointComponent"
        for offset in (0x28,0x50,0x54,0x5C,0x60,0x64,0x68):
            s.mem[other+offset] = s.mem[s.component+offset]
        s.mem.update({other+0x20:82,s.actor+0x54:(0x53000,2,2),0x53000:(s.component,other)})
        self.assertFalse(any(p.allowed and p.category=="objective"
                             for p in self.nav.inspect(self.steam).points))
        self.assertFalse(s.writes)

    def test_transition_with_real_objective_uses_validated_exit(self):
        s = self._transition(fast=False,explicit=True)
        points = self.nav.inspect(self.steam).points
        self.assertCountEqual([p.category for p in points],["objective","exit"])
        p, = [p for p in points if p.category=="objective"]
        self.assertEqual((p.objective,p.position,p.landing),(s.objective,s.diamond,s.arrival))
        self.assertTrue(p.allowed)
        self.assertIn("Trova Flynt",p.label)
        s.mem[s.slot] = (*s.diamond,s.actor,s.objective,0)
        self.assertFalse(any(p.allowed and p.category=="objective"
                             for p in self.nav.inspect(self.steam).points))
        with self.assertRaises(PatchError):
            self.nav.move(self.steam,p)
        self.assertFalse(s.writes)

    def test_transition_watch_tracks_flags_and_current_stage_with_same_actor(self):
        s = self._transition()
        s.mem[s.slot] = (*s.diamond,s.actor,0,0)
        self.assertFalse(any(p.category=="objective" for p in self.nav.watch(self.steam).points))
        s.mem[s.slot] = (*s.diamond,s.actor,0,1)
        original, = [p for p in self.nav.watch(self.steam).points if p.category=="objective"]
        s.mem[s.journal] = struct.pack("<IB15xI16x",s.mission,1,s.next_stage)
        changed, = [p for p in self.nav.watch(self.steam).points if p.category=="objective"]
        self.assertNotEqual(original.key,changed.key)
        with self.assertRaises(PatchError):
            self.nav.move(self.steam,original)
        self.nav.watch(self.steam)
        s.mem[s.slot] = (*s.diamond,s.actor,0,0)
        self.assertFalse(any(p.category=="objective" for p in self.nav.watch(self.steam).points))
        self.assertFalse(s.writes)

    def test_transition_revalidated_before_final_position_write(self):
        s = self._transition()
        for label,address,value in (
                ("flag",s.slot,(*s.diamond,s.actor,0,0)),
                ("stage",s.journal,struct.pack("<IB15xI16x",s.mission,1,s.next_stage)),
                ("deactivated",s.component+0x5C,0),("mission changed",s.component+0x60,0),
                ("level name",s.component+0x64,55864),("level suffix",s.component+0x68,1),
                ("walk exit",s.walk+0x60,(1275.,300.,200.)),("station gone",s.actor+0xB8,4)):
            with self.subTest(case=label),patch.dict(s.mem):
                p, = [p for p in self.nav.inspect(self.steam).points if p.category=="objective"]
                s.before_write = lambda: s.mem.update({address:value})
                with self.assertRaises(PatchError):
                    self.nav.move(self.steam,p)
                self.assertTrue(s.opens[-1])
                self.assertFalse(s.writes)

    def test_station_definition_change_invalidates_alias_at_identical_coordinates(self):
        s = self._transition()
        p, = [p for p in self.nav.inspect(self.steam).points if p.category=="objective"]
        replacement = 0x4E000
        s.ids[80],s.classes[replacement] = replacement,"FastTravelStationDefinition"
        s.mem.update({replacement+0x20:80,replacement+0x84:s.mem[s.definition+0x84],
                      s.actor+0x424:replacement})
        current, = [p for p in self.nav.inspect(self.steam).points if p.category=="objective"]
        self.assertEqual((p.label,p.position,p.landing),(current.label,current.position,current.landing))
        self.assertNotEqual(p.key,current.key)
        with self.assertRaises(PatchError):
            self.nav.move(self.steam,p)
        self.assertFalse(s.writes)

    def _turn_in(self,kind="WillowAIPawn"):
        s = self.s
        s.classes[s.actor] = kind
        s.marker(0,(0.,0.,0.),objective=0)
        s.slot = s.gri+0x1EC+5*24
        s.diamond = (950.,300.,257.)
        s.previous,s.directive,s.unrelated,s.another = range(0x41000,0x45000,0x1000)
        for i,(ref,cls) in enumerate(((s.previous,"MissionObjectiveSetDefinition"),
                (s.directive,"MissionDirectiveWaypointComponent"),(s.unrelated,kind),
                (s.another,"MissionDefinition")),71):
            s.classes[ref],s.ids[i],s.mem[ref+0x20] = cls,ref,i
        s.journal = 0x45000
        s.title = "Salvaguardia della fauna selvatica"
        text = (s.title+chr(0)).encode("utf-16le")
        s.mem.update({
            s.slot:(*s.diamond,s.actor,0,0),
            s.tracker+0x194:(s.journal,1,1),s.journal:struct.pack("<IB15xI16x",s.mission,3,s.previous),
            s.mission+0x48:(0x46000,len(text)//2,len(text)//2),0x46000:text,
            s.previous+0x28:s.mission,s.actor+0x28:s.level,
            s.unrelated+0x28:s.level,s.unrelated+0xE0:s.world,s.unrelated+0x60:s.target,
            s.level+0x3C:(0x47000,2,2),0x47000:(s.actor,s.unrelated),
            s.actor+0x48:(0x48000,1,1),s.actor+0x54:(0x48000,1,1),0x48000:(s.directive,),
            s.directive+0x28:s.actor,s.directive+0x50:s.actor,s.directive+0x54:1,s.directive+0x5C:1,
            s.directive+0x60:s.mission,s.directive+0x64:0,
        })
        return s

    def test_turn_in_uses_mission_title_and_ordinary_landing_near_the_npc(self):
        s = self._turn_in()
        p, = self.nav.inspect(self.steam).points
        self.assertTrue(p.allowed)
        self.assertEqual((p.category,p.kind,p.position,p.objective,p.turnin_actor),
                         ("objective","Consegna",s.diamond,0,s.actor))
        self.assertIn(s.title,p.label)
        self.assertEqual(p.landing,(1020.,310.,280.))
        self.assertFalse(s.writes)
        self.nav.move(self.steam,p)
        self.assertEqual(s.writes,[p.landing])
        self.assertEqual(s.mem[s.journal],struct.pack("<IB15xI16x",s.mission,3,s.previous))

    def test_turn_in_object_without_previous_stage_or_title_can_use_static_floor(self):
        s = self._turn_in("WillowInteractiveObject")
        s.mem.update({s.world+0x3B0:0,s.mission+0x48:(0,0,0),
                      s.journal:struct.pack("<IB15xI16x",s.mission,3,0)})
        with patch.object(tp.travel_floor,"arrivals",return_value=[()]):
            self.assertFalse(any(p.allowed for p in self.nav.inspect(self.steam).points))
        foot = (1050.,300.,205.)
        with patch.object(tp.travel_floor,"arrivals",return_value=[foot]):
            p, = self.nav.inspect(self.steam).points
            self.assertTrue(p.allowed)
            self.assertEqual((p.turnin_actor,p.label,p.landing),(s.actor,"Consegna missione",foot))
            self.nav.move(self.steam,p)
        self.assertEqual(s.writes,[foot])

    def test_turn_in_requires_the_exact_mission_actor_component_and_status(self):
        s = self._turn_in()
        comp = s.directive
        for label,address,value in (
                ("active",s.journal,struct.pack("<IB15xI16x",s.mission,1,s.previous)),
                ("completed",s.journal,struct.pack("<IB15xI16x",s.mission,4,0)),
                ("another mission",s.journal,struct.pack("<IB15xI16x",s.another,3,0)),
                ("other NPC",s.slot,(*s.diamond,s.unrelated,0,0)),
                ("station flag",s.slot,(*s.diamond,s.actor,0,1)),
                ("hidden",s.actor+0xB8,4),("foreign level",s.actor+0x28,0),
                ("stale",comp+0x20,71),("wrong owner",comp+0x50,s.unrelated),
                ("detached",comp+0x54,0),("inactive",comp+0x5C,0),
                ("different mission",comp+0x60,s.another),("branch ending",comp+0x64,1)):
            with self.subTest(case=label),patch.dict(s.mem,{address:value}):
                self.assertFalse(any(p.allowed for p in self.nav.inspect(self.steam).points))
        for ref,kind in ((s.actor,"WillowPlayerPawn"),(comp,"LevelTransitionWaypointComponent")):
            with self.subTest(kind=kind),patch.dict(s.classes,{ref:kind}):
                self.assertFalse(any(p.allowed for p in self.nav.inspect(self.steam).points))
        self.assertFalse(s.writes)

    def test_turn_in_never_replaces_a_real_waypoint_objective(self):
        s = self._turn_in()
        s.marker(5,s.diamond,s.actor,s.objective)
        p, = self.nav.inspect(self.steam).points
        self.assertEqual((p.label,p.objective,p.turnin_actor),("Trova Flynt",s.objective,0))
        self.assertTrue(p.allowed)
        self.assertFalse(s.writes)

    def test_turn_in_overlap_with_outgoing_objective_counts_once_in_either_order(self):
        s = self._turn_in()
        for i,j in ((5,0),(0,5)):
            s.marker(i,s.diamond,s.actor,0)
            s.marker(j,s.diamond,s.actor,s.objective)
            p, = self.nav.inspect(self.steam).points
            self.assertEqual((p.turnin_actor,p.objective,p.allowed),(0,s.objective,True))
        self.assertFalse(s.writes)

    def test_walking_recipient_does_not_cancel_preview_but_invalidates_an_old_jump(self):
        s = self._turn_in()
        original = tp._points
        moved = (1290.,300.,257.)
        def while_opening(*args):
            points = original(*args)
            s.mem[s.actor+0x60] = (1290.,300.,200.)
            s.marker(5,moved,s.actor,0)
            return points
        with patch.object(tp,"_points",side_effect=while_opening):
            first, = self.nav.inspect(self.steam).points
        self.assertEqual(first.position,s.diamond)
        current, = self.nav.watch(self.steam).points
        self.assertEqual(current.position,moved)
        with self.assertRaises(PatchError):
            self.nav.move(self.steam,first)
        self.assertFalse(s.writes)

    def test_turn_in_watch_and_final_write_revalidate_status_and_directive(self):
        s = self._turn_in()
        pending = s.mem[s.journal]
        completed = struct.pack("<IB15xI16x",s.mission,4,0)
        p, = self.nav.watch(self.steam).points
        s.mem[s.journal] = completed
        self.assertFalse(any(p.allowed for p in self.nav.watch(self.steam).points))
        s.mem[s.journal] = pending
        self.assertTrue(self.nav.watch(self.steam).points[0].allowed)
        for label,address,value in (("completed",s.journal,completed),
                                    ("inactive",s.directive+0x5C,0),
                                    ("different mission",s.directive+0x60,s.another)):
            with self.subTest(case=label),patch.dict(s.mem):
                s.before_write = lambda: s.mem.update({address:value})
                with self.assertRaises(PatchError):
                    self.nav.move(self.steam,p)
                self.assertTrue(s.opens[-1])
                self.assertFalse(s.writes)

    def test_station_without_active_mission_and_disappearance_before_write(self):
        s = self.s
        self._station_without_mission()
        station, = self.nav.inspect(self.steam).points
        self.assertEqual((station.category,station.position),("ride",s.target))
        self.assertTrue(station.allowed)
        s.before_write = lambda: s.mem.update({s.level+0x3C:(0,0,0)})
        with self.assertRaises(PatchError):
            self.nav.move(self.steam,station)
        self.assertIn(True,s.opens)
        self.assertFalse(s.writes)
        self.assertFalse(self.nav.inspect(self.steam).can_return)

    def test_collectible_is_rechecked_before_travel_and_never_automatically_picked_up(self):
        s = self.s
        s.mem[s.tracker+0x1DC] = 0
        echo = tp.travel_stations.Station((77,1),s.target,"ECHO perduta · 1","echo",())
        with patch.object(tp.travel_echo,"recordings",return_value=(echo,)) as available:
            p = self.point()
            self.assertEqual(p.category,"echo")
            self.assertTrue(p.allowed)
            available.return_value = ()
            with self.assertRaises(PatchError):
                self.nav.move(self.steam,p)
            self.assertFalse(s.writes)
            available.return_value = (echo,)
            self.nav.move(self.steam,p)
            self.assertEqual(s.writes,[p.landing])

    def test_disappearing_station_during_confirmation_never_opens_for_changes(self):
        self._station_without_mission()
        panel = engine.EnginePanel()
        panel.init_engine()
        panel.page, panel.root, panel.steam = 8, object(), self.steam
        panel.revision = 0
        panel.closing = panel.busy = panel.escaping = panel.confirming = False
        panel.draw, panel.after = Mock(),Mock()
        panel.travel = panel.engine.travel.inspect(self.steam)
        def confirm(*args,**kwargs):
            self.s.mem[self.s.actor+0xB8] = 4
            return True
        with patch("tkinter.messagebox.askokcancel",side_effect=confirm), \
                patch.object(engine,"Thread") as thread:
            panel.request_travel(panel.travel.points[0])
            thread.call_args.kwargs["target"]()
        _,error = panel._actions.get_nowait()
        self.assertTrue(error)
        self.assertNotIn(True,self.s.opens)
        self.assertFalse(self.s.writes)

    def test_vehicle_driver_permits_preview_but_never_move(self):
        s = self.s
        driver = s.player()
        s.mem[driver[0]+0x190] = 0x51000
        with patch.object(s,"player",side_effect=PatchError("Personaggio nel veicolo")), \
                patch.object(s,"vehicle_driver",return_value=driver,create=True) as seated:
            view = self.nav.inspect(self.steam)
            self.assertEqual(view.origin,s.origin)
            self.assertIn("veicolo",view.status)
            self.assertEqual(view.points[0].position,s.target)
            self.assertFalse(view.points[0].allowed)
            self.assertFalse(view.can_return)
            seated.reset_mock()
            with self.assertRaises(PatchError):
                self.nav.move(self.steam,view.points[0])
            seated.assert_not_called()
        self.assertNotIn(True,s.opens)
        self.assertFalse(s.writes)

    def test_station_without_nodes_uses_verified_static_navigation_surface(self):
        s = self.s
        self._station_without_mission()
        s.mem[s.world+0x3B0] = 0
        self.assertFalse(self.point().allowed)
        m,vertices,faces,sizes = 0x50000,0x51000,0x52000,0x53000
        s.classes[m], s.ids[81] = "GBXNavMesh",m
        none = 65535
        s.mem.update({
            s.world+0x3C4:m, m+0x20:81, m+0x28:s.level, m+0xE0:s.world,
            m+0x188:4, m+0x18C:struct.pack("<4I",1,2,3,4),
            m+0x230:tuple(float(i%5==0) for i in range(16)),
            m+0x1AC:(vertices,4,4), m+0x1B8:(faces,2,2), m+0x1D0:(sizes,1,1),
            vertices:struct.pack("<12f",1000,200,105,1300,200,105,1000,600,105,1300,600,105),
            faces:struct.pack("<14H",0,1,2,1,none,none,none,1,3,2,none,none,0,none),
            sizes:struct.pack("<ff8xI",50,185,0),
        })
        station = self.point()
        self.assertEqual(station.category,"ride")
        self.assertEqual(station.landing,(1100.,300.,200.))
        self.assertTrue(station.allowed)
        self.nav.move(self.steam,station)
        self.assertEqual(s.writes,[station.landing])
