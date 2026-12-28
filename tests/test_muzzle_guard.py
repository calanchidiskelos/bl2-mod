"""Read-only fire sampling with synthetic host actors."""
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import patch
import weakref

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from ingame.muzzle_guard import MuzzleGuard


class Actor:
    def _get_address(self):
        return id(self)


def guest(world):
    pc,pri,body,weapon = Actor(),Actor(),Actor(),Actor()
    pc.WorldInfo,pc.PlayerReplicationInfo,pc.Pawn = world,pri,body
    pc.Class = Obj(Name="WillowPlayerController")
    pc.bCinematicMode = pc.bDeleteMe = pc.bReturningToMenu = pc.bIsInHolding = False
    pri.Owner,pri.Team = pc,Obj(TeamIndex=0)
    pri.bSaveGameLoaded = True
    pri.bIsSpectator = pri.bOnlySpectator = pri.bBot = pri.bDeleteMe = False
    pri.bFromPreviousLevel = pri.bIsInactive = pri.bIsSaving = pri.bGFxMenuOpen = False
    pri.InjuredState = pri.InjuredDeadState = False
    body.Class = Obj(Name="WillowPlayerPawn")
    body.Controller,body.WorldInfo,body.PlayerReplicationInfo = pc,world,pri
    body.Location = Obj(X=200.,Y=300.,Z=400.)
    body.bDeleteMe = body.InjuredState = False
    body.Weapon = weapon
    weapon.Class = Obj(Name="WillowWeapon")
    weapon.bDeleteMe = False
    weapon.LastFireTime,weapon.CachedMuzzleLocationFrameNumber = 1.,2204
    weapon.CachedMuzzleLocation = Obj(X=210.,Y=290.,Z=440.)
    return pc


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.guard = MuzzleGuard()
        self.world = world = Actor()
        world.NetMode,world.PreparingLevelNames = 2,[]
        world.Game = Obj(NumPlayers=2,TravelCountdownTime=0)
        self.host,self.player = guest(world),guest(world)
        self.host.PlayerReplicationInfo.Team.TeamIndex = 2
        world.GRI = Obj(PRIArray=[self.host.PlayerReplicationInfo,self.player.PlayerReplicationInfo])
        self.body = self.player.Pawn
        self.gun = self.body.Weapon
        self.assertFalse(self.take(0.))

    def take(self,time):
        return self.guard.observe(self.host,time)

    def suspect(self):
        self.gun.LastFireTime += .25
        self.assertFalse(self.take(.25))
        self.body.Location.Y += 300
        self.gun.LastFireTime += .25
        self.assertFalse(self.take(.5))

    def test_confirm_once_per_freeze_and_rearm_on_render(self):
        self.suspect()
        self.assertFalse(self.take(.749))
        self.assertTrue(self.take(.75))
        self.assertFalse(self.take(1.))
        self.gun.LastFireTime += .75
        self.assertFalse(self.take(1.25))
        self.assertFalse(self.take(1.5))
        self.assertEqual((self.guard.shots,self.guard.stalls),(3,1))
        self.gun.CachedMuzzleLocationFrameNumber += 1
        self.gun.LastFireTime += .5
        self.assertFalse(self.take(1.75))
        self.gun.LastFireTime += .25
        self.body.Location.X += 200
        self.assertFalse(self.take(2.))
        self.assertTrue(self.take(2.25))
        self.assertEqual(self.guard.stalls,2)

    def test_moving_cached_origin_or_fresh_frame_cancels_alert(self):
        self.suspect()
        for i in range(8):
            self.gun.LastFireTime += .25
            self.body.Location.X += 175
            if i<4:
                self.gun.CachedMuzzleLocation.X += 175
            else:
                self.gun.CachedMuzzleLocationFrameNumber += 1
            self.assertFalse(self.take(.75+i*.25))
        self.assertEqual((self.guard.shots,self.guard.stalls),(10,0))

    def test_stationary_fire_and_movement_without_firing(self):
        for i in range(6):
            self.gun.LastFireTime += .25
            self.assertFalse(self.take(.25+i*.25))
        self.body.Location.Z += 200
        self.assertFalse(self.take(1.75))
        self.assertFalse(self.take(2.))
        self.assertEqual((self.guard.shots,self.guard.stalls),(6,0))

    def test_missing_or_uncertain_sample_discards_evidence(self):
        for obj,key,val in (
                (self.gun,"CachedMuzzleLocation",None),(self.gun,"CachedMuzzleLocationFrameNumber",0),
                (self.body.Location,"X",float("nan")),(self.body,"Weapon",guest(self.world).Pawn.Weapon),
                (self.gun,"LastFireTime",.5),(self.gun,"LastFireTime",float("inf")),
                (self.world.Game,"NumPendingPlayers",1),(self.world,"PreparingLevelNames",["new"]),
                (self.world,"NetMode",3),(self.world.Game,"NumPlayers",3),
                (self.player.PlayerReplicationInfo,"bBot",True),
                (self.player.PlayerReplicationInfo,"bIsSpectator",True),
                (self.player.PlayerReplicationInfo,"bGFxMenuOpen",True)):
            with self.subTest(key=key):
                self.guard = MuzzleGuard()
                self.take(0.)
                self.suspect()
                with patch.object(obj,key,val,create=True):
                    self.assertFalse(self.take(.75))
                self.assertFalse(self.take(1.))
                self.assertEqual(self.guard.stalls,0)

    def test_pause_resets_history(self):
        self.suspect()
        self.assertFalse(self.take(5.))
        self.assertFalse(self.take(5.25))
        self.assertEqual(self.guard.stalls,0)

    def test_full_party_retains_no_weapon_handles_or_vector_views(self):
        others = [guest(self.world) for i in range(3)]
        self.world.GRI.PRIArray.extend(pc.PlayerReplicationInfo for pc in others)
        self.world.Game.NumPlayers = 5
        self.assertFalse(self.take(.25))
        for n in range(2,5):
            for pc in [self.player,*others]:
                pc.Pawn.Weapon.LastFireTime += .25
                pc.Pawn.Location.X += 300
            self.assertEqual(self.take(n*.25),n==4)
        self.assertEqual((self.guard.shots,self.guard.stalls),(12,4))
        old = weakref.ref(others[0].Pawn.Weapon)
        others[0].Pawn.Weapon = None
        self.assertIsNone(old())

    def test_rejoin_needs_fresh_shots_even_with_reused_addresses(self):
        self.suspect()
        self.world.GRI.PRIArray.pop()
        self.world.Game.NumPlayers = 1
        self.assertFalse(self.take(.75))
        self.world.GRI.PRIArray.append(self.player.PlayerReplicationInfo)
        self.world.Game.NumPlayers = 2
        self.assertFalse(self.take(1.))
        self.gun.LastFireTime += .25
        self.body.Location.Z += 300
        self.assertFalse(self.take(1.25))
        self.assertFalse(self.take(1.5))
        self.assertEqual(self.guard.stalls,0)

    def test_filter_host_and_isolate_unreadable_guest(self):
        broken = guest(self.world)
        del broken.Pawn.Weapon.CachedMuzzleLocation
        self.world.GRI.PRIArray.append(broken.PlayerReplicationInfo)
        self.world.Game.NumPlayers = 3
        for n in range(1,4):
            self.host.Pawn.Location.X += 300
            self.host.Pawn.Weapon.LastFireTime += .25
            self.gun.LastFireTime += .25
            self.body.Location.X += 300
            self.world.GRI.PRIArray.reverse()
            self.assertEqual(self.take(n*.25),n==3)
        self.assertEqual((self.guard.shots,self.guard.stalls),(3,1))
