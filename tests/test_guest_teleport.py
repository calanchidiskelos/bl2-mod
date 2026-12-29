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
import party_size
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
                 bHidden=False,bUnderMatineeControl=False,bUnderMatineeAnimControl=False,
                 bViewingThirdPersonMenu=False,DrivenVehicle=None,bAwaitingInjuredRespawn=False,bAwaitingRespawn=False,
                 Location=Record(X=x,Y=1.,Z=1.),Velocity=Record(X=0,Y=0,Z=0),GetHealth=lambda:100.)
    owner = Actor("WillowPlayerController",WorldInfo=world,PlayerReplicationInfo=pri,Pawn=pawn,
                  Rotation=object(),TradeManager=None,bReturningToMenu=False,IsPaused=lambda:False,
                  bCinematicMode=False,bCinematicModeHidePlayer=False,bKismetEnabledCinematicMode=False,
                  bIgnoreMoveInput=0,bIgnoreLookInput=0,bIgnoreButtonInput=0,SetCinematicMode=Mock(),
                  bIsInHolding=False,bAwaitingRespawnDontSetCinematicMode=False,
                  bClientSimulatingViewTarget=False,bViewingThirdPersonMenu=False,CurrentThirdPersonMovie=None,
                  IsMissionMoviePlaying=lambda:False,IsLoadingMoviePlaying=lambda:False,
                  IsAnyBinkMoviePlaying=lambda:False,GetViewTarget=lambda:pawn,
                  TeamMessage=Mock(return_value=None),ClientMessage=Mock(return_value=None),ClientSetLocation=Mock())
    def move(dest,rotation,flag1,flag2):
        pawn.Location = dest
        return True
    owner.TeleportPlayer = Mock(side_effect=move)
    pri.Owner = pawn.Controller = owner
    world.GRI.PRIArray.append(pri)
    return owner


def point(n,category="objective",allowed=True,notice=""):
    return teleport.Point(str(n),(n,1,10),f"Mappa {n}","Rombo",n,allowed,"",
                          (n,10,20),category,notice=notice)


def impact(actor,start,z,normal=1.):
    if actor is None:
        return Record(HitActor=None)
    return Record(HitActor=actor,HitLocation=Record(X=start.X,Y=start.Y,Z=z),
                  HitNormal=Record(X=0.,Y=0.,Z=normal))


def equip_probe(pawn,floor):
    """Separate the long vertical ground rays from short sight lines to the destination."""
    weapon = Actor("WillowWeapon",Owner=pawn,Instigator=pawn,WorldInfo=pawn.WorldInfo,
                   ground=Mock(side_effect=floor),obstacle=Mock(return_value=None))
    def fire(*,StartTrace,EndTrace,bTestTrace):
        if bTestTrace is not True:
            raise AssertionError("A teleport probe must never fire the weapon")
        start,end = StartTrace,EndTrace
        if start.X==end.X and start.Y==end.Y and start.Z-end.Z>=100:
            hit = weapon.ground(start)
        else:
            hit = impact(weapon.obstacle(start,end),end,end.Z)
        return hit,start,end
    weapon.CalcWeaponFire = Mock(side_effect=fire)
    pawn.Weapon = weapon


class GuestTravelTests(unittest.TestCase):
    def setUp(self):
        self.now = 10.
        self.enterContext(patch.object(tp,"monotonic",side_effect=lambda:self.now))
        self.world = Actor("WorldInfo",NetMode=2,PreparingLevelNames=[],CommittedPersistentLevel=Actor("Level"),
            GRI=Actor("GRI",PRIArray=[],ActiveDuels=[],PotentialDuels=[]),
            Game=Actor("WillowCoopGameInfo",TravelCountdownInProcess=lambda:False,
                       TravelPostCountdownInProcess=lambda:False,TravelCountdownTime=0,TravelPostCountdownTime=0))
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
        job = self.queue.pop(0)
        for _ in range(70):
            job = self.tp.finish(self.get_pc,job,points)
            if type(job) is not tp.Request:
                return
            self.now += .045
        self.fail("Marker search did not terminate")

    def last_text(self):
        return self.guest.TeamMessage.call_args.args[1]

    def finish_local(self,*barriers):
        self.tp.finish(self.get_pc,self.queue.pop(0),teleport.LocalRoute(barriers))

    def test_short_commands_exact_only_and_private_info_never_consumes_a_selection(self):
        for action in ("ammo","mods","stats","ping","back","stuck"):
            self.assertTrue(self.tp.is_command("  !"+action.upper()+"\t"))
            for bad in ("!"+action+" 1","!tp "+action,"!"+action+"\n","!"+action+";foo"):
                self.assertFalse(self.send(bad))
        self.send("!tp list")
        self.finish(point(1200))
        self.guest.Pawn.Velocity.X = 240
        self.tp.info = Mock(return_value=["abc"*26,"two","three","four"])
        for action in ("ammo","mods","stats","ping"):
            self.guest.TeamMessage.reset_mock()
            self.send("!"+action)
            self.tp.info.assert_called_with(self.host,self.guest,action)
            self.tp.receive(self.get_pc,self.guest,"!ping",self.session,self.queue.append)
            self.assertEqual(self.guest.TeamMessage.call_count,3)
            longest = 68 if action=="ammo" else 60
            self.assertEqual(max(len(c.args[1]) for c in self.guest.TeamMessage.call_args_list),longest)
            self.assertTrue(self.last_text().endswith("three"))
        self.assertEqual(self.tp.info.call_count,4)
        self.assertFalse(self.queue)
        self.guest.Pawn.Velocity.X = 0
        self.send("!tp 1")
        self.finish(point(1200))
        self.guest.TeleportPlayer.assert_called_once()
        self.host.TeamMessage.assert_not_called()
        self.other.TeamMessage.assert_not_called()

    def test_info_fails_privately_when_unavailable_and_rejects_foreign_or_busy_senders(self):
        self.tp.info = Mock(side_effect=[RuntimeError("private"),"private\nother",()])
        for _ in range(3):
            self.send("!stats")
            self.assertIn(tp._REPLIES["no_info"],self.last_text())
        self.guest.PlayerReplicationInfo.bGFxMenuOpen = True
        self.send("!ping")
        self.assertIn(tp._REPLIES["menu"],self.last_text())
        self.guest.PlayerReplicationInfo.bGFxMenuOpen = False
        self.world.GRI.ActiveDuels = [True]
        self.send("!mods")
        self.assertIn(tp._REPLIES["duel"],self.last_text())
        self.world.GRI.ActiveDuels = []
        self.world.GRI.PRIArray.remove(self.guest.PlayerReplicationInfo)
        self.send("!ammo")
        self.assertEqual(self.tp.info.call_count,3)
        self.assertNotIn("private",str(self.guest.TeamMessage.call_args_list))
        self.assertFalse(self.queue)

    def test_results_count_one_confirmed_jump_or_failure_never_a_list_or_retry(self):
        self.tp.on_result = Mock()
        self.send("!tp go")
        self.finish(point(800),point(900))
        self.tp.on_result.assert_not_called()
        self.rejected()
        self.send("!tp 1")
        self.finish(point(800))
        self.assertEqual(self.guest.TeleportPlayer.call_count,2)
        self.tp.on_result.assert_called_once_with(self.guest,True)
        self.tp.on_result.side_effect = RuntimeError("counter")
        self.send("!tp go")
        self.guest.PlayerReplicationInfo.bGFxMenuOpen = True
        self.finish(point(900))
        self.tp.on_result.assert_called_with(self.guest,False)
        self.assertEqual(self.tp.on_result.call_count,2)
        self.assertIn(tp._REPLIES["menu"],self.last_text())

    def test_back_uses_actual_departure_once_for_same_guest_and_stuck_does_not_overwrite(self):
        pawn = self.walking_party()
        self.send("!tp go")
        pawn.Location.X = 85.
        self.finish(replace(point(800),landing=(800,10,80)))
        self.send("!back",self.other)
        self.assertFalse(self.queue)
        self.send("!stuck")
        self.finish_local()
        self.assertGreater(tp.dist((800,10,80),tp._xyz(pawn.Location)),60)
        self.assertLess(tp.dist((800,10,80),tp._xyz(pawn.Location)),120)
        self.send("!back")
        self.finish_local()
        self.assertEqual(tp._xyz(pawn.Location),(85.,1.,88.))
        self.send("!back")
        self.assertIn(tp._REPLIES["no_back"],self.last_text())
        self.assertFalse(self.queue)
        self.other.TeleportPlayer.assert_not_called()
        self.host.TeleportPlayer.assert_not_called()

    def test_return_is_not_saved_on_sync_failure_and_does_not_survive_session_or_expiry(self):
        self.walking_party()
        self.guest.ClientSetLocation.return_value = False
        self.send("!tp go")
        self.finish(point(800))
        self.assertFalse(self.tp._back)
        self.guest.ClientSetLocation.return_value = None
        self.send("!tp go")
        self.finish(point(1200))
        self.now += tp._BACK_TTL-3
        self.send("!back")
        self.now += 1.1
        self.finish_local()
        self.assertIn(tp._REPLIES["no_back"],self.last_text())
        self.tp.service_arrivals(self.get_pc,self.session)
        self.assertFalse(self.tp._back)
        self.send("!tp go")
        self.finish(point(1500))
        self.session = self.session[0],object()
        self.send("!back")
        self.assertFalse(self.queue or self.tp._back)

    def test_stuck_cannot_cross_a_wall_trigger_or_unsupported_floor_or_reuse_normal_scan(self):
        for failure in ("wall","floor","trigger","menu","duel","stale","scan","air","unarmed"):
            with self.subTest(failure=failure):
                pawn = self.walking_party()
                self.send("!stuck")
                if failure=="wall":
                    pawn.Weapon.obstacle.return_value = self.world
                if failure=="floor":
                    pawn.Weapon.ground.side_effect = lambda start:impact(self.world,start,-200.)
                if failure=="menu":
                    self.guest.PlayerReplicationInfo.bGFxMenuOpen = True
                if failure=="duel":
                    self.world.GRI.PotentialDuels = [True]
                if failure=="stale":
                    self.now += 6.
                if failure=="air":
                    pawn.Physics = 2
                if failure=="unarmed":
                    pawn.Weapon = None
                if failure=="trigger":
                    self.finish_local(((40.,1.,80.),(300.,300.,160.)))
                elif failure=="scan":
                    self.finish(point(900))
                else:
                    self.finish_local()
                self.world.GRI.PotentialDuels = []
                self.guest.PlayerReplicationInfo.bGFxMenuOpen = False
                self.guest.TeleportPlayer.assert_not_called()
                self.guest.ClientSetLocation.assert_not_called()

    def test_transition_diamond_with_host_on_exit_uses_only_guest_and_real_terminal_bounds(self):
        pawn = self.walking_party()
        pawn.Location.X = -45801.
        pawn.Weapon.obstacle.return_value = self.host.Pawn
        self.tp.log = Mock()
        # A 47601-unit trip to an exit one unit from the stationary host.
        # The east alternative is near the marker but too far from the terminal.
        target = replace(point(1750),position=(1750.,1.,80.),landing=(1800.,1.,81.),
                         kind="Uscita a piedi",station_actor=123,station_position=(1150.,1.,80.),
                         alternate=True)
        self.send("!tp go")
        self.finish(target)
        self.guest.TeleportPlayer.assert_called_once()
        self.guest.ClientSetLocation.assert_called_once()
        self.assertEqual(tp._xyz(pawn.Location),(1670.,1.,88.))
        self.assertEqual(tp._xyz(self.host.Pawn.Location),(1800.,1.,80.))
        self.host.TeleportPlayer.assert_not_called()
        self.host.ClientSetLocation.assert_not_called()
        self.assertIn(tp._REPLIES["adjusted"],self.last_text())
        self.assertIn(tp._NOTES["exit_busy"],str(self.tp.log.info.call_args_list))

    def test_numbered_transition_keeps_clear_of_terminal_and_stationary_host(self):
        pawn = self.walking_party()
        pawn.Weapon.obstacle.return_value = self.host.Pawn
        # Grass_P: exit ~190.41 from the station, 85.78 below it. East
        # would place the guest within 100 of the terminal after grounding.
        target = replace(point(1600),landing=(1800.,1.,81.),station_actor=123,
                         station_position=(1970.,1.,166.78),alternate=True)
        self.send("!tp list")
        self.finish(target)
        self.send("!tp 1")
        self.finish(target)
        self.guest.TeleportPlayer.assert_called_once()
        self.assertEqual(tp._xyz(pawn.Location),(1670.,1.,88.))
        self.host.TeleportPlayer.assert_not_called()
        self.assertEqual(tp._xyz(self.host.Pawn.Location),(1800.,1.,80.))

    def test_rejected_transition_cannot_retry_above_pedestrian_height_limit(self):
        self.walking_party()
        self.guest.TeleportPlayer.side_effect = lambda *_:False
        target = replace(point(800),landing=(800.,1.,81.),station_actor=123,
                         station_position=(1000.,1.,-218.),alternate=True)
        self.send("!tp go")
        self.finish(target)
        self.guest.TeleportPlayer.assert_called_once()
        self.guest.ClientSetLocation.assert_not_called()
        self.host.TeleportPlayer.assert_not_called()
        self.assertIn(tp._REPLIES["exit_space"],self.last_text())

    def test_occupied_transition_keeps_guards_and_binds_real_terminal_to_numbered_choice(self):
        pawn = self.walking_party()
        target = replace(point(1750),landing=(1800.,1.,81.),station_actor=123,
                         station_position=(1450.,1.,80.),alternate=True)
        self.send("!tp list")
        self.finish(target)
        self.send("!tp 1")
        self.finish(replace(target,station_position=(1550.,1.,80.)))
        self.assertIn(tp._REPLIES["changed"],self.last_text())
        self.send("!tp go")
        self.finish(replace(target,alternate=False))
        self.assertIn(tp._REPLIES["exit_guard"],self.last_text())
        pawn.FindSpot.assert_not_called()
        for invalid in (replace(target,station_position=()),
                        replace(target,barriers=(((900.,1.,80.),(100.,500.,500.)),))):
            self.send("!tp go")
            self.finish(invalid)
            self.assertIn(tp._REPLIES["exit_space"],self.last_text())
        pawn.Weapon.ground.side_effect = lambda start:impact(self.world,start,-200.)
        self.send("!tp go")
        self.finish(target)
        self.assertIn(tp._REPLIES["exit_space"],self.last_text())
        self.guest.TeleportPlayer.assert_not_called()
        self.guest.ClientSetLocation.assert_not_called()
        self.host.TeleportPlayer.assert_not_called()

    def test_occupied_direct_landing_uses_one_alternative_only_after_route_and_space_checks(self):
        pawn = self.walking_party()
        blocked = (1800.,1.,80.)
        target = replace(point(1800),landing=blocked,alternate=True)
        for invalid in (replace(target,alternate=False),replace(target,radius=20),
                        replace(target,barriers=(((900.,1.,80.),(100.,500.,500.)),))):
            self.send("!tp go")
            self.finish(invalid)
            self.guest.TeleportPlayer.assert_not_called()
        pawn.Weapon.obstacle.return_value = self.other.Pawn
        self.send("!tp go")
        self.finish(target)
        self.guest.TeleportPlayer.assert_not_called()
        pawn.Weapon.obstacle.return_value = self.host.Pawn
        self.send("!tp go")
        self.finish(target)
        self.guest.TeleportPlayer.assert_called_once()
        self.assertGreater(tp.dist(tp._xyz(pawn.Location),blocked),116.)
        self.assertIn(tp._REPLIES["adjusted"],self.last_text())
        self.guest.ClientSetLocation.assert_called_once()

    def test_go_can_reach_a_far_platform_near_an_elevated_marker_within_probe_budget(self):
        target = self.mission_probe()
        pawn = self.guest.Pawn
        def platform(start):
            gap = tp.dist((start.X,start.Y),target.position[:2])
            return impact(self.world if 880<=gap<=1540 else None,start,850.)
        pawn.Weapon.ground.side_effect = platform
        self.send("!tp go")
        self.finish(target)
        self.guest.TeleportPlayer.assert_called_once()
        self.assertEqual(pawn.Location.Z,940.)
        self.assertLessEqual(pawn.FindSpot.call_count,32)
        self.assertLessEqual(tp.dist(target.position,tp._xyz(pawn.Location)),1600.)
        self.assertIn(tp._REPLIES["approach"],self.last_text())

    def test_marker_explains_timeout_and_never_bypasses_tight_zone_with_a_far_landing(self):
        target = replace(self.mission_probe(),radius=96)
        pawn = self.guest.Pawn
        def slow(start):
            self.now += .006
            return impact(None,start,0.)
        pawn.Weapon.ground.side_effect = slow
        self.send("!tp go")
        self.finish(target)
        self.assertIn(tp._REPLIES["timeout"],self.last_text())
        self.guest.TeleportPlayer.assert_not_called()
        pawn.Weapon.ground.side_effect = lambda start:impact(self.world,start,1120.)
        self.send("!tp go")
        self.finish(target)
        self.guest.TeleportPlayer.assert_called_once()
        self.assertLessEqual(tp.dist(target.position,tp._xyz(pawn.Location)),96.)

    def test_exact_english_commands_only(self):
        for action in ("","help","go","next","prev","list","list 2","quest","quest 2","echo",
                       "side","side 2","hidden","hidden 3","team","team 2","team 3",
                       "ride 3","exit","fast","1","94","999"):
            with self.subTest(action=action):
                self.assertTrue(tp.Guests.is_command(("!tp "+action).rstrip()))
        self.assertTrue(self.tp.is_command(" \t!TP  QueSt\t2 "))
        self.assertTrue(self.tp.is_command("! tp team"))
        self.assertFalse(self.tp.is_command("! tp team | say"))
        for invalid in (None,42,"!tp;","!tp\n","!tp\t1\n","!tp\x00","!tp\u00a0list","!tp １２",
                        "!tp ſast","!tp quest now","!tp help 1","!tp go 2","!tp team 4","!tp 1000",
                        "!tp list 0","!tp 01","!tp next 2","!tp 1 x","!tp list"+" "*25,"!tp 1|say a",
                        "!tp lista","!tp aiuto","!tp alleati","!tp missioni","!tp uscite",
                        "!tp stazioni","!tp veicoli","BL2 Mod | !tp next"):
            with self.subTest(invalid=invalid):
                self.assertFalse(self.tp.is_command(invalid))
                self.assertFalse(self.send(invalid))
        self.assertFalse(self.queue)
        self.guest.TeamMessage.assert_not_called()

    def test_bare_command_is_help_even_when_moving_and_cannot_trigger_a_jump(self):
        self.guest.Pawn.Velocity.X = 300.
        self.assertTrue(self.send("!tp"))
        lines = [args[1] for args,_ in self.guest.TeamMessage.call_args_list]
        self.assertEqual(len(lines),3)
        for command in ("go","list","team","quest","side","hidden","echo","ride","exit","fast","next","prev","N"):
            self.assertIn("!tp "+command," ".join(lines))
        self.assertTrue(all(len(line)<=60 for line in lines))
        self.assertTrue(all(message.isascii() and len(message)<=50 for message in tp._REPLIES.values()))
        self.assertFalse(self.queue)
        self.guest.TeleportPlayer.assert_not_called()
        self.host.TeamMessage.assert_not_called()
        self.other.TeamMessage.assert_not_called()

    def test_reply_is_scoped_to_exact_recipient_and_message_even_when_nested(self):
        signals = []
        def nested(pri,text,*args):
            signals.append((self.tp.is_reply(self.other,text),self.tp.is_reply(self.guest,outer)))
        def send(pri,text,*args):
            signals.append((self.tp.is_reply(self.guest,text),self.tp.is_reply(self.other,text),
                            self.tp.is_reply(self.guest,text+"!")))
            self.tp.tell(self.host,self.other,"nested")
            signals.append((self.tp.is_reply(self.guest,text),self.tp.is_reply(self.other,"BL2 Mod | nested")))
        outer = "BL2 Mod | original"
        self.guest.TeamMessage.side_effect = send
        self.other.TeamMessage.side_effect = nested
        self.assertFalse(self.tp.is_reply(self.guest,outer))
        self.assertTrue(self.tp.tell(self.host,self.guest,"original"))
        self.assertEqual(signals,[(True,False,False),(True,False),(True,False)])
        self.assertFalse(self.tp.is_reply(self.guest,outer))
        self.assertFalse(self.tp.is_reply(self.other,"BL2 Mod | nested"))

    def test_team_message_exception_closes_exemption_before_client_message_fallback(self):
        checks = []
        def failed(pri,text,*args):
            checks.append(self.tp.is_reply(self.guest,text))
            raise RuntimeError("SDK error")
        def fallback(text,*args):
            checks.append(self.tp.is_reply(self.guest,text))
        self.guest.TeamMessage.side_effect = failed
        self.guest.ClientMessage.side_effect = fallback
        self.assertTrue(self.tp.tell(self.host,self.guest,"ok"))
        self.assertEqual(checks,[True,False])
        self.assertFalse(self.tp.is_reply(self.guest,"BL2 Mod | ok"))

    def test_next_and_prev_only_rescan_the_senders_current_filter_with_no_implicit_jump(self):
        points = (point(1),point(2,"ride"),point(3,"ride"),point(4,"ride"),point(5,"ride"))
        self.send("!tp ride")
        self.finish(*points)
        self.send("!tp prev")
        self.assertFalse(self.queue)
        self.assertIn(tp._REPLIES["first"],self.last_text())
        self.send("!tp next",self.other)
        self.assertFalse(self.queue)
        self.send("!tp help")
        self.send("!tp next")
        self.assertEqual(self.queue[0].action,"ride 2")
        self.finish(*points)
        self.assertIn("5 - Mappa 5",self.last_text())
        self.send("!tp next")
        self.assertFalse(self.queue)
        self.assertIn(tp._REPLIES["last"],self.last_text())
        self.send("!tp prev")
        self.assertEqual(self.queue[0].action,"ride 1")
        self.finish(*points)
        self.assertIn("3 - Mappa 3",self.last_text())
        self.send("!tp 5")
        self.assertFalse(self.queue)
        self.guest.TeleportPlayer.assert_not_called()

    def test_page_navigation_needs_an_unexpired_delivered_page_in_this_session(self):
        points = tuple(point(i) for i in range(1,5))
        self.send("!tp list")
        self.finish(*points)
        self.now += 35.
        self.send("!tp next")
        self.assertFalse(self.queue)
        self.assertIn(tp._REPLIES["selection"],self.last_text())
        self.send("!tp list 2")
        self.finish(*points)
        self.session = (self.session[0],object())
        self.send("!tp prev")
        self.assertFalse(self.queue)
        self.assertIn(tp._REPLIES["selection"],self.last_text())

    def test_fragments_added_by_the_mod_are_in_english_and_titles_remain_localized(self):
        self.send("!tp list")
        self.finish(replace(point(1),label="Consegna · Una missione"),
                    replace(point(2,"echo"),label="ECHO perduta · Hyperion · 2"))
        lines = [args[1] for args,_ in self.guest.TeamMessage.call_args_list]
        self.assertIn("Turn in Una missione",lines[1])
        self.assertIn("Lost ECHO Hyperion 2",lines[2])

    def test_lingering_respawn_camera_allows_list_and_jump_for_living_sender(self):
        guest = self.guest
        self.walking_party()
        guest.bAwaitingRespawnDontSetCinematicMode = True
        self.send("!tp list")
        self.finish(point(800))
        self.assertIn("Mappa 800",self.last_text())
        self.send("!tp 1")
        self.finish(point(800))
        self.assertIn(tp._REPLIES["done"],self.last_text())
        guest.TeleportPlayer.assert_called_once()
        self.assertTrue(guest.bAwaitingRespawnDontSetCinematicMode)
        guest.SetCinematicMode.assert_not_called()

    def test_five_players_lingering_camera_can_list_and_join_after_recovery(self):
        guest = self.guest
        self.walking_party()
        # All four names fit alongside the header and the sender's command.
        for x in (4000,5300):
            player = make_player(self.world,x)
            player.Pawn.Physics = 1
            player.Pawn.Location.Z = 80.
            player.Pawn.GetCollisionHeight = lambda:80.
            player.Pawn.GetCollisionRadius = lambda:40.
        self.enterContext(patch.object(party_size,"_host",(tp.lobby._identity(self.host)[:3],5)))
        guest.bAwaitingRespawnDontSetCinematicMode = True
        def jump(dest,rotation,flag1,flag2):
            guest.Pawn.Location = dest
            self.lock_player(True)
            return True
        guest.TeleportPlayer.side_effect = jump
        guest.SetCinematicMode.side_effect = lambda *args:self.lock_player(False)
        self.send("!tp team")
        self.finish()
        lines = [c.args[1] for c in guest.TeamMessage.call_args_list]
        self.assertEqual(len(lines),5)
        for number,line in enumerate(lines[1:],91):
            self.assertIn(f"{number} -",line)
        self.send("!tp 94")
        self.finish()
        self.assertIn(tp._REPLIES["joined"],self.last_text())
        guest.TeleportPlayer.assert_called_once()
        guest.SetCinematicMode.assert_called_once()
        self.assertTrue(tp._free(guest,guest.Pawn))
        self.assertTrue(guest.bAwaitingRespawnDontSetCinematicMode)

    def test_residual_camera_does_not_override_respawn_or_unsafe_movement(self):
        pawn = self.walking_party()
        guest = self.guest
        guest.bAwaitingRespawnDontSetCinematicMode = True
        for obj,key,value in ((guest,"bIsInHolding",True),(pawn,"bAwaitingInjuredRespawn",True),
                              (pawn,"bAwaitingRespawn",True),(pawn,"bIsAwaitingRespawn",True),
                              (pawn,"bBeingRevived",True),(pawn,"InjuredDeadState",1),
                              (guest.PlayerReplicationInfo,"InjuredDeadState",1),
                              (guest,"bIgnoreButtonInput",1),(pawn,"Physics",2)):
            for late in (True,False):
                with self.subTest(key=key,late=late):
                    if late:
                        self.send("!tp go")
                        self.assertTrue(self.queue)
                    with patch.object(obj,key,value,create=True):
                        if not late:
                            self.send("!tp go")
                        if self.queue:
                            self.finish(point(800))
                    guest.TeleportPlayer.assert_not_called()
                    guest.SetCinematicMode.assert_not_called()

    def test_respawn_camera_change_during_scan_aborts_before_move(self):
        self.walking_party()
        for initial in (True,False):
            self.guest.bAwaitingRespawnDontSetCinematicMode = initial
            self.send("!tp go")
            self.guest.bAwaitingRespawnDontSetCinematicMode = not initial
            self.finish(point(800))
            self.assertIn(tp._REPLIES["camera"],self.last_text())
            self.guest.TeleportPlayer.assert_not_called()

    def test_real_respawn_during_jump_prevents_unlock_even_with_old_camera(self):
        pawn = self.walking_party()
        guest = self.guest
        guest.bAwaitingRespawnDontSetCinematicMode = True
        def jump(dest,rotation,flag1,flag2):
            pawn.Location = dest
            self.lock_player(True)
            pawn.bIsAwaitingRespawn = True
            return True
        guest.TeleportPlayer.side_effect = jump
        self.send("!tp go")
        self.finish(point(800))
        guest.TeleportPlayer.assert_called_once()
        guest.SetCinematicMode.assert_not_called()
        guest.ClientSetLocation.assert_not_called()

    def test_team_listing_while_running_does_not_itself_permit_a_moving_jump(self):
        pawn = self.walking_party()
        pawn.Velocity.X = 430
        self.send("! tp team")
        pawn.Location.X += 350
        self.finish()
        self.assertIn("92 - Ally_",self.last_text())
        self.send("!tp 92")
        self.assertIn("Stand still",self.last_text())
        self.guest.TeleportPlayer.assert_not_called()

    def test_other_destinations_use_a_guarded_side_step_near_an_occupied_landing(self):
        for category in ("ride","echo","exit","fast","objective"):
            with self.subTest(category=category):
                pawn = self.walking_party()
                self.host.Pawn.Location = Record(X=800.,Y=10.,Z=80.)
                row = replace(point(800,category),position=(500.,10.,80.),landing=(800.,10.,80.),
                              alternate=True,turnin_actor=999 if category=="objective" else 0)
                self.send("!tp list")
                self.finish(row)
                self.send("!tp 1")
                self.finish(row)
                self.assertLess(tp.dist(tp._xyz(pawn.Location),row.landing),165.)
                self.assertGreater(tp.dist(tp._xyz(pawn.Location),row.landing),115.)
                self.host.TeleportPlayer.assert_not_called()

    def test_team_shows_respawning_target_without_authorizing_a_jump(self):
        self.walking_party()
        self.other.Pawn.bIsAwaitingRespawn = True
        self.send("!tp team")
        self.finish()
        self.assertIn("Ally_ (respawning)",self.last_text())
        self.other.Pawn.bIsAwaitingRespawn = False
        self.send("!tp 92")
        self.assertFalse(self.queue)
        self.assertIn(tp._REPLIES["team_selection"],self.last_text())
        self.guest.TeleportPlayer.assert_not_called()

    def test_stable_kismet_flags_survive_a_list_and_guest_jump_without_control_changes(self):
        host,guest = self.host,self.guest
        for flags in ((True,True),(True,False),(False,True)):
            with self.subTest(kismet=flags):
                host.bKismetEnabledCinematicMode,guest.bKismetEnabledCinematicMode = flags
                guest.Pawn.Location = Record(X=30,Y=1.,Z=1.)
                guest.TeleportPlayer.reset_mock()
                self.send("!tp list")
                self.assertEqual(self.queue[0].kismet,flags)
                self.assertTrue(all(type(value) is bool for value in self.queue[0].kismet))
                self.finish(point(800))
                self.assertIn("Mappa 800",self.last_text())
                self.send("!tp 1")
                self.finish(point(800))
                guest.TeleportPlayer.assert_called_once_with(guest.Pawn.Location,guest.Rotation,True,True)
                self.assertIn(tp._REPLIES["done"],self.last_text())
                self.assertEqual((host.bKismetEnabledCinematicMode,guest.bKismetEnabledCinematicMode),flags)
                guest.SetCinematicMode.assert_not_called()
                host.SetCinematicMode.assert_not_called()

    def test_same_residual_kismet_allows_only_the_new_exact_lock_to_be_released(self):
        guest = self.guest
        self.walking_party()
        self.host.bKismetEnabledCinematicMode = guest.bKismetEnabledCinematicMode = True
        def jump(dest,rotation,flag1,flag2):
            guest.Pawn.Location = dest
            self.lock_player(True)
            return True
        guest.TeleportPlayer.side_effect = jump
        guest.SetCinematicMode.side_effect = lambda *args:self.lock_player(False)
        self.send("!tp team")
        self.finish()
        self.send("!tp 91")
        self.finish()
        guest.TeleportPlayer.assert_called_once()
        guest.SetCinematicMode.assert_called_once_with(
            False,True,True,True,True,True,False,False,False,False,False)
        guest.ClientSetLocation.assert_called_once_with(guest.Pawn.Location,guest.Rotation)
        self.assertIn(tp._REPLIES["joined"],self.last_text())
        self.assertTrue(self.host.bKismetEnabledCinematicMode and guest.bKismetEnabledCinematicMode)
        self.host.SetCinematicMode.assert_not_called()
        self.other.SetCinematicMode.assert_not_called()

    def test_only_the_guests_old_flag_may_clear_inside_the_native_move(self):
        guest = self.guest
        guest.SetCinematicMode.side_effect = lambda *args:self.lock_player(False)
        for who in (self.host,guest):
            for during in (False,True):
                with self.subTest(who=who.id,during=during):
                    self.lock_player(False)
                    self.host.bKismetEnabledCinematicMode = guest.bKismetEnabledCinematicMode = True
                    guest.Pawn.Location = Record(X=30,Y=1.,Z=1.)
                    guest.TeleportPlayer.reset_mock()
                    guest.SetCinematicMode.reset_mock()
                    guest.ClientSetLocation.reset_mock()
                    self.send("!tp go")
                    def jump(dest,rotation,flag1,flag2):
                        guest.Pawn.Location = dest
                        self.lock_player(True)
                        who.bKismetEnabledCinematicMode = False
                        return True
                    guest.TeleportPlayer.side_effect = jump
                    if not during:
                        who.bKismetEnabledCinematicMode = False
                    self.finish(point(800))
                    self.assertEqual(guest.TeleportPlayer.call_count,int(during))
                    safe = during and who is guest
                    self.assertEqual(guest.SetCinematicMode.call_count,int(safe))
                    self.assertEqual(guest.ClientSetLocation.call_count,int(safe))
                    self.assertEqual(tp._REPLIES["done"] in self.last_text(),safe)

    def test_residual_kismet_never_overrides_active_cinematics(self):
        host,guest = self.host,self.guest
        host.bKismetEnabledCinematicMode = guest.bKismetEnabledCinematicMode = True
        for obj,key,value in ((host,"bCinematicMode",True),(guest,"bCinematicMode",True),
                              (host,"IsLoadingMoviePlaying",lambda:True),
                              (host,"IsMissionMoviePlaying",lambda:True),(host,"IsAnyBinkMoviePlaying",lambda:True),
                              (guest.Pawn,"bUnderMatineeControl",True),(guest.Pawn,"bUnderMatineeAnimControl",True)):
            with self.subTest(key=key):
                self.send("!tp go")
                with patch.object(obj,key,value):
                    self.finish(point(800))
                guest.TeleportPlayer.assert_not_called()
                guest.SetCinematicMode.assert_not_called()
                host.SetCinematicMode.assert_not_called()

    def test_real_scene_starting_within_jump_keeps_its_lock_despite_unchanged_kismet(self):
        guest = self.guest
        self.host.bKismetEnabledCinematicMode = guest.bKismetEnabledCinematicMode = True
        self.send("!tp go")
        def jump(dest,rotation,flag1,flag2):
            guest.Pawn.Location = dest
            self.lock_player(True)
            self.host.IsMissionMoviePlaying = lambda:True
            return True
        guest.TeleportPlayer.side_effect = jump
        self.finish(point(800))
        guest.TeleportPlayer.assert_called_once()
        guest.SetCinematicMode.assert_not_called()
        guest.ClientSetLocation.assert_not_called()
        self.assertTrue(guest.bCinematicMode and guest.Pawn.bHidden)

    def test_specific_private_replies_for_blockers_at_request_or_revalidation(self):
        guest = self.guest
        pri = guest.PlayerReplicationInfo
        self.host.bKismetEnabledCinematicMode = guest.bKismetEnabledCinematicMode = True
        for reason,obj,key,value in (
                ("menu",pri,"bGFxMenuOpen",1),("menu",pri,"bGFxMenuOpen",2),
                ("movie",self.host,"IsMissionMoviePlaying",lambda:True),
                ("inputs",guest,"bIgnoreMoveInput",1),("inputs",guest,"bIgnoreLookInput",2),
                ("inputs",guest,"bIgnoreButtonInput",1),
                ("duel",self.world.GRI,"ActiveDuels",[True]),
                ("travel",self.world.Game,"TravelCountdownInProcess",lambda:True),
                ("saving",pri,"bIsSaving",True),("trade",guest,"TradeManager",object()),
                ("injured",pri,"InjuredState",1)):
            for late in (False,True):
                with self.subTest(reason=reason,key=key,late=late):
                    if late:
                        self.send("!tp go")
                        self.assertEqual(len(self.queue),1)
                    with patch.object(obj,key,value):
                        if not late:
                            self.send("!tp go")
                        if self.queue:
                            self.finish(point(800))
                        self.assertEqual(getattr(obj,key),value)
                        self.assertEqual(self.last_text(),"BL2 Mod | "+tp._REPLIES[reason])
                    guest.TeleportPlayer.assert_not_called()
                    guest.SetCinematicMode.assert_not_called()
                    self.host.TeamMessage.assert_not_called()
                    self.other.TeamMessage.assert_not_called()

    def test_filters_id_pages_and_help_fit_in_three_short_private_messages(self):
        points = [point(i,category) for i,category in enumerate(tp._FILTERS.values(),1)]
        ordinary = [name for name in tp._FILTERS if name not in ("side","hidden")]
        for number,kind in enumerate(tp._FILTERS,1):
            with self.subTest(kind=kind):
                self.guest.TeamMessage.reset_mock()
                self.assertTrue(self.send("!tp "+kind.upper()))
                self.finish(*points)
                self.assertEqual(self.guest.TeamMessage.call_count,2)
                choice = ordinary.index(kind)+1 if kind in ordinary else 1
                self.assertIn(f"{choice} - Mappa {number}",self.last_text())
                self.assertIn("!tp help",self.guest.TeamMessage.call_args_list[0].args[1])
        self.guest.TeamMessage.reset_mock()
        self.send("!tp help")
        self.assertFalse(self.queue)
        self.assertEqual(self.guest.TeamMessage.call_count,3)
        for command in (*tp._FILTERS,"list","team"):
            self.assertIn("!tp "+command,str(self.guest.TeamMessage.call_args_list))
        self.send("!tp 5")
        self.finish(*points)
        self.guest.TeleportPlayer.assert_called_once()
        self.host.TeamMessage.assert_not_called()
        self.other.TeamMessage.assert_not_called()

    def test_deep_pages_never_reuse_ally_numbers_or_authorize_hidden_entries(self):
        points = [replace(point(i,"echo"),label="Registrazione "*10+str(i)) for i in range(1,94)]
        for page,expected in ((1,(1,2)),(10,(19,20)),(45,(89,90)),(46,(96,97)),(47,(98,))):
            self.guest.TeamMessage.reset_mock()
            self.send(f"!tp echo {page}")
            self.finish(*points)
            text = [args[1] for args,_ in self.guest.TeamMessage.call_args_list]
            self.assertEqual(len(text),1+len(expected))
            self.assertTrue(all(len(line)<=60 for line in text))
            self.assertIn(f"{page}/47",text[0])
            if page<47:
                self.assertIn(f"!tp echo {page+1}",text[0])
            for number,line in zip(expected,text[1:]):
                self.assertIn(f" {number} - ",line)
        self.send("!tp 96")
        self.assertFalse(self.queue)
        self.send("!tp echo 48")
        self.finish(*points)
        self.assertIn("No such page",self.last_text())
        self.send("!tp 97")
        self.assertFalse(self.queue)
        self.guest.TeleportPlayer.assert_not_called()

    def test_last_ally_on_second_page_and_stale_six_seat_grant_is_rejected(self):
        self.walking_party()
        for x in (4000,5300):
            extra = make_player(self.world,x)
            extra.Pawn.Physics = 1
            extra.Pawn.Location.Z = 80.
            extra.Pawn.GetCollisionHeight = lambda:80.
            extra.Pawn.GetCollisionRadius = lambda:40.
        self.enterContext(patch.object(party_size,"_host",None))
        identity = tp.lobby._identity(self.host)[:3]
        party_size.authorize(identity,5)
        self.send("!tp team 2")
        self.finish()
        self.assertIn("94 -",self.last_text())
        self.send("!tp team 3")
        self.finish()
        self.assertIn("No such page",self.last_text())
        make_player(self.world,6600)
        party_size.authorize(identity,6)
        self.send("!tp team 3")
        self.assertFalse(self.queue)
        self.guest.TeleportPlayer.assert_not_called()

    def test_ally_second_page_has_its_own_numbers_and_authorization(self):
        self.walking_party()
        extra = make_player(self.world,5000)
        extra.Pawn.Physics = 1
        extra.Pawn.GetCollisionHeight = lambda:80.
        extra.Pawn.GetCollisionRadius = lambda:40.
        extra.PlayerReplicationInfo.PlayerName = "Terzo"
        self.send("!tp team 1")
        self.finish()
        self.assertIn("!tp team 2",self.guest.TeamMessage.call_args_list[0].args[1])
        self.assertNotIn("Terzo",str(self.guest.TeamMessage.call_args_list))
        self.send("!tp next")
        self.finish()
        self.assertIn("93 - Terzo",self.last_text())
        self.send("!tp 91")
        self.assertFalse(self.queue)
        self.guest.TeleportPlayer.assert_not_called()

    def test_private_list_uses_three_messages_only_to_sender_from_host_pri(self):
        self.tp.log = Mock()
        self.assertTrue(self.send(" \t !TP    LiSt   "))
        self.assertEqual(self.queue[0].action,"list")
        self.guest.TeamMessage.assert_not_called()
        self.finish(point(1),point(2))
        self.assertEqual(self.guest.TeamMessage.call_count,3)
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
        self.assertNotIn("LiSt",str(self.tp.log.info.call_args_list))

    def test_missing_or_throwing_team_message_uses_private_client_message(self):
        self.guest.TeamMessage.side_effect = TypeError("sdk")
        self.send("!tp list")
        del self.guest.TeamMessage
        self.finish(point(1))
        self.assertEqual(self.guest.ClientMessage.call_count,2)
        text,kind,duration = self.guest.ClientMessage.call_args.args
        self.assertIn("1 - Mappa 1",text)
        self.assertEqual((kind,duration),("Event",4.))
        self.send("!tp 1")
        self.finish(point(1))
        self.guest.TeleportPlayer.assert_called_once()
        self.host.ClientMessage.assert_not_called()
        self.other.ClientMessage.assert_not_called()

    def test_failed_private_message_cannot_authorize_a_partial_list(self):
        self.tp.log = Mock()
        self.guest.TeamMessage.side_effect = [None,None,RuntimeError("secret")]
        self.guest.ClientMessage.side_effect = RuntimeError("secret")
        self.send("!tp list")
        self.finish(point(1),point(2))
        self.assertFalse(self.tp._lists)
        self.assertNotIn("secret",str(self.tp.log.info.call_args_list))
        self.assertIn("non inviata",str(self.tp.log.info.call_args_list))
        self.guest.TeamMessage.side_effect = None
        self.send("!tp 1")
        self.assertIn("Invalid",self.last_text())
        self.assertFalse(self.queue)
        self.guest.TeleportPlayer.assert_not_called()

    def test_movement_before_or_after_request_is_reported_without_moving(self):
        self.guest.Pawn.Velocity.X = 8.
        self.assertTrue(self.send("!tp go"))
        self.assertIn("Stand still",self.last_text())
        self.assertFalse(self.queue)
        self.guest.Pawn.Velocity.X = 0.
        for obj,key,value in ((self.guest.Pawn.Velocity,"Z",12.),(self.guest.Pawn.Location,"X",150.)):
            with self.subTest(key=key):
                self.send("!tp go")
                with patch.object(obj,key,value):
                    self.finish(point(1))
                self.assertIn("Stand still",self.last_text())
        self.guest.TeleportPlayer.assert_not_called()

    def test_busy_expiry_missing_data_and_empty_result_have_distinct_replies(self):
        self.assertTrue(self.tp.receive(self.get_pc,self.guest,"!tp list",self.session,lambda _:False))
        self.assertIn("Host busy",self.last_text())
        self.send("!tp list")
        self.now += 7.
        self.finish(point(1))
        self.assertIn("expired",self.last_text())
        self.send("!tp list")
        self.tp.finish(self.get_pc,self.queue.pop(0),None)
        self.assertNotIn("Scan failed",self.last_text())
        self.assertIn(tp._REPLIES["scan"],self.last_text())
        self.send("!tp list")
        self.finish()
        self.assertIn("No destinations",self.last_text())
        self.assertFalse(self.tp._lists)

    def test_busy_queue_preserves_selection_until_first_accepted_request(self):
        self.send("!tp list")
        self.finish(point(800))
        self.now += 2.
        self.assertTrue(self.tp.receive(self.get_pc,self.guest,"!tp 1",self.session,lambda _:False))
        self.assertIn(tp._REPLIES["busy"],self.last_text())
        self.send("!tp 1")
        self.assertEqual(len(self.queue),1)
        self.finish(point(800))
        self.guest.TeleportPlayer.assert_called_once()
        self.send("!tp 1")
        self.assertFalse(self.queue)
        self.assertIn(tp._REPLIES["selection"],self.last_text())

    def test_busy_queue_does_not_extend_the_original_list_deadline(self):
        self.send("!tp list")
        self.finish(point(800))
        self.now += tp._TTL-1.
        self.tp.receive(self.get_pc,self.guest,"!tp 1",self.session,lambda _:False)
        self.assertIn(tp._REPLIES["busy"],self.last_text())
        self.send("!tp 1")
        self.assertFalse(self.queue)
        self.assertIn(tp._REPLIES["selection"],self.last_text())
        self.guest.TeleportPlayer.assert_not_called()

    def test_missing_property_and_stale_roster_fail_closed_without_logging_user_data(self):
        self.tp.log = Mock()
        self.assertFalse(self.send("private chat"))
        self.tp.note("private chat")
        self.tp.log.info.assert_not_called()
        self.other.PlayerReplicationInfo.bIsInactive = True
        self.assertTrue(self.send("!tp list"))
        self.assertIn(tp._REPLIES["error"],self.last_text())
        self.other.PlayerReplicationInfo.bIsInactive = False
        del self.guest.PlayerReplicationInfo.InjuredDeadState
        self.assertTrue(self.send("!tp go"))
        self.assertIn(tp._REPLIES["error"],self.last_text())
        self.assertFalse(self.queue)
        self.assertNotIn("InjuredDeadState",str(self.tp.log.info.call_args_list))
        self.guest.TeleportPlayer.assert_not_called()

    def test_no_return_message_sent_to_a_replacement_player(self):
        self.send("!tp list")
        self.world.GRI.PRIArray.remove(self.guest.PlayerReplicationInfo)
        replacement = make_player(self.world,30)
        self.finish(point(1))
        self.guest.TeamMessage.assert_not_called()
        replacement.TeamMessage.assert_not_called()
        self.assertFalse(self.tp._lists)

    def test_native_move_error_has_one_result_and_is_never_retried(self):
        self.guest.TeleportPlayer.side_effect = RuntimeError("private sdk failure")
        self.send("!tp go")
        self.finish(point(1))
        self.assertIn(tp._REPLIES["error"],self.last_text())
        self.guest.TeleportPlayer.assert_called_once()
        self.guest.ClientSetLocation.assert_not_called()

    def test_single_objective_moves_only_actual_sender_and_not_host_or_other_guest(self):
        self.assertTrue(self.send("!tp go"))
        self.finish(point(501,"ride"),point(100))
        self.assertEqual(tp._xyz(self.guest.Pawn.Location),(100,10,20))
        self.guest.ClientSetLocation.assert_called_once()
        self.guest.TeleportPlayer.assert_called_once_with(self.guest.Pawn.Location,self.guest.Rotation,True,True)
        for flag in self.guest.TeleportPlayer.call_args.args[2:]:
            self.assertIs(flag,True)
        self.guest.SetCinematicMode.assert_not_called()
        self.host.TeleportPlayer.assert_not_called()
        self.other.TeleportPlayer.assert_not_called()
        self.other.ClientMessage.assert_not_called()

    def test_go_with_no_safe_quest_does_not_offer_stations_or_quest_givers(self):
        self.tp.on_result = Mock()
        self.send("!tp go")
        self.finish(point(9,"side"),point(8,"hidden"),point(100,"fast"),point(20,"exit"),
                    point(22,"ride"),point(11,"echo"),point(2,allowed=False),point(5,notice="danger"))
        self.guest.TeamMessage.assert_called_once()
        self.assertIn(tp._REPLIES["no_quest"],self.last_text())
        self.assertFalse(self.tp._lists)
        self.tp.on_result.assert_not_called()
        self.guest.TeleportPlayer.assert_not_called()

    def test_go_with_multiple_objectives_only_offers_private_quest_pages(self):
        rows = (point(10),point(20),point(30),point(12,"side"),point(11,"hidden"),point(3,"fast"))
        self.send("!tp go")
        self.assertFalse(tp.needs_sources(self.queue[0]))
        self.finish(*rows)
        self.assertIn("!tp quest 2",self.guest.TeamMessage.call_args_list[0].args[1])
        self.send("!tp next")
        self.assertEqual(self.queue[0].action,"quest 2")
        self.finish(*rows)
        self.assertIn("3 - Mappa 30",self.last_text())
        for name in ("Mappa 12","Mappa 11","Mappa 3 "):
            self.assertNotIn(name,str(self.guest.TeamMessage.call_args_list))
        self.host.TeamMessage.assert_not_called()
        self.other.TeamMessage.assert_not_called()
        self.guest.TeleportPlayer.assert_not_called()

    def test_sources_are_opt_in_paginated_and_bound_to_sender_category_key_and_location(self):
        for kind,other in (("side","hidden"),("hidden","side")):
            with self.subTest(kind=kind):
                rows = [point(i,kind) for i in (11,12,13)]+[point(51,other),point(80),point(90,"fast")]
                self.send("!tp list")
                self.assertFalse(tp.needs_sources(self.queue[0]))
                self.finish(*rows)
                self.assertNotIn("Mappa 11",str(self.guest.TeamMessage.call_args_list))
                self.guest.TeamMessage.reset_mock()
                self.send("!tp "+kind)
                self.assertTrue(tp.needs_sources(self.queue[0]))
                self.finish(*rows)
                self.assertIn(f"!tp {kind} 2",self.guest.TeamMessage.call_args_list[0].args[1])
                self.send("!tp next")
                self.assertTrue(tp.needs_sources(self.queue[0]))
                self.finish(*rows)
                lines = str(self.guest.TeamMessage.call_args_list)
                for n in (11,12,13):
                    self.assertIn(f"Mappa {n}",lines)
                for n in (51,80,90):
                    self.assertNotIn(f"Mappa {n}",lines)
                self.send("!tp 3",self.other)
                self.assertFalse(self.queue)
                for replacement in (dict(category=other),dict(key="other"),dict(position=(13.,30.,40.))):
                    self.send(f"!tp {kind} 2")
                    self.finish(*rows)
                    self.send("!tp 3")
                    self.assertTrue(tp.needs_sources(self.queue[0]))
                    self.finish(replace(rows[2],**replacement))
                    self.assertIn(tp._REPLIES["changed"],self.last_text())
                self.guest.TeamMessage.reset_mock()
        self.guest.TeleportPlayer.assert_not_called()
        self.host.TeamMessage.assert_not_called()
        for job in (None,Record(action="123",selected=("side",)),Record(action="!tp side"),
                    Record(action="sidekick"),Record(action="91",selected=tp._Ally((1,2,3)))):
            self.assertFalse(tp.needs_sources(job))

    def test_unverified_scan_cannot_authorize_an_ally_jump(self):
        self.walking_party()
        self.send("!tp team")
        self.finish()
        self.send("!tp 91")
        self.tp.finish(self.get_pc,self.queue.pop(0),None)
        self.guest.TeleportPlayer.assert_not_called()
        self.assertIn(tp._REPLIES["scan"],self.last_text())

    def watch_jump(self):
        self.tp = tp.Guests()
        self.tp.log = Mock()
        self.tp.on_result = Mock()
        self.world.Game.NumPlayers = len(self.world.GRI.PRIArray)
        self.guest.ClientSetLocation.reset_mock()
        self.guest.TeleportPlayer.reset_mock()
        pawn = self.walking_party()
        start = tp._xyz(pawn.Location)
        self.send("!tp go")
        self.finish(point(8200))
        self.guest.ClientSetLocation.assert_called_once()
        self.assertIn(tp._NOTES["confirmed"],str(self.tp.log.info.call_args_list))
        return start

    def movement(self,stamp,pos,owner=None):
        x,y,z = pos
        args = Record(TimeStamp=stamp,ClientLoc=Record(X=x,Y=y,Z=z))
        self.tp.observe_move(owner or self.guest,args)
        return args

    def test_two_distinct_delayed_origins_resync_only_current_guest_position_and_recheck(self):
        start = self.watch_jump()
        self.now += .52
        self.movement(10.,start)
        self.tp.service_arrivals(self.get_pc,self.session)
        self.guest.ClientSetLocation.assert_called_once()
        args = self.movement(10.1,start)
        args.ClientLoc.X = 99_999  # SDK parameters expire when the callback returns.
        self.guest.ClientSetLocation.assert_called_once()
        current = self.guest.Pawn.Location = Record(X=8250,Y=10,Z=20)
        self.tp.service_arrivals(self.get_pc,self.session)
        self.guest.ClientSetLocation.assert_called_with(current,self.guest.Rotation)
        self.assertEqual(self.guest.ClientSetLocation.call_count,2)
        self.movement(10.2,start)
        self.movement(10.3,start)
        self.tp.service_arrivals(self.get_pc,self.session)
        self.assertTrue(self.tp._arrivals)
        self.now += .6
        self.movement(10.7,tp._xyz(current))
        self.movement(10.8,tp._xyz(current))
        self.tp.service_arrivals(self.get_pc,self.session)
        self.assertFalse(self.tp._arrivals)
        self.assertEqual(self.guest.ClientSetLocation.call_count,2)
        self.guest.TeleportPlayer.assert_called_once()
        self.tp.on_result.assert_called_once_with(self.guest,True)
        log = str(self.tp.log.info.call_args_list)
        for key in ("diverged","resent","realigned"):
            self.assertIn(tp._NOTES[key],log)
        for secret in ("Sender","8250","8200"):
            self.assertNotIn(secret,log)
        for owner in (self.host,self.other):
            owner.ClientSetLocation.assert_not_called()
            owner.TeleportPlayer.assert_not_called()

    def test_repeated_disagreement_or_rpc_failure_never_causes_a_second_correction(self):
        for outcome in (None,False,RuntimeError("private")):
            with self.subTest(outcome=outcome):
                start = self.watch_jump()
                with patch.object(self.guest,"ClientSetLocation",side_effect=[outcome]) as send:
                    for i in range(3):
                        self.now += .55
                        self.movement(10.+i,start)
                        self.movement(10.1+i,start)
                        self.tp.service_arrivals(self.get_pc,self.session)
                    send.assert_called_once()
                    self.assertFalse(self.tp._arrivals)
                    key = "still_apart" if outcome is None else "no_sync"
                    self.assertIn(tp._NOTES[key],str(self.tp.log.info.call_args_list))
                    self.guest.TeleportPlayer.assert_called_once()

    def test_move_reports_use_no_idle_reads_or_unconfirmed_jump_and_accept_only_current_sender(self):
        with patch.object(tp,"monotonic") as clock,patch.object(tp.lobby,"_addr") as read:
            self.tp.observe_move(self.guest,None)
            clock.assert_not_called()
            read.assert_not_called()
        with patch.object(self.guest,"ClientSetLocation",return_value=False):
            self.send("!tp go")
            self.finish(point(8200))
        self.assertFalse(self.tp._arrivals)
        start = self.watch_jump()
        self.movement(9.,start)
        self.movement(9.1,start)
        self.now += .55
        for owner in (self.host,self.other):
            self.movement(10.,start,owner)
            self.movement(10.2,start,owner)
        for stamp in (9.,9.1,-1,True,"9.7",float("nan"),float("inf")):
            self.movement(stamp,start)
        for pos in ((0,0,0),(1,2,3),(None,0,0),(True,1,1),(0,float("nan"),0),(0,1e9,0)):
            self.movement(9.5,pos)
        self.tp.observe_move(self.guest,Record(TimeStamp=9.7))
        self.movement(10.,start)
        self.movement(10.,start)
        self.tp.service_arrivals(self.get_pc,self.session)
        self.guest.ClientSetLocation.assert_called_once()
        self.now += .4
        self.movement(10.4,start)  # The previous sample is too old.
        self.tp.service_arrivals(self.get_pc,self.session)
        self.guest.ClientSetLocation.assert_called_once()
        target = tp._xyz(self.guest.Pawn.Location)
        self.movement(10.5,target)
        self.movement(10.6,target)
        self.tp.service_arrivals(self.get_pc,self.session)
        self.assertIn(tp._NOTES["aligned"],str(self.tp.log.info.call_args_list))
        self.assertFalse(self.tp._arrivals)
        self.guest.ClientSetLocation.assert_called_once()

    def test_correction_requires_unchanged_session_fresh_data_and_free_character_still_at_destination(self):
        owner,body = self.guest,self.guest.Pawn
        pri = owner.PlayerReplicationInfo
        for obj,key,value in ((pri,"bGFxMenuOpen",1),(pri,"bIsSaving",True),(pri,"InjuredState",1),
                              (owner,"TradeManager",object()),(owner,"bCinematicMode",True),
                              (owner,"bIsShopping",True),(owner,"bUsingVendingMachine",True),
                              (owner,"bIgnoreMoveInput",1),(body,"DrivenVehicle",object()),
                              (body,"Physics",2),(body,"bBeingRevived",True),(body,"bHidden",True),
                              (body,"id",0),(body,"GetHealth",lambda:0),(body.Velocity,"X",180.),
                              (body,"Location",Record(X=4200,Y=5,Z=15)),(self.world.Game,"NumPlayers",2),
                              (self.world,"CommittedPersistentLevel",Actor("Level")),
                              (self.world,"PreparingLevelNames",["Next"]),
                              (self.world.GRI,"PRIArray",[self.host.PlayerReplicationInfo])):
            with self.subTest(key=key):
                start = self.watch_jump()
                self.now += .6
                self.movement(1.,start)
                self.movement(1.1,start)
                with patch.object(obj,key,value,create=True):
                    self.tp.service_arrivals(self.get_pc,self.session)
                self.tp.service_arrivals(self.get_pc,self.session)
                self.guest.ClientSetLocation.assert_called_once()
                self.guest.TeleportPlayer.assert_called_once()
                self.guest.SetCinematicMode.assert_not_called()
        for session,delay in ((self.session,2.1),(None,.6),((self.session[0],object()),.6)):
            start = self.watch_jump()
            self.now += delay
            self.movement(1.,start)
            self.movement(1.1,start)
            self.tp.service_arrivals(self.get_pc,session)
            self.assertFalse(self.tp._arrivals)
            self.guest.ClientSetLocation.assert_called_once()

    def test_distant_unrelated_positions_and_mixed_samples_do_not_trigger_a_resync(self):
        start = self.watch_jump()
        self.now += .6
        for i,pos in enumerate(((4300,10,20),(4300,10,20),start,tp._xyz(self.guest.Pawn.Location))):
            self.movement(10.+i*.05,pos)
            self.tp.service_arrivals(self.get_pc,self.session)
        self.now += 2.
        self.tp.service_arrivals(self.get_pc,self.session)
        self.guest.ClientSetLocation.assert_called_once()
        self.assertNotIn(tp._NOTES["aligned"],str(self.tp.log.info.call_args_list))
        self.assertNotIn(tp._NOTES["diverged"],str(self.tp.log.info.call_args_list))

    def test_delayed_check_observes_once_and_never_unlocks_a_later_scene(self):
        for locked in (False,True):
            with self.subTest(locked=locked):
                self.send("!tp go")
                self.finish(point(800))
                self.tp.log = Mock()
                inspect = Mock(return_value=self.host)
                self.tp.service_arrivals(inspect,self.session)
                inspect.assert_not_called()
                self.lock_player(locked)
                self.now += .5
                self.tp.service_arrivals(inspect,self.session)
                self.tp.service_arrivals(inspect,self.session)
                inspect.assert_called_once()
                self.tp.log.info.assert_called_once()
                key = "controls_locked" if locked else "controls_ok"
                self.assertIn(tp._NOTES[key],self.tp.log.info.call_args.args[0])
                self.guest.SetCinematicMode.assert_not_called()
                self.lock_player(False)

    def test_delayed_check_discards_revoked_and_old_sessions(self):
        for session in (None,(self.session[0],object()),self.session):
            self.send("!tp go")
            self.finish(point(800))
            inspect = Mock()
            self.now += 4 if session is self.session else .5
            self.tp.service_arrivals(inspect,session)
            inspect.assert_not_called()
            self.assertFalse(self.tp._arrivals)

    def test_idle_cleanup_drops_expired_commands_without_reading_game_or_sending_chat(self):
        self.send("!tp list")
        self.finish(point(800),point(900))
        self.guest.TeamMessage.reset_mock()
        inspect = Mock()
        self.assertTrue(self.tp._last and self.tp._lists and self.tp._orders)
        self.now += 2.
        self.tp.service_arrivals(inspect,self.session)
        self.assertFalse(self.tp._last)
        self.assertTrue(self.tp._lists and self.tp._orders)
        self.now += tp._TTL-2.
        self.tp.service_arrivals(inspect,self.session)
        self.assertFalse(self.tp._last or self.tp._lists or self.tp._orders)
        inspect.assert_not_called()
        self.guest.TeamMessage.assert_not_called()
        self.guest.TeleportPlayer.assert_not_called()

    def test_idle_cleanup_is_incremental_even_for_an_entire_revoked_session(self):
        for owner in (self.guest,self.other):
            self.send("!tp list",owner)
            self.finish(point(800),point(900))
        inspect = Mock()
        replacement = (self.session[0],object())
        for _ in range(20):
            self.tp.service_arrivals(inspect,replacement)
        self.assertEqual((len(self.tp._lists),len(self.tp._orders)),(1,1))
        self.now += .5
        self.tp.service_arrivals(inspect,replacement)
        self.assertFalse(self.tp._last or self.tp._lists or self.tp._orders)
        inspect.assert_not_called()

    def test_cleanup_keeps_live_order_cooldown_and_in_flight_selection(self):
        self.send("!tp list")
        self.finish(point(800),point(900))
        self.send("!tp list",self.other)
        self.finish(point(700))
        self.send("!tp list")
        self.finish(point(900),point(800))
        self.now += tp._TTL-2.
        inspect = Mock()
        self.tp.service_arrivals(inspect,self.session)
        self.assertEqual(len(self.tp._orders),1)
        self.tp.receive(self.get_pc,self.guest,"!tp 1",self.session,lambda job:self.queue.append(job) or True)
        self.assertEqual(len(self.queue),1)
        self.now += .5
        self.tp.service_arrivals(inspect,self.session)
        submit = Mock()
        self.tp.receive(self.get_pc,self.guest,"!tp go",self.session,submit)
        submit.assert_not_called()
        self.now += 2.
        self.tp.service_arrivals(inspect,self.session)
        self.assertFalse(self.tp._last or self.tp._lists or self.tp._orders)
        self.finish(point(900),point(800))
        self.assertEqual(tp._xyz(self.guest.Pawn.Location),(800,10,20))
        self.guest.ClientSetLocation.assert_called_once()
        inspect.assert_not_called()

    def test_cleanup_preserves_busy_queue_page_and_its_original_expiry(self):
        self.send("!tp list")
        self.finish(point(800))
        self.send("!tp list",self.other)
        self.finish(point(900))
        self.now += 2.
        self.tp.receive(self.get_pc,self.guest,"!tp 1",self.session,lambda _:False)
        inspect = Mock()
        self.tp.service_arrivals(inspect,self.session)
        self.assertEqual(len(self.tp._lists),2)
        self.now += tp._TTL-4.
        for _ in range(2):
            self.tp.service_arrivals(inspect,self.session)
            self.now += .5
        self.assertEqual(len(self.tp._lists),1)
        self.tp.receive(self.get_pc,self.other,"!tp 1",self.session,lambda job:self.queue.append(job) or True)
        self.finish(point(900))
        self.other.ClientSetLocation.assert_called_once()
        inspect.assert_not_called()

    def test_normal_chat_and_free_coordinates_are_ignored(self):
        for text in ("ciao","!tp 1 2 3","!tp -1","!tp 1;foo","!tp @altro","!tp 1\n","!tp 99.9",
                     "!tp list 0","!"*500,None,42):
            self.assertFalse(self.send(text))
        self.assertFalse(self.send("!tp go",self.host))
        self.assertFalse(self.queue)
        self.guest.TeamMessage.assert_not_called()
        self.guest.ClientMessage.assert_not_called()

    def test_preexisting_cinematic_hidden_player_and_input_blocks_suppress_map_jump(self):
        guest = self.guest
        for obj,key,value in ((self.host,"bCinematicMode",True),(self.host,"bKismetEnabledCinematicMode",True),
                              (guest,"bCinematicMode",True),(guest,"bKismetEnabledCinematicMode",True),
                              (guest.Pawn,"bHidden",True),(guest,"bIgnoreMoveInput",1),
                              (guest,"bIgnoreLookInput",2),(guest,"bIgnoreButtonInput",1)):
            with self.subTest(key=key):
                self.send("!tp go")
                with patch.object(obj,key,value):
                    self.finish(point(800))
                guest.TeleportPlayer.assert_not_called()
                guest.SetCinematicMode.assert_not_called()
                guest.ClientSetLocation.assert_not_called()

    def test_new_lock_during_ally_or_alternate_probe_prevents_move_and_release(self):
        for route in ("ally","alternate"):
            with self.subTest(route=route):
                self.guest.TeleportPlayer.reset_mock()
                if route=="ally":
                    pawn = self.walking_party()
                    self.send("!tp team")
                    self.finish()
                    self.send("!tp 91")
                else:
                    pawn = self.rejected()
                    self.send("!tp go")
                def find(size,probe):
                    self.guest.bIgnoreMoveInput = 1
                    return True,probe
                pawn.FindSpot.side_effect = find
                with patch.object(self.guest,"bIgnoreMoveInput",0):
                    self.finish(point(800))
                    self.assertEqual(self.guest.bIgnoreMoveInput,1)
                self.assertEqual(self.guest.TeleportPlayer.call_count,int(route=="alternate"))
                self.guest.SetCinematicMode.assert_not_called()
                self.guest.ClientSetLocation.assert_not_called()

    def lock_player(self,active):
        guest = self.guest
        guest.bCinematicMode = guest.bCinematicModeHidePlayer = guest.Pawn.bHidden = active
        guest.bIgnoreMoveInput = guest.bIgnoreLookInput = guest.bIgnoreButtonInput = int(active)

    def test_exact_new_teleport_lock_released_once_for_sender_on_each_route(self):
        guest = self.guest
        for route in ("map","ally","alternate"):
            with self.subTest(route=route):
                guest.TeleportPlayer.reset_mock()
                guest.SetCinematicMode.reset_mock()
                self.walking_party()
                if route=="alternate":
                    self.rejected()
                if route=="ally":
                    self.send("!tp team")
                    self.finish()
                    self.send("!tp 91")
                else:
                    self.send("!tp go")
                def jump(dest,rotation,flag1,flag2):
                    if route=="alternate" and guest.TeleportPlayer.call_count==1:
                        return False
                    guest.Pawn.Location = dest
                    self.lock_player(True)
                    return True
                guest.TeleportPlayer.side_effect = jump
                guest.SetCinematicMode.side_effect = lambda *args:self.lock_player(False)
                self.finish(point(800))
                self.assertEqual(guest.TeleportPlayer.call_count,2 if route=="alternate" else 1)
                guest.SetCinematicMode.assert_called_once_with(
                    False,True,True,True,True,True,False,False,False,False,False)
                self.assertTrue(all(type(flag) is bool for flag in guest.SetCinematicMode.call_args.args))
                self.assertFalse(guest.Pawn.bHidden)
                self.assertFalse(guest.bCinematicMode)
                self.assertEqual((guest.bIgnoreMoveInput,guest.bIgnoreLookInput,guest.bIgnoreButtonInput),(0,0,0))
                self.host.SetCinematicMode.assert_not_called()
                self.other.SetCinematicMode.assert_not_called()

    def test_never_release_a_partial_lock_real_scene_or_changed_guest_after_jump(self):
        guest = self.guest
        pawn,pri = guest.Pawn,guest.PlayerReplicationInfo
        self.walking_party()
        for obj,key,value in ((guest,"bCinematicMode",False),(guest,"bCinematicModeHidePlayer",False),
                              (guest,"bKismetEnabledCinematicMode",True),(pawn,"bHidden",False),
                              (guest,"bIgnoreMoveInput",2),(guest,"bIgnoreLookInput",0),
                              (guest,"bIgnoreButtonInput",2),(pri,"bGFxMenuOpen",1),
                              (pawn,"bUnderMatineeControl",True),(pawn,"bUnderMatineeAnimControl",True),
                              (pawn,"bAwaitingRespawn",True),(pawn,"bAwaitingInjuredRespawn",True),
                              (guest,"bIsInHolding",True),(guest,"bAwaitingRespawnDontSetCinematicMode",True),
                              (self.host,"bCinematicMode",True),(self.host,"bKismetEnabledCinematicMode",True),
                              (self.host,"IsLoadingMoviePlaying",lambda:True),
                              (self.world,"PreparingLevelNames",["next"]),
                              (pawn,"InjuredState",1),(pri,"InjuredState",1),
                              (guest,"id",guest.id+500),(pawn,"id",pawn.id+500),
                              (pri,"Owner",self.other)):
            with self.subTest(key=key,value=value):
                self.lock_player(False)
                pawn.Location = Record(X=40,Y=1.,Z=80.)
                guest.SetCinematicMode.reset_mock()
                self.send("!tp go")
                guest.TeleportPlayer.reset_mock()
                def jump(dest,rotation,flag1,flag2):
                    pawn.Location = dest
                    self.lock_player(True)
                    setattr(obj,key,value)
                    return True
                guest.TeleportPlayer.side_effect = jump
                with patch.object(obj,key,getattr(obj,key)):
                    self.finish(point(800))
                guest.TeleportPlayer.assert_called_once()
                guest.SetCinematicMode.assert_not_called()
                self.host.SetCinematicMode.assert_not_called()
                self.other.SetCinematicMode.assert_not_called()

    def test_unconfirmed_release_does_not_trigger_a_second_unlock_or_jump(self):
        guest = self.guest
        self.walking_party()
        def jump(dest,rotation,flag1,flag2):
            guest.Pawn.Location = dest
            self.lock_player(True)
            return True
        guest.TeleportPlayer.side_effect = jump
        self.send("!tp go")
        self.finish(point(800))
        guest.TeleportPlayer.assert_called_once()
        guest.SetCinematicMode.assert_called_once()
        self.assertTrue(guest.Pawn.bHidden)
        self.assertNotIn("Teleported",self.last_text())

    def test_list_is_private_one_use_and_bound_to_guest_and_landing(self):
        self.send("!tp go")
        self.finish(point(201),point(202))
        self.guest.TeleportPlayer.assert_not_called()
        self.other.ClientMessage.assert_not_called()
        self.send("!tp 2",self.other)
        self.assertFalse(self.queue)
        self.send("!tp 2")
        self.finish(point(201),point(203))
        self.guest.TeleportPlayer.assert_not_called()
        self.send("!tp 2")
        self.assertFalse(self.queue)
        self.send("!tp list 3")
        choices = tuple(point(i,"fast") for i in range(1,7))
        self.finish(*choices)
        self.send("!tp 5")
        self.finish(*choices)
        self.assertEqual(tp._xyz(self.guest.Pawn.Location),(5,10,20))

    def test_declines_unsafe_and_expired_points(self):
        self.send("!tp go")
        self.finish(point(3,allowed=False),point(2,notice="Evento di missione"))
        self.guest.TeleportPlayer.assert_not_called()
        self.send("!tp list")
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
                self.send("!tp go")
                with patch.object(obj,key,value):
                    self.finish(point(1))
                self.guest.TeleportPlayer.assert_not_called()
        self.send("!tp go")
        self.now += 7
        self.finish(point(1))
        self.guest.TeleportPlayer.assert_not_called()

    def test_no_client_move_if_collision_rejects_or_unconfirmed(self):
        self.guest.TeleportPlayer.side_effect = None
        self.guest.TeleportPlayer.return_value = False
        self.send("!tp go")
        self.finish(point(1))
        self.assertIn(tp._REPLIES["weapon"],self.last_text())
        self.guest.ClientSetLocation.assert_not_called()

    def rejected(self):
        pawn = self.guest.Pawn
        pawn.GetCollisionHeight = Mock(return_value=80.)
        pawn.GetCollisionRadius = Mock(return_value=40.)
        pawn.FindSpot = Mock(side_effect=lambda extent,probe:(True,probe))
        equip_probe(pawn,lambda start:impact(self.world,start,start.Z-96.))
        def move(dest,rotation,flag1,flag2):
            if self.guest.TeleportPlayer.call_count==1:
                return False
            pawn.Location = dest
            return True
        self.guest.TeleportPlayer.side_effect = move
        return pawn

    def test_rejected_anchor_uses_only_one_verified_native_retry(self):
        pawn = self.rejected()
        self.send("!tp go")
        self.finish(point(800))
        self.assertEqual(self.guest.TeleportPlayer.call_count,2)
        self.assertEqual(pawn.FindSpot.call_count,2)
        self.assertEqual(tp._xyz(pawn.FindSpot.call_args.args[0]),(40,40,80))
        self.assertEqual(tp._xyz(pawn.Location),(800,10,44))
        self.assertEqual(pawn.Weapon.CalcWeaponFire.call_count,2)
        rays = [call.kwargs for call in pawn.Weapon.CalcWeaponFire.call_args_list]
        self.assertTrue(all(ray["bTestTrace"] is True for ray in rays))
        self.assertEqual([(tp._xyz(ray["StartTrace"]),tp._xyz(ray["EndTrace"])) for ray in rays],
                         [((800,10,44),(800,10,20)),((800,10,44),(800,10,-166))])
        for call in self.guest.TeleportPlayer.call_args_list:
            self.assertEqual(call.args[1:],(self.guest.Rotation,True,True))
            for flag in call.args[2:]:
                self.assertIs(flag,True)
        self.assertIn("clear spot",self.last_text())
        self.guest.ClientSetLocation.assert_called_once_with(pawn.Location,self.guest.Rotation)
        self.host.TeleportPlayer.assert_not_called()
        self.other.TeleportPlayer.assert_not_called()

    def test_station_native_berth_permitted_only_for_selected_pedestrian_exit(self):
        pawn = self.rejected()
        station = replace(point(800,"exit"),position=(600,10,20),alternate=True)
        pawn.FindSpot.side_effect = lambda *_:(True,Record(X=890,Y=10,Z=20))
        self.assertIsNone(tp._nearby(pawn,replace(station,alternate=False)))
        wall = (((830,10,20),(2,2,2)),)
        self.assertIsNone(tp._nearby(pawn,replace(station,barriers=wall)))
        self.send("!tp list")
        self.finish(station)
        self.send("!tp 1")
        self.finish(station)
        self.assertEqual(tp._xyz(pawn.Location),(890,10,20))
        self.assertEqual(self.guest.TeleportPlayer.call_count,2)
        self.guest.ClientSetLocation.assert_called_once()

    def test_retry_requires_an_equipped_probe_and_real_floor(self):
        pawn = self.rejected()
        weapon = pawn.Weapon
        for reason in ("unarmed","pawn","wrong world","missing impact"):
            with self.subTest(reason=reason):
                self.guest.TeleportPlayer.reset_mock()
                pawn.Weapon = None if reason=="unarmed" else weapon
                actor = Actor("WorldInfo") if reason=="wrong world" else self.other.Pawn
                weapon.ground.side_effect = lambda start:impact(actor,start,start.Z-96.)
                if reason=="missing impact":
                    weapon.CalcWeaponFire.side_effect = lambda **kwargs:()
                self.send("!tp go")
                self.finish(point(800))
                self.guest.TeleportPlayer.assert_called_once()
                if reason=="unarmed":
                    self.assertIn("Equip a weapon",self.last_text())
                self.assertEqual(tp._xyz(pawn.Location),(30,1.,1.))
                self.guest.ClientSetLocation.assert_not_called()

    def test_native_float_anchor_keeps_mission_xy_without_allowing_lateral_drift(self):
        class Vector(Structure):
            _fields_ = [(axis,c_float) for axis in "XYZ"]
        pawn = self.rejected()
        pawn.Location = Vector(30,1,1)
        target = replace(point(800),landing=(800.1,10.3,20.))
        self.send("!tp go")
        self.finish(target)
        expected = tp._xyz(Vector(*target.landing))
        self.assertNotEqual(expected[:2],target.landing[:2])
        self.assertEqual(tp._xyz(pawn.Location),(*expected[:2],44.))
        self.assertEqual(self.guest.TeleportPlayer.call_count,2)
        self.guest.ClientSetLocation.assert_called_once()

    def test_invalid_first_clearance_does_not_prevent_safe_vertical_probe(self):
        pawn = self.rejected()
        pawn.FindSpot.side_effect = [(True,Record(X=801,Y=10,Z=20)),(True,Record(X=800,Y=10,Z=44))]
        self.send("!tp go")
        self.finish(point(800))
        self.assertEqual([args[1].Z for args,_ in pawn.FindSpot.call_args_list],[20,44])
        self.assertEqual([tp._xyz(args[0]) for args,_ in self.guest.TeleportPlayer.call_args_list],
                         [(800,10,20),(800,10,44)])
        self.guest.ClientSetLocation.assert_called_once()

    def test_failed_probe_and_rejected_retry_have_distinct_private_diagnostics(self):
        pawn = self.rejected()
        self.tp.log = Mock()
        pawn.Weapon.obstacle.return_value = self.world
        self.send("!tp go")
        self.finish(point(800))
        self.assertIn("Nessun punto alternativo",str(self.tp.log.info.call_args_list))
        self.guest.TeleportPlayer.assert_called_once()
        pawn.Weapon.obstacle.return_value = None
        self.guest.TeleportPlayer.side_effect = [False,False]
        self.send("!tp go")
        self.finish(point(800))
        self.assertIn("rifiutato anche il punto alternativo",str(self.tp.log.info.call_args_list))
        self.assertNotIn("800",str(self.tp.log.info.call_args_list))
        self.guest.ClientSetLocation.assert_not_called()

    def test_no_retry_after_unknown_result_or_false_with_partial_movement(self):
        pawn = self.rejected()
        self.tp.log = Mock()
        for result in (None,0,1,(True,),False):
            with self.subTest(result=result):
                def ambiguous(dest,rotation,flag1,flag2):
                    if result is False:
                        pawn.Location.X += 1
                    return result
                self.guest.TeleportPlayer.reset_mock()
                self.guest.TeleportPlayer.side_effect = ambiguous
                self.send("!tp go")
                self.finish(point(800))
                self.guest.TeleportPlayer.assert_called_once()
                self.assertIn(tp._REPLIES["error"],self.last_text())
        pawn.FindSpot.assert_not_called()
        self.assertIn("Esito di TeleportPlayer",str(self.tp.log.info.call_args_list))
        self.guest.ClientSetLocation.assert_not_called()

    def test_reject_changed_mission_route_drop_wall_and_stale_guest(self):
        pawn = self.rejected()
        for failure in ("lateral","far","invalid","outside","wall","drop","steep","duel","late"):
            with self.subTest(failure=failure):
                self.guest.TeleportPlayer.reset_mock()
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
                pawn.Weapon.obstacle.return_value = self.world if failure=="wall" else None
                pawn.Weapon.ground.side_effect = lambda start: impact(
                    None if failure=="drop" else self.world,start,-54,.7 if failure=="steep" else 1.)
                self.send("!tp go")
                self.finish(target)
                self.world.GRI.ActiveDuels = []
                self.guest.TeleportPlayer.assert_called_once()
                self.guest.ClientSetLocation.assert_not_called()

    def test_never_attempt_third_move_or_sync_unconfirmed_spot(self):
        pawn = self.rejected()
        for outcome in (False,None,True):
            with self.subTest(outcome=outcome):
                self.guest.TeleportPlayer.reset_mock()
                self.guest.TeleportPlayer.side_effect = [False,outcome]
                self.send("!tp go")
                self.finish(point(800))
                self.assertEqual(self.guest.TeleportPlayer.call_count,2)
                self.guest.ClientSetLocation.assert_not_called()

    def test_throttle_and_session_binding(self):
        self.send("!tp go")
        self.now -= 1.8
        self.send("!tp go")
        self.assertEqual(len(self.queue),1)
        self.session = (self.session[0],object())
        self.send("!tp go")
        self.finish(point(1))
        self.guest.TeleportPlayer.assert_not_called()

    def test_second_guest_gets_one_private_busy_reply_during_global_throttle(self):
        self.send("!tp list")
        self.finish(point(800))
        self.guest.TeamMessage.reset_mock()
        self.now += .2
        submit = Mock(return_value=True)
        for _ in range(3):
            self.assertTrue(self.tp.receive(self.get_pc,self.other,"!tp list",self.session,submit))
        submit.assert_not_called()
        self.other.TeamMessage.assert_called_once()
        self.assertIn(tp._REPLIES["busy"],self.other.TeamMessage.call_args.args[1])
        self.guest.TeamMessage.assert_not_called()
        self.host.TeamMessage.assert_not_called()
        self.send("!tp list",self.other)
        self.assertEqual(len(self.queue),1)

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
        equip_probe(pawn,lambda start:impact(self.world,start,0.))
        return pawn

    def mission_probe(self):
        pawn = self.walking_party()
        pawn.Weapon.ground.side_effect = lambda start:impact(self.world,start,1120.)
        return replace(point(800),position=(8000.,5000.,1200.),objective=123,
                       probe=True,allowed=False,landing=())

    def mission_step(self):
        self.walking_party()
        self.world.Game.NumPlayers = len(self.world.GRI.PRIArray)
        return replace(point(2200),position=(2200.,1.,80.),landing=(1200.,1.,80.),
                       step=True,objective=123,radius=30,
                       barriers=(((1500.,1.,80.),(100.,120.,160.)),))

    def test_step_verifies_floor_and_space_then_stops_before_trigger_ignoring_marker_radius(self):
        target = self.mission_step()
        self.assertTrue(teleport.step_candidate(target))
        self.tp.log = Mock()
        pawn = self.guest.Pawn
        self.send("!tp go")
        self.finish(target,point(400,"fast"))
        self.guest.TeleportPlayer.assert_called_once()
        self.assertEqual(tp._xyz(pawn.Location),(1200.,1.,88.))
        self.assertEqual(pawn.Weapon.ground.call_count,6)
        pawn.FindSpot.assert_called_once()
        self.assertIn("on foot",self.last_text())
        self.assertIn(tp._NOTES["step"],str(self.tp.log.info.call_args_list))
        self.host.TeamMessage.assert_not_called()
        self.other.TeamMessage.assert_not_called()
        self.host.TeleportPlayer.assert_not_called()

    def test_occupied_step_uses_only_a_supported_nearby_stop_and_never_the_marker(self):
        target = self.mission_step()
        pawn = self.guest.Pawn
        self.host.Pawn.Location.X = target.landing[0]
        pawn.Weapon.obstacle.return_value = self.host.Pawn
        self.send("!tp quest")
        self.finish(target)
        self.assertIn("1 - Step ",self.last_text())
        pawn.FindSpot.assert_not_called()
        self.send("!tp 1")
        self.finish(target)
        self.guest.TeleportPlayer.assert_called_once()
        self.assertEqual(tp._xyz(pawn.Location),(1330.,1.,88.))
        self.assertLessEqual(tp.dist(tp._xyz(pawn.Location),target.landing),140)
        self.assertIn(tp._REPLIES["step"],self.last_text())

    def test_invalid_steps_cannot_fall_through_to_regular_jumps_or_replace_a_choice(self):
        target = self.mission_step()
        pawn = self.guest.Pawn
        for changes in (dict(barriers=()),dict(alternate=True),dict(probe=True),dict(step=1),
                        dict(objective=0),dict(landing=target.position),dict(notice="unsafe")):
            with self.subTest(changes=changes):
                self.send("!tp go")
                self.finish(replace(target,**changes))
                self.assertIn(tp._REPLIES["no_quest"],self.last_text())
        for changes in (dict(step=False),dict(objective=124),dict(landing=(1202.,1.,80.)),
                        dict(barriers=(((1510.,1.,80.),(100.,120.,160.)),))):
            self.send("!tp quest")
            self.finish(target)
            self.send("!tp 1")
            self.finish(replace(target,**changes))
            self.assertIn(tp._REPLIES["changed"],self.last_text())
        pawn.FindSpot.assert_not_called()
        self.guest.TeleportPlayer.assert_not_called()

    def test_step_blocks_walls_gaps_out_of_range_side_steps_and_crossed_volumes(self):
        for reason in ("wall","far","blocked","drop","edge","crossed","inside","timeout"):
            with self.subTest(reason=reason):
                target = self.mission_step()
                pawn = self.guest.Pawn
                self.host.Pawn.Location.X = 1200.
                if reason=="wall":
                    pawn.Weapon.obstacle.return_value = self.world
                if reason=="far":
                    def too_far(extent,probe):
                        probe.X += 11
                        return probe.X>1340,probe
                    pawn.FindSpot.side_effect = too_far
                if reason=="blocked":
                    pawn.FindSpot.side_effect = lambda extent,probe:(False,probe)
                if reason=="drop":
                    pawn.Weapon.ground.side_effect = lambda start:impact(None,start,0)
                if reason=="edge":
                    pawn.Weapon.ground.side_effect = lambda start:impact(self.world if start.Z>100 else None,start,0.)
                if reason in ("crossed","inside"):
                    x = 500. if reason=="crossed" else 40.
                    target = replace(target,barriers=target.barriers+(((x,1.,80.),(20.,500.,150.)),))
                if reason=="timeout":
                    def slow(extent,probe):
                        self.now += .02
                        return True,probe
                    pawn.FindSpot.side_effect = slow
                self.send("!tp go")
                self.finish(target)
                self.assertLessEqual(pawn.FindSpot.call_count,9)
                self.guest.TeleportPlayer.assert_not_called()
                self.guest.ClientSetLocation.assert_not_called()

    def test_step_rechecks_party_identity_location_and_session_after_ground_tests(self):
        for reason in ("pending","gone","id","save","moved","occupied","uncertain","different level"):
            with self.subTest(reason=reason):
                target = self.mission_step()
                pawn = self.guest.Pawn
                def check_last(start):
                    if pawn.Weapon.ground.call_count==6:
                        obj,key,value = {
                            "pending":(self.world.Game,"NumPendingPlayers",1),
                            "gone":(self.other,"Pawn",None),
                            "id":(self.other.Pawn,"id",999999),
                            "save":(self.guest.PlayerReplicationInfo,"bIsSaving",True),
                            "moved":(pawn.Location,"X",68.),
                            "occupied":(self.other.Pawn.Location,"X",1200.),
                            "uncertain":(self.other.Pawn.Location,"Z",float("nan")),
                            "different level":(self.world,"CommittedPersistentLevel",Actor("Level")),
                        }[reason]
                        change = patch.object(obj,key,value,create=True)
                        change.start()
                        changed.append(change)
                    return impact(self.world,start,0.)
                changed = []
                pawn.Weapon.ground.side_effect = check_last
                try:
                    self.send("!tp go")
                    self.finish(target)
                    self.assertTrue(changed)
                    self.guest.TeleportPlayer.assert_not_called()
                    self.guest.ClientSetLocation.assert_not_called()
                finally:
                    for change in changed:
                        change.stop()

    def test_step_native_rejection_never_falls_back_to_marker_or_another_move(self):
        target = self.mission_step()
        self.guest.TeleportPlayer.side_effect = [False]
        self.send("!tp go")
        self.finish(target)
        self.guest.TeleportPlayer.assert_called_once()
        self.assertNotEqual(tp._xyz(self.guest.TeleportPlayer.call_args.args[0]),target.position)
        self.guest.ClientSetLocation.assert_not_called()

    def test_empty_side_and_hidden_have_distinct_private_hints(self):
        for kind in ("side","hidden"):
            self.send("!tp "+kind)
            self.finish()
            self.assertIn(tp._REPLIES["no_"+kind],self.last_text())
        self.host.TeamMessage.assert_not_called()

    def test_numbered_side_choice_follows_only_the_same_nearby_npc(self):
        pawn = self.walking_party()
        self.world.Game.NumPlayers = len(self.world.GRI.PRIArray)
        original = replace(point(1200,"side"),position=(1500.,1.,80.),landing=(1200.,1.,80.),
                           alternate=True,side_npc=True)
        current = replace(original,position=(1509.,19.,80.),landing=(1220.,1.,80.))
        choice = tp._token(original)
        for change in (dict(side_npc=False),dict(key="different"),dict(label="different"),
                       dict(position=(1700.,1.,80.)),dict(position=(1500.,1.,129.)),
                       dict(landing=(900.,1.,80.)),dict(category="hidden"),
                       dict(barriers=(((500.,1.,80.),(20.,20.,20.)),))):
            self.assertFalse(tp._matches_choice(replace(current,**change),choice))
        self.send("!tp side")
        self.finish(original)
        self.send("!tp 1")
        self.assertEqual(tp.needs_sources(self.queue[0]),"side")
        self.finish(current)
        self.guest.TeleportPlayer.assert_called_once()
        self.assertEqual(pawn.Location.X,1220.)

    def test_source_landing_requires_live_clearance_and_a_safe_route_inside_source_limits(self):
        for kind in ("side","hidden"):
            for issue in ("ok","occupied","no floor","far","high","trigger","tight","bad extent","carrier"):
                with self.subTest(kind=kind,issue=issue):
                    pawn = self.walking_party()
                    self.world.Game.NumPlayers = len(self.world.GRI.PRIArray)
                    target = replace(point(1200,kind),position=(1500.,1.,80.),landing=(1200.,1.,80.),alternate=True)
                    if issue=="carrier":
                        target = replace(target,kind=tp.teleport._CARRIER,position=(1210.,1.,80.))
                    if issue in ("occupied","tight"):
                        self.host.Pawn.Location.X = 1200.
                    if issue=="tight":
                        target = replace(target,radius=50)
                    if issue=="no floor":
                        pawn.Weapon.ground.side_effect = lambda start:impact(None,start,0.)
                    if issue=="far":
                        target = replace(target,position=(2801.,1.,80.))
                    if issue=="high":
                        target = replace(target,position=(1200.,1.,390.))
                    if issue in ("trigger","bad extent"):
                        extent = 500. if issue=="trigger" else float("nan")
                        target = replace(target,barriers=(((500.,1.,80.),(30.,extent,100.)),))
                    self.guest.TeleportPlayer.reset_mock()
                    self.send("!tp "+kind)
                    self.finish(target)
                    if self.tp._lists:
                        self.send("!tp 1")
                        self.finish(target)
                    if issue in ("ok","occupied"):
                        self.guest.TeleportPlayer.assert_called_once()
                        self.assertTrue(pawn.FindSpot.called)
                        self.assertGreaterEqual(pawn.Weapon.ground.call_count,6)
                        self.assertEqual(pawn.Location.X,1200. if issue=="ok" else 1330.)
                    else:
                        self.guest.TeleportPlayer.assert_not_called()

    def select_probe(self,*points):
        self.send("!tp quest")
        self.finish(*points)
        self.assertIn("1 - ~ Mappa 800",self.guest.TeamMessage.call_args_list[-len(points)].args[1])
        self.guest.TeleportPlayer.assert_not_called()
        self.send("!tp 1")
        self.assertEqual(len(self.queue),1)

    def test_distinct_diamonds_with_same_label_use_one_checked_landing_for_selected_id(self):
        first = replace(self.mission_probe(),barriers=(((3000.,9000.,600.),(300.,300.,300.)),))
        second = replace(first,key="801",position=(12000.,7000.,1200.),distance=900)
        pawn = self.guest.Pawn
        self.select_probe(second,first)
        self.assertIn("2 - ~ Mappa 800",self.guest.TeamMessage.call_args_list[2].args[1])
        pawn.Weapon.CalcWeaponFire.assert_not_called()
        self.finish(second,first)
        self.guest.TeleportPlayer.assert_called_once_with(pawn.Location,self.guest.Rotation,True,True)
        self.guest.ClientSetLocation.assert_called_once_with(pawn.Location,self.guest.Rotation)
        self.assertNotEqual(tp._xyz(pawn.Location),first.position)
        x,y,z = tp._xyz(pawn.Location)
        self.assertAlmostEqual(((x-8000.)**2+(y-5000.)**2)**.5,140.,delta=1.)
        self.assertTrue(1200.<=z<=1228.)
        self.assertGreaterEqual(pawn.Weapon.ground.call_count,6)
        self.assertTrue(pawn.Weapon.obstacle.called)
        self.assertTrue(pawn.FindSpot.called)
        self.assertIn(tp._REPLIES["approach"],self.last_text())
        self.host.TeleportPlayer.assert_not_called()
        self.other.TeleportPlayer.assert_not_called()
        self.send("!tp 1")
        self.assertFalse(self.queue)

    def test_probe_refuses_bad_ground_clearance_or_line_of_sight_without_trying_a_move(self):
        for failure in ("deep","steep","drop","ledge","clearance","wall","unarmed"):
            with self.subTest(failure=failure):
                target = self.mission_probe()
                pawn = self.guest.Pawn
                self.select_probe(target)
                def ground(start):
                    missing = failure=="drop" or (failure=="ledge" and start.Z<=1228.)
                    return impact(None if missing else self.world,start,
                                  500. if failure=="deep" else 1120.,.5 if failure=="steep" else 1.)
                pawn.Weapon.ground.side_effect = ground
                if failure=="clearance":
                    pawn.FindSpot.side_effect = lambda extent,probe:(False,probe)
                if failure=="wall":
                    pawn.Weapon.obstacle.return_value = self.world
                if failure=="unarmed":
                    pawn.Weapon = None
                self.finish(target)
                self.assertIn(tp._REPLIES["weapon" if failure=="unarmed" else "floor"],self.last_text())
                self.assertLessEqual(pawn.FindSpot.call_count,64)
                self.guest.TeleportPlayer.assert_not_called()
                self.guest.ClientSetLocation.assert_not_called()
                self.assertEqual(tp._xyz(pawn.Location),(40,1.,80.))

    def test_probe_cannot_stack_on_teammate_even_when_findspot_reports_free_space(self):
        target = self.mission_probe()
        pawn = self.guest.Pawn
        self.other.Pawn.Location = Record(X=8140.,Y=5000.,Z=1200.)
        def ground(start):
            on_platform = abs(start.X-8140.)<=45 and abs(start.Y-5000.)<=45
            return impact(self.world if on_platform else None,start,1120.)
        pawn.Weapon.ground.side_effect = ground
        self.select_probe(target)
        self.finish(target)
        self.assertIn(tp._REPLIES["floor"],self.last_text())
        self.assertTrue(any(abs(call.args[0].X-8140.)<1 and abs(call.args[0].Y-5000.)<1
                            for call in pawn.Weapon.ground.call_args_list))
        self.guest.TeleportPlayer.assert_not_called()
        self.guest.ClientSetLocation.assert_not_called()
        self.other.TeleportPlayer.assert_not_called()

    def test_probe_ascending_through_the_bottom_of_a_trigger_is_blocked(self):
        target = replace(self.mission_probe(),barriers=(((4000.,2500.,600.),(2000.,2500.,50.)),))
        self.assertTrue(tp._crosses(target,(40.,1.,80.),(8140.,5000.,1210.),80.,40.))
        self.send("!tp go")
        self.finish(target)
        self.assertIn(tp._REPLIES["mission"],self.last_text())
        self.guest.TeleportPlayer.assert_not_called()

    def test_probe_never_crosses_pending_mission_volume(self):
        target = replace(self.mission_probe(),barriers=(((4000.,2500.,600.),(500.,1400.,500.)),))
        self.select_probe(target)
        self.finish(target)
        self.assertIn(tp._REPLIES["mission"],self.last_text())
        self.guest.TeleportPlayer.assert_not_called()
        self.guest.ClientSetLocation.assert_not_called()

    def test_later_ring_yields_after_eight_and_rechecks_before_one_move(self):
        target = self.mission_probe()
        weapon = self.guest.Pawn.Weapon
        def ground(start):
            return impact(self.world if weapon.ground.call_count>32 else None,start,1120.)
        weapon.ground.side_effect = ground
        self.tp.on_result = Mock()
        self.send("!tp go")
        job = self.queue.pop(0)
        for index in range(1,5):
            job = self.tp.finish(self.get_pc,job,(target,))
            self.assertEqual(job.search.cursor,index*8)
            self.assertFalse(job.search.verify)
            self.assertEqual(weapon.ground.call_count,index*8)
            self.now += .045
        job = self.tp.finish(self.get_pc,job,(target,))
        self.assertTrue(job.search.verify)
        self.tp.on_result.assert_not_called()
        self.guest.TeleportPlayer.assert_not_called()
        self.assertIsNone(self.tp.finish(self.get_pc,job,(target,)))
        self.tp.on_result.assert_called_once_with(self.guest,True)
        self.guest.TeleportPlayer.assert_called_once()

    def test_slow_probe_continues_but_never_uses_stale_marker_or_different_floor(self):
        target = self.mission_probe()
        weapon = self.guest.Pawn.Weapon
        def slow(start):
            self.now += .006
            return impact(self.world,start,1120.)
        weapon.ground.side_effect = slow
        self.send("!tp go")
        job = self.tp.finish(self.get_pc,self.queue.pop(0),(target,))
        self.assertEqual(job.search.cursor,1)
        self.assertEqual(weapon.ground.call_count,1)
        weapon.ground.side_effect = lambda start:impact(self.world,start,1120.)
        job = self.tp.finish(self.get_pc,job,(target,))
        self.assertTrue(job.search.verify)
        weapon.ground.side_effect = lambda start:impact(self.world,start,975.)
        job = self.tp.finish(self.get_pc,job,(target,))
        self.assertEqual(job.search.cursor,2)
        self.assertFalse(job.search.verify)
        self.assertIsNone(self.tp.finish(self.get_pc,job,(replace(target,objective=777),)))
        self.assertIn(tp._REPLIES["changed"],self.last_text())
        self.guest.TeleportPlayer.assert_not_called()

    def test_probe_rechecks_objective_and_barriers_even_when_key_and_position_are_unchanged(self):
        target = self.mission_probe()
        for change in (dict(objective=456),dict(barriers=(((3000.,9000.,600.),(300.,300.,300.)),))):
            with self.subTest(field=next(iter(change))):
                self.select_probe(target)
                self.finish(replace(target,**change))
                self.assertIn(tp._REPLIES["changed"],self.last_text())
                self.guest.Pawn.Weapon.CalcWeaponFire.assert_not_called()
                self.guest.TeleportPlayer.assert_not_called()
                self.guest.ClientSetLocation.assert_not_called()

    def test_probe_rejection_is_never_retried_or_synced_to_client(self):
        for result in (False,None,True,RuntimeError("sdk")):
            with self.subTest(result=result):
                target = self.mission_probe()
                self.guest.TeleportPlayer.reset_mock()
                self.guest.TeleportPlayer.side_effect = [result]
                self.select_probe(target)
                self.finish(target)
                self.guest.TeleportPlayer.assert_called_once()
                self.assertNotEqual(tp._xyz(self.guest.TeleportPlayer.call_args.args[0]),target.position)
                self.guest.ClientSetLocation.assert_not_called()

    def probe_host(self):
        self.walking_party()
        pawn = self.host.Pawn
        pawn.FindSpot = Mock(side_effect=lambda size,probe:(True,probe))
        equip_probe(pawn,lambda start:impact(self.world,start,0.))
        self.tp.note = Mock()
        return pawn

    def test_host_probe_checks_only_once_per_session_without_moving_or_sending_chat(self):
        pawn = self.probe_host()
        get_pc = Mock(return_value=self.host)
        self.tp.probe(get_pc,None)
        get_pc.assert_not_called()
        for count,session in enumerate((self.session,(self.session[0],object())),1):
            self.tp.probe(get_pc,session)
            self.tp.probe(get_pc,session)
            self.assertEqual(get_pc.call_count,count)
            self.assertEqual(pawn.FindSpot.call_count,count)
            self.assertEqual(pawn.Weapon.CalcWeaponFire.call_count,count)
            self.assertIs(pawn.Weapon.CalcWeaponFire.call_args.kwargs["bTestTrace"],True)
            self.tp.note.assert_called_with("probe_ok")
            self.assertEqual(tp._xyz(pawn.Location),(1800,1.,80.))
        for player in (self.host,self.guest,self.other):
            player.TeleportPlayer.assert_not_called()
            player.ClientSetLocation.assert_not_called()
            player.TeamMessage.assert_not_called()
            player.ClientMessage.assert_not_called()

    def test_host_probe_fails_closed_without_movement_or_repeating_failed_calls(self):
        pawn = self.probe_host()
        for obj,key,value,reason in (
                (self.host,"TeleportPlayer",None,"probe_api"),
                (pawn,"Physics",2,"probe_size"),
                (pawn,"FindSpot",Mock(return_value=(False,None)),"probe_space"),
                (pawn,"Weapon",None,"weapon"),
                (pawn.Weapon,"ground",Mock(return_value=impact(self.guest.Pawn,pawn.Location,0.)),"probe_ground"),
                (pawn.Weapon,"CalcWeaponFire",Mock(side_effect=RuntimeError("private SDK error")),"probe_api")):
            with self.subTest(key=key):
                session = (self.session[0],object())
                self.tp.note.reset_mock()
                with patch.object(obj,key,value):
                    self.tp.probe(self.get_pc,session)
                self.tp.probe(self.get_pc,session)
                self.tp.note.assert_called_once_with(reason)
                self.host.TeleportPlayer.assert_not_called()
                self.host.ClientSetLocation.assert_not_called()
                self.assertEqual(tp._xyz(pawn.Location),(1800,1.,80.))
        self.tp.probe(self.get_pc,(self.session[0],object()))
        self.tp.note.assert_called_with("probe_ok")

    def test_geometry_must_be_live_and_in_the_same_world(self):
        pawn = self.walking_party()
        mesh = Actor("StaticMeshActor",WorldInfo=self.world,bWorldGeometry=True)
        pawn.Weapon.ground.side_effect = lambda start:impact(mesh,start,0.)
        self.assertEqual(tp._ground(pawn,pawn.Location,120.),0.)
        for key,value in (("WorldInfo",Actor("WorldInfo")),("bWorldGeometry",False),("bDeleteMe",True)):
            with self.subTest(key=key),patch.object(mesh,key,value):
                self.assertIsNone(tp._ground(pawn,pawn.Location,120.))

    def test_separate_ally_and_map_pages_preserve_private_names_and_map_ids(self):
        self.walking_party()
        self.tp.log = Mock()
        self.send("!tp list")
        self.finish(*(point(i) for i in range(1,7)))
        text = [args[1] for args,_ in self.guest.TeamMessage.call_args_list]
        self.assertEqual(len(text),3)
        self.assertIn("!tp list 2",text[0])
        self.assertIn("2 - Mappa 2",text[2])
        self.assertNotIn("HostName",str(text))
        self.send("!tp team")
        self.finish()
        text = [args[1] for args,_ in self.guest.TeamMessage.call_args_list[3:]]
        self.assertEqual(len(text),3)
        self.assertIn("91 - Host HostName",text[-2])
        self.assertIn("92 - Ally_",text[-1])
        for name in ("Sender","!","<",">","\n"):
            self.assertNotIn(name,text[-1])
        for name in ("HostName","Sender","Ally"):
            self.assertNotIn(name,str(self.tp.log.info.call_args_list))
        self.host.TeamMessage.assert_not_called()
        self.other.TeamMessage.assert_not_called()
        self.send("!tp list 2")
        self.finish(*(replace(point(i),distance=7-i) for i in range(1,7)))
        self.assertIn("4 - Mappa 4",self.last_text())
        self.send("!tp 4")
        self.finish(point(4))
        self.assertEqual(tp._xyz(self.guest.Pawn.Location),(4,10,20))

    def test_join_host_or_guest_without_objectives_uses_one_open_verified_spot(self):
        for command,n,target in (("!tp team",91,self.host),("!tp TEAM",92,self.other)):
            with self.subTest(n=n):
                pawn = self.walking_party()
                if target is self.other:
                    pawn.Weapon.obstacle.return_value = target.Pawn
                self.guest.TeleportPlayer.reset_mock()
                self.guest.ClientSetLocation.reset_mock()
                self.send(command)
                self.finish()
                self.assertIn(str(n)+" -",str(self.guest.TeamMessage.call_args_list[-2:]))
                self.send(f"!tp {n}")
                self.finish()
                self.guest.TeleportPlayer.assert_called_once_with(pawn.Location,self.guest.Rotation,True,True)
                for flag in self.guest.TeleportPlayer.call_args.args[2:]:
                    self.assertIs(flag,True)
                self.assertEqual(tp._xyz(pawn.Location),(target.Pawn.Location.X+124,1.,90.))
                self.assertEqual(tp._xyz(pawn.FindSpot.call_args.args[0]),(40,40,80))
                self.assertEqual(pawn.Weapon.ground.call_count,6)
                self.assertEqual(pawn.Weapon.CalcWeaponFire.call_count,7)
                pawn.Weapon.obstacle.assert_called_once()
                a,b = pawn.Weapon.obstacle.call_args.args
                self.assertEqual(tp._xyz(a),tp._xyz(pawn.Location))
                self.assertEqual(tp._xyz(b),tp._xyz(target.Pawn.Location))
                self.guest.ClientSetLocation.assert_called_once_with(pawn.Location,self.guest.Rotation)
                self.host.TeleportPlayer.assert_not_called()
                self.other.TeleportPlayer.assert_not_called()
                self.assertIn("near your teammate",self.last_text())

    def test_no_ally_by_guess_name_or_another_guests_list(self):
        pawn = self.walking_party()
        self.assertFalse(self.send("!tp HostName"))
        self.assertFalse(self.send("!tp team 91"))
        self.send("!tp 91")
        self.assertFalse(self.queue)
        self.send("!tp team")
        self.finish(point(100))
        self.assertNotIn("Mappa",self.last_text())
        self.send("!tp 91",self.other)
        self.assertFalse(self.queue)
        self.send("!tp 1")
        self.assertFalse(self.queue)
        self.send("!tp 91")
        self.assertFalse(self.queue)
        self.send("!tp team")
        self.finish()
        self.now += 36
        self.send("!tp 92")
        self.assertFalse(self.queue)
        self.guest.TeleportPlayer.assert_not_called()

    def test_split_host_and_sender_are_hidden_but_all_three_other_guests_fit_even_when_busy(self):
        self.walking_party()
        self.host.PlayerReplicationInfo.Team = Record(TeamIndex=2)
        self.other.Pawn.Velocity.X = 30.
        saving = make_player(self.world,5000)
        saving.PlayerReplicationInfo.PlayerName = "Saving"
        saving.PlayerReplicationInfo.bIsSaving = True
        target = make_player(self.world,7000)
        target.PlayerReplicationInfo.PlayerName = "Ready"
        target.Pawn.Physics = 1
        target.Pawn.Location.Z = 80.
        target.Pawn.GetCollisionHeight = lambda:80.
        target.Pawn.GetCollisionRadius = lambda:40.
        self.enterContext(patch.object(party_size,"_host",(tp.lobby._identity(self.host)[:3],5)))
        for _ in range(2):
            self.guest.TeamMessage.reset_mock()
            self.send("!tp team")
            self.finish()
            lines = [c.args[1] for c in self.guest.TeamMessage.call_args_list]
            self.assertEqual(len(lines),4)
            self.assertIn("!tp N",lines[0])
            self.assertNotIn("HostName",str(lines))
            self.assertNotIn("Sender",str(lines))
            self.assertIn("92 - Ally_",lines[1])
            self.assertIn("Saving (saving)",lines[2])
            self.assertIn("94 - Ready",lines[3])
            self.world.GRI.PRIArray.reverse()
        self.other.Pawn.Velocity.X = 0.
        self.send("!tp 94")
        self.finish()
        self.assertIn(tp._REPLIES["joined"],self.last_text())
        self.assertLess(tp.dist(tp._xyz(self.guest.Pawn.Location),tp._xyz(target.Pawn.Location)),256.)
        for other in (self.host,self.other,saving,target):
            other.TeamMessage.assert_not_called()
            other.TeleportPlayer.assert_not_called()

    def test_host_separated_after_list_cannot_serve_as_a_destination(self):
        self.walking_party()
        self.send("!tp team")
        self.finish()
        self.send("!tp 91")
        self.host.PlayerReplicationInfo.Team = Record(TeamIndex=2)
        self.finish()
        self.assertIn(tp._REPLIES["stale"],self.last_text())
        self.guest.TeleportPlayer.assert_not_called()

    def test_guest_in_menu_is_numbered_but_departure_cannot_retarget_old_number(self):
        self.walking_party()
        self.host.PlayerReplicationInfo.Team = Record(TeamIndex=2)
        self.other.PlayerReplicationInfo.bGFxMenuOpen = 1
        self.send("!tp team")
        self.finish()
        self.assertIn("92 - Ally_",self.last_text())
        self.send("!tp 91")
        self.assertFalse(self.queue)
        self.other.PlayerReplicationInfo.bGFxMenuOpen = 0
        self.send("!tp team")
        self.finish()
        self.assertIn("92 - Ally_",self.last_text())
        self.world.GRI.PRIArray.remove(self.other.PlayerReplicationInfo)
        self.other = make_player(self.world,3200)
        self.walking_party()
        self.send("!tp 92")
        self.finish()
        self.assertIn(tp._REPLIES["stale"],self.last_text())
        self.guest.TeleportPlayer.assert_not_called()

    def test_team_uses_live_position_and_size_even_after_a_long_run_and_crouch(self):
        pawn = self.walking_party()
        target = self.other.Pawn
        target.Velocity.X = 620.
        self.send("!tp team")
        self.finish()
        self.assertIn("92 - Ally_",self.last_text())
        target.Location.X += 750.
        self.send("!tp 92")
        target.Location.X += 500.
        target.GetCollisionHeight = lambda:44.
        target.GetCollisionRadius = lambda:32.
        target.Location.Z = 44.
        self.finish()
        self.assertIn(tp._REPLIES["joined"],self.last_text())
        self.assertEqual(tp._xyz(pawn.Location),(target.Location.X+116,1.,90.))
        self.guest.TeleportPlayer.assert_called_once()
        self.other.TeleportPlayer.assert_not_called()

    def test_team_can_reach_a_menu_user_or_injured_or_recovered_ally_without_changing_them(self):
        for state in ("menu","shop","trade","down","reviving","stale pri","injured during selection"):
            with self.subTest(state=state):
                pawn = self.walking_party()
                target,pri = self.other.Pawn,self.other.PlayerReplicationInfo
                self.guest.TeleportPlayer.reset_mock()
                pri.bGFxMenuOpen = int(state=="menu")
                self.other.bIsShopping = self.other.bUsingVendingMachine = state=="shop"
                self.other.TradeManager = object() if state=="trade" else None
                self.other.bViewingThirdPersonMenu = target.bViewingThirdPersonMenu = state=="menu"
                target.bBeingRevived = state=="reviving"
                pri.InjuredState = 2 if state in ("down","reviving","stale pri") else 0
                target.InjuredState = 2 if state in ("down","reviving") else 0
                target.GetHealth = lambda:0 if target.InjuredState else 100.
                self.send("!tp team")
                self.finish()
                self.assertIn("92 - Ally_",self.last_text())
                self.send("!tp 92")
                if state=="injured during selection":
                    target.InjuredState = pri.InjuredState = 1
                before = (target.InjuredState,pri.InjuredState,pri.bGFxMenuOpen,tp._xyz(target.Location))
                self.finish()
                self.assertEqual(before,(target.InjuredState,pri.InjuredState,pri.bGFxMenuOpen,tp._xyz(target.Location)))
                self.assertEqual(tp._xyz(pawn.Location),(3324.,1.,90.))
                self.guest.TeleportPlayer.assert_called_once()
                self.other.TeleportPlayer.assert_not_called()
                self.other.ClientSetLocation.assert_not_called()
                self.other.SetCinematicMode.assert_not_called()

    def test_unreliable_target_rejected_at_list_and_again_on_selection(self):
        self.walking_party()
        target = self.other
        body,pri = target.Pawn,target.PlayerReplicationInfo
        for obj,key,value in ((body,"Physics",2),(body,"DrivenVehicle",object()),
                              (body,"WorldInfo",object()),(body,"GetHealth",lambda:0),
                              (body,"bAwaitingInjuredRespawn",True),(body,"bAwaitingRespawn",True),
                              (body,"Location",Record(X=0,Y=0,Z=0)),(body.Location,"X",float("nan")),
                              (body,"GetCollisionHeight",lambda:0),(body,"GetCollisionRadius",lambda:200),
                              (pri,"InjuredDeadState",1),(target,"bIsInHolding",True),
                              (pri,"bSaveGameLoaded",False),(pri,"bIsSaving",True),
                              (target,"Pawn",None),(body,"InjuredDeadState",1),
                              (target,"bReturningToMenu",True)):
            with self.subTest(key=key):
                with patch.object(obj,key,value,create=True):
                    self.send("!tp team")
                    self.finish()
                    self.assertNotIn("92 -",self.last_text())
                    self.assertIn("Ally_ (",self.last_text())
                self.send("!tp team")
                self.finish()
                self.send("!tp 92")
                with patch.object(obj,key,value,create=True):
                    self.finish()
                    self.assertIn("moved or left",self.last_text())
        self.guest.TeleportPlayer.assert_not_called()

    def test_stale_pri_cannot_authorize_zero_health_or_respawning_pawn(self):
        self.walking_party()
        self.other.PlayerReplicationInfo.InjuredState = 2
        self.other.Pawn.GetHealth = lambda:0
        self.send("!tp team")
        self.finish()
        self.assertNotIn("92 -",self.last_text())
        self.other.Pawn.InjuredState = 2
        self.other.Pawn.bAwaitingRespawn = True
        self.send("!tp team")
        self.finish()
        self.assertIn("Ally_ (respawning)",self.last_text())
        self.guest.TeleportPlayer.assert_not_called()

    def test_never_follow_replaced_departing_or_changed_during_probe_target(self):
        pawn = self.walking_party()
        for mode in ("changed","controller","duel","scan","during"):
            with self.subTest(mode=mode):
                self.send("!tp team")
                self.finish()
                self.send("!tp 92")
                if mode=="changed":
                    self.other.Pawn.id += 100
                if mode=="controller":
                    self.other.id += 100
                if mode=="duel":
                    self.world.GRI.ActiveDuels = [True]
                if mode=="during":
                    def change(size,probe):
                        self.other.Pawn.Location.X += 2
                        return True,probe
                    pawn.FindSpot.side_effect = change
                self.tp.finish(self.get_pc,self.queue.pop(0),None if mode=="scan" else ())
                self.world.GRI.ActiveDuels = []
                self.guest.TeleportPlayer.assert_not_called()
                self.guest.ClientSetLocation.assert_not_called()

    def test_ally_avoids_blocked_spot_and_never_stacks_on_other_players(self):
        pawn = self.walking_party()
        self.other.Pawn.Location.X = self.host.Pawn.Location.X+124
        pawn.Weapon.obstacle.side_effect = [None,self.world,None]
        self.send("!tp team")
        self.finish()
        self.send("!tp 91")
        self.finish()
        self.assertEqual(tp._xyz(pawn.Location),(1800,125.,90.))
        self.assertEqual(pawn.FindSpot.call_count,3)
        self.guest.TeleportPlayer.assert_called_once()

    def test_team_checks_for_a_late_occupant_after_probing_the_floor(self):
        pawn = self.walking_party()
        def floor(start):
            if pawn.Weapon.ground.call_count==6:
                self.host.Pawn.Location.X = self.other.Pawn.Location.X+124.
            return impact(self.world,start,0.)
        pawn.Weapon.ground.side_effect = floor
        self.send("!tp team")
        self.finish()
        self.send("!tp 92")
        self.finish()
        self.assertIn(tp._REPLIES["occupied"],self.last_text())
        self.guest.TeleportPlayer.assert_not_called()
        self.guest.ClientSetLocation.assert_not_called()

    def test_no_ally_move_over_ledge_wall_unsafe_floor_or_failed_probe(self):
        for reason in ("wall","drop","steep","edge","occupied","mismatch","near"):
            with self.subTest(reason=reason):
                pawn = self.walking_party()
                if reason=="wall":
                    pawn.Weapon.obstacle.return_value = self.world
                if reason=="near":
                    pawn.Location.X = self.host.Pawn.Location.X-150
                if reason=="occupied":
                    pawn.FindSpot.side_effect = lambda size,probe:(False,probe)
                if reason=="mismatch":
                    pawn.FindSpot.side_effect = lambda size,probe:(True,self.host.Pawn.Location)
                if reason in ("drop","steep","edge"):
                    def trace(start):
                        bad = reason=="drop" or (reason=="edge" and start.Z<100)
                        return impact(None if bad else self.world,start,0.,.5 if reason=="steep" else 1.)
                    pawn.Weapon.ground.side_effect = trace
                self.send("!tp team")
                self.finish()
                self.send("!tp 91")
                self.finish()
                self.assertLessEqual(pawn.FindSpot.call_count,8)
                self.guest.TeleportPlayer.assert_not_called()
                self.guest.ClientSetLocation.assert_not_called()

    def test_no_second_ally_move_or_client_sync_on_rejection_or_unknown_outcome(self):
        pawn = self.walking_party()
        for result in (False,None,True,RuntimeError("private")):
            with self.subTest(result=result):
                self.guest.TeleportPlayer.reset_mock()
                self.guest.TeleportPlayer.side_effect = [result]
                self.send("!tp team")
                self.finish()
                self.send("!tp 91")
                self.finish()
                self.guest.TeleportPlayer.assert_called_once()
                self.guest.ClientSetLocation.assert_not_called()
                self.send("!tp 91")
                self.assertFalse(self.queue)

    def test_target_pawn_allowed_on_sight_line_only_never_as_ground_or_edge(self):
        for reason in ("unarmed","target floor","third player floor","target edge","third player blocking"):
            with self.subTest(reason=reason):
                pawn = self.walking_party()
                self.send("!tp team")
                self.finish()
                self.send("!tp 91")
                if reason=="unarmed":
                    pawn.Weapon = None
                elif reason=="third player blocking":
                    pawn.Weapon.obstacle.return_value = self.other.Pawn
                else:
                    def floor(start):
                        if reason=="target edge" and start.Z>100:
                            return impact(self.world,start,0.)
                        body = self.other.Pawn if reason=="third player floor" else self.host.Pawn
                        return impact(body,start,0.)
                    pawn.Weapon.ground.side_effect = floor
                self.finish()
                self.guest.TeleportPlayer.assert_not_called()
                self.guest.ClientSetLocation.assert_not_called()
                if reason=="unarmed":
                    self.assertIn("Equip a weapon",self.last_text())
