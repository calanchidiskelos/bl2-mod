"""Replay non-stacking kill skills on the same synthetic host as the Axton tests."""
from types import SimpleNamespace as Row
import unittest
from unittest.mock import Mock, patch

import test_onslaught as fixtures
from test_onslaught import Actor
import party_size


GAIGE = "GD_Tulip_Mechromancer_Skills.BestFriendsForever.UnstoppableForce"
SALVADOR = "GD_Mercenary_Skills.Gun_Lust.LayWaste"
KRIEG = "GD_Lilac_Skills_Bloodlust.Skills.NervousBlood"
MAYA = "GD_Siren_Skills.Motion.Inertia"
ZERO = "GD_Assassin_Skills.Bloodshed.FollowThrough"
SPEED = "D_Attributes.GameplayAttributes.FootSpeed"
SHIELD = "D_Attributes.ShieldResourcePool.ShieldPassiveRegenerationRate"
DAMAGE = "D_Attributes.Weapon.WeaponDamage"


def effect(path,kind,value):
    attr = Actor("AttributeDefinition",_path_name=lambda:path) if path else None
    return Row(EffectData=Row(AttributeToModify=attr),
               Modifier=Actor("AttributeModifier",Type=kind,Value=value))


class KillSkillTests(unittest.TestCase):
    player = fixtures.OnslaughtTests.player
    poll = fixtures.OnslaughtTests.poll

    def setUp(self):
        fixtures.OnslaughtTests.setUp(self)
        self.definitions = {}

    def activate(self,path,stamp,owner=None,grade=3):
        owner = owner or self.guest
        if path not in self.definitions:
            self.definitions[path] = Actor("SkillDefinition",_path_name=lambda:path,
                                           SkillType=3,DurationType=0,TrackedSkillType=0,
                                           CustomStackCount=None)
        stack = owner.Pawn.GroundSpeedModifierStack
        if path==GAIGE:
            # Three live effects at grade 3, including a context-only shield row.
            effects = [effect(SHIELD,2,419.94696),effect(None,0,.008*grade),effect(SPEED,0,.07*grade)]
            stack.append(effects[-1].Modifier)
        else:
            effects = [effect(DAMAGE,0,.04*grade)]
        skill = Actor("Skill",Definition=self.definitions[path],SkillInstigator=owner,
                      SkillState=1,ActivatedTime=stamp,GetGrade=lambda:grade,Duration=0.,
                      AdditionalSkillTarget=None,bWantsToDeactivate=False,
                      bForceRefreshModifiersNextTick=False,SkillEffects=effects)
        self.manager.ActiveSkills.append(skill)
        def deactivate():
            self.manager.ActiveSkills.remove(skill)
            if path==GAIGE:
                stack.remove(effects[-1].Modifier)
        skill.Deactivate = Mock(side_effect=deactivate)
        return skill

    def test_five_players_gaige_27_activations_keep_newest_and_equipment(self):
        self.enterContext(patch.object(party_size,"_host",None))
        party_size.authorize(self.lobby.identity[:3])
        for _ in range(3):
            self.player()
        shield = Actor("AttributeModifier",Type=0,Value=.21)
        self.guest.Pawn.GroundSpeedModifierStack.append(shield)
        newest = self.activate(GAIGE,99)
        stale = [self.activate(GAIGE,10+i) for i in range(26)]
        self.poll()
        self.assertEqual(len(self.manager.ActiveSkills),27)
        for _ in range(32):
            before = len(self.manager.ActiveSkills)
            self.poll()
            self.assertLessEqual(before-len(self.manager.ActiveSkills),1)
        self.assertEqual(self.guard.diagnostics(),(27,26,0))
        self.assertEqual(self.manager.ActiveSkills,[newest])
        self.assertEqual(self.guest.Pawn.GroundSpeedModifierStack,[shield,newest.SkillEffects[-1].Modifier])
        self.assertEqual(self.guest.Pawn.GroundSpeed,440.)
        newest.Deactivate.assert_not_called()
        for skill in stale:
            skill.Deactivate.assert_called_once_with()

    def test_other_classes_recover_without_a_speed_stack(self):
        for path in (SALVADOR,KRIEG,MAYA,ZERO):
            with self.subTest(path=path):
                old = self.activate(path,10)
                recent = self.activate(path,99)
                self.poll()
                old.Deactivate.assert_not_called()
                self.poll(3)
                old.Deactivate.assert_called_once_with()
                recent.Deactivate.assert_not_called()
                self.assertIn(recent,self.manager.ActiveSkills)

    def test_intentional_stacks_and_unrelated_definitions_survive_repair(self):
        paths = ("GD_Tulip_Mechromancer_Skills.BestFriendsForever.UpshotRobot_DamageStack",
                 "GD_Tulip_Mechromancer_Skills.EmbraceChaos.Anarchy",
                 "GD_Tulip_Mechromancer_Skills.EmbraceChaos.Anarchy_Feedback",
                 "GD_Challenges.BadassSkill.BadassSkill",
                 "OtherMod.Motion.Inertia",KRIEG+"_Stack")
        keep = [self.activate(path,t) for path in paths for t in (10,20)]
        duplicate = self.activate(GAIGE,10)
        keep.append(self.activate(GAIGE,20))
        self.poll(6)
        duplicate.Deactivate.assert_called_once_with()
        self.assertEqual(self.manager.ActiveSkills,keep)
        for skill in keep:
            skill.Deactivate.assert_not_called()

    def test_rejects_stack_counter_and_unexpected_skill_metadata(self):
        old = self.activate(SALVADOR,10)
        new = self.activate(SALVADOR,99)
        for key,value in (("SkillType",0),("DurationType",2),("TrackedSkillType",7),
                          ("CustomStackCount",Actor("AttributeDefinition"))):
            with self.subTest(key=key), patch.object(old.Definition,key,value):
                self.poll(3)
                old.Deactivate.assert_not_called()
                new.Deactivate.assert_not_called()
        self.poll(3)
        old.Deactivate.assert_called_once_with()

    def test_same_definition_on_two_players_is_counted_separately(self):
        other = self.player()
        first = self.activate(MAYA,10)
        first.Definition.TrackedSkillType = 1
        second = self.activate(MAYA,20,other)
        self.poll(3)
        first.Deactivate.assert_not_called()
        second.Deactivate.assert_not_called()
        latest = self.activate(MAYA,99,other)
        self.poll(4)
        self.assertEqual(self.manager.ActiveSkills,[first,latest])
        second.Deactivate.assert_called_once_with()

    def test_pause_during_revive_without_touching_the_revive_bonus(self):
        pawn = self.guest.Pawn
        crawl = Actor("AttributeModifier",Type=1,Value=290.)
        pawn.GroundSpeedModifierStack.append(crawl)
        old = self.activate(GAIGE,10)
        keep = self.activate(GAIGE,99)
        self.poll()
        with patch.object(pawn,"bBeingRevived",True,create=True):
            self.poll(3)
        self.poll()
        old.Deactivate.assert_not_called()
        self.poll(3)
        old.Deactivate.assert_called_once_with()
        self.assertEqual(pawn.GroundSpeedModifierStack,[crawl,keep.SkillEffects[-1].Modifier])

    def test_two_groups_on_separate_guests_share_the_per_pass_limit(self):
        other = self.player()
        stale = [self.activate(MAYA,10),self.activate(KRIEG,20,other)]
        keep = [self.activate(MAYA,99),self.activate(KRIEG,99,other)]
        for _ in range(8):
            before = len(self.manager.ActiveSkills)
            self.poll()
            self.assertLessEqual(before-len(self.manager.ActiveSkills),1)
        for skill in stale:
            skill.Deactivate.assert_called_once_with()
        self.assertEqual(self.manager.ActiveSkills,keep)

    def test_independent_groups_and_unconfirmed_removal(self):
        failed = self.activate(KRIEG,10)
        keep = self.activate(KRIEG,99)
        failed.Deactivate.side_effect = None
        self.poll(4)
        failed.Deactivate.assert_called_once_with()
        other = self.activate(SALVADOR,20)
        latest = self.activate(SALVADOR,99)
        self.poll(5)
        failed.Deactivate.assert_called_once_with()
        other.Deactivate.assert_called_once_with()
        self.assertEqual(self.manager.ActiveSkills,[failed,keep,latest])
        self.assertEqual(self.guard.diagnostics(),(2,1,1))

    def test_changed_modifier_needs_fresh_confirmation(self):
        old = self.activate(KRIEG,10)
        self.activate(KRIEG,99)
        self.poll()
        old.SkillEffects[0].Modifier = effect(DAMAGE,0,.12).Modifier
        self.poll()
        old.Deactivate.assert_not_called()
        self.poll()
        old.Deactivate.assert_called_once_with()

    def test_never_shorten_an_extended_duration(self):
        old = self.activate(SALVADOR,90)
        old.Duration = 15.
        keep = self.activate(SALVADOR,99)
        self.poll(3)
        old.Deactivate.assert_not_called()
        self.world.TimeSeconds = 106.
        self.poll(2)
        old.Deactivate.assert_called_once_with()
        keep.Deactivate.assert_not_called()

    def test_stale_candidate_must_survive_two_readings(self):
        first = self.activate(KRIEG,10)
        self.activate(KRIEG,99)
        self.poll()
        first.ActivatedTime = 98
        self.poll(4)
        first.Deactivate.assert_not_called()
        self.world.TimeSeconds = 120.
        self.poll(3)
        first.Deactivate.assert_called_once_with()
