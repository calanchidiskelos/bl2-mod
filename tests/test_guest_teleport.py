"""Simulate ordinary unmodified BL2 clients. No real chat messages."""
from ctypes import Structure, c_float
from dataclasses import replace
from itertools import count
from pathlib import Path
import sys
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from ingame import guest_teleport as tp
import teleport


class Actor:
    ids = count(1)

    def __init__(self,kind,**values):
        self.id = next(self.ids)
        self.Class = Record(Name=kind)
        self.bDeleteMe = False
        self.__dict__.update(values)

    def _get_address(self):
        return self.id


def make_player(world,x):
    pri = Actor("WillowPlayerReplicationInfo",WorldInfo=world,bIsSpectator=False,
                bOnlySpectator=False,bIsInactive=False,bFromPreviousLevel=False,bBot=False,
                bSaveGameLoaded=True,bGFxMenuOpen=0,bIsSaving=False,InjuredState=0,InjuredDeadState=0)
    pawn = Actor("WillowPlayerPawn",WorldInfo=world,PlayerReplicationInfo=pri,InjuredState=0,
                 Location=Record(X=x,Y=1.,Z=1.),Velocity=Record(X=0,Y=0,Z=0),GetHealth=lambda:100.)
    owner = Actor("WillowPlayerController",WorldInfo=world,PlayerReplicationInfo=pri,Pawn=pawn,
                  Rotation=object(),TradeManager=None,bReturningToMenu=False,IsPaused=lambda:False,
                  TeamMessage=Mock(return_value=None),ClientMessage=Mock(return_value=None),ClientSetLocation=Mock())
    def move(dest):
        pawn.Location = dest
        return True
    pawn.SetLocation = Mock(side_effect=move)
    pri.Owner = pawn.Controller = owner
    world.GRI.PRIArray.append(pri)
    return owner


def point(n,category="objective",allowed=True,notice=""):
    return teleport.Point(str(n),(n,1,10),f"Mappa {n}","Rombo",n,allowed,"",
                          (n,10,20),category,notice=notice)


class GuestTravelTests(unittest.TestCase):
    def setUp(self):
        self.now = 10.
        self.enterContext(patch.object(tp,"monotonic",side_effect=lambda:self.now))
        self.world = Actor("WorldInfo",NetMode=2,PreparingLevelNames=[],CommittedPersistentLevel=Actor("Level"),
            GRI=Actor("GRI",PRIArray=[],ActiveDuels=[],PotentialDuels=[]),
            Game=Actor("WillowCoopGameInfo",TravelCountdownInProcess=lambda:False,
                       TravelPostCountdownInProcess=lambda:False))
        self.host,self.guest,self.other = [make_player(self.world,x) for x in (10,30,80)]
        self.get_pc = lambda:self.host
        self.session = (tp.lobby._identity(self.host)[:4],object())
        self.queue = []
        self.tp = tp.Guests()

    def send(self,text,player=None):
        self.now += 2.
        return self.tp.receive(self.get_pc,player or self.guest,text,self.session,
                               lambda job:self.queue.append(job) or True)

    def finish(self,*points):
        self.tp.finish(self.get_pc,self.queue.pop(0),points)

    def last_text(self):
        return self.guest.TeamMessage.call_args.args[1]

    def test_private_list_ack_and_results_use_only_sender_and_host_pri(self):
        self.tp.log = Mock()
        self.assertTrue(self.send(" \t !TP    LiStA   "))
        self.assertEqual(self.queue[0].action,"lista")
        self.assertIn("Cerco",self.last_text())
        self.finish(point(1),point(2))
        self.assertEqual(self.guest.TeamMessage.call_count,4)
        for args,_ in self.guest.TeamMessage.call_args_list:
            self.assertIs(args[0],self.host.PlayerReplicationInfo)
            self.assertTrue(args[1].startswith("BL2 Mod | "))
            self.assertEqual(args[2:],("Say",8.))
        self.assertIn("2 - Mappa 2",self.last_text())
        self.guest.ClientMessage.assert_not_called()
        self.host.TeamMessage.assert_not_called()
        self.other.TeamMessage.assert_not_called()
        self.assertTrue(self.tp.log.info.called)
        self.assertNotIn("Mappa 2",str(self.tp.log.info.call_args_list))
        self.assertNotIn("LiStA",str(self.tp.log.info.call_args_list))

    def test_missing_or_throwing_team_message_uses_private_client_message(self):
        self.guest.TeamMessage.side_effect = TypeError("sdk")
        self.send("!tp lista")
        del self.guest.TeamMessage
        self.finish(point(1))
        self.assertEqual(self.guest.ClientMessage.call_count,3)
        text,kind,duration = self.guest.ClientMessage.call_args.args
        self.assertIn("1 - Mappa 1",text)
        self.assertEqual((kind,duration),("Event",4.))
        self.send("!tp 1")
        self.finish(point(1))
        self.guest.Pawn.SetLocation.assert_called_once()
        self.host.ClientMessage.assert_not_called()
        self.other.ClientMessage.assert_not_called()

    def test_failed_private_message_cannot_authorize_a_partial_list(self):
        self.tp.log = Mock()
        self.guest.TeamMessage.side_effect = [None,None,None,RuntimeError("secret")]
        self.guest.ClientMessage.side_effect = RuntimeError("secret")
        self.send("!tp lista")
        self.finish(point(1),point(2))
        self.assertFalse(self.tp._lists)
        self.assertNotIn("secret",str(self.tp.log.info.call_args_list))
        self.assertIn("non inviata",str(self.tp.log.info.call_args_list))
        self.guest.TeamMessage.side_effect = None
        self.send("!tp 1")
        self.assertIn("non valida",self.last_text())
        self.assertFalse(self.queue)
        self.guest.Pawn.SetLocation.assert_not_called()

    def test_movement_before_or_after_request_is_reported_without_moving(self):
        self.guest.Pawn.Velocity.X = 8.
        self.assertTrue(self.send("!tp"))
        self.assertIn("Fermati",self.last_text())
        self.assertFalse(self.queue)
        self.guest.Pawn.Velocity.X = 0.
        for obj,key,value in ((self.guest.Pawn.Velocity,"Z",12.),(self.guest.Pawn.Location,"X",150.)):
            with self.subTest(key=key):
                self.send("!tp")
                with patch.object(obj,key,value):
                    self.finish(point(1))
                self.assertIn("mosso",self.last_text())
        self.guest.Pawn.SetLocation.assert_not_called()

    def test_busy_expiry_missing_data_and_empty_result_have_distinct_replies(self):
        self.assertTrue(self.tp.receive(self.get_pc,self.guest,"!tp lista",self.session,lambda _:False))
        self.assertIn("occupato",self.last_text())
        self.send("!tp lista")
        self.now += 7.
        self.finish(point(1))
        self.assertIn("scaduta",self.last_text())
        self.send("!tp lista")
        self.tp.finish(self.get_pc,self.queue.pop(0),None)
        self.assertIn("non riuscita",self.last_text())
        self.send("!tp lista")
        self.finish()
        self.assertIn("Nessun arrivo",self.last_text())
        self.assertFalse(self.tp._lists)

    def test_missing_property_and_stale_roster_fail_closed_without_logging_user_data(self):
        self.tp.log = Mock()
        self.assertFalse(self.send("private chat"))
        self.tp.note("private chat")
        self.tp.log.info.assert_not_called()
        self.other.PlayerReplicationInfo.bIsInactive = True
        self.assertTrue(self.send("!tp lista"))
        self.assertIn("non confermata",self.last_text())
        self.other.PlayerReplicationInfo.bIsInactive = False
        del self.guest.PlayerReplicationInfo.InjuredDeadState
        self.assertTrue(self.send("!tp"))
        self.assertIn("non confermata",self.last_text())
        self.assertFalse(self.queue)
        self.assertNotIn("InjuredDeadState",str(self.tp.log.info.call_args_list))
        self.guest.Pawn.SetLocation.assert_not_called()

    def test_no_return_message_sent_to_a_replacement_player(self):
        self.send("!tp lista")
        self.world.GRI.PRIArray.remove(self.guest.PlayerReplicationInfo)
        replacement = make_player(self.world,30)
        self.finish(point(1))
        self.guest.TeamMessage.assert_called_once()
        replacement.TeamMessage.assert_not_called()
        self.assertFalse(self.tp._lists)

    def test_native_move_error_has_one_result_and_is_never_retried(self):
        self.guest.Pawn.SetLocation.side_effect = RuntimeError("private sdk failure")
        self.send("!tp")
        self.finish(point(1))
        self.assertIn("non confermata",self.last_text())
        self.guest.Pawn.SetLocation.assert_called_once()
        self.guest.ClientSetLocation.assert_not_called()

    def test_single_objective_moves_only_actual_sender_and_not_host_or_other_guest(self):
        self.assertTrue(self.send("!tp"))
        self.finish(point(501,"ride"),point(100))
        self.assertEqual(tp._xyz(self.guest.Pawn.Location),(100,10,20))
        self.guest.ClientSetLocation.assert_called_once()
        self.guest.Pawn.SetLocation.assert_called_once()
        self.host.Pawn.SetLocation.assert_not_called()
        self.other.Pawn.SetLocation.assert_not_called()
        self.other.ClientMessage.assert_not_called()

    def test_normal_chat_and_free_coordinates_are_ignored(self):
        for text in ("ciao","!tp 1 2 3","!tp -1","!tp 1;foo","!tp @altro","!tp 1\n","!tp 99.9",
                     "!tp lista 0","!"*500,None,42):
            self.assertFalse(self.send(text))
        self.assertFalse(self.send("!tp",self.host))
        self.assertFalse(self.queue)
        self.guest.TeamMessage.assert_not_called()
        self.guest.ClientMessage.assert_not_called()

    def test_list_is_private_one_use_and_bound_to_guest_and_landing(self):
        self.send("!tp")
        self.finish(point(201),point(202))
        self.guest.Pawn.SetLocation.assert_not_called()
        self.other.ClientMessage.assert_not_called()
        self.send("!tp 2",self.other)
        self.assertFalse(self.queue)
        self.send("!tp 2")
        self.finish(point(201),point(203))
        self.guest.Pawn.SetLocation.assert_not_called()
        self.send("!tp 2")
        self.assertFalse(self.queue)
        self.send("!tp lista 2")
        choices = tuple(point(i,"fast") for i in range(1,7))
        self.finish(*choices)
        self.send("!tp 5")
        self.finish(*choices)
        self.assertEqual(tp._xyz(self.guest.Pawn.Location),(5,10,20))

    def test_declines_unsafe_and_expired_points(self):
        self.send("!tp")
        self.finish(point(3,allowed=False),point(2,notice="Evento di missione"))
        self.guest.Pawn.SetLocation.assert_not_called()
        self.send("!tp lista")
        self.finish(point(4))
        self.now += 36
        self.send("!tp 1")
        self.assertFalse(self.queue)

    def test_no_move_after_loading_trading_departure_motion_or_revocation(self):
        for obj,key,value in ((self.world,"NetMode",3),(self.world,"CommittedPersistentLevel",Actor("Level")),
                               (self.guest,"TradeManager",object()),(self.guest.Pawn,"InjuredState",1),
                               (self.guest.Pawn.Velocity,"Z",50),(self.world.GRI,"ActiveDuels",[True]),
                               (self.guest.PlayerReplicationInfo,"bIsSaving",True),
                               (self.guest.PlayerReplicationInfo,"bIsSpectator",True),
                               (self.world.GRI,"PRIArray",self.world.GRI.PRIArray[::2]),
                               (self.guest.Pawn.Location,"X",1000)):
            with self.subTest(key=key):
                self.send("!tp")
                with patch.object(obj,key,value):
                    self.finish(point(1))
                self.guest.Pawn.SetLocation.assert_not_called()
        self.send("!tp")
        self.now += 7
        self.finish(point(1))
        self.guest.Pawn.SetLocation.assert_not_called()

    def test_no_client_move_if_collision_rejects_or_unconfirmed(self):
        self.guest.Pawn.SetLocation.side_effect = None
        self.guest.Pawn.SetLocation.return_value = False
        self.send("!tp")
        self.finish(point(1))
        self.assertIn("occupato",self.last_text())
        self.guest.ClientSetLocation.assert_not_called()

    def rejected(self):
        pawn = self.guest.Pawn
        pawn.GetCollisionHeight = Mock(return_value=80.)
        pawn.GetCollisionRadius = Mock(return_value=40.)
        pawn.FindSpot = Mock(side_effect=lambda extent,probe:(True,probe))
        pawn.FastTrace = Mock(return_value=True)
        pawn.Trace = Mock(side_effect=lambda a,b,end,start,actors:(
            self.world, Record(X=start.X,Y=start.Y,Z=start.Z-96.), Record(Z=1.)))
        def move(dest):
            if pawn.SetLocation.call_count==1:
                return False
            pawn.Location = dest
            return True
        pawn.SetLocation.side_effect = move
        return pawn

    def test_rejected_anchor_uses_only_one_verified_native_retry(self):
        pawn = self.rejected()
        self.send("!tp")
        self.finish(point(800))
        self.assertEqual(pawn.SetLocation.call_count,2)
        self.assertEqual(pawn.FindSpot.call_count,2)
        self.assertEqual(tp._xyz(pawn.FindSpot.call_args.args[0]),(40,40,80))
        self.assertEqual(tp._xyz(pawn.Location),(800,10,44))
        self.assertIs(pawn.Trace.call_args.args[4],False)
        self.assertIn("punto libero",self.last_text())
        self.guest.ClientSetLocation.assert_called_once_with(pawn.Location,self.guest.Rotation)
        self.host.Pawn.SetLocation.assert_not_called()
        self.other.Pawn.SetLocation.assert_not_called()

    def test_station_native_berth_permitted_only_for_selected_pedestrian_exit(self):
        pawn = self.rejected()
        station = replace(point(800,"exit"),position=(600,10,20))
        pawn.FindSpot.side_effect = lambda *_:(True,Record(X=890,Y=10,Z=20))
        self.send("!tp lista")
        self.finish(station)
        self.send("!tp 1")
        self.finish(station)
        self.assertEqual(tp._xyz(pawn.Location),(890,10,20))
        self.assertEqual(pawn.SetLocation.call_count,2)
        self.guest.ClientSetLocation.assert_called_once()

    def test_native_float_anchor_keeps_mission_xy_without_allowing_lateral_drift(self):
        class Vector(Structure):
            _fields_ = [(axis,c_float) for axis in "XYZ"]
        pawn = self.rejected()
        pawn.Location = Vector(30,1,1)
        target = replace(point(800),landing=(800.1,10.3,20.))
        self.send("!tp")
        self.finish(target)
        expected = tp._xyz(Vector(*target.landing))
        self.assertNotEqual(expected[:2],target.landing[:2])
        self.assertEqual(tp._xyz(pawn.Location),(*expected[:2],44.))
        self.assertEqual(pawn.SetLocation.call_count,2)
        self.guest.ClientSetLocation.assert_called_once()

    def test_invalid_first_clearance_does_not_prevent_safe_vertical_probe(self):
        pawn = self.rejected()
        pawn.FindSpot.side_effect = [(True,Record(X=801,Y=10,Z=20)),(True,Record(X=800,Y=10,Z=44))]
        self.send("!tp")
        self.finish(point(800))
        self.assertEqual([args[1].Z for args,_ in pawn.FindSpot.call_args_list],[20,44])
        self.assertEqual([tp._xyz(args[0]) for args,_ in pawn.SetLocation.call_args_list],
                         [(800,10,20),(800,10,44)])
        self.guest.ClientSetLocation.assert_called_once()

    def test_failed_probe_and_rejected_retry_have_distinct_private_diagnostics(self):
        pawn = self.rejected()
        self.tp.log = Mock()
        pawn.FastTrace.return_value = False
        self.send("!tp")
        self.finish(point(800))
        self.assertIn("Nessun punto alternativo",str(self.tp.log.info.call_args_list))
        pawn.SetLocation.assert_called_once()
        pawn.FastTrace.return_value = True
        pawn.SetLocation.side_effect = [False,False]
        self.send("!tp")
        self.finish(point(800))
        self.assertIn("rifiutato anche il punto alternativo",str(self.tp.log.info.call_args_list))
        self.assertNotIn("800",str(self.tp.log.info.call_args_list))
        self.guest.ClientSetLocation.assert_not_called()

    def test_no_retry_after_unknown_result_or_false_with_partial_movement(self):
        pawn = self.rejected()
        for result in (None,0,1,(True,),False):
            with self.subTest(result=result):
                def ambiguous(_):
                    if result is False:
                        pawn.Location.X += 1
                    return result
                pawn.SetLocation.reset_mock()
                pawn.SetLocation.side_effect = ambiguous
                self.send("!tp")
                self.finish(point(800))
                pawn.SetLocation.assert_called_once()
                self.assertIn("non confermata",self.last_text())
        pawn.FindSpot.assert_not_called()
        self.guest.ClientSetLocation.assert_not_called()

    def test_reject_changed_mission_route_drop_wall_and_stale_guest(self):
        pawn = self.rejected()
        for failure in ("lateral","far","invalid","outside","wall","drop","steep","duel","late"):
            with self.subTest(failure=failure):
                pawn.SetLocation.reset_mock()
                target = point(800)
                if failure=="outside":
                    target = replace(target,radius=20)
                def find(extent,probe):
                    if failure=="lateral":
                        probe.X += 8
                    if failure=="far":
                        probe.Z += 100
                    if failure=="invalid":
                        return (1,probe)
                    if failure=="duel":
                        self.world.GRI.ActiveDuels = [True]
                    if failure=="late":
                        self.now += 7.
                    return True,probe
                pawn.FindSpot.side_effect = find
                pawn.FastTrace.return_value = failure!="wall"
                pawn.Trace.side_effect = lambda *args: (
                    None if failure=="drop" else self.world,Record(X=800,Y=10,Z=-54),
                    Record(Z=.7 if failure=="steep" else 1.))
                self.send("!tp")
                self.finish(target)
                self.world.GRI.ActiveDuels = []
                pawn.SetLocation.assert_called_once()
                self.guest.ClientSetLocation.assert_not_called()

    def test_never_attempt_third_move_or_sync_unconfirmed_spot(self):
        pawn = self.rejected()
        for outcome in (False,None,True):
            with self.subTest(outcome=outcome):
                pawn.SetLocation.reset_mock()
                pawn.SetLocation.side_effect = [False,outcome]
                self.send("!tp")
                self.finish(point(800))
                self.assertEqual(pawn.SetLocation.call_count,2)
                self.guest.ClientSetLocation.assert_not_called()

    def test_throttle_and_session_binding(self):
        self.send("!tp")
        self.now -= 1.8
        self.send("!tp")
        self.assertEqual(len(self.queue),1)
        self.session = (self.session[0],object())
        self.send("!tp")
        self.finish(point(1))
        self.guest.Pawn.SetLocation.assert_not_called()

    def walking_party(self):
        for owner,x,name in ((self.host,1800,"HostName"),(self.guest,40,"Sender"),
                             (self.other,3200,"<Ally>!_\n")):
            owner.PlayerReplicationInfo.PlayerName = name
            body = owner.Pawn
            body.Physics,body.DrivenVehicle = 1,None
            body.Location = Record(X=x,Y=1.,Z=80.)
            body.GetCollisionHeight = lambda:80.
            body.GetCollisionRadius = lambda:40.
        pawn = self.guest.Pawn
        pawn.FindSpot = Mock(side_effect=lambda size,probe:(True,probe))
        pawn.FastTrace = Mock(return_value=True)
        pawn.Trace = Mock(side_effect=lambda a,b,end,start,actors:(
            self.world,Record(X=start.X,Y=start.Y,Z=0.),Record(Z=1.)))
        return pawn

    def test_first_page_adds_private_allies_without_changing_map_ids(self):
        self.walking_party()
        self.tp.log = Mock()
        self.send("!tp lista")
        self.finish(*(point(i) for i in range(1,7)))
        text = [args[1] for args,_ in self.guest.TeamMessage.call_args_list]
        self.assertIn("!tp lista 2",text[1])
        self.assertIn("!tp alleati",text[1])
        self.assertIn("4 - Mappa 4",text[-2])
        self.assertIn("91 - Host HostName",text[-1])
        self.assertIn("92 - Ally_",text[-1])
        for name in ("Sender","!","<",">","\n"):
            self.assertNotIn(name,text[-1])
        for name in ("HostName","Sender","Ally"):
            self.assertNotIn(name,str(self.tp.log.info.call_args_list))
        self.host.TeamMessage.assert_not_called()
        self.other.TeamMessage.assert_not_called()
        self.send("!tp 4")
        self.finish(point(4))
        self.assertEqual(tp._xyz(self.guest.Pawn.Location),(4,10,20))

    def test_join_host_or_guest_without_objectives_uses_one_open_verified_spot(self):
        for command,n,target in (("!tp lista",91,self.host),("!tp ALLEATI",92,self.other)):
            with self.subTest(n=n):
                pawn = self.walking_party()
                pawn.SetLocation.reset_mock()
                self.guest.ClientSetLocation.reset_mock()
                self.send(command)
                self.finish()
                self.assertIn(str(n),self.last_text())
                self.send(f"!tp {n}")
                self.finish()
                pawn.SetLocation.assert_called_once()
                self.assertEqual(tp._xyz(pawn.Location),(target.Pawn.Location.X+124,1.,90.))
                self.assertEqual(tp._xyz(pawn.FindSpot.call_args.args[0]),(40,40,80))
                self.assertEqual(pawn.Trace.call_count,6)
                self.guest.ClientSetLocation.assert_called_once_with(pawn.Location,self.guest.Rotation)
                self.host.Pawn.SetLocation.assert_not_called()
                self.other.Pawn.SetLocation.assert_not_called()
                self.assertIn("vicino al compagno",self.last_text())

    def test_no_ally_by_guess_name_or_another_guests_list(self):
        pawn = self.walking_party()
        self.assertFalse(self.send("!tp HostName"))
        self.assertFalse(self.send("!tp alleati 91"))
        self.send("!tp 91")
        self.assertFalse(self.queue)
        self.send("!tp alleati")
        self.finish(point(100))
        self.assertNotIn("Mappa",self.last_text())
        self.send("!tp 91",self.other)
        self.assertFalse(self.queue)
        self.send("!tp 1")
        self.assertFalse(self.queue)
        self.send("!tp 91")
        self.assertFalse(self.queue)
        self.send("!tp alleati")
        self.finish()
        self.now += 36
        self.send("!tp 92")
        self.assertFalse(self.queue)
        pawn.SetLocation.assert_not_called()

    def test_stationary_target_required_at_list_and_again_on_selection(self):
        pawn = self.walking_party()
        target = self.other
        body,pri = target.Pawn,target.PlayerReplicationInfo
        for obj,key,value in ((body,"Physics",2),(body,"DrivenVehicle",object()),
                              (body,"InjuredState",1),(body,"WorldInfo",object()),
                              (body,"GetHealth",lambda:0),(body.Velocity,"X",9),
                              (pri,"bSaveGameLoaded",False),(pri,"bIsSaving",True),
                              (pri,"bGFxMenuOpen",1),(target,"TradeManager",object()),
                              (target,"bReturningToMenu",True)):
            with self.subTest(key=key):
                with patch.object(obj,key,value):
                    self.send("!tp alleati")
                    self.finish()
                    self.assertNotIn("92 -",self.last_text())
                self.send("!tp alleati")
                self.finish()
                self.send("!tp 92")
                with patch.object(obj,key,value):
                    self.finish()
                    self.assertIn("non è più disponibile",self.last_text())
        pawn.SetLocation.assert_not_called()

    def test_never_follow_moved_replaced_or_departing_target(self):
        pawn = self.walking_party()
        for mode in ("moved","changed","duel","scan","during"):
            with self.subTest(mode=mode):
                self.send("!tp alleati")
                self.finish()
                self.send("!tp 92")
                if mode=="moved":
                    self.other.Pawn.Location.X += 1000
                if mode=="changed":
                    self.other.Pawn.id += 100
                if mode=="duel":
                    self.world.GRI.ActiveDuels = [True]
                if mode=="during":
                    def change(size,probe):
                        self.other.Pawn.Location.X += 2
                        return True,probe
                    pawn.FindSpot.side_effect = change
                self.tp.finish(self.get_pc,self.queue.pop(0),None if mode=="scan" else ())
                self.world.GRI.ActiveDuels = []
                pawn.SetLocation.assert_not_called()
                self.guest.ClientSetLocation.assert_not_called()

    def test_ally_avoids_blocked_spot_and_never_stacks_on_other_players(self):
        pawn = self.walking_party()
        self.other.Pawn.Location.X = self.host.Pawn.Location.X+124
        pawn.FastTrace.side_effect = [True,False,True]
        self.send("!tp alleati")
        self.finish()
        self.send("!tp 91")
        self.finish()
        self.assertEqual(tp._xyz(pawn.Location),(1800,125.,90.))
        self.assertEqual(pawn.FindSpot.call_count,3)
        pawn.SetLocation.assert_called_once()

    def test_no_ally_move_over_ledge_wall_unsafe_floor_or_failed_probe(self):
        for reason in ("wall","drop","steep","edge","occupied","mismatch","near"):
            with self.subTest(reason=reason):
                pawn = self.walking_party()
                if reason=="wall":
                    pawn.FastTrace.return_value = False
                if reason=="near":
                    pawn.Location.X = self.host.Pawn.Location.X-150
                if reason=="occupied":
                    pawn.FindSpot.side_effect = lambda size,probe:(False,probe)
                if reason=="mismatch":
                    pawn.FindSpot.side_effect = lambda size,probe:(True,self.host.Pawn.Location)
                if reason in ("drop","steep","edge"):
                    def trace(a,b,end,start,actors):
                        bad = reason=="drop" or (reason=="edge" and start.Z<100)
                        return (None if bad else self.world,Record(X=start.X,Y=start.Y,Z=0.),
                                Record(Z=.5 if reason=="steep" else 1.))
                    pawn.Trace.side_effect = trace
                self.send("!tp lista")
                self.finish()
                self.send("!tp 91")
                self.finish()
                self.assertLessEqual(pawn.FindSpot.call_count,8)
                pawn.SetLocation.assert_not_called()
                self.guest.ClientSetLocation.assert_not_called()

    def test_no_second_ally_move_or_client_sync_on_rejection_or_unknown_outcome(self):
        pawn = self.walking_party()
        for result in (False,None,True,RuntimeError("private")):
            with self.subTest(result=result):
                pawn.SetLocation.reset_mock()
                pawn.SetLocation.side_effect = [result]
                self.send("!tp alleati")
                self.finish()
                self.send("!tp 91")
                self.finish()
                pawn.SetLocation.assert_called_once()
                self.guest.ClientSetLocation.assert_not_called()
                self.send("!tp 91")
                self.assertFalse(self.queue)
