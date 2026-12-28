"""End-to-end 0.9.5 host policy over a synthetic BL2 drop surface."""
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch
import weakref

import test_enemy_drops as fixture
from test_gear_rewards import stock_row, weapon_table
from ingame import enemy_drops as d, gear_rewards as rewards, supply_needs as needs
from ingame import container_loot


class HostDrops(unittest.TestCase):
    def setUp(self):
        fixture.EnemyDropTests.setUp(self)
        self.rules = self.identity,2,*self.rules[2:]
        self.drops = d.EnemyDrops(base=2,fixed=True)
        self.player.GetMaxHealth = lambda:100.
        self.world.Game = Obj(TravelCountdownTime=0,TravelPostCountdownTime=0)
        self.chance = self.enterContext(patch.object(rewards,"random",return_value=.95))
        self.clock = self.enterContext(patch.object(d,"monotonic",return_value=10.))
        self.pump()

    for name in ("party","equipment_pools","boss","boss_weapon","bonus","enemy","row",
                 "pool","hostile","pickup","item","pump","kill","weighted_pool"):
        locals()[name] = getattr(fixture.EnemyDropTests,name)

    def step(self,level=0):
        self.clock.return_value += .08
        return self.pump(level)

    def test_queued_loot_is_separate_from_native_quest_and_survives_corpse_removal(self):
        pawn = self.boss(2300.)
        ref = weakref.ref(pawn)
        self.kill(pawn)
        self.kill(pawn)
        self.roll.assert_not_called()
        del pawn
        self.assertIsNone(ref())
        self.assertEqual(self.drops.stats()["roll_pending"],3)
        for count in (1,2,3):
            self.assertEqual(self.step()[0],3-count)
            self.assertEqual(len(self.pickups),count)
            self.assertEqual(self.pickups[-1].Location,Obj(X=10.,Y=200.,Z=182.))
        stats = self.drops.stats()
        self.assertEqual((stats["bosses"],stats["roll_ok"],stats["gear_purple"]),(1,3,3))
        self.assertEqual(stats["weapon_shotgun"],3)
        self.assertGreater(stats["gear_peak_us"],0)
        self.assertEqual(self.drops.stats()["gear_peak_us"],0)

    def test_resistance_shield_influences_bonus_never_edits_native_list(self):
        pawn = self.boss(140.)
        pawn.GetMaxShieldStrength = lambda:60.
        self.kill(pawn)
        self.step()
        self.assertEqual(self.roll.call_args.args[0].path,d._RARE)
        self.assertEqual(self.drops.stats()["gear_blue"],1)
        self.assertEqual(len(pawn.ItemPoolList),1)

    def test_three_slots_mix_two_accessories_and_a_free_etech_weapon_without_rerolls(self):
        pawn = self.boss(2200.)
        self.world.CommittedPersistentLevel.path = "Outwash_P.TheWorld:PersistentLevel"
        self.pc.GetCurrentPlaythrough = lambda:1
        selector = self.pool(d._VERY_RARE)
        children = [r.ItmPoolDefinition for r in selector.BalancedItems]
        children[1].bAutoReadyItems = children[3].bAutoReadyItems = True
        selector.BalancedItems = [stock_row(i,child) for i,child in enumerate(children)]
        alien = self.pools[rewards._ETECH] = weapon_table("05_VeryRare_Alien")
        pistol,launcher = (alien.BalancedItems[i].ItmPoolDefinition for i in (0,5))
        self.rules = (*self.rules[:3],frozenset((children[0].addr,pistol.ident)))
        self.kill(pawn)
        relic,grenade,weapon = (self.boss_weapon() for _ in range(3))
        for obj,kind,path,rank in (
                (relic,"WillowArtifact","GD_Artifacts.A_Item.A_AggressionB_Rare",3),
                (grenade,"WillowGrenadeMod","GD_GrenadeMods.A_Item.GM_Singularity_4_VeryRare",4)):
            obj.Class.Name,obj.RarityLevel = kind,rank
            obj.DefinitionData.BalanceDefinition = fixture.Object("ItemBalanceDefinition",path)
        weapon.DefinitionData.BalanceDefinition = launcher.BalancedItems[0].InvBalanceDefinition
        self.roll.side_effect = [(True,[relic]),(True,[grenade]),(True,[weapon])]
        choices = iter((4,2,"launcher"))
        def choose(options):
            selected = next(choices)
            self.assertIn(selected,options)
            return selected
        with patch.object(rewards,"choice",side_effect=choose):
            for pending in (2,1,0):
                self.assertEqual(self.step()[0],pending)
        self.assertEqual([call.args[0] for call in self.roll.call_args_list],
                         [children[4],children[2],launcher])
        self.assertEqual(len(self.pickups),3)
        stats = self.drops.stats()
        self.assertEqual((stats["roll_ok"],stats["gear_purple"],stats["gear_launchers"]),(3,2,1))
        self.assertEqual([stats["rarity_"+k] for k in ("blue","purple","etech","unknown")],[1,1,1,0])

    def test_weak_and_medium_do_not_get_a_second_gear_roll_from_old_policy(self):
        low = self.boss(149.)
        medium = self.boss(199.)
        self.kill(low)
        self.kill(medium)
        self.assertEqual(self.step(),(0,""))
        self.roll.assert_not_called()
        self.chance.return_value = .29
        self.kill(self.boss(150.))
        self.step()
        self.assertEqual(self.roll.call_count,1)

    def test_missing_legendary_uses_one_checked_purple_table_and_reports_actual_item(self):
        self.chance.return_value = .05
        self.kill(self.boss(1200.))
        gear = [self.boss_weapon() for _ in range(3)]
        for item in gear:
            item.RarityLevel = "Rare"
        self.roll.side_effect = [(True,[item]) for item in gear]
        for _ in range(3):
            self.step()
        stats = self.drops.stats()
        self.assertEqual([call.args[0].path for call in self.roll.call_args_list],[d._VERY_RARE]*3)
        self.assertEqual((stats["roll_ok"],stats["roll_fallback"],stats["roll_missing"]),(3,1,0))
        self.assertEqual((stats["rarity_blue"],stats["rarity_purple"],stats["rarity_orange"]),(3,0,0))
        self.assertEqual(self.drops._rewards.rewards.dry,1)
        for item in gear:
            item.DropFrom.assert_called_once()

    def test_fallback_to_blue_counts_one_success_per_slot_even_from_legendary(self):
        self.chance.return_value = .05
        self.kill(self.boss(1200.))
        self.pool(d._VERY_RARE).bAutoReadyItems = True
        for _ in range(3):
            self.step()
        stats = self.drops.stats()
        self.assertEqual([call.args[0].path for call in self.roll.call_args_list],[d._RARE]*3)
        self.assertEqual((stats["roll_ok"],stats["roll_fallback"],stats["roll_missing"]),(3,3,0))
        self.assertEqual((stats["gear_blue"],stats["gear_purple"]),(3,0))

    def test_failed_or_mission_fallback_never_retries_and_never_claims_success(self):
        self.chance.return_value = .05
        self.kill(self.boss(1200.))
        self.pool(d._VERY_RARE).bShopsHaveInfiniteQuantity = True
        quest = self.boss_weapon()
        quest.IsMissionWeapon = lambda:True
        uncertain = self.boss_weapon()
        uncertain.DropFrom.side_effect = RuntimeError
        self.roll.side_effect = [(True,[quest]),(True,[uncertain]),(False,[])]
        for _ in range(4):
            self.step()
        stats = self.drops.stats()
        self.assertEqual(self.roll.call_count,3)
        self.assertEqual((stats["roll_ok"],stats["roll_fallback"],stats["roll_missing"]),(0,0,0))
        self.assertEqual((stats["roll_blocked"],stats["roll_refused"]),(1,2))
        quest.DropFrom.assert_not_called()
        uncertain.DropFrom.assert_called_once()

    def test_missing_legendary_still_skips_with_no_safe_fallback(self):
        self.chance.return_value = .05
        self.kill(self.boss(1200.))
        self.step()
        self.step()
        for tier in (d._VERY_RARE,d._RARE):
            self.pool(tier).bShopsHaveInfiniteQuantity = True
        self.step()
        stats = self.drops.stats()
        self.assertEqual(stats["roll_missing"],1)
        self.assertEqual(stats["roll_fallback"],0)
        self.assertEqual(stats["roll_ok"],2)
        self.assertEqual(self.roll.call_count,2)

    def test_protected_blue_roll_in_pandorapark_never_generates_an_item(self):
        pawn = self.boss(200.)
        self.level.path = "PandoraPark_P.TheWorld:PersistentLevel"
        table = self.pool(d._RARE)
        branches = [row.ItmPoolDefinition for row in table.BalancedItems]
        branches[0] = weapon_table("04_Rare")
        branches[0].BalancedItems[-1].Probability.BaseValueScaleConstant = 4.
        table.BalancedItems = [stock_row(i,branch) for i,branch in enumerate(branches)]
        blocked = {item.addr for item in branches[1:]}
        blocked.update(row.ItmPoolDefinition.ident for row in branches[0].BalancedItems)
        self.rules = (*self.rules[:3],frozenset(blocked))
        self.kill(pawn)
        self.step()
        stats = self.drops.stats()
        self.assertEqual((stats["roll_reserved"],stats["roll_missing"],stats["roll_fallback"]),(1,0,0))
        self.assertEqual((stats["roll_ok"],stats["roll_pending"]),(0,0))
        self.roll.assert_not_called()

    def test_gear_queue_does_not_reuse_existing_or_mission_items(self):
        self.kill(self.boss(700.))
        previous,quest = self.boss_weapon(),self.boss_weapon()
        self.pickup(previous)
        quest.IsMissionWeapon = lambda:True
        self.roll.side_effect = [(True,[previous]),(True,[quest])]
        self.step()
        self.step()
        self.assertEqual(self.drops.stats()["roll_blocked"],2)
        self.assertEqual(len(self.pickups),1)
        previous.DropFrom.assert_not_called()
        quest.DropFrom.assert_not_called()

    def test_ambiguous_drop_is_never_replayed(self):
        self.kill(self.boss(300.))
        gear = self.boss_weapon()
        gear.DropFrom.side_effect = RuntimeError
        self.roll.side_effect = lambda *a:(True,[gear])
        self.step()
        self.step()
        self.assertEqual(gear.DropFrom.call_count,1)
        self.assertEqual(self.drops.stats()["roll_refused"],1)

    def test_cancel_on_travel_level_change_disabling_or_expiry(self):
        for reason in ("travel","level","disabled","expired"):
            with self.subTest(reason=reason):
                self.drops = d.EnemyDrops(base=2,fixed=True)
                self.kill(self.boss(500.))
                rules = self.rules
                if reason=="travel":
                    self.world.Game.TravelCountdownTime = 1
                elif reason=="level":
                    self.world.CommittedPersistentLevel = fixture.Object("Level")
                elif reason=="disabled":
                    self.rules = None
                else:
                    self.clock.return_value += d._GEAR_TTL+1
                self.step()
                self.assertEqual(self.drops.stats()["roll_expired"],2)
                self.roll.assert_not_called()
                self.world.Game.TravelCountdownTime = 0
                self.world.CommittedPersistentLevel = self.level
                self.rules = rules

    def test_party_replacement_cancels_queued_bonus_even_at_same_size(self):
        self.rules = self.identity,2,*self.party(2)[2:]
        self.kill(self.boss(210.))
        self.party(2)
        self.step()
        self.assertEqual(self.drops.stats()["roll_expired"],1)
        self.roll.assert_not_called()

    def test_queue_bound_and_high_load_cadence(self):
        actors = [self.boss(2100.) for _ in range(17)]
        for pawn in actors:
            self.kill(pawn)
        self.assertEqual(self.drops.stats()["roll_full"],3)
        self.assertEqual(self.drops.stats()["roll_pending"],48)
        self.pump(2)
        self.pump(2)
        self.assertEqual(self.roll.call_count,1)
        self.step(2)
        self.assertEqual(self.roll.call_count,2)

    def test_directed_grade_uses_existing_supply_budget_and_respects_blocks(self):
        hint = needs.Hint("SMG",False,False)
        self.draw.return_value = .40
        stage = 14
        grade = self.balances[fixture._SMG[1]]
        self.sdk.find_object.side_effect = lambda cls,path:grade if path==grade.path else self.pool(path)
        api = self.sdk.find_class.return_value.ClassDefaultObject
        def give(blocked):
            return d._supplies(self.enemy(),self.pc,self.sdk,api,stage,blocked,0,set(),{},1,True,hint)
        self.assertEqual(give(set()),(1,1))
        self.spawn.assert_called_once_with(grade,1,stage,0,self.pc,[])
        self.sdk.find_object.side_effect = lambda cls,path:grade if path==grade.path else (
            None if path==d.stock._AMMO[0] else self.pool(path))
        self.assertEqual(give({grade.addr}),(1,1))
        self.assertEqual(self.spawn.call_count,1)
        self.assertEqual(len(self.pickups),2)

    def test_full_team_hint_applies_across_frames_without_repeating_first_bonus(self):
        self.pump(1)
        with patch.object(needs.TeamNeeds,"current",return_value=needs.Hint("",True,True)):
            self.assertIn("in coda 1",self.kill())
            self.draw.return_value = .10
            self.assertEqual(self.step(),(0,""))
        self.assertEqual([c.args[0].path for c in self.roll.call_args_list],[d.stock._BIG]*3)

    def test_full_host_queue_limits_only_surplus_draws_and_preserves_direct_copies(self):
        self.pump(2)
        with patch.object(d,"_MAX_SLOTS",1):
            self.assertIn("in coda 1",self.kill())
            pawn = self.enemy()
            self.drops.before(pawn,self.pc,self.sdk,self.rules)
            native = self.pickup(self.item(self.balances[fixture._SMG[1]]))
            self.assertEqual(self.drops.after(pawn,self.pc,self.sdk,self.rules),(1,1,2,0))
            self.assertIs(self.pickups[1],native)
            self.assertEqual(len(self.pickups),3)
            self.assertEqual(self.roll.call_count,1)
            self.assertEqual(self.spawn.call_count,1)
            self.assertEqual(self.drops._supplies.full,2)
            self.assertEqual(self.step(),(0,""))
            self.assertEqual(len(self.pickups),4)

    def test_failed_targeted_draw_consumes_only_one_slot_now_or_after_deferral(self):
        grade = self.balances[fixture._SMG[1]]
        self.sdk.find_object.side_effect = lambda cls,path:grade if path==grade.path else self.pool(path)
        self.draw.return_value = .45
        self.spawn.side_effect = [(False,[]),(True,[])]
        with patch.object(needs.TeamNeeds,"current",return_value=needs.Hint("SMG",False,False)):
            self.pump(1)
            self.assertIn("in coda 1",self.kill())
            self.assertIn("in coda 3",self.kill())
            self.assertEqual(self.step(1),(3,""))
            left,note = self.step(1)
            self.assertEqual(left,1)
            self.assertIn("mancanti 1",note)
            self.assertEqual(self.step(),(0,""))
        self.assertEqual(self.spawn.call_count,2)
        self.assertEqual(self.roll.call_count,4)
        self.assertEqual(len(self.pickups),4)
        self.assertEqual(self.drops.stats()["bonus_resources"],4)


class TeamSupplyTests(unittest.TestCase):
    @staticmethod
    def player(hp,ammo):
        return Obj(Pawn=Obj(GetHealth=lambda:hp,GetMaxHealth=lambda:100),ammo=ammo)

    def test_complete_view_without_using_host_and_no_stale_menus(self):
        host = Obj(WorldInfo=Obj(NetMode=2),PlayerReplicationInfo=Obj(Team=Obj(TeamIndex=2)))
        people = [(host,None),(self.player(100,0),1),(self.player(22,100),2)]
        team = needs.TeamNeeds()
        def update(t,pressure=0):
            team.update(lambda:host,(10,),t,pressure,lambda pc:20)
            return team.current(10,20,t)
        with patch.object(container_loot,"_collectors",return_value=people), \
             patch.object(container_loot,"_ammo_pools",side_effect=lambda p:p.ammo), \
             patch.object(container_loot,"_unique_counts",side_effect=lambda n,k:(n,100)):
            self.assertEqual(update(1.).urgent,"RocketLauncher")
            self.assertEqual(update(1.4).urgent,"heal")
            self.assertIsNone(team.current(10,99,1.4))
            people.pop()
            self.assertEqual(update(1.8).urgent,"RocketLauncher")
            self.assertIsNone(update(6.,2))

    def test_specific_scarcity_and_unknown_limits_never_claim_full(self):
        player = self.player(100,100)
        with patch.object(container_loot,"_ammo_pools",return_value={}), \
             patch.object(container_loot,"_unique_counts",side_effect=lambda p,k:
                    (10,100) if k.endswith("combat_shotgun_pool") else (100,100)):
            self.assertEqual(needs._sample(player),((2,.1,"Shotgun"),True,False))
        self.assertEqual(needs._sample(player),(None,True,False))

    def test_full_team_only_increases_first_eridium_roll_and_does_not_waste_heals(self):
        with patch.object(d,"random",return_value=.10):
            hint = needs.Hint("",True,True)
            self.assertEqual(d._bonus_sources(True,hint)[0],d._STICK)
            self.assertNotIn(d._STICK,d._bonus_sources(False,hint))
            self.assertNotIn(d._HEAL,d._bonus_sources(False,hint))
