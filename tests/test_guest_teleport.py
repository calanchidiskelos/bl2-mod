"""Simulate ordinary unmodified BL2 clients. No real chat messages."""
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
                  ClientMessage=Mock(),ClientSetLocation=Mock())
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
