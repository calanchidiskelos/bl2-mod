"""Exercise temporary Badass bonuses on a simulated BL2 listen server."""
from copy import copy
from pathlib import Path
import sys
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, patch
import weakref

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from ingame import rank50


_PATH = "GD_Challenges.BadassSkill.BadassSkill"
_INIT = "GD_Challenges.BadassSkill.Init_BadassBonusCalc_"


class Actor:
    def __init__(self,kind,path="",**fields):
        self.Class = Record(Name=kind)
        self.path = path
        self.bDeleteMe = False
        self.__dict__.update(fields)

    def _get_address(self):
        return id(self)

    def _path_name(self):
        return self.path


def value(constant,scale=1.,init=None):
    return Record(BaseValueConstant=constant,BaseValueScaleConstant=scale,
                  InitializationDefinition=init,BaseValueAttribute=None)


def definition():
    rows = []
    for suffix,(init,sign) in rank50._STATS.items():
        attribute = Actor("AttributeDefinition","D_Attributes."+suffix,bIsSimpleAttribute=False)
        source = Actor("AttributeInitializationDefinition",_INIT+init)
        rows.append(Record(EffectTarget=1,TargetCriteria=0,ModifierType=0,
                           AttributeToModify=attribute,BaseModifierValue=value(1.,sign*.01,source),
                           GradeToStartApplyingEffect=1,PerGradeUpgradeInterval=1,
                           PerGradeUpgrade=value(0.),BonusUpgradeList=[],TargetInstanceDataName="None",
                           bIncludeDuelingTargets=False,bIncludeSelfAsTarget=False,
                           bOnlyEffectTargetsInRange=False,bExcludeNonPlayerCharacters=False))
    return Actor("SkillDefinition",_PATH,SkillEffectDefinitions=rows)


def refresh(skill):
    """A manager refresh uses each instance's effect data, preserving modifier identities."""
    for entry in skill.SkillEffects:
        base = entry.EffectData.BaseModifierValue
        if base.InitializationDefinition is None:
            amount = base.BaseValueConstant
        else:
            amount = skill.SkillInstigator.profile[base.InitializationDefinition._path_name()]
        entry.Modifier.Value = amount*base.BaseValueScaleConstant
    skill.bForceRefreshModifiersNextTick = False


def live_values(skill):
    return [entry.Modifier.Value for entry in skill.SkillEffects]


def sources(rows):
    return [(row.AttributeToModify,row.BaseModifierValue.BaseValueConstant,
             row.BaseModifierValue.BaseValueScaleConstant,row.BaseModifierValue.InitializationDefinition,
             row.BaseModifierValue.BaseValueAttribute) for row in rows]


class Rank50Tests(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch.object(rank50,"monotonic",return_value=0.))
        self.definition = definition()
        self.stock = sources(self.definition.SkillEffectDefinitions)
        self.manager = Actor("SkillEffectManager",ActiveSkills=[],bUpdatingSkills=False,
                             bAllowSkillActivation=True)
        self.manager.GetActiveSkillForInstigatorByDefinition = self.active
        self.manager.ActivateSkill = Mock(side_effect=self.activate)
        self.manager.DeactivateSkill = Mock(side_effect=self.deactivate)
        self.world = Actor("WorldInfo",NetMode=2,PreparingLevelNames=[],
                           GRI=Actor("WillowGameReplicationInfo",PRIArray=[]),
                           Game=Actor("WillowCoopGameInfo",NumPlayers=0,TravelCountdownTime=0,
                                      GlobalSkillManager=self.manager))
        self.host = self.add(101,9.)
        self.get_pc = Mock(return_value=self.host)
        self.sdk = Record(weak=weakref.ref,find_object=Mock(side_effect=self.lookup))
        self.mod = rank50.Rank50()

    def lookup(self,cls,path):
        if cls in ("SkillDefinition","WillowGame.SkillDefinition") and path==_PATH:
            return self.definition
        raise LookupError(path)

    def add(self,number,percent,*,disabled=False,loaded=True):
        profile = {_INIT+name:percent for name,sign in rank50._STATS.values()}
        pc = Actor("WillowPlayerController",WorldInfo=self.world,bAwesomeSkillDisabled=disabled,
                   bReturningToMenu=False,profile=profile,GetSkillManager=lambda:self.manager)
        net = Record(Uid=Record(A=number,B=-1),ShiftId=tuple(number.to_bytes(16,"little")))
        pri = pc.PlayerReplicationInfo = Actor("WillowPlayerReplicationInfo",WorldInfo=self.world,
                Owner=pc,UniqueId=net,bIsInactive=False,bFromPreviousLevel=False,bSaveGameLoaded=True,
                bIsSaving=False,bIsSpectator=False,bOnlySpectator=False,bBot=False,
                InjuredState=0,InjuredDeadState=0)
        pc.Pawn = Actor("WillowPlayerPawn",WorldInfo=self.world,Controller=pc,PlayerReplicationInfo=pri,
                        InjuredState=0,GetHealth=lambda:100.,Weapon=None)
        self.world.GRI.PRIArray.append(pri)
        self.world.Game.NumPlayers += 1
        if loaded:
            self.spawn(pc)
        return pc

    def spawn(self,pc):
        entries = []
        for row in self.definition.SkillEffectDefinitions:
            data = copy(row)
            data.BaseModifierValue = copy(row.BaseModifierValue)
            mod = Actor("AttributeModifier",Type=0,Value=0.)
            entries.append(Record(EffectData=data,Modifier=mod,Contexts=[]))
        skill = Actor("Skill",Definition=self.definition,SkillInstigator=pc,SkillEffects=entries,
                      Grade=1,SkillState=1,bWantsToDeactivate=False,bForceRefreshModifiersNextTick=False)
        skill.GetGrade = lambda:skill.Grade
        refresh(skill)
        self.manager.ActiveSkills.append(skill)
        return skill

    def active(self,pc,definition):
        return next((s for s in self.manager.ActiveSkills if s.SkillInstigator is pc
                     and s.Definition is definition and s.SkillState!=0),None)

    def skill(self,pc):
        return self.active(pc,self.definition)

    def activate(self,pc,definition,target,grade):
        if self.skill(pc) is not None or definition is not self.definition or target is not None or grade!=1:
            return False
        self.spawn(pc)
        return True

    def deactivate(self,pc,definition,force):
        skill = self.active(pc,definition)
        if not skill or force:
            return False
        skill.SkillState = 0
        self.manager.ActiveSkills.remove(skill)
        return True

    def tick(self,enabled=True,elapsed=2.1):
        self.clock.return_value += elapsed
        note = self.mod.update(self.get_pc,self.sdk,enabled)
        for skill in self.manager.ActiveSkills:
            if skill.bForceRefreshModifiersNextTick:
                refresh(skill)
        return note

    def settle(self,enabled=True):
        for _ in range(3):
            self.tick(enabled)

    def check(self,pc,percent):
        skill = self.skill(pc)
        self.assertIsNotNone(skill)
        self.assertEqual(len(skill.SkillEffects),19)
        for entry in skill.SkillEffects:
            suffix = entry.EffectData.AttributeToModify._path_name().removeprefix("D_Attributes.")
            self.assertAlmostEqual(entry.Modifier.Value,percent*.01*rank50._STATS[suffix][1],places=5)

    def equip(self,pc):
        effects = {row.EffectData.AttributeToModify._path_name():row.Modifier
                   for row in self.skill(pc).SkillEffects}
        gun = Actor("WillowWeapon",WorldInfo=pc.WorldInfo,Instigator=pc.Pawn,
                    InstantHitDamageModifierStack=[effects["D_Attributes.Weapon.WeaponDamage"]],
                    ReloadTimeModifierStack=[effects["D_Attributes.Weapon.WeaponReloadSpeed"]])
        pc.Pawn.Weapon = gun
        return gun

    def test_swap_with_missing_reload_link_requests_one_native_refresh_on_first_safe_frame(self):
        guest = self.add(202,12.)
        self.equip(self.host)
        self.equip(guest)
        self.settle()
        old = self.skill(guest).SkillEffects
        profile = guest.profile.copy()
        gun = self.equip(guest)
        gun.AmmoInClip = 3
        reload_mod = gun.ReloadTimeModifierStack.pop()
        self.mod.weapon_event(self.get_pc,guest.Pawn)
        self.assertFalse(self.skill(guest).bForceRefreshModifiersNextTick)
        with patch(f"{__name__}.refresh",wraps=refresh) as native:
            self.assertIsNone(self.tick(elapsed=.016))
            native.assert_called_once_with(self.skill(guest))
            # The engine has not rebound the modifier yet. The two reload
            # callbacks must not cause another refresh or erase the failure.
            self.mod.weapon_event(self.get_pc,guest)
            self.mod.weapon_event(self.get_pc,gun)
            note = self.tick(elapsed=.016)
            self.assertIn("Grado Duro · Ricarica",note)
            self.assertEqual(gun.ReloadTimeModifierStack,[])
            gun.ReloadTimeModifierStack.append(reload_mod)
            for _ in range(20):
                self.assertIsNone(self.tick(elapsed=.04))
            native.assert_called_once_with(self.skill(guest))
        self.assertEqual(gun.AmmoInClip,3)
        self.assertIs(self.skill(guest).SkillEffects,old)
        self.assertEqual(guest.profile,profile)
        self.check(self.host,109.)
        self.check(guest,112.)
        self.settle(False)
        self.check(guest,12.)

    def test_pre_reload_observation_survives_recovery_before_next_frame_without_false_refresh(self):
        gun = self.equip(self.host)
        self.settle()
        for obj in (self.host,gun):
            with self.subTest(source=obj.Class.Name):
                self.clock.return_value += 30.
                self.tick(elapsed=0.)
                mod = gun.ReloadTimeModifierStack.pop()
                self.mod.weapon_event(self.get_pc,obj)
                gun.ReloadTimeModifierStack.append(mod)
                with patch(f"{__name__}.refresh") as native:
                    note = self.tick(elapsed=.016)
                    self.assertIn("Grado Duro · Ricarica",note)
                    self.assertIn("richiesta al server" if obj==self.host else "chiamata sull’arma",note)
                    self.assertNotIn("chiamata sull’arma" if obj==self.host else "richiesta al server",note)
                    native.assert_not_called()

    def test_controller_pre_cannot_hide_an_immediate_weapon_call_after_swap(self):
        guest = self.add(202,12.)
        self.equip(guest)
        self.settle()
        gun = self.equip(guest)
        gun.AmmoInClip = gun.ClipSize = 12
        self.mod.weapon_event(self.get_pc,guest.Pawn)
        with patch.object(rank50,"_reload_link",wraps=rank50._reload_link) as read:
            self.mod.weapon_event(self.get_pc,guest)
            gun.ReloadTimeModifierStack.clear()
            self.clock.return_value += .001
            for _ in range(20):
                for obj in (guest,gun):
                    self.assertIsNone(self.mod.weapon_event(self.get_pc,obj))
            self.assertEqual(read.call_count,2)
            self.assertFalse(self.skill(guest).bForceRefreshModifiersNextTick)
        with patch(f"{__name__}.refresh",wraps=refresh) as native:
            note = self.tick(elapsed=.016)
            self.assertIn("chiamata sull’arma 1",note)
            self.assertNotIn("richiesta al server",note)
            for _ in range(10):
                self.tick(elapsed=.06)
            native.assert_called_once_with(self.skill(guest))
        self.assertEqual((gun.AmmoInClip,gun.ClipSize),(12,12))
        self.assertEqual(gun.ReloadTimeModifierStack,[])

    def test_full_clip_request_alone_is_not_reported_as_a_weapon_call(self):
        guest = self.add(202,12.)
        self.equip(guest)
        self.settle()
        gun = self.equip(guest)
        gun.AmmoInClip = gun.ClipSize = 12
        self.mod.weapon_event(self.get_pc,guest.Pawn)
        mod = gun.ReloadTimeModifierStack.pop()
        self.assertIsNone(self.mod.weapon_event(self.get_pc,guest))
        gun.ReloadTimeModifierStack.append(mod)
        with patch(f"{__name__}.refresh") as native:
            note = self.tick(elapsed=.016)
            self.assertIn("richiesta al server 1",note)
            self.assertNotIn("chiamata sull’arma",note)
            self.assertIsNone(self.tick(elapsed=.10))
            native.assert_not_called()
        self.assertEqual(gun.AmmoInClip,12)

    def test_post_swap_equal_counters_distinguish_each_stage_and_preserve_ammo(self):
        guest = self.add(202,12.)
        self.equip(guest)
        self.settle()
        gun = self.equip(guest)
        gun.ReloadCnt = gun.LastClipSize = 8
        gun.ClipSize = Record(CurrentValue=8)
        gun.AmmoLeftInClipDuringReload = 6
        gun.AmmoNotInClip = 18
        gun.path = "private"
        self.mod.weapon_event(self.get_pc,guest.Pawn)
        with patch(f"{__name__}.refresh") as native:
            self.assertIsNone(self.mod.weapon_event(self.get_pc,guest))
            gun.AmmoNotInClip = 0
            self.assertIsNone(self.mod.weapon_event(self.get_pc,gun))
            note = self.tick(elapsed=.016)
            self.assertIn("richiesta al server (ReloadCnt = LastClipSize = 8, riserva 18)",note)
            self.assertIn("chiamata sull’arma (ReloadCnt = LastClipSize = 8, riserva 0)",note)
            for excluded in ("private","caricatore","vuoto","collegamento non confermato"):
                self.assertNotIn(excluded,note)
            for _ in range(6):
                self.mod.weapon_event(self.get_pc,guest.Pawn)
                self.mod.weapon_event(self.get_pc,guest)
                self.mod.weapon_event(self.get_pc,gun)
                self.assertIsNone(self.tick(elapsed=.06))
            native.assert_not_called()
        self.assertEqual((gun.ReloadCnt,gun.LastClipSize,gun.AmmoNotInClip,
                          gun.AmmoLeftInClipDuringReload),(8,8,0,6))
        self.tick(elapsed=10.)
        self.mod.weapon_event(self.get_pc,guest.Pawn)
        self.mod.weapon_event(self.get_pc,gun)
        self.assertIn("chiamata sull’arma (ReloadCnt",self.tick(elapsed=.016))

    def test_count_probe_only_after_swap_and_only_on_the_current_gun_with_valid_counts(self):
        gun = self.equip(self.host)
        self.settle()
        gun.ReloadCnt = gun.LastClipSize = gun.ClipSize = 8
        gun.AmmoNotInClip = 18
        with patch.object(rank50,"_equal_counts",wraps=rank50._equal_counts) as read:
            self.mod.weapon_event(self.get_pc,gun)
            self.mod.weapon_event(self.get_pc,self.host.Pawn)
            self.tick(elapsed=.51)
            self.mod.weapon_event(self.get_pc,gun)
            self.mod.weapon_event(self.get_pc,self.host.Pawn)
            self.equip(self.host)
            self.mod.weapon_event(self.get_pc,gun)
            read.assert_not_called()
        for field,wrong in (("ReloadCnt",True),("LastClipSize",8.),("LastClipSize",7),
                            ("AmmoNotInClip",-1),("AmmoNotInClip",True),("AmmoNotInClip",2**31),
                            ("ClipSize",7),("ClipSize",Record(CurrentValue=9))):
            with self.subTest(field=field,value=wrong):
                gun = self.equip(self.host)
                gun.ReloadCnt = gun.LastClipSize = gun.ClipSize = 8
                gun.AmmoNotInClip = 18
                setattr(gun,field,wrong)
                self.mod.weapon_event(self.get_pc,self.host.Pawn)
                self.mod.weapon_event(self.get_pc,gun)
                self.assertIsNone(self.tick(elapsed=.016))

    def test_unknown_clip_capacity_keeps_only_observed_counts_and_link_diagnosis(self):
        self.settle()
        gun = self.equip(self.host)
        gun.ReloadCnt = gun.LastClipSize = 8
        gun.AmmoNotInClip = 18
        gun.ClipSize = object()
        gun.ReloadTimeModifierStack.clear()
        self.mod.weapon_event(self.get_pc,self.host.Pawn)
        self.mod.weapon_event(self.get_pc,self.host)
        note = self.tick(elapsed=.016)
        self.assertIn("collegamento non confermato",note)
        self.assertIn("richiesta al server (ReloadCnt = LastClipSize = 8, riserva 18)",note)
        self.assertNotIn("chiamata sull’arma",note)

    def test_successful_pre_events_keep_one_delayed_check_and_repair_lost_link(self):
        self.settle()
        gun = self.equip(self.host)
        self.mod.weapon_event(self.get_pc,self.host.Pawn)
        self.mod.weapon_event(self.get_pc,self.host)
        self.mod.weapon_event(self.get_pc,gun)
        self.tick(elapsed=.016)
        gun.ReloadTimeModifierStack.clear()
        with patch(f"{__name__}.refresh",wraps=refresh) as native:
            for _ in range(4):
                self.mod.weapon_event(self.get_pc,self.host.Pawn)
                self.tick(elapsed=.016)
            native.assert_not_called()
            self.tick(elapsed=.03)
            native.assert_called_once_with(self.skill(self.host))

    def test_same_weapon_change_rearms_completed_check_without_continuous_polling(self):
        self.settle()
        gun = self.equip(self.host)
        self.mod.weapon_event(self.get_pc,self.host.Pawn)
        with patch.object(rank50,"_reload_link",wraps=rank50._reload_link) as read:
            for _ in range(20):
                self.tick(elapsed=.016)
            self.assertEqual(read.call_count,2)
            gun.ReloadTimeModifierStack.clear()
            self.mod.weapon_event(self.get_pc,self.host.Pawn)
            with patch(f"{__name__}.refresh",wraps=refresh) as native:
                self.tick(elapsed=.016)
                native.assert_called_once_with(self.skill(self.host))

    def test_switch_near_end_of_previous_watch_keeps_its_own_followup(self):
        self.settle()
        gun = self.equip(self.host)
        self.mod.weapon_event(self.get_pc,self.host)
        self.clock.return_value += .95
        self.mod.weapon_event(self.get_pc,self.host.Pawn)
        self.tick(elapsed=.016)
        gun.ReloadTimeModifierStack.clear()
        with patch(f"{__name__}.refresh",wraps=refresh) as native:
            self.tick(elapsed=.10)
            native.assert_called_once_with(self.skill(self.host))

    def test_missing_link_on_swap_escalates_once_if_it_persists_without_reload(self):
        gun = self.equip(self.host)
        self.settle()
        gun.ReloadTimeModifierStack.clear()
        notes = []
        with patch(f"{__name__}.refresh",wraps=refresh) as native:
            for _ in range(50):
                self.mod.weapon_event(self.get_pc,self.host.Pawn)
                note = self.tick(elapsed=.016)
                if note:
                    notes.append(note)
            native.assert_called_once_with(self.skill(self.host))
        self.assertEqual(len(notes),1)
        self.assertIn("Grado Duro · Ricarica",notes[0])
        self.assertEqual(gun.ReloadTimeModifierStack,[])

    def test_one_reload_repair_never_replaces_original_skill_or_foreign_link(self):
        gun = self.equip(self.host)
        self.settle()
        effects = self.skill(self.host).SkillEffects
        mod = gun.ReloadTimeModifierStack[0]
        other = Actor("AttributeModifier",Value=.4,Type=0)
        gun.ReloadTimeModifierStack.append(other)
        mod.Value = -.09
        self.mod.weapon_event(self.get_pc,gun)
        self.assertAlmostEqual(mod.Value,-.09)
        self.tick(elapsed=.016)
        self.assertAlmostEqual(mod.Value,-1.09,places=5)
        self.assertEqual(other.Value,.4)
        self.assertIs(self.skill(self.host).SkillEffects,effects)
        self.assertEqual(gun.ReloadTimeModifierStack,[mod,other])

    def test_weapon_callbacks_never_touch_unknown_duplicate_or_invalid_links(self):
        self.settle()
        with patch(f"{__name__}.refresh") as native:
            for issue in ("missing property","duplicate","foreign skill","invalid target","other gun","other world","gone"):
                with self.subTest(issue=issue):
                    gun = self.equip(self.host)
                    mod = gun.ReloadTimeModifierStack[0]
                    if issue=="missing property":
                        del gun.ReloadTimeModifierStack
                    elif issue=="duplicate":
                        gun.ReloadTimeModifierStack.append(mod)
                    else:
                        gun.ReloadTimeModifierStack.clear()
                    if issue=="other gun":
                        self.equip(self.host)
                    if issue=="other world":
                        gun.WorldInfo = object()
                    if issue=="gone":
                        gun.bDeleteMe = True
                    effect = next(row for row in self.skill(self.host).SkillEffects if row.Modifier is mod)
                    old = effect.EffectData.BaseModifierValue.BaseValueConstant
                    if issue=="invalid target":
                        effect.EffectData.BaseModifierValue.BaseValueConstant = -.77
                    if issue=="foreign skill":
                        effect.Modifier = copy(mod)
                    self.mod.weapon_event(self.get_pc,gun)
                    self.tick(elapsed=.05)
                    effect.EffectData.BaseModifierValue.BaseValueConstant = old
                    effect.Modifier = mod
                    native.assert_not_called()

    def test_swap_waits_for_a_stable_roster_and_rechecks_only_the_current_gun(self):
        guest = self.add(202,12.)
        self.equip(guest)
        self.settle()
        with patch(f"{__name__}.refresh",wraps=refresh) as native:
            for obj,field,unsafe in ((self.manager,"bUpdatingSkills",True),
                                     (guest.PlayerReplicationInfo,"bIsSaving",True),
                                     (self.world,"PreparingLevelNames",["new"]),
                                     (self.world.Game,"TravelPostCountdownTime",1.)):
                with self.subTest(field=field):
                    self.equip(guest).ReloadTimeModifierStack.clear()
                    self.mod.weapon_event(self.get_pc,guest.Pawn)
                    with patch.object(obj,field,unsafe,create=True):
                        self.tick(elapsed=.016)
                        native.assert_not_called()
                    self.tick(elapsed=.06)
                    native.assert_called_once_with(self.skill(guest))
                    native.reset_mock()
            self.equip(guest).ReloadTimeModifierStack.clear()
            self.mod.weapon_event(self.get_pc,guest.Pawn)
            self.equip(guest).ReloadTimeModifierStack.clear()
            self.tick(elapsed=.06)
            native.assert_not_called()

    def test_holster_then_partial_clip_and_duplicate_events_do_not_repeat_refreshes(self):
        self.equip(self.host)
        self.settle()
        self.host.Pawn.Weapon = None
        self.mod.weapon_event(self.get_pc,self.host.Pawn)
        self.tick(elapsed=.016)
        gun = self.equip(self.host)
        gun.ReloadTimeModifierStack.clear()
        with patch(f"{__name__}.refresh",wraps=refresh) as native:
            self.tick(elapsed=.06)
            native.assert_called_once_with(self.skill(self.host))
            self.get_pc.reset_mock()
            for _ in range(20):
                self.mod.weapon_event(self.get_pc,gun)
                self.mod.weapon_event(self.get_pc,self.host)
                self.tick(elapsed=.001)
            self.assertEqual(self.get_pc.call_count,1)
            native.assert_called_once_with(self.skill(self.host))

    def test_swap_never_resamples_a_pending_token_or_interferes_with_disable(self):
        self.equip(self.host)
        self.settle()
        self.host.profile.update(dict.fromkeys(self.host.profile,18.))
        self.equip(self.host).ReloadTimeModifierStack.clear()
        self.mod.weapon_event(self.get_pc,self.host.Pawn)
        self.mod.dirty(self.host)
        self.tick(elapsed=.016)
        self.check(self.host,109.)
        self.settle()
        self.check(self.host,118.)
        self.mod.weapon_event(self.get_pc,self.host)
        self.tick(False,elapsed=.016)
        self.settle(False)
        self.assertEqual(self.mod._status,rank50._OFF)
        self.check(self.host,18.)
        with patch(f"{__name__}.refresh") as native:
            self.mod.weapon_event(self.get_pc,self.host)
            self.tick(False)
            native.assert_not_called()

    def test_fast_swaps_with_correct_links_do_not_trigger_full_scans_or_skill_writes(self):
        guest = self.add(202,12.)
        self.settle()
        self.sdk.find_object.reset_mock()
        with patch(f"{__name__}.refresh") as native:
            for _ in range(8):
                for player in (self.host,guest):
                    self.equip(player)
                    self.mod.weapon_event(self.get_pc,player.Pawn)
                self.get_pc.reset_mock()
                self.assertIsNone(self.tick(elapsed=.06))
                self.get_pc.assert_called_once_with()
            self.sdk.find_object.assert_not_called()
            native.assert_not_called()

    def test_damage_and_reload_each_require_the_exact_primary_modifier_once(self):
        gun = self.equip(self.host)
        self.settle()
        self.assertIn("danno 1/1 · ricarica 1/1",self.mod._status)
        hit,speed = gun.InstantHitDamageModifierStack,gun.ReloadTimeModifierStack
        hit.insert(0,copy(hit[0]))
        speed.append(speed[0])
        self.settle()
        self.assertIn("danno 1/1 · ricarica 0/1",self.mod._status)
        hit.append(hit[-1])
        speed.pop()
        self.settle()
        self.assertIn("danno 0/1 · ricarica 1/1",self.mod._status)
        hit[:] = hit[:1]
        speed[:] = [copy(speed[0])]
        self.settle()
        self.assertIn("danno 0/1 · ricarica 0/1",self.mod._status)
        self.check(self.host,109)

    def test_brief_holster_and_swap_do_not_log_or_recalculate_any_bonus(self):
        self.equip(self.host)
        self.settle()
        skill = self.skill(self.host)
        effects = skill.SkillEffects
        self.host.Pawn.Weapon = None
        with patch.object(rank50,"_weapon_checks",wraps=rank50._weapon_checks) as checks:
            with patch(f"{__name__}.refresh") as engine:
                self.assertIsNone(self.tick(elapsed=1.))
                self.assertIsNone(self.tick(elapsed=1.))
                gun = self.equip(self.host)
                self.assertIsNone(self.tick(elapsed=1.))
                hit = gun.InstantHitDamageModifierStack.pop()
                self.assertIsNone(self.tick(elapsed=1.))
                gun.InstantHitDamageModifierStack.append(hit)
                self.assertIsNone(self.tick(elapsed=1.))
                self.assertEqual(checks.call_count,5)
                engine.assert_not_called()
        self.assertIs(skill.SkillEffects,effects)
        self.assertIn("danno 1/1 · ricarica 1/1",self.mod._status)
        self.check(self.host,109)

    def test_persistent_weapon_change_logs_after_two_seconds_without_delaying_skill_failure(self):
        self.equip(self.host)
        self.settle()
        self.host.Pawn.Weapon = None
        self.assertIsNone(self.tick(elapsed=1.))
        self.assertIsNone(self.tick(elapsed=1.))
        note = self.tick(elapsed=1.)
        self.assertIn("senza arma in mano 1",note)
        self.assertNotIn("0/1",note)
        self.assertIsNone(self.tick())
        gun = self.equip(self.host)
        gun.ReloadTimeModifierStack.clear()
        self.assertIsNone(self.tick(elapsed=1.))
        self.assertIn("danno 1/1 · ricarica 0/1",self.tick(elapsed=2.))
        self.equip(self.host)
        self.assertIsNone(self.tick(elapsed=1.))
        self.skill(self.host).SkillEffects[0].Modifier.Value = 0.
        note = self.tick(elapsed=1.)
        self.assertIn("0/1 giocatori",note)
        self.assertNotIn("danno",note)
        self.assertIn("danno 1/1 · ricarica 1/1",self.tick(elapsed=.15))

    def test_mixed_party_counts_only_observable_links_of_confirmed_players(self):
        host = self.equip(self.host)
        idle,guest,partial,joining = [self.add(i,9.) for i in range(201,205)]
        self.equip(guest).InstantHitDamageModifierStack = host.InstantHitDamageModifierStack
        del self.equip(partial).ReloadTimeModifierStack
        self.equip(joining)
        joining.PlayerReplicationInfo.bSaveGameLoaded = False
        self.settle()
        self.assertIn("4/5 giocatori",self.mod._status)
        self.assertIn("danno 2/3 · ricarica 2/2",self.mod._status)
        self.assertIn("dati ricarica non disponibili per 1",self.mod._status)
        self.assertIn("senza arma in mano 1",self.mod._status)
        self.check(idle,109)
        self.check(joining,9)

    def test_missing_weapon_property_and_unreadable_stacks_are_not_disconnections(self):
        del self.host.Pawn.Weapon
        self.settle()
        for gun in (Actor("WillowWeapon"),Actor("WillowWeapon",bDeleteMe=True),
                    Actor("OtherWeapon"),Actor("WillowWeapon",InstantHitDamageModifierStack=None,
                                              ReloadTimeModifierStack=[None]*129)):
            with self.subTest(gun=gun):
                self.assertIn("dati danno non disponibili per 1",self.mod._status)
                self.assertIn("dati ricarica non disponibili per 1",self.mod._status)
                self.assertNotIn("senza arma",self.mod._status)
                self.host.Pawn.Weapon = gun
                self.assertIsNone(self.tick())
                self.assertIsNone(self.tick())
        self.check(self.host,109)

    def test_weapon_replaced_between_stack_reads_cannot_be_reported_as_equipped(self):
        gun = self.equip(self.host)
        other = self.equip(self.host)
        self.host.Pawn.Weapon = gun
        pawn = self.host.Pawn
        class SwitchingStack(list):
            def __iter__(self):
                pawn.Weapon = other
                return super().__iter__()
        gun.ReloadTimeModifierStack = SwitchingStack(gun.ReloadTimeModifierStack)
        self.tick()
        note = self.tick()
        self.assertIn("dati danno non disponibili per 1",note)
        self.assertIn("dati ricarica non disponibili per 1",note)
        self.settle()
        self.assertIn("danno 1/1 · ricarica 1/1",self.mod._status)

    def test_all_fourteen_bonuses_both_hands_and_inverse_stats(self):
        self.assertEqual(len(rank50._STATS),19)
        self.assertEqual(len({name for name,_ in rank50._STATS.values()}),14)
        inverse = {"Shield_Delay","Gun_Accuracy","Gun_FireRate","Gun_RecoilReduction","Gun_ReloadSpeed"}
        for name,sign in rank50._STATS.values():
            self.assertEqual(sign,-1 if name in inverse else 1)
        self.settle()
        self.check(self.host,109)

    def test_full_bonus_exact_native_coefficients_without_touching_personal_stats(self):
        guest = self.add(202,0.)
        profile = guest.profile.copy()
        self.settle()
        self.assertIn("+100% verificato sull’host per 2/2",self.mod._status)
        for row in self.skill(guest).SkillEffects:
            suffix = row.EffectData.AttributeToModify._path_name().removeprefix("D_Attributes.")
            with self.subTest(stat=suffix):
                self.assertEqual(row.Modifier.Value,rank50._STATS[suffix][1])
        self.assertEqual(guest.profile,profile)
        self.settle(False)
        self.check(guest,0)

    def test_personal_values_stay_separate_for_all_players_while_enabled(self):
        team = [self.host]+[self.add(202+i,x) for i,x in enumerate((12.,35.,57.,77.))]
        for pc in team:
            for i,name in enumerate(pc.profile):
                pc.profile[name] += i*.125
            refresh(self.skill(pc))
        originals = [pc.profile.copy() for pc in team]
        self.settle()
        for pc,snapshot in zip(team,originals):
            self.assertEqual(pc.profile,snapshot)
            for effect in self.skill(pc).SkillEffects:
                name,sign = rank50._STATS[effect.EffectData.AttributeToModify._path_name()[13:]]
                self.assertAlmostEqual(effect.Modifier.Value,(snapshot[_INIT+name]+100)*.01*sign,
                                       places=6)
        for _ in range(10):
            self.tick()
        self.assertEqual([pc.profile for pc in team],originals)
        self.assertEqual(sources(self.definition.SkillEffectDefinitions),self.stock)

    def test_only_changed_controller_refreshes_after_a_token_and_events_coalesce(self):
        guest = self.add(202,12.)
        self.settle()
        self.check(guest,112.)
        host_effects = self.skill(self.host).SkillEffects
        guest.profile[_INIT+"Gun_Damage"] = 13.
        for _ in range(5):
            self.mod.dirty(guest)
        self.check(guest,112.)
        self.tick(elapsed=.15)
        self.assertIs(self.skill(self.host).SkillEffects,host_effects)
        self.assertEqual(sources(row.EffectData for row in self.skill(guest).SkillEffects),self.stock)
        self.settle()
        for effect in self.skill(guest).SkillEffects:
            if "WeaponDamage" in effect.EffectData.AttributeToModify._path_name():
                self.assertAlmostEqual(effect.Modifier.Value,1.13,places=6)
        self.assertEqual(guest.profile[_INIT+"Gun_Damage"],13.)
        self.assertIs(self.skill(self.host).SkillEffects,host_effects)
        self.check(self.host,109.)

    def test_no_double_addition_during_delayed_refresh_or_duplicate_events(self):
        self.settle()
        current = self.skill(self.host)
        self.mod.dirty(self.host)
        self.clock.return_value += 1.
        self.mod.update(self.get_pc,self.sdk,True)
        self.assertTrue(current.bForceRefreshModifiersNextTick)
        for _ in range(3):
            self.clock.return_value += 2.
            self.mod.dirty(self.host)
            self.mod.update(self.get_pc,self.sdk,True)
            self.assertEqual(sources(x.EffectData for x in current.SkillEffects),self.stock)
            self.check(self.host,109)
        refresh(current)
        self.settle()
        self.check(self.host,109)

    def test_token_between_native_refresh_and_sampling_uses_latest_points(self):
        self.settle()
        for amount in (12.,13.,14.25):
            self.host.profile.update(dict.fromkeys(self.host.profile,amount))
            self.mod.dirty(self.host)
            self.tick()
            self.check(self.host,amount)
        self.settle()
        self.check(self.host,114.25)
        self.settle(False)
        self.check(self.host,14.25)

    def test_token_during_save_and_rapid_toggle_cannot_stack(self):
        self.settle()
        self.host.PlayerReplicationInfo.bIsSaving = True
        self.host.profile.update(dict.fromkeys(self.host.profile,12.))
        self.mod.dirty(self.host)
        self.settle()
        self.check(self.host,109)
        self.host.PlayerReplicationInfo.bIsSaving = False
        self.settle()
        self.check(self.host,112)
        for _ in range(4):
            self.tick(False,0.)
            self.tick(True,0.)
            self.settle()
            self.check(self.host,112.)
        self.settle(False)
        self.check(self.host,12.)

    def test_switching_personal_preference_does_not_change_it_or_sum_disabled_points(self):
        guest = self.add(209,72.)
        self.settle()
        self.check(guest,172.)
        guest.bAwesomeSkillDisabled = True
        self.settle()
        self.check(guest,100.)
        self.assertTrue(guest.bAwesomeSkillDisabled)
        guest.bAwesomeSkillDisabled = False
        self.mod.dirty(guest)
        self.settle()
        self.check(guest,172.)
        self.settle(False)
        self.check(guest,72.)

    def test_foreign_or_invalid_native_coefficient_never_silently_replaces_an_effect(self):
        for invalid in (float("inf"),float("nan"),-.4):
            with self.subTest(invalid=invalid):
                effects = self.skill(self.host).SkillEffects
                with patch.object(effects[0].Modifier,"Value",invalid):
                    self.settle()
                    self.assertIs(self.skill(self.host).SkillEffects,effects)
                    self.assertEqual(sources(x.EffectData for x in effects),self.stock)
        self.settle()
        self.check(self.host,109)

    def test_partial_native_rebuild_uses_new_values_once(self):
        self.settle()
        skill = self.skill(self.host)
        skill.SkillEffects[0].EffectData = copy(self.definition.SkillEffectDefinitions[0])
        self.host.profile.update(dict.fromkeys(self.host.profile,12.25))
        self.settle()
        self.check(self.host,112.25)
        self.assertIn("1/1",self.mod._status)

    def test_off_at_start_keeps_personal_bonuses_even_after_token_events(self):
        guest = self.add(202,70.)
        disabled = self.add(203,0.,disabled=True,loaded=False)
        self.settle(False)
        for key in guest.profile:
            guest.profile[key] += 1.
        refresh(self.skill(guest))
        self.mod.dirty()
        self.settle(False)
        self.check(self.host,9.)
        self.check(guest,71.)
        self.assertIsNone(self.skill(disabled))
        self.manager.ActivateSkill.assert_not_called()
        self.manager.DeactivateSkill.assert_not_called()
        self.sdk.find_object.assert_not_called()

    def test_five_independent_profiles_above_and_below_target_are_restored(self):
        team = [self.host]+[self.add(i+201,v) for i,v in enumerate((0.,25.,100.,126.))]
        snapshots = [(pc,pc.profile.copy(),self.skill(pc),live_values(self.skill(pc))) for pc in team]
        self.settle()
        for pc,expected in zip(team,(109,100,125,200,226)):
            self.check(pc,expected)
        self.assertEqual(sources(self.definition.SkillEffectDefinitions),self.stock)
        self.settle(False)
        for pc,profile,skill,old in snapshots:
            self.assertIs(self.skill(pc),skill)
            self.assertEqual(live_values(skill),old)
            self.assertEqual(sources(e.EffectData for e in skill.SkillEffects),self.stock)
            self.assertEqual(pc.profile,profile)
            self.assertFalse(pc.bAwesomeSkillDisabled)
        self.manager.ActivateSkill.assert_not_called()
        self.manager.DeactivateSkill.assert_not_called()

    def test_stat_event_and_disable_use_latest_profile_without_replacing_modifier_or_other_skill(self):
        current = self.skill(self.host)
        foreign = self.spawn(self.host)
        foreign.Definition = Actor("SkillDefinition","Other.Passive")
        old = live_values(foreign)
        mods = [entry.Modifier for entry in current.SkillEffects]
        self.settle()
        for key in self.host.profile:
            self.host.profile[key] = 63.
        self.mod.dirty()
        self.settle()
        self.check(self.host,163)
        self.settle(False)
        self.check(self.host,63)
        self.assertEqual([e.Modifier for e in current.SkillEffects],mods)
        self.assertEqual(live_values(foreign),old)
        self.assertFalse(foreign.bForceRefreshModifiersNextTick)
        self.assertEqual(sources(self.definition.SkillEffectDefinitions),self.stock)

    def test_disabled_player_gets_only_one_temporary_skill_after_grace_period(self):
        guest = self.add(202,33.,disabled=True,loaded=False)
        self.tick(elapsed=0.)
        self.tick(elapsed=.4)
        self.manager.ActivateSkill.assert_not_called()
        self.settle()
        self.check(guest,100)
        self.manager.ActivateSkill.assert_called_once_with(guest,self.definition,None,1)
        self.assertTrue(guest.bAwesomeSkillDisabled)
        self.settle(False)
        self.manager.DeactivateSkill.assert_called_once_with(guest,self.definition,False)
        self.assertIsNone(self.skill(guest))
        self.assertTrue(guest.bAwesomeSkillDisabled)
        self.check(self.host,9)

    def test_replacement_skill_and_new_guest_have_their_own_state(self):
        self.settle()
        previous = self.skill(self.host)
        self.manager.ActiveSkills.remove(previous)
        previous.SkillState = 0
        current = self.spawn(self.host)
        guest = self.add(202,85.)
        self.mod.dirty()
        self.settle()
        self.check(self.host,109)
        self.check(guest,185)
        self.settle(False)
        self.assertIs(self.skill(self.host),current)
        self.check(self.host,9)
        self.check(guest,85)
        self.manager.DeactivateSkill.assert_not_called()

    def test_no_edits_during_save_or_incomplete_guest_load(self):
        guest = self.add(202,29.)
        guest.PlayerReplicationInfo.bIsSaving = True
        self.host.PlayerReplicationInfo.bSaveGameLoaded = False
        self.settle()
        self.check(self.host,9)
        self.check(guest,29)
        guest.PlayerReplicationInfo.bIsSaving = False
        self.host.PlayerReplicationInfo.bSaveGameLoaded = True
        self.settle()
        self.check(self.host,109)
        self.check(guest,129)

    def test_invalid_roster_and_busy_manager_leave_bonuses_alone(self):
        guest = self.add(202,71.,disabled=True,loaded=False)
        for obj,key,bad in ((self.world,"NetMode",3),(self.world,"PreparingLevelNames",["next"]),
                            (self.world.Game,"NumPlayers",1),(self.manager,"bUpdatingSkills",True),
                            (guest.PlayerReplicationInfo,"Owner",self.host),
                            (self.world.GRI,"PRIArray",[self.host.PlayerReplicationInfo]*2)):
            with self.subTest(key=key),patch.object(obj,key,bad):
                self.settle()
                self.check(self.host,9)
                self.manager.ActivateSkill.assert_not_called()

    def test_dirty_rechecks_new_instances_without_running_in_the_event(self):
        self.settle()
        old = self.skill(self.host)
        old.SkillState = 0
        self.manager.ActiveSkills.remove(old)
        self.spawn(self.host)
        self.tick(elapsed=.05)
        self.check(self.host,9)
        self.mod.dirty()
        self.check(self.host,9)
        self.tick(elapsed=.20)
        self.check(self.host,109)

    def test_paused_skill_is_not_resumed_or_duplicated(self):
        skill = self.skill(self.host)
        skill.SkillState = 2
        self.settle()
        self.check(self.host,9)
        self.assertEqual(skill.SkillState,2)
        self.manager.ActivateSkill.assert_not_called()
        self.manager.DeactivateSkill.assert_not_called()
        skill.SkillState = 1
        self.settle()
        self.check(self.host,109)

    def test_restore_retries_after_save_without_overwriting_new_profile_values(self):
        self.settle()
        self.host.PlayerReplicationInfo.bIsSaving = True
        self.tick(False,0.)
        self.check(self.host,109)
        self.host.PlayerReplicationInfo.bIsSaving = False
        self.settle(False)
        self.check(self.host,9)

    def test_engine_owned_skill_replacing_temporary_one_is_never_deactivated(self):
        guest = self.add(202,12.,disabled=True,loaded=False)
        self.settle()
        temporary = self.skill(guest)
        self.assertIsNotNone(temporary)
        self.manager.ActiveSkills.remove(temporary)
        temporary.SkillState = 0
        guest.bAwesomeSkillDisabled = False
        current = self.spawn(guest)
        self.mod.dirty()
        self.settle()
        self.check(guest,112)
        self.settle(False)
        self.assertIs(self.skill(guest),current)
        self.check(guest,12)
        self.manager.DeactivateSkill.assert_not_called()

    def test_unavailable_or_modified_definition_never_changes_live_values(self):
        guest = self.add(202,12.,disabled=True,loaded=False)
        with patch.object(self.sdk.find_object,"side_effect",LookupError("not loaded")):
            self.settle()
            self.check(self.host,9)
        row = self.definition.SkillEffectDefinitions[0]
        with patch.object(row.BaseModifierValue,"BaseValueScaleConstant",.5):
            self.settle()
            self.check(self.host,9)
        self.assertIsNone(self.skill(guest))
        self.manager.ActivateSkill.assert_not_called()

    def test_preexisting_external_override_is_never_adopted_on_later_ticks(self):
        other = self.add(202,12.)
        skill = self.skill(other)
        for row in skill.SkillEffects:
            key = row.EffectData.AttributeToModify._path_name().removeprefix("D_Attributes.")
            row.EffectData.BaseModifierValue = value(.5*rank50._STATS[key][1])
        refresh(skill)
        original = sources(item.EffectData for item in skill.SkillEffects)
        self.settle()
        self.check(self.host,109)
        self.settle(False)
        self.check(self.host,9)
        self.check(other,50)
        self.assertEqual(sources(item.EffectData for item in skill.SkillEffects),original)
        self.assertFalse(self.mod._owned)
        self.assertEqual(self.mod._status,rank50._OFF)

    def test_missing_or_unrecognized_effect_never_patches_half_a_skill(self):
        skill = self.skill(self.host)
        last = skill.SkillEffects[-1].EffectData
        initial = live_values(skill)
        with patch.object(last,"AttributeToModify",Actor("AttributeDefinition","D_Attributes.Other")):
            self.settle()
            self.assertEqual(live_values(skill),initial)
            self.assertEqual(sources(e.EffectData for e in skill.SkillEffects)[:-1],self.stock[:-1])
        with patch.object(skill,"SkillEffects",skill.SkillEffects[:-1]):
            self.settle()
            self.assertEqual(live_values(skill),initial[:-1])
        self.assertEqual(sources(self.definition.SkillEffectDefinitions),self.stock)

    def test_declined_activation_never_generates_unowned_deactivation(self):
        guest = self.add(202,10.,disabled=True,loaded=False)
        self.manager.ActivateSkill.side_effect = None
        self.manager.ActivateSkill.return_value = False
        self.settle()
        self.assertIsNone(self.skill(guest))
        self.settle(False)
        self.manager.DeactivateSkill.assert_not_called()

    def test_confirmation_requires_all_modifiers_after_engine_refresh(self):
        guest = self.add(301,92.)
        self.assertIn("0/2",self.tick())
        self.assertIn("2/2",self.tick())
        self.skill(guest).SkillEffects[13].Modifier.Value = -.77
        self.assertIn("1/2",self.tick())
        self.assertIn("2/2",self.tick())
        self.check(guest,192)

    def test_rejoining_during_travel_never_receives_previous_players_restore(self):
        guest = self.add(301,92.)
        self.settle()
        self.world.PreparingLevelNames.append("next")
        self.world.GRI.PRIArray.pop()
        self.world.Game.NumPlayers -= 1
        self.manager.ActiveSkills.remove(self.skill(guest))
        other = self.add(302,13.)
        self.tick()
        self.check(other,13)
        self.world.PreparingLevelNames.clear()
        self.settle()
        self.check(other,113)
        self.settle(False)
        self.check(other,13)
