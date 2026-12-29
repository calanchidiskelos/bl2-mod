"""Read-only guest destination scans against the synthetic co-op world."""
from dataclasses import replace
from math import dist
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from test_host_teleport import TravelSession
from deathtrap import PatchError
import teleport as tp


class GuestPointTests(unittest.TestCase):
    def setUp(self):
        self.s = s = TravelSession()
        self.steam = dict(pid=s.pid,folder="fixture",status="running",build="9218157",role="host")
        self.host = s.pc,s.pawn,s.world,s.level,s.gri
        self.guest = s.guest,s.ally,s.other
        self.origin = s._unpack("fff",s.other+0x60)
        self.enterContext(patch.object(tp.live,"_session",side_effect=s.session))
        self.enterContext(patch.object(tp,"_process",side_effect=lambda session:session.identity))
        self.relocate = self.enterContext(patch.object(tp,"_relocate"))

    def tearDown(self):
        self.assertFalse(any(self.s.calls) or self.s.writes)
        self.relocate.assert_not_called()

    def read(self):
        return tp.guest_points(self.steam,self.host,self.guest,self.origin)

    def local(self):
        return tp.guest_points(self.steam,self.host,self.guest,self.origin,local=True)

    def sources(self,category="hidden"):
        return tp.guest_points(self.steam,self.host,self.guest,self.origin,sources=category)

    def giver(self,mission=1,board=0):
        s = self.s
        key = (s.world,s.level,1234,30,mission,34,3456,s.level,board,4567,1)
        return tp.travel_stations.Station(key,s.target,"Offer","side",())

    def test_quest_source_scan_never_uses_a_guest_as_host_or_launches_a_mission(self):
        s = self.s
        sources = (self.giver(),tp.travel_stations.Station((s.world,s.level,"hidden"),s.target,"hidden","hidden",()))
        with patch.object(tp.mission_map,"travel_sources",return_value=sources) as scan:
            self.assertEqual(self.read()[0].category,"objective")
            scan.assert_not_called()
            with patch.object(tp,"_mission") as objectives:
                result = self.sources("side")
                scan.assert_called_with(s,(s.pc,s.pawn,s.world),side_only=True)
                result += self.sources()
                objectives.assert_not_called()
            self.assertEqual([p.category for p in result],["side","hidden"])
            self.assertEqual(len(set(p.key for p in result)),2)
            self.assertTrue(all(p.landing and p.alternate and not p.step for p in result))
            self.assertEqual(scan.call_count,4)
            scan.assert_called_with(s,(s.pc,s.pawn,s.world),enemies=True)

    def test_pacing_giver_keeps_checked_anchor_and_latest_marker_only(self):
        npc,board,expired = self.giver(),self.giver(2,123),self.giver(3)
        x,y,z = npc.position
        moved = replace(npc,position=(x+9,y+18,z))
        with patch.object(tp.mission_map,"travel_sources",side_effect=[(npc,expired,board),(board,moved)]):
            found = self.sources("side")
        self.assertEqual(len(found),2)
        self.assertTrue(found[0].side_npc)
        self.assertEqual(found[0].position,moved.position)
        self.assertEqual(found[0].distance,round(dist(self.origin,moved.position)))
        self.assertFalse(found[1].side_npc)
        self.assertTrue(all(p.landing and p.alternate for p in found))

    def test_lost_side_offer_never_authorizes_a_stale_jump(self):
        a = self.giver()
        x,y,z = a.position
        for new in ((),(replace(a,position=(x+500,y,z)),),(self.giver(2),)):
            with patch.object(tp.mission_map,"travel_sources",side_effect=[(a,),new]):
                self.assertEqual(self.sources("side"),())

    def test_moving_enemy_does_not_invalidate_a_verified_drop(self):
        s = self.s
        drop = tp.travel_stations.Station((1,),s.target,"starter","hidden",())
        carrier = replace(drop,key=(s.world,s.level,"enemy",4),label="Enemy - other")
        with patch.object(tp.mission_map,"travel_sources",side_effect=[(drop,carrier),(drop,)]):
            self.assertEqual([p.label for p in self.sources()],["starter"])

    def test_stale_quest_item_or_director_invalidates_the_scan_and_no_offers_skip_floor_search(self):
        s = self.s
        item = tp.travel_stations.Station((1,),s.target,"starter","hidden",())
        for new in ((),(replace(item,key=(2,)),),(replace(item,position=(820.,470.,200.)),)):
            with self.subTest(new=new),patch.object(tp.mission_map,"travel_sources",
                    side_effect=[(item,),new]),self.assertRaises(PatchError):
                self.sources()
        with patch.object(tp.mission_map,"travel_sources",return_value=()),patch.object(tp,"_points") as scan:
            self.assertEqual(self.sources(),())
            scan.assert_not_called()

    def test_unreadable_mission_volumes_cannot_allow_side_landings(self):
        s = self.s
        item = self.giver()
        with patch.object(tp.mission_map,"travel_sources",return_value=(item,)),patch.object(
                tp.travel_stations,"stations",side_effect=self._unknown_trigger):
            self.assertEqual(self.sources("side"),())

    def test_recovery_checks_roster_and_map_without_building_destination_lists(self):
        with patch.object(tp,"_points") as scan:
            self.assertEqual(self.local(),tp.LocalRoute(()))
            scan.assert_not_called()
        self.assertEqual(self.s.calls,[False])
        route = tp._local_route
        def changed(*args):
            result = route(*args)
            self.s.memory[self.s.gri+0x1C8] = 1
            return result
        with patch.object(tp,"_local_route",side_effect=changed),self.assertRaises(PatchError):
            self.local()

    def test_guest_approach_is_allowed_only_for_the_fresh_unprotected_route(self):
        target, = self.read()
        self.assertTrue(target.alternate)
        with patch.object(tp.travel_stations,"stations",side_effect=self._unknown_trigger):
            target, = self.read()
        self.assertFalse(target.alternate)
        with patch.object(tp.travel_stations,"stations",side_effect=self._unknown_trigger),self.assertRaises(PatchError):
            self.local()

    @staticmethod
    def _unknown_trigger(s,world,level,*,triggers):
        triggers.extend([(level,0)]*1024)
        return ()

    def test_local_route_and_lateral_move_keep_pending_event_bounds_and_reject_damaged_data(self):
        from test_travel_route import Route
        s = Route()
        identity = ((s.stamp,s.level,0,s._path(s.level)),0,s.pawn,s.world,s.gri)
        selection = tp._selection(s,identity)
        s.mem[s.brush+0x60] = (3400.,430.,200.)
        route = tp._local_route(s,identity,selection)
        self.assertEqual(route.barriers,(((3400.,430.,200.),(180.,260.,260.)),))
        target, = tp._points(s,identity,s.origin,[])
        self.assertTrue(target.alternate)
        self.assertEqual(target.barriers,route.barriers)
        s.mem[s.brush+0x6C] = (180.,float("nan"),260.)
        with self.assertRaises(PatchError):
            tp._local_route(s,identity,selection)
        target, = tp._points(s,identity,s.origin,[])
        self.assertFalse(target.alternate)
        s.mem[s.event+0xA4] = 1
        self.assertEqual(tp._local_route(s,identity,selection),tp.LocalRoute(()))

    def test_scan_uses_guest_position_and_cylinder_but_host_mission(self):
        s = self.s
        s.fill(s._uint(s.other+0x434)+0x210,(98.,47.))
        s.fill(s.pawn+0x104,(40.,0.,0.))
        before = s.memory.copy()
        with patch.object(tp,"_points",wraps=tp._points) as scan:
            point, = self.read()
        self.assertEqual(s.calls,[False])
        self.assertIs(type(point),tp.Point)
        self.assertTrue(point.allowed)
        self.assertEqual((point.position,point.radius),(s.target,s.radius))
        self.assertEqual(point.distance,round(dist(self.origin,s.target)))
        self.assertNotEqual(point.distance,round(dist(s.origin,s.target)))
        _,identity,pos,_,guest,sources = scan.call_args.args
        self.assertTrue(guest)
        self.assertIsNone(sources)
        self.assertEqual(identity[1:],(s.ally,s.other,s.world,s.gri))
        self.assertEqual(tp._size(s,identity[2]),(98.,47.))
        self.assertEqual(pos,self.origin)
        self.assertEqual(s.memory,before)
        # A guest preview cannot be replayed as the host's own selection.
        with self.assertRaises(PatchError):
            tp.Navigator().move(self.steam,point)

    def test_rejects_unverified_steam_and_different_process(self):
        for field,invalid in (("role","guest"),("role","solo"),("build","wrong"),
                              ("pid",True),("pid",self.s.pid+1),("status","stopped"),("folder","")):
            with self.subTest(field=field),patch.dict(self.steam,{field:invalid}),self.assertRaises(PatchError):
                self.read()

    def test_no_chat_payload_arbitrary_destination_or_host_identity(self):
        s = self.s
        for field,value in (("origin","!tp 1 2 3"),("origin",list(self.origin)),
                            ("origin",(0.,0.,0.)),("origin",(True,44.,90.)),
                            ("origin",(float("nan"),44.,90.)),("origin",s.target),
                            ("origin",(self.origin[0]+100.,*self.origin[1:])),
                            ("guest",(s.pri,s.pc,s.pawn)),("guest",(s.guest,s.pc,s.other)),
                            ("guest",(s.pri,s.ally,s.other)),("guest",(s.guest,s.ally,s.pawn)),
                            ("guest",(s.guest,s.ally,0)),("guest","!tp another-player"),
                            ("host",list(self.host))):
            with self.subTest(field=field,value=value),patch.object(self,field,value),self.assertRaises(PatchError):
                self.read()
        # Even within the tolerance, the supplied origin cannot choose a destination.
        point, = self.read()
        with patch.object(self,"origin",(self.origin[0]+99.,*self.origin[1:])):
            self.assertEqual(self.read(),(point,))

    def test_rejects_every_stale_address_including_other_valid_guest(self):
        s = self.s
        other = (s.add("WillowPlayerReplicationInfo"),s.add("WillowPlayerController"),
                 s.add("WillowPlayerPawn"))
        pri,owner,body = other
        s.memory.update({s.gri+0x1C8:3,0x12008:pri,pri+0xA4:owner,pri+0xE0:s.world,
                         owner+0x190:body,owner+0x194:pri,owner+0xE0:s.world,
                         body+0xE0:s.world,body+0x1B0:owner,body+0x3EC:pri})
        self.assertTrue(self.read())
        for field,original,changed in (("guest",self.guest,other),("host",self.host,(s.engine,)*5)):
            for i,ref in enumerate(changed):
                value = (*original[:i],ref,*original[i+1:])
                with self.subTest(field=field,i=i),patch.object(self,field,value),self.assertRaises(PatchError):
                    self.read()
        with patch.dict(s.memory,{owner+0x190:s.other}),self.assertRaises(PatchError):
            self.read()

    def test_unsafe_or_departing_guest_and_unstable_zone_never_reach_scan(self):
        s = self.s
        with patch.object(tp,"_points") as scan:
            for addr,value in ((s.world+0x370,3),(s.world+0x418,1),(s.world+0x420,0),
                               (s.guest+0x1C4,2),(s.guest+0xA4,0),(s.guest+0x3DC,0x20),
                               (s.ally+0x194,s.pri),(s.ally+0x190,0),(s.ally+0xB8,16),
                               (s.other+0xE0,0),(s.other+0x1B0,s.pc),(s.other+0x3EC,s.pri),
                               (s.other+0x9C,0),(s.other+0x7AA,1),(s.other+0x104,8.),
                               (s.other+0x434,0),(s.other+0x60,float("inf"))):
                with self.subTest(address=addr),patch.dict(s.memory,{addr:value}),self.assertRaises(PatchError):
                    self.read()
            scan.assert_not_called()

    def test_rescan_rejects_roster_mission_or_position_change(self):
        s = self.s
        scan = tp._points
        for addr,value in ((s.other+0x60,self.origin[0]+100.),(s.other+0x104,12.),
                           (s.ally+0x190,0),(s.gri+0x1C8,1),(s.world+0x36C,0),
                           (s.world+0x418,1),(s.gri+0x354,0),(s.gri+0x27C+20*3+12,80)):
            def changed(*args):
                points = scan(*args)
                s.memory[addr] = value
                return points
            with (self.subTest(address=addr),patch.dict(s.memory),
                  patch.object(tp,"_points",side_effect=changed),self.assertRaises(PatchError)):
                self.read()

    def test_excludes_unavailable_malformed_and_unconfirmed_route_arrivals(self):
        point, = self.read()
        choices = (point,replace(point,allowed=False),replace(point,notice="Verifica il percorso"),
                   replace(point,landing=()),replace(point,landing=(1.,2.,float("nan"))),"!tp 1 2 3")
        with patch.object(tp,"_points",return_value=choices):
            self.assertEqual(self.read(),(point,))

    def test_high_interactive_diamonds_are_only_candidates_until_live_ground_checks(self):
        s = self.s
        s.memory[s.gri+0x27C+20*3+16] = 0
        s.fill(s._uint(s.world+0x3B0)+0x60,(875.,440.,500.))
        locations = ((830.,470.,1200.),(1120.,480.,1200.))
        for index,pos in enumerate(locations):
            actor = s.add("WillowInteractiveObject")
            s.memory[actor+0xE0] = s.world
            s.fill(actor+0x60,pos)
            s.fill(s.gri+0x1EC+24*index,(0.,0.,0.,actor,s.memory[0x13000],0))
        points = self.read()
        self.assertEqual(tuple(p.position for p in points),locations)
        for p in points:
            self.assertTrue(tp.probe_candidate(p))
            self.assertEqual((p.allowed,p.landing,p.barriers),(False,(),()))
            with self.assertRaises(PatchError):
                tp.Navigator().move(self.steam,p)

    def test_search_zone_retains_radius_without_a_static_arrival(self):
        self.s.memory[self.s.world+0x3B0] = 0
        point, = self.read()
        self.assertTrue(tp.probe_candidate(point))
        self.assertEqual((point.radius,point.position),(self.s.radius,self.s.target))

    def test_invalid_actor_does_not_become_probe_even_with_objective_and_position(self):
        s = self.s
        s.memory[s.gri+0x27C+20*3+16] = 0
        s.memory[s.world+0x3B0] = 0
        for name in ("FastTravelStation","LevelTravelStation","WillowPlayerPawn","WillowInteractiveObject"):
            with self.subTest(name=name):
                actor = s.add(name)
                s.memory[actor+0xE0] = s.world
                s.fill(actor+0x60,(s.target[0],s.target[1],s.target[2]+700))
                s.fill(s.gri+0x1EC,(*s.target,actor,s.memory[0x13000],0))
                self.assertEqual(self.read(),())

    def test_probe_does_not_override_route_protections_or_malformed_geometry(self):
        point, = self.read()
        candidate = replace(point,probe=True,landing=(),allowed=False)
        for field,value in (("notice","Verifica il percorso"),("notice","Passaggio di missione"),
                            ("kind","Passaggio di Tannis"),("category","exit"),("objective",0),
                            ("station_actor",123),("turnin_actor",123),("allowed",True),("probe",False),
                            ("landing",point.landing),("position",(0.,0.,0.)),("position",(0.,1.,float("nan"))),
                            ("barriers",(((1.,2.,3.),(5.,6.,0.)),)),("barriers",((1,2),))):
            invalid = replace(candidate,**{field:value})
            with self.subTest(field=field,value=value),patch.object(tp,"_points",return_value=(invalid,)):
                self.assertFalse(tp.probe_candidate(invalid))
                self.assertEqual(self.read(),())

    def test_never_exposes_raw_session_details(self):
        with patch.object(tp,"_points",side_effect=OSError("private data")),self.assertRaises(PatchError) as error:
            self.read()
        self.assertNotIn("private",str(error.exception))
