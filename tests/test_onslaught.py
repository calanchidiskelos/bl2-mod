"""Replay a duplicated Onslaught stack on an isolated synthetic listen server."""
from pathlib import Path
import sys
from types import SimpleNamespace as Row
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from ingame import lobby, onslaught


class Actor:
    def __init__(self,kind="",**fields):
        self.Class = Row(Name=kind)
        self.bDeleteMe = False
        self.__dict__.update(fields)

    def _get_address(self):
        return id(self)


class OnslaughtTests(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch.object(onslaught,"monotonic",return_value=0.))
        self.guard = onslaught.Onslaught()
        self.skill_defs = {}
        self.manager = Actor(ActiveSkills=[],bUpdatingSkills=False)
        self.game = Actor("WillowCoopGameInfo",GlobalSkillManager=self.manager,
                          Teams=[Actor(TeamIndex=i) for i in range(3)],TravelCountdownTime=0,NumPlayers=0)
        self.world = Actor(NetMode=2,TimeSeconds=100.,PreparingLevelNames=[],Game=self.game,GRI=Actor(PRIArray=[]))
        self.host = self.player(2)
        self.guest = self.player()
        self.lobby = lobby.Lobby()
        self.lobby.identity = lobby._identity(self.host)
        self.lobby.separate_host = True
        self.lobby.original_team = id(self.game.Teams[0])
        self.lobby.extra_team = self.lobby.identity,id(self.game.Teams[2])

    def player(self,team=0):
        owner = Actor("WillowPlayerController",WorldInfo=self.world,bCinematicMode=False,
                      bReturningToMenu=False,TradeManager=None)
        pri = Actor("WillowPlayerReplicationInfo",WorldInfo=self.world,Owner=owner,Team=self.game.Teams[team],
                    bSaveGameLoaded=True,bIsSaving=False,bGFxMenuOpen=0,InjuredState=0,InjuredDeadState=0,
                    bIsSpectator=False,bOnlySpectator=False,bBot=False,bFromPreviousLevel=False,bIsInactive=False)
        owner.PlayerReplicationInfo = pri
        owner.Pawn = Actor("WillowPlayerPawn",WorldInfo=self.world,Controller=owner,PlayerReplicationInfo=pri,
                           InjuredState=0,GetHealth=lambda:100.,GroundSpeedModifierStack=[],GroundSpeed=440.)
        self.world.GRI.PRIArray.append(pri)
        self.game.NumPlayers += 1
        return owner

    def skill(self,stamp,owner=None,grade=5,path=onslaught._PATH):
        owner = owner or self.guest
        def effect(name,value):
            return Row(EffectData=Row(AttributeToModify=Row(_path_name=lambda:name)),
                       Modifier=Actor("AttributeModifier",Type=0,Value=value*grade))
        damage,speed = effect(onslaught._DAMAGE,.06),effect(onslaught._SPEED,.12)
        stack = owner.Pawn.GroundSpeedModifierStack
        stack.append(speed.Modifier)
        definition = self.skill_defs.setdefault(path,Actor("SkillDefinition",_path_name=lambda:path,
                                                          SkillType=3,DurationType=0,TrackedSkillType=0,
                                                          CustomStackCount=None))
        skill = Actor("Skill",Definition=definition,Duration=0.,
                      SkillState=1,SkillInstigator=owner,GetGrade=lambda:grade,ActivatedTime=stamp,
                      AdditionalSkillTarget=None,bWantsToDeactivate=False,bForceRefreshModifiersNextTick=False,
                      SkillEffects=[damage,speed])
        self.manager.ActiveSkills.append(skill)
        def deactivate():
            self.manager.ActiveSkills.remove(skill)
            stack.remove(speed.Modifier)
        skill.Deactivate = Mock(side_effect=deactivate)
        return skill

    def poll(self,n=1,enabled=True):
        for _ in range(n):
            self.clock.return_value += 1.
            self.guard.update(lambda:self.host,self.lobby,enabled)

    def test_large_stack_tied_times_preserves_one_and_other_bonuses(self):
        extra = self.skill(3,path="Shield")
        guest = self.guest.Pawn
        copies = [self.skill(10) for i in range(59)]
        self.poll()
        self.assertEqual(len(guest.GroundSpeedModifierStack),60)
        self.poll()
        self.assertEqual(len(guest.GroundSpeedModifierStack),59)
        self.assertEqual(self.guard.diagnostics(),(59,0,0))
        self.guard.update(lambda:self.host,self.lobby,True)
        self.assertEqual(len(guest.GroundSpeedModifierStack),59)
        self.poll(59)
        self.assertEqual(self.guard.diagnostics(),(59,58,0))
        self.assertEqual(self.manager.ActiveSkills,[extra,copies[-1]])
        self.assertEqual(guest.GroundSpeed,440.)
        for skill in copies[:-1]:
            skill.Deactivate.assert_called_once_with()

    def test_order_is_by_time_not_position_and_one_fresh_activation_is_preserved(self):
        latest = self.skill(99)
        old = self.skill(95)
        self.poll(3)
        old.Deactivate.assert_not_called()
        self.world.TimeSeconds = 104.
        self.poll(2)
        self.assertEqual(self.manager.ActiveSkills,[latest])

    def test_never_combines_host_or_distinct_guests(self):
        other = self.player()
        keep = [self.skill(5,self.host),self.skill(6,self.host),self.skill(10),self.skill(20,other)]
        self.poll(3)
        self.assertEqual(self.manager.ActiveSkills,keep)
        self.skill(2,other)
        self.poll(3)
        self.assertEqual(self.manager.ActiveSkills,keep)
        self.assertEqual(self.guard.diagnostics(),(2,1,0))

    def test_invalidated_session_or_guest_requires_new_confirmation(self):
        old = self.skill(1)
        self.skill(2)
        for obj,key,value in ((self.manager,"bUpdatingSkills",True),(self.lobby,"separate_host",False),
                              (self.game,"TravelCountdownTime",4),(self.game,"NumPlayers",3),
                              (self.guest,"TradeManager",Actor()),(self.guest.Pawn,"InjuredState",1),
                              (self.guest.PlayerReplicationInfo,"bIsSaving",True),
                              (self.guest.PlayerReplicationInfo,"bGFxMenuOpen",1),
                              (self.world,"NetMode",3),(self.lobby,"identity",(1,)),(self.lobby,"closing",True)):
            with self.subTest(key=key):
                with patch.object(obj,key,value):
                    self.poll(2)
                self.poll()
                old.Deactivate.assert_not_called()
        self.poll(2,enabled=False)
        self.poll()
        old.Deactivate.assert_not_called()
        self.poll()
        old.Deactivate.assert_called_once_with()

    def test_no_action_for_single_duplicated_reference_mixed_or_foreign_effects(self):
        old = self.skill(1)
        self.manager.ActiveSkills.append(old)
        self.poll(3)
        self.manager.ActiveSkills.pop()
        new = self.skill(20)
        for obj,key,value in ((new,"GetGrade",lambda:4),(new,"AdditionalSkillTarget",self.host),
                              (old,"ActivatedTime",float("nan")),(new,"bWantsToDeactivate",True),
                              (old,"bForceRefreshModifiersNextTick",True),
                              (new.SkillEffects[0].Modifier,"Value",.35),(old,"SkillState",0),
                              (old.SkillEffects[1],"Modifier",new.SkillEffects[1].Modifier)):
            with patch.object(obj,key,value):
                self.poll(3)
        self.guest.Pawn.GroundSpeedModifierStack.pop()
        self.poll(3)
        old.Deactivate.assert_not_called()
        new.Deactivate.assert_not_called()

    def test_unconfirmed_deactivation_is_never_replayed_even_after_menu(self):
        old = self.skill(1)
        self.skill(2)
        old.Deactivate.side_effect = None
        self.poll(2)
        with patch.object(self.guest.PlayerReplicationInfo,"bGFxMenuOpen",1):
            self.poll()
        self.poll(4)
        with patch.object(self.guest.PlayerReplicationInfo,"bGFxMenuOpen",1):
            self.poll()
        self.poll(3)
        old.Deactivate.assert_called_once_with()
        self.assertEqual(self.guard.diagnostics(),(2,0,1))

    def test_guest_in_menu_cannot_block_other_guest_or_expire_their_guard(self):
        self.skill(1)
        keep = self.skill(93.2)
        self.poll(2)
        other = self.player()
        old = self.skill(10,other)
        self.skill(20,other)
        with patch.object(self.guest.PlayerReplicationInfo,"bGFxMenuOpen",1):
            self.poll(3)
            old.Deactivate.assert_called_once_with()
            self.world.TimeSeconds = 101.
            keep.Deactivate()
        self.poll()
        self.assertEqual(self.guard.diagnostics(),(2,1,0))
        next_old = self.skill(21)
        self.skill(93)
        self.poll(3)
        next_old.Deactivate.assert_called_once_with()
        self.assertEqual(self.guard.diagnostics(),(2,2,0))

    def test_single_activation_with_equipment_is_not_a_duplicate(self):
        self.skill(10)
        self.skill(20,path="Shield")
        self.poll(4)
        self.assertEqual(self.guard.diagnostics(),(0,0,0))

    def test_native_exception_is_isolated(self):
        old = self.skill(1)
        self.skill(2)
        old.Deactivate.side_effect = RuntimeError
        self.poll(4)
        old.Deactivate.assert_called_once_with()
        self.assertEqual(self.guard.diagnostics(),(2,0,1))
