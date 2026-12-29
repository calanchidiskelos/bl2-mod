"""Synthetic mission journal, loaded actors and touch sequences through Navigator."""
import struct
import unittest
from dataclasses import replace
from unittest.mock import patch

from test_teleport import Fixture, PatchError, tp


class Route(Fixture):
    origin = (100.,100.,200.)
    target = (5100.,100.,200.)
    floor = (5180.,100.,100.)
    direct = (5180.,100.,200.)
    entry = (3020.,100.,200.)
    cursor = 0x40000

    def __init__(self):
        super().__init__()
        self.stage = self.obj("MissionObjectiveSetDefinition",self.mission)
        self.other = self.obj("MissionObjectiveDefinition",self.mission)
        self.other_mission = self.obj("MissionDefinition")
        self.mem[self.objective+0x28] = self.mission
        self.journal = self.allocate()
        self.mem[self.tracker+0x194] = (self.journal,1,1)
        self.mem[self.journal] = struct.pack("<IB15xI16x",self.mission,1,self.stage)
        self.active = self.pointers(self.stage+0x3C,self.objective)
        self.sequence = self.obj("Sequence",self.level)
        self.volume,self.brush,self.event,self.condition,self.action = self.trigger(3400.)
        self.pointers(self.level+0x3C,self.volume)

    def allocate(self):
        self.cursor += 0x1000
        return self.cursor

    def obj(self,kind,outer=0):
        obj = self.allocate()
        index = len(self.ids)+1
        self.classes[obj],self.ids[index] = kind,obj
        self.mem[obj+0x20],self.mem[obj+0x28] = index,outer
        return obj

    def pointers(self,address,*refs):
        ptr = self.allocate()
        self.mem[address],self.mem[ptr] = (ptr,len(refs),len(refs)),refs
        return ptr

    def connect(self,source,destination):
        out,links = self.allocate(),self.allocate()
        self.mem[source+0x58] = (out,2,2)
        self.mem[out] = (links,1,1)
        self.mem[links] = (destination,0)

    def trigger(self,x):
        volume = self.obj("TriggerVolume",self.level)
        brush = self.obj("BrushComponent",volume)
        event = self.obj("SeqEvent_Touch",self.sequence)
        condition = self.obj("SequenceEventEnableByMission",event)
        action = self.obj("WillowSeqAct_MissionCustomEvent",self.sequence)
        self.mem.update({
            volume+0xE0:self.world, volume+0x158:brush, volume+0x60:(x,100.,200.),
            brush+0x60:(x,100.,200.), brush+0x6C:(180.,260.,260.),
            event+0x98:volume, event+0xA4:0, event+0xB0:11, event+0xC0:condition,
            condition+0x40:self.mission, condition+0x44:2, condition+0x48:1,
            condition+0x4C:self.objective, condition+0x50:2, condition+0x54:(0,0,0),
            action+0xA4:self.mission,
        })
        self.pointers(volume+0x16C,event)
        self.connect(event,action)
        return volume,brush,event,condition,action


class MissionRouteTests(unittest.TestCase):
    def setUp(self):
        self.s = Route()
        self.nav = tp.Navigator()
        self.steam = {"pid":43,"folder":"fixture","build":"9218157","status":"running"}
        self.enterContext(patch.object(tp.live,"_session",side_effect=self.s.session))
        self.enterContext(patch.object(tp,"_process",side_effect=lambda s:s.stamp))
        self.approaches = self.enterContext(patch.object(tp.travel_floor,"approaches",
                                                        return_value=[self.s.entry]))

    def point(self):
        point, = self.nav.inspect(self.steam).points
        self.assertTrue(point.allowed)
        self.assertEqual(point.position,self.s.target)
        return point

    def ordinary(self):
        point = self.point()
        self.assertEqual((point.notice,point.landing),("",self.s.direct))
        return point

    def guest(self):
        identity,_ = tp._world(self.s,preview=True,shared=True)
        point, = tp._points(self.s,identity,self.s.origin,[],True)
        self.assertFalse(self.s.writes)
        return point

    def test_guest_dialogue_uses_the_first_walkable_stop_without_authorizing_host_move(self):
        s = self.s
        dialog = s.obj("GearboxSeqAct_TriggerDialog",s.sequence)
        s.connect(s.event,dialog)
        s.mem[dialog+0x58] = (0,0,0)
        with patch.object(tp.travel_floor,"_landings",return_value=[s.entry]):
            step = self.guest()
        self.assertEqual(step.position,s.target)
        self.assertEqual(step.landing,s.entry)
        self.assertTrue(tp.step_candidate(step))
        self.assertNotEqual(step.key,self.point().key)
        self.assertEqual(self.point().notice,"Verifica il percorso")
        self.assertFalse(tp.probe_candidate(step))
        for invalid in (dict(allowed=False),dict(barriers=()),dict(alternate=True),dict(probe=True),
                        dict(landing=s.target),dict(position=(0.,0.,0.)),dict(notice="warn"),
                        dict(category="side"),dict(objective=0),dict(turnin_actor=1),dict(station_actor=1)):
            self.assertFalse(tp.step_candidate(replace(step,**invalid)))
        with patch.dict(s.mem,{s.event+0xA4:1}):
            point = self.guest()
            self.assertFalse(point.step or point.notice)
            self.assertEqual(point.landing,s.direct)

    def test_guest_with_two_events_stops_before_the_first_and_does_not_use_wrong_side(self):
        s = self.s
        second,*_ = s.trigger(4300.)
        s.pointers(s.level+0x3C,second,s.volume)
        with patch.object(tp.travel_floor,"_landings",return_value=[(3990.,100.,200.),s.entry]):
            step = self.guest()
        self.assertTrue(tp.step_candidate(step))
        self.assertEqual((step.landing,len(step.barriers)),(s.entry,2))
        with patch.object(tp.travel_floor,"_landings",return_value=[(3990.,100.,200.)]):
            denied = self.guest()
        self.assertTrue(denied.notice)
        self.assertFalse(denied.step)

    def test_guest_path_is_rechecked_when_touch_disappears_during_navigation_scan(self):
        def consumed(*args):
            self.s.mem[self.s.event+0xA4] = 1
            return [self.s.entry]
        with patch.object(tp.travel_floor,"guest_approaches",side_effect=consumed),self.assertRaises(PatchError):
            self.guest()

    def test_guest_without_confirmed_approach_cannot_use_the_marker_as_fallback(self):
        s = self.s
        with patch.object(tp.travel_floor,"_landings",return_value=[]):
            point = self.guest()
        self.assertTrue(point.notice)
        self.assertFalse(tp.step_candidate(point) or tp.probe_candidate(point))
        with patch.object(tp.travel_floor,"_landings",return_value=[s.entry]),patch.dict(
                s.mem,{s.world+0x3B0:0}):
            probe = self.guest()
        self.assertTrue(tp.step_candidate(probe))
        self.assertFalse(probe.probe)

    def test_transition_alternative_guards_all_active_objectives_even_without_a_reference(self):
        s = self.s
        s.pointers(s.mission+0xE0,s.objective,s.other)
        s.pointers(s.stage+0x3C,s.objective,s.other)
        identity,_ = tp._world(s,preview=True,shared=True)
        def review(ref=0,*,alternates=True,count=1):
            diamond = tp.Point("station",s.target,"Exit","Uscita a piedi",5000,True,"",s.direct,
                               station_actor=s.actor,station_position=(4800.,100.,200.),objective=ref)
            point, = tp.travel_route.review(s,identity,s.origin,(diamond,),[(s.level,s.volume)]*count,
                                            tp._size,alternates=alternates)
            self.assertEqual((point.landing,point.notice),(s.direct,""))
            return point
        for ref in (0,s.other):
            point = review(ref)
            self.assertTrue(point.alternate)
            self.assertEqual(point.barriers,(((3400.,100.,200.),(180.,260.,260.)),))
        self.assertFalse(review(alternates=False).alternate)
        self.assertFalse(review(count=1024).alternate)
        with patch.dict(s.mem,{s.brush+0x6C:(180.,float("nan"),260.)}):
            self.assertFalse(review().alternate)
        s.pointers(s.mission+0xE0,s.other)
        self.assertFalse(review().alternate)
        self.approaches.assert_not_called()
        self.assertFalse(s.writes)

    def map_row(self,category):
        s = self.s
        turnin = category=="objective"
        return tp.Point(category,s.target,category,"Consegna" if turnin else "Terminale",
                        5000,True,"",s.direct,category,turnin_actor=s.actor if turnin else 0)

    def review_map(self,points,*,alternates=True,count=1):
        s = self.s
        identity,_ = tp._world(s,preview=True,shared=True)
        return tp.travel_route.review(s,identity,s.origin,points,[(s.level,s.volume)]*count,
                                      tp._size,alternates=alternates)

    def test_unlinked_map_rows_share_all_active_stage_barriers_in_a_single_pass(self):
        s = self.s
        rows = tuple(map(self.map_row,("fast","exit","ride","echo","side","hidden")))
        s.pointers(s.mission+0xE0,s.objective,s.other)
        s.pointers(s.stage+0x3C,s.other,s.objective)
        route = tp.travel_route
        with patch.object(route,"_crossings",wraps=route._crossings) as scan:
            result = self.review_map(rows)
            scan.assert_called_once()
        bounds = (((3400.,100.,200.),(180.,260.,260.)),)
        self.assertEqual(result,tuple(replace(p,alternate=True,barriers=bounds) for p in rows))
        self.assertEqual(self.review_map(rows,alternates=False),rows)
        self.assertEqual(self.review_map(rows,count=1024),rows)
        for addr,value in ((s.brush+0x6C,(180.,float("nan"),260.)),(s.tracker+0x194,(s.journal,2,1)),
                           (s.stage+0x3C,(s.active,0,1)),(s.mission+0xE0,(s.active,1,1))):
            with self.subTest(addr=addr),patch.dict(s.mem,{addr:value}):
                self.assertEqual(self.review_map(rows),rows)
        self.approaches.assert_not_called()
        self.assertFalse(s.writes)

    def test_full_scan_adds_barriers_only_to_guest_rows_and_keeps_the_mission_detour(self):
        s = self.s
        identity,_ = tp._world(s,preview=True,shared=True)
        def station(kind):
            return tp.travel_stations.Station((s.world,s.level,kind),(5000.,100.,200.),
                                              "Stop",kind,s.direct)
        def stations(*args,triggers):
            triggers.append((s.level,s.volume))
            return tuple(map(station,("fast","exit","ride")))
        with patch.object(tp.travel_stations,"stations",side_effect=stations),patch.object(
                tp.travel_echo,"recordings",return_value=(station("echo"),)):
            guests = tp._points(s,identity,s.origin,[])
            host = tp._points(s,identity,s.origin)
        self.assertEqual(guests[0].notice,"Passaggio di missione")
        self.assertEqual(guests[0].landing,s.entry)
        self.assertEqual([p.category for p in guests[1:]],["fast","exit","ride","echo"])
        for row,original in zip(guests[1:],host[1:]):
            self.assertFalse(original.alternate or original.barriers)
            self.assertEqual(row,replace(original,alternate=True,
                                         barriers=(((3400.,100.,200.),(180.,260.,260.)),)))
        self.assertFalse(s.writes)

    def test_map_alternatives_reject_incomplete_or_unreviewed_points_and_oversized_scans(self):
        s = self.s
        point = self.map_row("fast")
        rejected = tuple(replace(point,key=str(i),**fields) for i,fields in enumerate((
            {"allowed":False},{"landing":()},{"notice":"Passaggio di missione"},
            {"kind":"Passaggio di Tannis"},{"category":"unknown"},{"station_actor":s.actor})))
        self.assertEqual(self.review_map(rejected),rejected)
        events = [(s.objective,s.volume,s.event,2,((float(i),20.,30.),(10.,10.,10.)))
                  for i in range(65)]
        with patch.object(tp.travel_route,"_crossings",return_value=events):
            self.assertEqual(self.review_map((point,)),(point,))
        active = tuple(s.obj("MissionObjectiveDefinition",s.mission) for _ in range(33))
        s.pointers(s.mission+0xE0,*active)
        s.pointers(s.stage+0x3C,*active)
        with patch.object(tp.travel_route,"_crossings") as scan:
            self.assertEqual(self.review_map((point,)),(point,))
            scan.assert_not_called()

    def test_empty_tracker_turn_in_and_invalid_journal_are_distinct(self):
        s = self.s
        stop,turnin = self.map_row("ride"),self.map_row("objective")
        transition = replace(stop,key="station",station_actor=s.actor,station_position=s.target)
        rows = stop,turnin,transition
        with patch.dict(s.mem,{s.tracker+0x1DC:0}):
            self.assertEqual(self.review_map(rows),(replace(stop,alternate=True),turnin,transition))
        for address,value in ((s.gri+0x354,0),(s.tracker+0x1DC,None)):
            with patch.dict(s.mem,{address:value}):
                self.assertEqual(self.review_map(rows),rows)
        self.assertFalse(self.review_map(rows)[1].alternate)
        s.mem[s.journal] = struct.pack("<IB15xI16x",s.mission,3,s.stage)
        self.assertEqual(self.review_map(rows),
                         (replace(stop,alternate=True),replace(turnin,alternate=True),transition))
        self.assertEqual(self.review_map(rows,count=1024),rows)
        s.mem[s.journal] = struct.pack("<IB15xI16x",s.mission,4,s.stage)
        self.assertEqual(self.review_map(rows),rows)
        self.assertFalse(s.writes)

    def test_live_probe_carries_only_the_matching_trigger_bounds_and_cannot_move_host(self):
        s = self.s
        s.mem[s.world+0x3B0] = 0
        s.pointers(s.mission+0xE0,s.objective,s.other)
        s.pointers(s.stage+0x3C,s.objective,s.other)
        s.mem[s.other+0x48] = (0,0,0)
        s.marker(1,(5200.,150.,200.),objective=s.other)
        first,second = self.nav.inspect(self.steam).points
        self.assertTrue(tp.probe_candidate(first) and tp.probe_candidate(second))
        self.assertEqual(first.barriers,(((3400.,100.,200.),(180.,260.,260.)),))
        self.assertEqual(second.barriers,())
        self.assertFalse(first.allowed or first.landing)
        with self.assertRaises(PatchError):
            self.nav.move(self.steam,first)
        self.approaches.assert_not_called()
        self.assertFalse(s.writes)

    def test_probe_includes_dialog_and_off_axis_barrier_until_event_is_consumed(self):
        s = self.s
        s.mem[s.world+0x3B0] = 0
        dialog = s.obj("GearboxSeqAct_TriggerDialog",s.sequence)
        s.connect(s.event,dialog)
        s.mem[dialog+0x58] = (0,0,0)
        second,brush,event,*_ = s.trigger(4200.)
        s.mem[brush+0x60] = (4200.,1200.,200.)
        s.pointers(s.level+0x3C,second,s.volume)
        point, = self.nav.inspect(self.steam).points
        self.assertTrue(tp.probe_candidate(point))
        self.assertEqual(point.barriers,(((3400.,100.,200.),(180.,260.,260.)),
                                         ((4200.,1200.,200.),(180.,260.,260.))))
        s.mem[event+0xA4] = s.mem[s.event+0xA4] = 1
        point, = self.nav.inspect(self.steam).points
        self.assertTrue(tp.probe_candidate(point))
        self.assertFalse(point.barriers)

    def test_damaged_relevant_trigger_prevents_probe_unrelated_trigger_does_not(self):
        s = self.s
        s.mem[s.world+0x3B0] = 0
        out = s.mem[s.event+0x58][0]
        for address,value in ((s.tracker+0x194,(s.journal,2,1)),(s.stage+0x3C,(s.active,2,1)),
                              (out,(0,1,1)),(s.brush+0x6C,(180.,float("nan"),260.))):
            with self.subTest(address=address),patch.dict(s.mem,{address:value}):
                point, = self.nav.inspect(self.steam).points
                self.assertFalse(point.probe or point.allowed or point.landing)
                s.mem[s.condition+0x4C] = s.other
                other, = self.nav.inspect(self.steam).points
                self.assertTrue(tp.probe_candidate(other))
                self.assertEqual(other.barriers,())

    def test_one_live_crossing_moves_only_to_approach_and_preserves_return(self):
        s = self.s
        point = self.point()
        self.assertEqual((point.notice,point.landing),("Passaggio di missione",s.entry))
        self.assertEqual(point.objective,s.objective)
        self.assertTrue(point.reason)
        self.assertFalse(s.writes)
        self.nav.move(self.steam,point)
        self.assertEqual(s.writes,[s.entry])
        self.assertEqual(s.mem[s.event+0xA4],0)
        s.mem[s.event+0xA4] = 1
        self.assertTrue(self.nav.inspect(self.steam).can_return)
        self.ordinary()
        self.nav.move(self.steam,None)
        self.assertEqual(s.writes,[s.entry,s.origin])

    def test_area_uses_same_objective_via_a_dialog_link(self):
        s = self.s
        s.marker(0,(0.,0.,0.),objective=0)
        s.mem[s.gri+0x27C] = (*s.target,650,s.objective)
        dialog = s.obj("GearboxSeqAct_TriggerDialog",s.sequence)
        s.connect(s.event,dialog)
        s.connect(dialog,s.action)
        point = self.point()
        self.assertEqual((point.radius,point.objective),(650,s.objective))
        self.assertEqual((point.notice,point.landing),("Passaggio di missione",s.entry))
        self.assertFalse(s.writes)

    def test_only_the_known_gather_check_for_this_volume_is_a_mission_step(self):
        s = self.s
        prefix = "PandoraPark_Dynamic.TheWorld:PersistentLevel."
        paths = {s.action:prefix+"Main_Sequence.Episode10.SeqAct_IsInVolume_0",
                 s.volume:prefix+"TriggerVolume_1"}
        s.classes[s.action] = "SeqAct_IsInVolume"
        with patch.object(tp.travel_route.bl2_objects,"path",side_effect=lambda _,o:paths[o]):
            self.assertEqual(self.point().notice,"Passaggio di missione")
            paths[s.volume] = prefix+"TriggerVolume_2"
            self.ordinary()
        self.assertFalse(s.writes)

    def test_adjacent_diamond_and_echo_keep_their_own_destination(self):
        s = self.s
        s.pointers(s.mission+0xE0,s.objective,s.other)
        s.pointers(s.stage+0x3C,s.objective,s.other)
        s.mem[s.other+0x48] = (0,0,0)
        s.marker(1,(5200.,150.,200.),objective=s.other)
        echo = tp.travel_stations.Station((s.world,s.level),(5200.,50.,200.),"ECHO","echo",())
        with patch.object(tp.travel_echo,"recordings",return_value=(echo,)):
            linked,other,recording = self.nav.inspect(self.steam).points
        self.assertEqual((linked.notice,linked.landing),("Passaggio di missione",s.entry))
        self.assertEqual((other.objective,other.notice,other.landing),(s.other,"",s.direct))
        self.assertEqual((recording.category,recording.notice,recording.landing),("echo","",s.direct))
        self.assertFalse(s.writes)

    def test_dialog_only_and_nearby_approach_warn_without_moving(self):
        s = self.s
        dialog = s.obj("GearboxSeqAct_TriggerDialog",s.sequence)
        s.connect(s.event,dialog)
        s.mem[dialog+0x58] = (0,0,0)
        warning = self.point()
        self.assertEqual((warning.notice,warning.landing),("Verifica il percorso",s.direct))
        self.approaches.assert_not_called()
        s.connect(dialog,s.action)
        s.mem[s.pawn+0x60] = (s.entry[0]-100.,100.,200.)
        near = self.point()
        self.assertEqual((near.notice,near.landing),("Verifica il percorso",s.direct))
        self.approaches.assert_called_once()
        self.assertFalse(s.writes)

    def test_same_map_streamed_trigger_and_floor_only(self):
        s = self.s
        stream = s.obj("LevelStreaming",s.world)
        sector = s.obj("Level")
        s.pointers(s.world+0x314,stream)
        s.mem[stream+0x44] = sector
        s.mem[s.volume+0x28] = sector
        s.pointers(sector+0x3C,s.volume)
        names = {s.level:s._path(s.level),sector:"Ice_Dynamic.TheWorld.PersistentLevel"}
        s._path = names.__getitem__
        self.approaches.side_effect = lambda _,world,level,*args:[s.entry if level==sector else ()]
        point = self.point()
        self.assertEqual((point.notice,point.landing),("Passaggio di missione",s.entry))
        self.assertEqual([call.args[2] for call in self.approaches.call_args_list],[s.level,sector])
        names[sector] = "Other_Dynamic.TheWorld.PersistentLevel"
        self.ordinary()
        self.assertFalse(s.writes)

    def test_cylinder_requires_a_crossing_more_than_400_units_before_landing(self):
        s = self.s
        s.classes[s.volume] = "WillowTrigger"
        s.classes[s.brush] = "CylinderComponent"
        s.mem[s.brush+0x210] = (260.,180.)
        s.mem[s.volume+0x60] = (s.direct[0]-400.+180.,100.,200.)
        self.ordinary()
        self.approaches.assert_not_called()
        s.mem[s.volume+0x60] = (3400.,100.,200.)
        self.assertEqual(self.point().landing,s.entry)
        self.assertFalse(s.writes)

    def test_no_safe_approach_or_two_crossings_warn_but_keep_the_original_landing(self):
        s = self.s
        with patch.dict(s.mem,{s.event+0xA4:1}):
            ordinary = self.ordinary()
        self.approaches.return_value = [()]
        unsafe = self.point()
        self.approaches.return_value = [s.entry,(3750.,100.,200.)]
        second,*_ = s.trigger(4100.)
        s.pointers(s.level+0x3C,s.volume,second)
        ambiguous = self.point()
        for point in (unsafe,ambiguous):
            self.assertEqual((point.notice,point.landing),("Verifica il percorso",s.direct))
            self.assertNotEqual(point.key,ordinary.key)
            self.assertNotEqual(point.reason,ordinary.reason)
        self.assertFalse(s.writes)

    def test_only_the_enabled_uncrossed_event_for_this_stage_and_objective_counts(self):
        s = self.s
        out = s.mem[s.event+0x58][0]
        link = s.mem[out][0]
        for address,changed in (
                (s.stage+0x28,s.other_mission),(s.active,(s.other,)),
                (s.journal,struct.pack("<IB15xI16x",s.mission,3,s.stage)),
                (s.event+0xB0,10),(s.event+0xA4,1),(s.event+0x98,s.actor),
                (s.event+0xE8,4),(out+24,2),(link,(s.action,1)),
                (s.condition+0x44,1),(s.condition+0x48,0),(s.condition+0x50,1),
                (s.condition+0x40,s.other_mission),(s.condition+0x4C,s.other),
                (s.action+0xA4,s.other_mission),(s.action+0x28,s.level),
                (s.brush+0x28,s.actor),(s.volume+0xE0,s.level),
                (s.brush+0x60,(3400.,100.,5000.)),(s.brush+0x60,(3400.,4600.,200.))):
            with self.subTest(address=hex(address),changed=changed),patch.dict(s.mem,{address:changed}):
                self.ordinary()
        self.approaches.assert_not_called()
        self.assertFalse(s.writes)

    def test_stage_restrictions_and_change_during_floor_scan(self):
        s = self.s
        other = s.obj("MissionObjectiveSetDefinition",s.mission)
        restriction = s.pointers(s.condition+0x54,other)
        self.ordinary()
        s.mem[restriction] = (s.stage,)
        self.assertEqual(self.point().landing,s.entry)

        def advance(*args):
            s.mem[s.journal] = struct.pack("<IB15xI16x",s.mission,1,other)
            return [s.entry]

        self.approaches.side_effect = advance
        self.assertFalse(self.nav.inspect(self.steam).points)
        self.assertFalse(s.writes)

    def test_bad_journal_or_link_does_not_hide_the_original_diamond(self):
        s = self.s
        out = s.mem[s.event+0x58][0]
        for address,value in ((s.tracker+0x194,(s.journal,2,1)),(s.stage+0x3C,(s.active,2,1)),
                              (out,(0,1,1)),(s.brush+0x6C,(180.,float("nan"),260.))):
            with self.subTest(address=hex(address)),patch.dict(s.mem,{address:value}):
                self.ordinary()
        read = s._read
        with patch.object(s,"_read",side_effect=lambda addr,size:
                          b"short" if addr==s.journal else read(addr,size)):
            self.ordinary()
        with patch.dict(s.ids,{s.mem[s.event+0x20]:s.action}):
            self.ordinary()
        self.assertFalse(s.writes)

    def test_watch_drops_the_detour_after_the_event_even_if_the_diamond_is_unchanged(self):
        s = self.s
        point = self.point()
        self.assertEqual(point.notice,"Passaggio di missione")
        s.mem[s.event+0xA4] = 1
        updated, = self.nav.watch(self.steam).points
        self.assertEqual((updated.notice,updated.landing),("",s.direct))
        self.assertNotEqual(updated.key,point.key)
        with self.assertRaises(PatchError):
            self.nav.move(self.steam,point)
        self.assertNotIn(True,s.opens)
        self.assertFalse(s.writes)

    def test_new_warning_rejects_stale_direct_jump_just_before_write(self):
        s = self.s
        s.mem[s.event+0xA4] = 1
        before = self.ordinary()
        self.approaches.return_value = [()]
        s.before_write = lambda: s.mem.update({s.event+0xA4:0})
        with self.assertRaises(PatchError):
            self.nav.move(self.steam,before)
        self.assertIn(True,s.opens)
        self.assertFalse(s.writes)
        after = self.point()
        self.assertEqual((after.notice,after.landing),("Verifica il percorso",before.landing))
        self.assertNotEqual(after.key,before.key)

    def test_direct_jump_expires_when_the_stage_changes_with_the_same_marker(self):
        s = self.s
        s.mem[s.event+0xA4] = 1
        before = self.ordinary()
        other = s.obj("MissionObjectiveSetDefinition",s.mission)
        s.pointers(other+0x3C,s.objective)
        s.mem[s.journal] = struct.pack("<IB15xI16x",s.mission,1,other)
        with self.assertRaises(PatchError):
            self.nav.move(self.steam,before)
        self.assertFalse(s.writes)
        self.assertNotEqual(self.ordinary().key,before.key)

    def test_unconditional_touch_requires_an_explicit_update_to_the_exact_objective(self):
        s = self.s
        s.mem[s.event+0xC0] = 0
        self.ordinary()
        apply = s.obj("SeqAct_ApplyBehavior",s.sequence)
        update = s.obj("Behavior_UpdateMissionObjective",apply)
        s.pointers(apply+0xA4,update)
        s.connect(s.event,apply)
        s.mem[update+0x4C] = s.other
        self.ordinary()
        s.mem[update+0x4C] = s.objective
        point = self.point()
        self.assertEqual((point.notice,point.landing),("Passaggio di missione",s.entry))
        self.assertFalse(s.writes)
