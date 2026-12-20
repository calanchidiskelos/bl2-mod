"""Co-op travel on a synthetic listen server with a distinct guest pawn."""
from math import dist
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from test_shared_host import Session
from deathtrap import PatchError
import engine
import teleport as tp


class TravelSession(Session):
    origin = (50.,20.,90.)
    target = (830.,470.,200.)
    radius = 280

    def __init__(self):
        super().__init__()
        self.level = self.add("Level","Glacial_P.TheWorld.PersistentLevel")
        tracker = self.add("MissionTracker")
        mission = self.add("MissionDefinition")
        objective = self.add("MissionObjectiveDefinition")
        node = self.add("PathNode")
        self.ally = ally = self.add("WillowPlayerController")
        self.other = self.add("WillowPlayerPawn")
        self.memory.update({self.world+0x420:self.level,self.world+0x3B0:node,node+0xE0:self.world,
                            self.gri+0x354:tracker,tracker+0x1DC:mission,self.guest+0xA4:ally,
                            ally+0x194:self.guest,ally+0x190:self.other,ally+0xE0:self.world,
                            self.other+0xE0:self.world,self.other+0x1B0:ally,self.other+0x3EC:self.guest})
        self.fill(mission+0xE0,(0x13000,1,1))
        self.memory[0x13000] = objective
        self.fill(self.gri+0x27C+20*3,(*self.target,self.radius,objective))
        self.fill(node+0x60,(875.,440.,180.))
        for pawn,position in ((self.pawn,self.origin),(self.other,(35.,44.,90.))):
            cylinder = self.add("CylinderComponent")
            self.memory.update({pawn+0x434:cylinder,pawn+0x158:cylinder,cylinder+0x28:pawn,
                                pawn+0x9C:1,pawn+0xBF:0x50})
            self.fill(cylinder+0x210,(80.,42.))
            self.fill(pawn+0x60,position)

    def fill(self,addr,values):
        for i,value in enumerate(values):
            self.memory[addr+i*4] = value

    def _read(self,addr,count):
        if addr == self.gri+0x1EC and count == 224:
            return (b"".join(struct.pack("<fffIII",*self._unpack("fffIII",addr+i*24)) for i in range(6))
                    + b"".join(struct.pack("<fffII",*self._unpack("fffII",addr+144+i*20)) for i in range(4)))
        if count == 12:
            return struct.pack("<fff",*self._unpack("fff",addr))
        return super()._read(addr,count)

    def _put(self,handle,addr,data,count,written):
        assert self.change and handle is self.handle and len(data) == count == 12
        position = struct.unpack("<fff",data)
        self.writes.append((addr,position))
        self.fill(addr,position)
        written._obj.value = count
        return True


class HostTeleportTests(unittest.TestCase):
    def setUp(self):
        self.s = s = TravelSession()
        self.steam = dict(pid=s.pid,folder="fixture",status="running",build="9218157",role="host")
        self.enterContext(patch.object(tp.live,"_session",side_effect=s.session))
        self.enterContext(patch.object(tp,"_process",side_effect=lambda current:current.identity))
        self.backup = self.enterContext(patch.object(engine.save_backup,"snapshot",return_value="Backup"))
        self.nav = tp.Navigator()

    def test_area_preview_jump_and_return_only_touch_host_position(self):
        s = self.s
        before = s.memory.copy()
        view = self.nav.inspect(self.steam)
        self.assertEqual(view.origin,s.origin)
        self.assertIs(self.nav.watch(self.steam),view)
        self.assertFalse(any(s.calls))
        point, = view.points
        self.assertEqual(point.kind,"Zona di ricerca")
        self.assertEqual(point.radius,s.radius)
        self.assertIn(str(s.radius),point.reason)
        self.assertTrue(point.allowed)
        self.assertLessEqual(dist(point.landing,s.target),s.radius)
        self.nav.move(self.steam,point)
        self.assertEqual(s.writes,[(s.pawn+0x60,point.landing)])
        self.assertTrue(self.nav.watch(self.steam).can_return)
        self.nav.move(self.steam,None)
        self.assertEqual(s.writes,[(s.pawn+0x60,point.landing),(s.pawn+0x60,s.origin)])
        self.assertEqual(s.memory,before)
        self.assertFalse(self.nav.inspect(self.steam).can_return)

    def test_party_gate_does_not_block_host_travel_or_trigger_a_second_backup(self):
        app = engine.Engine()
        app._gate = Mock(active=True)
        point, = app.travel.inspect(self.steam).points
        self.assertTrue(app.jump(self.steam,point).travel.can_return)
        self.assertFalse(app.jump(self.steam,None).travel.can_return)
        self.backup.assert_called_once()
        self.assertEqual(self.s.writes,[(self.s.pawn+0x60,point.landing),(self.s.pawn+0x60,self.s.origin)])

    def test_driver_can_preview_but_not_jump_using_an_earlier_selection(self):
        s = self.s
        point, = self.nav.watch(self.steam).points
        s.drive()
        view = self.nav.watch(self.steam)
        self.assertEqual(view.origin,s.origin)
        self.assertEqual(len(view.points),1)
        self.assertFalse(view.points[0].allowed or view.can_return)
        with self.assertRaises(PatchError):
            self.nav.move(self.steam,point)
        self.assertFalse(any(s.calls) or s.writes)

    def test_guest_hint_hides_destinations_and_clears_the_previous_return_point(self):
        app = engine.Engine()
        point, = app.travel.inspect(self.steam).points
        app.jump(self.steam,point)
        self.s.calls.clear()
        self.backup.reset_mock()
        guest = dict(self.steam,role="guest")
        self.assertFalse(app.travel.watch(guest).points)
        for selection in (point,None):
            with self.assertRaises(PatchError):
                app.jump(guest,selection)
        self.assertFalse(self.s.calls)
        self.backup.assert_not_called()
        self.assertFalse(app.travel.inspect(self.steam).can_return)

    def test_shrinking_search_radius_invalidates_cached_arrival(self):
        s = self.s
        point, = self.nav.inspect(self.steam).points
        s.memory[s.gri+0x27C+20*3+12] = 50
        updated, = self.nav.watch(self.steam).points
        self.assertFalse(updated.allowed)
        for selection in (point,updated):
            with self.assertRaises(PatchError):
                self.nav.move(self.steam,selection)
        self.assertFalse(any(s.calls) or s.writes)

    def test_stale_host_hint_never_grants_a_client_or_invalid_roster_access(self):
        s = self.s
        point, = self.nav.watch(self.steam).points
        for field,value in ((s.world+0x370,3),(s.pri+0xA4,0),(s.pc+0x194,s.guest),
                            (s.gri+0x1C8,5),(s.guest+0xB8,16),(s.pawn+0x1B0,s.ally),
                            (s.pawn+0x3EC,s.guest),(s.ally+0x190,s.pawn)):
            with self.subTest(field=field),patch.dict(s.memory,{field:value}):
                self.assertFalse(self.nav.watch(self.steam).points)
                with self.assertRaises(PatchError):
                    self.nav.move(self.steam,point)
        self.assertFalse(any(s.calls) or s.writes)

    def test_lost_authority_during_destination_rescan_blocks_final_write(self):
        s = self.s
        point, = self.nav.inspect(self.steam).points
        scan = tp._points
        def rescan(*args,**kwargs):
            result = scan(*args,**kwargs)
            if s.change:
                s.memory[s.world+0x370] = 3
            return result
        with patch.object(tp,"_points",side_effect=rescan),self.assertRaises(PatchError):
            self.nav.move(self.steam,point)
        self.assertIn(True,s.calls)
        self.assertFalse(s.writes)
        self.assertFalse(self.nav.watch(self.steam).can_return)

    def test_session_and_local_pawn_changes_invalidate_selection_and_return(self):
        s = self.s
        point, = self.nav.inspect(self.steam).points
        self.nav.move(self.steam,point)
        for change in ("guest","process","pawn","level"):
            with self.subTest(change=change),patch.dict(s.memory),patch.object(s,"identity",s.identity):
                if change == "guest":
                    s.memory[s.world+0x370] = 3
                elif change == "process":
                    s.identity = (s.pid,12,13,14)
                elif change == "pawn":
                    s.memory[s.pc+0x190] = s.other
                else:
                    s.memory[s.world+0x420] = s.add("Level","Next_P.TheWorld.PersistentLevel")
                for selection in (point,None):
                    with self.assertRaises(PatchError):
                        self.nav.move(self.steam,selection)
        self.assertEqual(s.writes,[(s.pawn+0x60,point.landing)])
