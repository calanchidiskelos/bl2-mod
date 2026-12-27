"""Game-thread replay using a synthetic InjuredDefinition, no game or process."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import weakref

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from ingame import revive


class Definition:
    ReviveDuration = 5.
    bForceCrouch = True
    bAllowSprinting = False
    InjuredMovementSpeed = 150.

    def __init__(self,address=100):
        self.Class = SimpleNamespace(Name="InjuredDefinition")
        self.address = address
        self.path = "GD_PlayerShared.injured.PlayerInjuredDefinition"
        self.AttributeEffects = ("shield","health")
        self.writes = []
        self.fail = self.ignore = None

    def _get_address(self):
        return self.address

    def _path_name(self):
        return self.path

    def __setattr__(self,name,value):
        if name in ("ReviveDuration","bForceCrouch","bAllowSprinting","InjuredMovementSpeed"):
            self.writes.append((name,value))
            if name==self.ignore:
                return
            if name==self.fail:
                self.fail = None
                super().__setattr__(name,value)
                raise RuntimeError("private SDK details")
        super().__setattr__(name,value)

    def values(self):
        return self.ReviveDuration,self.bForceCrouch,self.bAllowSprinting,self.InjuredMovementSpeed


class Actor:
    def __init__(self,kind,world,**values):
        self.Class = SimpleNamespace(Name=kind)
        self.WorldInfo = world
        self.bDeleteMe = False
        self.__dict__.update(values)

    def _get_address(self):
        return id(self)


class Modifier:
    def __init__(self,kind=None,value=0.):
        self.Type,self.Value = kind,value


class Foot:
    """Simulate engine recalculation, with a live skill, shield and flat effects."""
    def refresh(self,pawn):
        stack = pawn.GroundSpeedModifierStack
        def total(kind):
            return sum(m.Value for m in stack if m.Type==kind)
        pawn.GroundSpeed = ((pawn.GroundSpeedBaseValue+total("Pre")) *
                            (1+total("Scale"))+total("Post"))

    def AddAttributeModifier(self,pawn,mod):
        pawn.GroundSpeedModifierStack.append(mod)
        self.refresh(pawn)
        return True

    def RemoveAttributeModifier(self,pawn,mod):
        pawn.GroundSpeedModifierStack.remove(mod)
        self.refresh(pawn)
        return True


class ReviveTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.
        self.enterContext(patch.object(revive,"monotonic",side_effect=lambda:self.now))
        self.obj = Definition()
        self.sdk = SimpleNamespace(find_object=Mock(return_value=self.obj),
                                   weak=weakref.ref)
        self.mod = revive.Revive()

    def update(self,enabled=True,elapsed=0.):
        self.now += elapsed
        return self.mod.update(self.sdk,enabled)

    def player(self,forced=True):
        world = SimpleNamespace(NetMode=2,PreparingLevelNames=[])
        pc = Actor("WillowPlayerController",world,bDuck=0,bCrouchToggle=False)
        pri = Actor("WillowPlayerReplicationInfo",world,Owner=pc,bIsSpectator=False,
                    bOnlySpectator=False,bBot=False,InjuredDeadState=0)
        pc.PlayerReplicationInfo = pri
        pc.Pawn = Actor("WillowPlayerPawn",world,Controller=pc,PlayerReplicationInfo=pri,
                        InjuredState=1,bIsCrouched=True,bForceInjuredCrouch=forced,
                        bBeingRevived=False,InjuredDeadState=0,GroundSpeedModifierStack=[],
                        GroundSpeed=0.,
                        bCanSprintWhileInjured=True,GroundSpeedBaseValue=440.,
                        GetInjuredDefinition=Mock(return_value=self.obj),
                        ShouldCrouch=Mock(),UnCrouch=Mock(),UndoForceCrouch=Mock())
        return pc.Pawn

    def fight(self):
        self.update()
        p = self.player()
        pc,world,pri = p.Controller,p.WorldInfo,p.PlayerReplicationInfo
        world.GRI = SimpleNamespace(ActiveDuels=[],PotentialDuels=[])
        game = world.Game = SimpleNamespace(TravelCountdownTime=0.,TravelPostCountdownTime=0.)
        pc.bReturningToMenu = pc.bCinematicMode = False
        p.InjuredState = pri.InjuredState = 2
        p.bCausePlayerDeath = pri.bIsSaving = False
        p.InjuredPreDeathState = 0
        pri.bSaveGameLoaded = True
        p.GetStateName = lambda:"Injured"
        p.KilledEnemy = Mock()
        self.mod.on_targeted(p)
        enemy = Actor("WillowAIPawn",world,IsEnemy=lambda a:a==p,GetHealth=lambda:0.)
        return p,game,SimpleNamespace(Killer=pc,KilledPawn=enemy,DamageType="DamageOverTime")

    def test_missing_elemental_credit_notifies_only_after_two_matching_authority_events(self):
        p,g,a = self.fight()
        self.mod.dying_enemy(a.KilledPawn,a.Killer)
        self.update(elapsed=.03)
        self.mod.confirmed_kill(g,a)
        self.update(elapsed=.07)
        p.KilledEnemy.assert_not_called()
        self.assertIn("Second Wind",self.update(elapsed=.07))
        self.mod.dying_enemy(a.KilledPawn,a.Killer)
        self.mod.confirmed_kill(g,a)
        self.update(elapsed=.17)
        p.KilledEnemy.assert_called_once_with(a.KilledPawn)

    def test_cancelled_death_cannot_mask_a_real_kill_in_a_burst(self):
        p,g,a = self.fight()
        cancelled = Actor("WillowAIPawn",p.WorldInfo,IsEnemy=lambda other:True)
        self.mod.dying_enemy(cancelled,a.Killer)
        self.mod.dying_enemy(a.KilledPawn,a.Killer)
        self.mod.confirmed_kill(g,a)
        self.mod.dying_enemy(cancelled,a.Killer)
        self.update(elapsed=.15)
        p.KilledEnemy.assert_called_once_with(a.KilledPawn)

    def test_native_recovery_called_inside_credit_does_not_reapply_modifiers(self):
        p,g,a = self.fight()
        def native(enemy):
            p.InjuredState = 0
            self.mod.on_recovered(p)
        p.KilledEnemy.side_effect = native
        self.mod.dying_enemy(a.KilledPawn,a.Killer)
        self.mod.confirmed_kill(g,a)
        self.assertIn("confermato",self.update(elapsed=.15))
        self.assertFalse(self.mod._injuries)
        self.assertFalse(p.GroundSpeedModifierStack)

    def test_shared_xp_friendly_or_different_killer_never_recovers(self):
        p,g,a = self.fight()
        self.mod.confirmed_kill(g,a)
        self.update(elapsed=.16)
        self.mod.dying_enemy(a.KilledPawn,a.Killer)
        other = self.player()
        self.mod.confirmed_kill(g,SimpleNamespace(KilledPawn=a.KilledPawn,Killer=other.Controller))
        self.mod.confirmed_kill(g,SimpleNamespace(KilledPawn=other,Killer=a.Killer))
        self.update(elapsed=.18)
        self.update(elapsed=.6)
        a.KilledPawn.IsEnemy = lambda p:False
        self.mod.dying_enemy(a.KilledPawn,a.Killer)
        self.mod.confirmed_kill(g,a)
        self.update(elapsed=.16)
        p.KilledEnemy.assert_not_called()

    def test_never_repeat_native_kill_or_second_wind(self):
        p,g,a = self.fight()
        self.mod.dying_enemy(a.KilledPawn,a.Killer)
        self.mod.wind_started(p,a.KilledPawn)
        self.mod.confirmed_kill(g,a)
        self.update(elapsed=.14)
        self.mod.dying_enemy(a.KilledPawn,a.Killer)
        self.mod.confirmed_kill(g,a)
        self.mod.wind_started(p)
        self.update(elapsed=.14)
        p.KilledEnemy.assert_not_called()

    def test_elemental_and_grenade_burst_matches_out_of_order_events(self):
        p,g,a = self.fight()
        other = Actor("WillowAIPawn",p.WorldInfo,IsEnemy=lambda _:True,GetHealth=lambda:0.)
        b = SimpleNamespace(Killer=p.Controller,KilledPawn=other,DamageType="Grenade")
        self.mod.dying_enemy(a.KilledPawn,a.Killer)
        self.mod.dying_enemy(other,b.Killer)
        self.mod.wind_started(p,other)
        self.mod.confirmed_kill(g,b)
        self.mod.confirmed_kill(g,a)
        self.update(elapsed=.13)
        p.KilledEnemy.assert_called_once_with(a.KilledPawn)

    def test_gone_or_false_death_does_not_mask_another_confirmed_kill(self):
        p,g,a = self.fight()
        targets = [Actor("WillowAIPawn",p.WorldInfo,IsEnemy=lambda _:True,GetHealth=lambda:0.)
                   for _ in range(12)]
        for target in targets:
            self.mod.dying_enemy(target,a.Killer)
            self.mod.confirmed_kill(g,SimpleNamespace(Killer=a.Killer,KilledPawn=target))
        self.assertEqual(len(self.mod._injuries[id(p)].deaths),revive._KILL_LIMIT)
        targets[0].bDeleteMe = True
        targets[1].GetHealth = lambda:1.
        self.update(elapsed=.13)
        self.update(elapsed=.17)
        p.KilledEnemy.assert_called_once_with(targets[2])

    def test_delayed_replication_requires_agreement_before_kill_retry(self):
        p,g,a = self.fight()
        p.PlayerReplicationInfo.InjuredState = 1
        self.mod.dying_enemy(a.KilledPawn,a.Killer)
        self.mod.confirmed_kill(g,a)
        self.update(elapsed=.15)
        p.KilledEnemy.assert_not_called()
        p.PlayerReplicationInfo.InjuredState = 2
        self.update(elapsed=.05)
        p.KilledEnemy.assert_called_once_with(a.KilledPawn)

    def test_summon_requires_same_owner_and_explicit_direct_credit(self):
        for reason in ("ok","other","indirect","changed","controlled","deleted","wrong_world"):
            with self.subTest(reason=reason):
                p,g,a = self.fight()
                bot = Actor("WillowAIController",p.WorldInfo)
                bot.Pawn = Actor("WillowAIPawn",p.WorldInfo,Controller=bot,PlayerMaster=p.Controller)
                if reason=="controlled":
                    bot.Pawn.ThoughtlockMaster = p.Controller
                if reason=="wrong_world":
                    bot.Pawn.WorldInfo = self.player().WorldInfo
                self.mod.dying_enemy(a.KilledPawn,bot)
                if reason=="other": a.Killer = self.player().Controller
                if reason=="indirect": a.Killer = bot
                if reason=="changed": bot.Pawn.PlayerMaster = self.player().Controller
                if reason=="deleted": bot.Pawn.bDeleteMe = True
                self.mod.confirmed_kill(g,a)
                self.update(elapsed=.17)
                if reason=="ok":
                    p.KilledEnemy.assert_called_once_with(a.KilledPawn)
                else:
                    p.KilledEnemy.assert_not_called()
                self.mod.on_recovered(p)

    def test_earlier_attempt_does_not_survive_assist_or_ownership_change(self):
        p,g,a = self.fight()
        self.mod.dying_enemy(a.KilledPawn,a.Killer)
        self.mod.confirmed_kill(g,a)
        p.bBeingRevived = True
        self.update(elapsed=.03)
        p.bBeingRevived = False
        self.update(elapsed=.11)
        p.KilledEnemy.assert_not_called()
        self.mod.dying_enemy(a.KilledPawn,a.Killer)
        self.mod.confirmed_kill(g,a)
        p.PlayerReplicationInfo = p.Controller.PlayerReplicationInfo = self.player().PlayerReplicationInfo
        self.update(elapsed=.16)
        p.KilledEnemy.assert_not_called()

    def test_player_must_be_alive_after_second_wind_for_counter_to_increment(self):
        p,g,a = self.fight()
        self.mod.on_recovery = Mock()
        p.GetHealth = lambda:0.
        self.mod.wind_started(p,reason=1)
        self.mod.wind_started(p,reason=1)
        self.mod.on_recovered(p)
        self.update(elapsed=.05)
        self.mod.on_recovery.assert_not_called()
        p.InjuredState = p.PlayerReplicationInfo.InjuredState = 0
        self.update(elapsed=.11)
        self.mod.on_recovery.assert_not_called()
        p.GetHealth = lambda:10.
        for _ in range(6):
            self.update(elapsed=.11)
            self.mod.on_recovered(p)
        self.mod.on_recovery.assert_called_once_with("second_wind",p.Controller)
        self.assertFalse(self.mod._recoveries)

    def test_confirmed_ally_revive_and_failed_assist_are_distinct(self):
        self.mod.on_recovery = Mock()
        for cause in ("canceled","respawn","stale","valid"):
            p,g,a = self.fight()
            p.GetHealth = lambda:25.
            p.bBeingRevived = True
            self.update(elapsed=.05)
            p.bBeingRevived = False
            if cause=="canceled":
                self.update(elapsed=.05)
            if cause=="respawn":
                p.bAwaitingRespawn = True
            if cause=="stale":
                p.Controller.Pawn = None
            p.InjuredState = p.PlayerReplicationInfo.InjuredState = 0
            self.mod.on_recovered(p)
            self.update(elapsed=.1)
            if cause=="valid":
                self.mod.on_recovery.assert_called_once_with("revive",p.Controller)
            else:
                self.mod.on_recovery.assert_not_called()

    def test_second_wind_counter_never_counts_a_failed_notification_as_a_revive(self):
        p,g,a = self.fight()
        self.mod.on_recovery = Mock()
        self.mod.dying_enemy(a.KilledPawn,a.Killer)
        self.mod.confirmed_kill(g,a)
        self.update(elapsed=.17)
        self.update(elapsed=1.)
        p.GetHealth = lambda:50.
        p.InjuredState = p.PlayerReplicationInfo.InjuredState = 0
        self.mod.on_recovered(p)
        self.mod.on_recovery.assert_not_called()

    def test_credit_never_crosses_assist_travel_duel_respawn_or_timeout(self):
        for name in ("assist","travel","duel","respawn","timeout","destroyed","alive","disabled","stance"):
            with self.subTest(reason=name):
                p,g,a = self.fight()
                self.mod.dying_enemy(a.KilledPawn,a.Killer)
                self.mod.confirmed_kill(g,a)
                if name=="assist": p.bBeingRevived = True
                if name=="travel": g.TravelCountdownTime = 4.
                if name=="duel": p.WorldInfo.GRI.ActiveDuels = [1]
                if name=="respawn": p.InjuredDeadState = 1
                if name=="destroyed": a.KilledPawn.bDeleteMe = True
                if name=="alive": a.KilledPawn.GetHealth = lambda:10.
                if name=="stance": p.GetStateName = lambda:"Walking"
                self.update(enabled=name!="disabled",elapsed=.6 if name=="timeout" else .18)
                p.KilledEnemy.assert_not_called()
                self.mod.on_recovered(p)

    def test_one_native_request_per_injury_and_player_even_if_headroom_is_blocked(self):
        self.update()
        pawn,other = self.player(),self.player(False)
        for _ in range(3):
            self.mod.on_injured(pawn)
            self.mod.on_injured(other)
            self.update(elapsed=3.)
        pawn.ShouldCrouch.assert_called_once_with(False)
        other.ShouldCrouch.assert_not_called()
        for actor in (pawn,other):
            actor.UnCrouch.assert_called_once_with()
            actor.UndoForceCrouch.assert_not_called()
            self.assertIs(actor.bIsCrouched,True)
            self.assertIs(actor.bCanSprintWhileInjured,True)
            self.assertEqual(actor.GroundSpeedBaseValue,440.)
        self.assertIs(pawn.bForceInjuredCrouch,True)
        self.assertIs(other.bForceInjuredCrouch,False)
        pawn.InjuredState = 0
        self.update(elapsed=3.)
        pawn.InjuredState = 1
        self.mod.on_injured(pawn)
        self.assertEqual(pawn.UnCrouch.call_count,2)

    def moving(self,base=150.,current=150.,*,standing=True):
        self.foot = Foot()
        def lookup(cls,name):
            if (cls,name)==(revive._CLASS,revive._PATH):
                return self.obj
            if (cls,name)==("AttributeDefinition","D_Attributes.GameplayAttributes.FootSpeed"):
                return self.foot
            raise LookupError(name)
        self.sdk.find_object.side_effect = lookup
        self.sdk.find_enum = Mock(return_value=SimpleNamespace(MT_PreAdd="Pre"))
        self.sdk.construct_object = Mock(side_effect=lambda cls,owner:Modifier())
        self.update()
        pawn = self.player()
        pawn.bIsCrouched = not standing
        pawn.GroundSpeedBaseValue,pawn.GroundSpeed = base,current
        self.mod.on_injured(pawn)
        pawn.InjuredState = 2
        return pawn

    def grenade_player(self):
        pawn = self.moving(440.,440.)
        pawn.UseInjuredDefinitionOverride = pawn.InjuredPreDeathState = 0
        pc,pri = pawn.Controller,pawn.PlayerReplicationInfo
        pri.InjuredState,pri.bSaveGameLoaded,pri.bIsSaving = 2,True,False
        pc.bCinematicMode = False
        pc.CanThrowGrenadesWhileInDownState = 0.
        pc.CanThrowGrenadesWhileInDownStateBaseValue = 0.
        stack = pc.CanThrowGrenadesWhileInDownStateModifierStack = []
        def refresh():
            pc.CanThrowGrenadesWhileInDownState = (pc.CanThrowGrenadesWhileInDownStateBaseValue
                                                   +sum(mod.Value for mod in stack))
        def add(mod,name,suppress):
            stack.append(mod)
            refresh()
            return True
        def remove(mod,name,suppress):
            stack.remove(mod)
            refresh()
            return True
        pc.AddModifier,pc.RemoveModifier = Mock(side_effect=add),Mock(side_effect=remove)
        return pawn,pc,stack

    def test_permission_is_only_an_individual_host_controller_effect(self):
        pawn,pc,stack = self.grenade_player()
        self.assertEqual(self.update(),revive._PERMITTED)
        other,another,others = self.grenade_player()
        self.assertIsNone(self.update())
        effect, = stack
        self.assertIsNot(effect,others[0])
        self.assertEqual((effect.Type,effect.Value),("Pre",1.))
        pc.AddModifier.assert_called_once_with(effect,"CanThrowGrenadesWhileInDownState",False)
        self.assertEqual(pc.CanThrowGrenadesWhileInDownStateBaseValue,0.)
        self.assertEqual(pc.CanThrowGrenadesWhileInDownState,1.)
        pawn.InjuredState = 0
        self.mod.on_recovered(pawn)
        pc.RemoveModifier.assert_called_once_with(effect,"CanThrowGrenadesWhileInDownState",False)
        self.assertFalse(stack)
        self.assertEqual(pc.CanThrowGrenadesWhileInDownState,0.)
        self.assertEqual(another.CanThrowGrenadesWhileInDownState,1.)
        self.update(False)
        self.assertFalse(others)

    def test_no_permission_for_special_injury_existing_skill_or_uncertain_identity(self):
        for target,field,value in (
                ("world","NetMode",0),("world","NetMode",3),
                ("pawn","UseInjuredDefinitionOverride",1),("pawn","InjuredPreDeathState",1),
                ("pawn","InjuredState",1),("pawn","bBeingRevived",True),
                ("pri","InjuredState",0),("pri","bIsSaving",True),("pri","bSaveGameLoaded",False),
                ("pc","bCinematicMode",True),("pc","CanThrowGrenadesWhileInDownState",1.),
                ("pc","CanThrowGrenadesWhileInDownStateBaseValue",1.),
                ("pc","CanThrowGrenadesWhileInDownStateModifierStack",[Modifier("Pre",0.)]),
                ("pc","CanThrowGrenadesWhileInDownStateModifierStack",None),
                ("pc","RemoveModifier",None)):
            with self.subTest(field=field,value=value):
                pawn,pc,stack = self.grenade_player()
                obj = dict(world=pawn.WorldInfo,pawn=pawn,pc=pc,pri=pawn.PlayerReplicationInfo)[target]
                setattr(obj,field,value)
                self.update()
                pc.AddModifier.assert_not_called()
                self.assertFalse(stack)
                self.mod.on_recovered(pawn)

    def test_permission_removed_even_after_the_player_pawn_has_been_collected(self):
        pawn,pc,stack = self.grenade_player()
        self.update()
        self.assertTrue(stack)
        pc.Pawn = None
        ref = weakref.ref(pawn)
        del pawn
        self.assertIsNone(ref())
        self.update()
        self.assertFalse(stack)
        pc.RemoveModifier.assert_called_once()
        self.assertFalse(self.mod._injuries)

    def test_permission_ends_on_respawn_travel_or_controller_change(self):
        for reason in ("death","deleted","travel","replaced","special"):
            with self.subTest(reason=reason):
                pawn,pc,stack = self.grenade_player()
                self.update()
                self.assertTrue(stack)
                if reason=="death":
                    pawn.InjuredDeadState = 1
                elif reason=="deleted":
                    pawn.bDeleteMe = True
                elif reason=="travel":
                    pawn.WorldInfo.PreparingLevelNames = ["next"]
                elif reason=="replaced":
                    pc.Pawn = self.player()
                else:
                    pawn.UseInjuredDefinitionOverride = 1
                self.update()
                self.assertFalse(stack)
                self.mod.on_recovered(pawn)
                pc.RemoveModifier.assert_called_once()

    def test_foreign_permission_granted_during_injury_remains_untouched(self):
        pawn,pc,stack = self.grenade_player()
        self.update()
        own, = stack
        skill = Modifier("Pre",1.)
        pc.AddModifier(skill,revive._GRENADE,False)
        self.update()
        self.assertEqual(stack,[skill])
        self.mod.on_recovered(pawn)
        self.assertEqual(pc.CanThrowGrenadesWhileInDownState,1.)
        pc.RemoveModifier.assert_called_once_with(own,revive._GRENADE,False)

    def test_late_reinserted_modifiers_are_removed_by_identity_only(self):
        pawn,pc,stack = self.grenade_player()
        pawn.GroundSpeedBaseValue = pawn.GroundSpeed = 150.
        self.update()
        effect, = stack
        speed, = pawn.GroundSpeedModifierStack
        pawn.InjuredState,pawn.GroundSpeedBaseValue = 0,440.
        self.mod.on_recovered(pawn)
        shield,skill = Modifier("Scale",.25),Modifier("Pre",1.)
        self.foot.AddAttributeModifier(pawn,shield)
        self.foot.AddAttributeModifier(pawn,speed)
        pc.AddModifier(skill,revive._GRENADE,False)
        pc.AddModifier(effect,revive._GRENADE,False)
        with patch.object(pc,"RemoveModifier",return_value=False):
            self.assertEqual(self.update(elapsed=.1),revive._RETRY)
        self.assertEqual(pawn.GroundSpeedModifierStack,[shield])
        self.assertEqual(pawn.GroundSpeed,550.)
        self.assertEqual(stack,[skill,effect])
        self.update(elapsed=.5)
        self.assertEqual(stack,[skill])
        self.assertEqual(pc.CanThrowGrenadesWhileInDownState,1.)
        self.assertFalse(self.mod._recoveries)

    def test_bad_counter_callback_cannot_block_cleanup(self):
        pawn,pc,stack = self.grenade_player()
        pc.bReturningToMenu = False
        pawn.GetHealth = lambda:50.
        self.mod.on_recovery = Mock(side_effect=RuntimeError("unavailable"))
        self.update()
        self.mod.wind_started(pawn,reason=1)
        pawn.InjuredState = pawn.PlayerReplicationInfo.InjuredState = 0
        self.mod.on_recovered(pawn)
        self.update(elapsed=.2)
        self.assertFalse(stack)
        self.assertFalse(self.mod._injuries)
        self.mod.on_recovery.assert_called_once_with("second_wind",pc)

    def test_permission_rollback_when_add_throws_refuses_or_does_not_update_value(self):
        for reason in ("error","refused","unchanged"):
            with self.subTest(reason=reason):
                pawn,pc,stack = self.grenade_player()
                def uncertain(mod,name,suppress):
                    stack.append(mod)
                    if reason=="error":
                        raise RuntimeError("details")
                    return reason!="refused"
                pc.AddModifier.side_effect = uncertain
                self.assertEqual(self.update(),revive._UNCONFIRMED)
                self.update()
                self.assertFalse(stack)
                pc.AddModifier.assert_called_once()
                pc.RemoveModifier.assert_called_once()
                self.update(False)

    def test_missing_remove_confirmation_retries_without_leaking_speed_bonus(self):
        pawn,pc,stack = self.grenade_player()
        pawn.GroundSpeedBaseValue = pawn.GroundSpeed = 150.
        self.update()
        self.assertTrue(pawn.GroundSpeedModifierStack)
        self.assertTrue(stack)
        with patch.object(pc,"RemoveModifier",return_value=False):
            self.assertEqual(self.update(False),revive._RETRY)
            self.assertFalse(pawn.GroundSpeedModifierStack)
            self.assertTrue(stack)
        self.update(False)
        self.assertFalse(stack)
        self.assertFalse(self.mod._injuries)

    def test_reentrant_revival_during_grenade_grant_does_not_keep_the_effect(self):
        pawn,pc,stack = self.grenade_player()
        add = pc.AddModifier.side_effect
        def revive_now(*args):
            self.mod.on_recovered(pawn)
            return add(*args)
        pc.AddModifier.side_effect = revive_now
        self.update()
        self.assertFalse(stack)
        self.assertFalse(self.mod._injuries)

    def test_shield_recharged_and_new_kill_skill_during_injury_survive_ally_revive(self):
        pawn = self.moving()
        shield,skill,flat = Modifier("Scale",.5),Modifier("Scale",.25),Modifier("Post",10.)
        self.foot.AddAttributeModifier(pawn,shield)
        self.foot.AddAttributeModifier(pawn,flat)
        self.assertEqual(self.update(),revive._BONUS)
        self.assertEqual(pawn.GroundSpeed,670.)
        self.assertEqual(pawn.GroundSpeedBaseValue,150.)
        self.assertEqual(pawn.GroundSpeedModifierStack[-1].Value,290.)
        self.foot.RemoveAttributeModifier(pawn,shield)
        self.foot.AddAttributeModifier(pawn,skill)
        self.update(elapsed=3.)
        self.assertEqual(pawn.GroundSpeed,560.)
        pawn.bBeingRevived = True
        pawn.GroundSpeed = 0.
        self.update()
        self.assertEqual(pawn.GroundSpeed,0.)
        pawn.InjuredState,pawn.GroundSpeedBaseValue = 0,440.
        self.mod.on_recovered(pawn)
        self.assertEqual(pawn.GroundSpeedModifierStack,[flat,skill])
        self.assertEqual(pawn.GroundSpeed,560.)
        self.sdk.construct_object.assert_called_once_with("AttributeModifier",pawn)
        self.assertFalse(self.mod._injuries)

    def test_crawl_with_walking_base_recalculates_without_double_bonus_on_second_wind(self):
        pawn = self.moving(440.)
        skill = Modifier("Scale",.25)
        pawn.GroundSpeedModifierStack.append(skill)
        self.update()
        self.assertEqual(pawn.GroundSpeed,550.)
        self.assertEqual(pawn.GroundSpeedModifierStack[-1].Value,0.)
        self.foot.RemoveAttributeModifier(pawn,skill)
        self.assertEqual(pawn.GroundSpeed,440.)
        pawn.InjuredState,pawn.GroundSpeed = 0,150.
        self.update()  # Even without the immediate recovery callback.
        self.assertEqual(pawn.GroundSpeed,440.)
        self.assertFalse(pawn.GroundSpeedModifierStack)

    def test_immediate_second_injury_rearms_without_waiting_for_a_tick(self):
        pawn = self.moving(standing=False)
        self.update()
        pawn.InjuredState = 0
        self.mod.on_recovered(pawn)
        pawn.InjuredState = 1
        self.mod.on_injured(pawn)
        pawn.InjuredState = 2
        self.update()
        self.assertEqual(pawn.UnCrouch.call_count,2)
        self.assertEqual(pawn.GroundSpeed,440.)
        self.assertEqual(len(pawn.GroundSpeedModifierStack),1)

    def test_simultaneous_players_and_duplicates_never_share_a_modifier(self):
        first,second = self.moving(),self.moving()
        same_value = Modifier("Pre",290.)
        second.GroundSpeedModifierStack.append(same_value)
        for _ in range(5):
            self.mod.on_injured(first)
            self.mod.on_injured(second)
            self.update()
        self.assertEqual(self.sdk.construct_object.call_count,2)
        self.assertIsNot(first.GroundSpeedModifierStack[-1],second.GroundSpeedModifierStack[-1])
        first.InjuredState = 0
        self.mod.on_recovered(first)
        self.assertFalse(first.GroundSpeedModifierStack)
        self.assertEqual(len(second.GroundSpeedModifierStack),2)
        self.update(False)
        self.assertEqual(second.GroundSpeedModifierStack,[same_value])

    def test_targeted_only_no_bonus_while_frozen_reviving_or_dead(self):
        pawn = self.moving()
        for state,speed,helping in ((1,150.,False),(2,0.,False),(2,150.,True)):
            pawn.InjuredState,pawn.GroundSpeed,pawn.bBeingRevived = state,speed,helping
            self.update()
            self.assertFalse(pawn.GroundSpeedModifierStack)
        pawn.bBeingRevived = False
        self.update()
        self.assertEqual(pawn.GroundSpeed,440.)
        pawn.InjuredDeadState = 1
        self.update()
        self.assertFalse(pawn.GroundSpeedModifierStack)

    def test_aborted_revive_and_disconnect_or_travel_release_the_right_effect(self):
        for reason in ("bIsInactive","travel","client","detached","alternate"):
            with self.subTest(reason=reason):
                pawn = self.moving()
                self.update()
                pawn.bBeingRevived,pawn.GroundSpeed = True,0.
                self.update()
                pawn.bBeingRevived,pawn.GroundSpeed = False,150.
                self.update()
                self.assertEqual(pawn.GroundSpeed,440.)
                self.assertEqual(len(pawn.GroundSpeedModifierStack),1)
                if reason=="travel":
                    pawn.WorldInfo.PreparingLevelNames = ["new"]
                elif reason=="client":
                    pawn.WorldInfo.NetMode = 3
                elif reason=="detached":
                    pawn.Controller.Pawn = None
                elif reason=="alternate":
                    pawn.GetInjuredDefinition.return_value = Definition(88)
                else:
                    pawn.PlayerReplicationInfo.bIsInactive = True
                self.update()
                self.assertFalse(pawn.GroundSpeedModifierStack)

    def test_unrecognized_base_or_custom_movement_is_untouched(self):
        for base,current in ((610.,150.),(440.,300.),(440.,540.),(440.,float("nan"))):
            with self.subTest(base=base,current=current):
                pawn = self.moving(base,current)
                self.update()
                self.sdk.construct_object.assert_not_called()
                self.assertFalse(pawn.GroundSpeedModifierStack)
                self.mod.on_recovered(pawn)

    def test_fallback_at_targeted_stage_never_forces_input_and_respects_sdk_wrappers(self):
        pawn = self.moving(standing=False)
        self.mod.on_recovered(pawn)
        pawn.GroundSpeedBaseValue = pawn.GroundSpeed = object()
        self.foot.GetBaseValueFromContext = Mock(return_value=440.)
        self.foot.GetValueFromContext = Mock(return_value=150.)
        self.foot.refresh = Mock()
        self.mod.on_targeted(pawn)
        self.mod.on_targeted(pawn)
        self.update()
        pawn.UnCrouch.assert_called_once()
        self.assertEqual(len(pawn.GroundSpeedModifierStack),1)
        self.assertEqual(pawn.GroundSpeedModifierStack[0].Value,0.)

    def test_native_base_change_during_injury_never_keeps_the_additive_bonus(self):
        pawn = self.moving()
        self.update()
        pawn.GroundSpeedBaseValue = 440.
        self.foot.refresh(pawn)
        self.update()
        self.assertFalse(pawn.GroundSpeedModifierStack)
        self.assertEqual(pawn.GroundSpeed,440.)

    def test_canceled_revival_does_not_recalculate_while_movement_is_frozen(self):
        pawn = self.moving()
        self.update()
        pawn.bBeingRevived,pawn.GroundSpeed = True,0.
        self.update()
        pawn.bBeingRevived = False
        self.update()
        self.assertEqual(pawn.GroundSpeed,0.)
        pawn.GroundSpeed = 150.
        self.update()
        self.assertEqual(pawn.GroundSpeed,440.)

    def test_missing_controller_pri_or_definition_cleans_up_our_modifier(self):
        for attr in ("PlayerReplicationInfo","Controller","WorldInfo","GetInjuredDefinition"):
            with self.subTest(attr=attr):
                pawn = self.moving()
                self.update()
                setattr(pawn,attr,None)
                self.update()
                self.assertFalse(pawn.GroundSpeedModifierStack)
                self.assertFalse(self.mod._injuries)

    def test_uncertain_add_never_stacks_and_failed_removal_retries_after_disable(self):
        pawn = self.moving()
        add = self.foot.AddAttributeModifier
        def uncertain(owner,mod):
            add(owner,mod)
            raise RuntimeError("private details")
        self.foot.AddAttributeModifier = uncertain
        self.assertEqual(self.update(),revive._SKIP)
        self.update()
        self.assertEqual(len(pawn.GroundSpeedModifierStack),1)
        with patch.object(self.foot,"RemoveAttributeModifier",return_value=False):
            self.assertEqual(self.update(False),revive._RETRY)
            self.assertEqual(len(pawn.GroundSpeedModifierStack),1)
        self.update(False)
        self.assertFalse(pawn.GroundSpeedModifierStack)
        self.assertFalse(self.mod._injuries)

    def test_no_sdk_modifier_support_never_falls_back_to_a_direct_write(self):
        pawn = self.moving()
        self.sdk.find_enum.side_effect = ValueError("not available")
        self.assertEqual(self.update(),revive._SKIP)
        self.update()
        self.assertEqual((pawn.GroundSpeed,pawn.GroundSpeedBaseValue),(150.,150.))
        self.assertEqual(self.obj.InjuredMovementSpeed,150.)
        self.sdk.construct_object.assert_not_called()

    def test_only_current_down_player_without_crouch_input_on_authority_is_eligible(self):
        self.update()
        pawn = self.player()
        pc,pri = pawn.Controller,pawn.PlayerReplicationInfo
        for obj,key,value in ((pawn,"bDeleteMe",True),(pawn.Class,"Name","WillowAIPawn"),
                              (pawn,"InjuredState",0),(pawn,"bIsCrouched",False),
                              (pawn.WorldInfo,"NetMode",3),(pawn.WorldInfo,"PreparingLevelNames",["map"]),
                              (pri,"InjuredDeadState",1),(pri,"bIsSpectator",True),
                              (pc,"Pawn",None),(pri,"Owner",None),(pc,"bDeleteMe",True),
                              (pc,"bDuck",1),(pc,"bCrouchToggle",True)):
            with self.subTest(key=key),patch.object(obj,key,value):
                self.mod.on_injured(pawn)
                pawn.ShouldCrouch.assert_not_called()
                pawn.UnCrouch.assert_not_called()
        pawn.bForceInjuredCrouch = False
        pc.bCrouchToggle = True
        self.mod.on_injured(pawn)
        pawn.UnCrouch.assert_not_called()

    def test_two_injuries_between_definition_polls_rearm_only_after_recovery(self):
        self.update()
        pawn = self.player()
        self.mod.on_injured(pawn)
        self.update(elapsed=.2)
        self.mod.on_injured(pawn)
        pawn.UnCrouch.assert_called_once()
        pawn.InjuredState = 0
        self.update(elapsed=.5)
        pawn.InjuredState = 1
        self.mod.on_injured(pawn)
        self.mod.on_injured(pawn)
        self.assertEqual(pawn.UnCrouch.call_count,2)
        self.sdk.find_object.assert_called_once_with(revive._CLASS,revive._PATH)

    def test_unloaded_definition_rechecks_a_stock_replacement_at_the_same_address(self):
        self.update()
        replacement = Definition(self.obj.address)
        self.sdk.find_object.return_value = replacement
        self.update(elapsed=3.)
        self.assertFalse(replacement.writes)
        del self.obj
        self.assertIsNone(self.mod._weak())
        self.update(elapsed=3.)
        self.assertEqual(replacement.values(),(2.5,False,True,150.))
        self.update(False)
        self.assertEqual(replacement.values(),(5.,True,False,150.))

    def test_unloaded_definition_never_adopts_foreign_values(self):
        self.update()
        replacement = Definition(200)
        replacement.InjuredMovementSpeed = 300.
        replacement.writes.clear()
        self.sdk.find_object.return_value = replacement
        del self.obj
        self.assertIsNone(self.mod._weak())
        self.assertEqual(self.update(elapsed=3.),revive._OTHER)
        self.update(False)
        self.assertFalse(replacement.writes)

    def test_foreign_speed_or_definition_or_disabled_patch_never_changes_posture(self):
        pawn = self.player()
        self.mod.on_injured(pawn)
        self.update()
        replacement = Definition(self.obj.address)
        for name,_,value in revive._FIELDS:
            setattr(replacement,name,value)
        pawn.GetInjuredDefinition.return_value = replacement
        self.mod.on_injured(pawn)
        pawn.GetInjuredDefinition.return_value = self.obj
        self.obj.InjuredMovementSpeed = 390.
        self.mod.on_injured(pawn)
        self.update(elapsed=3.)
        self.assertEqual(self.obj.values(),(5.,True,False,390.))
        self.update(False)
        self.obj.InjuredMovementSpeed = 150.
        self.update()
        self.update(False)
        self.mod.on_injured(pawn)
        pawn.ShouldCrouch.assert_not_called()
        pawn.UnCrouch.assert_not_called()

    def test_native_callback_can_finish_posture_change_or_fail_without_second_input(self):
        self.update()
        # Actors use id(self) as the game address. Keep all four alive so
        # garbage collection cannot recycle an address between callbacks.
        players = {outcome:self.player() for outcome in ("standing","input","error","reentrant")}
        for outcome,pawn in players.items():
            with self.subTest(outcome=outcome):
                def native(_):
                    if outcome=="standing":
                        pawn.bIsCrouched = False
                    if outcome=="input":
                        pawn.Controller.bDuck = 1
                    if outcome=="error":
                        raise RuntimeError("private")
                    if outcome=="reentrant":
                        self.mod.on_injured(pawn)
                pawn.ShouldCrouch.side_effect = native
                self.mod.on_injured(pawn)
                self.mod.on_injured(pawn)
                pawn.ShouldCrouch.assert_called_once_with(False)
                if outcome=="reentrant":
                    pawn.UnCrouch.assert_called_once_with()
                else:
                    pawn.UnCrouch.assert_not_called()
                pawn.UndoForceCrouch.assert_not_called()

    def test_only_three_fields_changed_never_writes_speed_and_immediate_restore(self):
        before = vars(self.obj).copy()
        self.assertIsNone(self.update(False))
        self.sdk.find_object.assert_not_called()
        note = self.update()
        self.assertIn("2,5",note)
        self.assertIn("bonus personale",note)
        self.assertEqual(self.obj.values(),(2.5,False,True,150.))
        for _ in range(50):
            self.assertIsNone(self.update(elapsed=.01))
        self.sdk.find_object.assert_called_once_with("WillowGame.InjuredDefinition",
                                                     "GD_PlayerShared.injured.PlayerInjuredDefinition")
        self.assertIsNone(self.update(elapsed=3.))
        self.assertEqual(len(self.obj.writes),3)
        self.assertIsNone(self.update(False))
        self.assertEqual(self.obj.values(),(5.,True,False,150.))
        self.assertEqual(len(self.obj.writes),6)
        self.assertNotIn("InjuredMovementSpeed",[key for key,_ in self.obj.writes])
        for field,value in before.items():
            self.assertEqual(getattr(self.obj,field),value)
        self.assertIn("2,5",self.update())

    def test_missing_definition_retries_without_spamming_or_exposing_details(self):
        self.sdk.find_object.side_effect = [None,ValueError("private info"),self.obj,self.obj]
        first = self.update()
        self.assertTrue(first)
        self.assertNotIn("private",first)
        self.assertIsNone(self.update(elapsed=3.))
        self.assertIn("2,5",self.update(elapsed=3.))
        self.assertIsNone(self.update(elapsed=3.))

    def test_wrong_identity_or_foreign_values_are_never_adopted(self):
        for field,value in (("address",0),("path","Other.PlayerInjuredDefinition"),
                            ("Class",SimpleNamespace(Name="Object")),("ReviveDuration",8.),
                            ("bForceCrouch",1),("bAllowSprinting",True),
                            ("InjuredMovementSpeed",160.),("InjuredMovementSpeed",150)):
            with self.subTest(field=field):
                obj = Definition()
                setattr(obj,field,value)
                obj.writes.clear()
                self.sdk.find_object.return_value = obj
                self.assertTrue(self.update())
                self.assertIsNone(self.update(elapsed=3.))
                self.update(False)
                self.assertEqual(obj.writes,[])

    def test_partial_write_failure_and_ignored_setter_roll_back_every_owned_field(self):
        for attr in ("ignore","fail"):
            for field in ("ReviveDuration","bForceCrouch","bAllowSprinting"):
                with self.subTest(attr=attr,field=field):
                    setattr(self.obj,attr,field)
                    message = self.update()
                    self.assertTrue(message)
                    self.assertNotIn("private",message)
                    self.assertEqual(self.obj.values(),(5.,True,False,150.))
                    self.assertIsNone(self.update(elapsed=3.))
                    self.update(False)
                    setattr(self.obj,attr,None)

    def test_foreign_write_while_enabled_stops_reapplication_and_survives_disable(self):
        self.update()
        self.obj.ReviveDuration = 3.25
        self.assertTrue(self.update(elapsed=3.))
        self.assertEqual(self.obj.values(),(3.25,True,False,150.))
        count = len(self.obj.writes)
        self.assertIsNone(self.update(elapsed=3.))
        self.update(False)
        self.assertEqual(len(self.obj.writes),count)

    def test_disable_never_reverts_another_mod_or_a_replacement_at_same_address(self):
        self.update()
        other = Definition(self.obj.address)
        other.ReviveDuration,other.bForceCrouch,other.bAllowSprinting,other.InjuredMovementSpeed = self.obj.values()
        other.writes.clear()
        self.sdk.find_object.return_value = other
        self.assertTrue(self.update(False))
        self.assertEqual(other.writes,[])
        self.obj.ReviveDuration = 4.
        self.sdk.find_object.return_value = self.obj
        self.update(False,3.)
        self.assertEqual(self.obj.values(),(4.,True,False,150.))

    def test_failed_restore_retries_only_unresolved_fields(self):
        self.update()
        self.obj.ignore = "bForceCrouch"
        self.assertTrue(self.update(False))
        self.assertEqual(self.obj.values(),(5.,False,False,150.))
        self.obj.ignore = None
        self.obj.writes.clear()
        self.update(False,3.)
        self.assertEqual(self.obj.writes,[("bForceCrouch",True)])
        self.assertEqual(self.obj.values(),(5.,True,False,150.))

    def test_address_only_sdk_never_restores_a_different_object(self):
        del self.sdk.weak
        self.assertTrue(self.update())
        other = Definition(200)
        self.sdk.find_object.return_value = other
        self.update(False)
        self.assertFalse(other.writes)
        self.sdk.find_object.return_value = self.obj
        self.update(False,3.)
        self.assertEqual(self.obj.values(),(5.,True,False,150.))
