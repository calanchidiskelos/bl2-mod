"""Fixed-server reward policy against value-like inventory and lobby fixtures."""
from itertools import count
from pathlib import Path
import sys
from types import SimpleNamespace as Row
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from ingame import enemy_drops as d, gear_rewards as g
import loot_catalog


class Asset:
    ids = count(100)

    def __init__(self,kind,path="",**fields):
        self.ident = next(self.ids)
        self.Class = Row(Name=kind)
        self.path = path
        self.__dict__.update(fields)

    def _path_name(self):
        return self.path

    def _get_address(self):
        return self.ident


def actor(kind="WillowAIPawn",stage=15):
    return Asset(kind,GetGameStageForSpawnedInventory=lambda:stage,bDeleteMe=False)


def world(zone="Frost_P",mode=0):
    return Row(NetMode=mode,CommittedPersistentLevel=Asset("Level",zone+".TheWorld:PersistentLevel"),
               PreparingLevelNames=[],GRI=Row(PRIArray=[]))


def player(w,stage,team=0):
    pri = Asset("WillowPlayerReplicationInfo",Team=Row(TeamIndex=team),bDeleteMe=False,bIsInactive=False,
                bIsSpectator=False,bOnlySpectator=False,bBot=False,bFromPreviousLevel=False,bSaveGameLoaded=True)
    pawn = actor("WillowPlayerPawn",stage)
    pawn.WorldInfo = w
    pri.Owner = Asset("WillowPlayerController",WorldInfo=w,PlayerReplicationInfo=pri,Pawn=pawn,bDeleteMe=False,
                      GetCurrentPlaythrough=lambda:2)
    w.GRI.PRIArray.append(pri)
    return pri.Owner


class StrengthTests(unittest.TestCase):
    def setUp(self):
        self.pc = player(world(),15)
        self.mob = actor()

    def score(self,health=100.,stage=15,baseline=100.):
        return g.strength(self.mob,self.pc,stage,health,baseline)

    def test_maximum_shield_only_with_safe_ceiling(self):
        self.mob.GetShieldStrength = Mock(side_effect=AssertionError)
        self.assertEqual(self.score(),1)
        self.mob.GetMaxShieldStrength = lambda:50.
        self.assertEqual(self.score(),1.5)
        self.mob.GetMaxShieldStrength = lambda:210.
        self.assertEqual(self.score(),2)
        del self.mob.GetMaxShieldStrength
        self.mob.ShieldResourcePool = Row(MaxValue=88.)
        self.assertAlmostEqual(self.score(),1.88)

    def test_missing_nonsensical_or_stale_values_cannot_promote(self):
        for value in (None,True,-1,0.,float("nan"),float("inf"),"50",1e19):
            with self.subTest(value=value):
                self.assertEqual(self.score(health=value),0.)
                self.assertEqual(self.score(baseline=value),0.)
                self.mob.GetMaxShieldStrength = lambda:value
                self.assertEqual(self.score(),1.)
        self.mob.GetMaxShieldStrength = Mock(side_effect=ReferenceError)
        self.assertEqual(self.score(),1.)
        for level in (True,0,101,1.5):
            self.assertEqual(self.score(stage=level),0.)
        self.assertEqual(self.score(1e8),100.)

    def test_median_guest_stage_no_hidden_host_or_stale_owner(self):
        w = world(mode=2)
        self.pc = player(w,1,2)
        self.pc.Pawn.GetGameStageForSpawnedInventory = Mock(side_effect=AssertionError("idle host"))
        self.assertEqual(self.score(),1.)
        player(w,12)
        player(w,16)
        player(w,2).PlayerReplicationInfo.bIsInactive = True
        player(w,80).Pawn.bDeleteMe = True
        self.assertAlmostEqual(self.score(),1.05)
        self.assertAlmostEqual(self.score(stage=96),1.15)
        self.assertEqual(self.score(300.,stage=4),3.)

    def test_raid_signal_must_be_a_real_boss(self):
        self.mob.WorldInfo = world("ThresherRaid_P")
        self.mob.IsBoss = lambda:False
        self.assertFalse(g.is_raid(self.mob,False))
        self.assertEqual(g.enemy_kind(self.mob),"unknown")
        self.mob.IsBoss = lambda:True
        self.assertEqual(g.enemy_kind(self.mob),"raid")
        self.mob.WorldInfo.PreparingLevelNames.append("next")
        self.assertEqual(g.enemy_kind(self.mob),"boss")
        self.mob.WorldInfo = world("Orchid_Refinery_P")
        self.mob.bIsRaidBoss = 1
        self.assertEqual(g.enemy_kind(self.mob),"boss")
        self.mob.bIsRaidBoss = True
        self.assertEqual(g.enemy_kind(self.mob),"raid")
        self.mob.IsBoss = lambda:False
        self.assertEqual(g.enemy_kind(self.mob),"unknown")
        self.mob.WorldInfo.GRI.BossPawn = self.mob
        self.assertEqual(g.enemy_kind(self.mob),"raid")

    def test_balances_and_exact_tables_only(self):
        self.mob.WorldInfo = world()
        bal = Asset("AIPawnBalanceDefinition","GD_Population_Skag.Balance.PawnBalance_SkagAdult",Champion=False)
        self.mob.BalanceDefinitionState = Row(BalanceDefinition=bal)
        self.assertEqual(g.enemy_kind(self.mob),"common")
        bal.path = "The_Big_Badass_Boss"
        self.assertEqual(g.enemy_kind(self.mob),"unknown")
        bal.Champion = True
        table = Asset("ItemPoolListDefinition")
        bal.DefaultItemPoolIncludedLists = [table]
        for tier,expected in (("Badass","badass"),("SuperBadass","super"),("UltimateBadass","super")):
            table.path = "GD_Itempools.ListDefs."+tier+"EnemyGunsAndGear"
            self.assertEqual(g.enemy_kind(self.mob),expected)
        table.path = "Mission.ListDefs.SuperBadassEnemyGunsAndGear"
        self.assertEqual(g.enemy_kind(self.mob),"unknown")
        self.assertEqual(g.enemy_kind(None),"unknown")


class PlanTests(unittest.TestCase):
    def test_thresholds_and_raid_do_not_multiply_again_with_party_size(self):
        with patch.object(g,"random",return_value=.999):
            for ratio,expected in ((0.,()),(1.499,()),(2.,("blue",)),(2.999,("blue",)),
                                     (3.,("purple",)),(4.999,("purple",)),(5.,("purple",)*2),
                                     (9.999,("purple",)*2),(10.,("purple",)*2),
                                     (19.999,("purple",)*2),(20.,("purple",)*3)):
                with self.subTest(ratio=ratio):
                    self.assertEqual(g.plan(ratio,False,False,0),expected)
                    self.assertEqual(g.plan(ratio,True,False,0),expected)
            self.assertEqual(g.plan(.5,True,True,0),("purple",)*3)
            self.assertEqual(g.plan(.5,False,True,0),())

    def test_single_extra_draw_percentages(self):
        for ratio,boss,raid,probability,tier in ((1.5,False,False,30,"blue"),
                 (10.,False,False,15,"legendary"),(20.,True,False,30,"legendary"),
                 (5.,True,True,50,"legendary")):
            with self.subTest(ratio=ratio),patch.object(g,"random",side_effect=[i/100 for i in range(100)]):
                self.assertEqual(sum(g.plan(ratio,boss,raid,0).count(tier) for _ in range(100)),probability)

    def test_dry_spell_counts_qualifying_deaths_not_items_or_failed_requests(self):
        history = g.History()
        for _ in range(30):
            history.begin(1.5,False)
        self.assertEqual(history.dry,0)
        with patch.object(g,"random",return_value=.005):
            for _ in range(15):
                self.assertEqual(g.plan(3.,False,False,history.dry),("purple",))
                history.begin(3.,False)
            self.assertEqual(g.plan(3.,False,False,history.dry),("purple","legendary"))
        for _ in range(100):
            history.begin(10.,True)
        with patch.object(g,"random",return_value=.151):
            self.assertEqual(g.plan(3.,False,False,history.dry),("purple",))
        history.record("WillowShield",False,g.Details("purple"))
        self.assertGreater(history.dry,0)
        history.record("WillowWeapon",False,g.Details("orange","sniper"))
        self.assertEqual(history.dry,0)


def pool(path,*rows):
    return Asset("ItemPoolDefinition",path,BalancedItems=list(rows),
                 bAutoReadyItems=False,bShopsHaveInfiniteQuantity=False)


def row(child=None,balance=None,weight=1.):
    prob = Row(BaseValueConstant=weight,BaseValueScaleConstant=1.,
               BaseValueAttribute=None,InitializationDefinition=None)
    return Row(ItmPoolDefinition=child,InvBalanceDefinition=balance,bDropOnDeath=True,Probability=prob)


def item(path,name="WillowWeapon",**attrs):
    cls = "WeaponBalanceDefinition" if name=="WillowWeapon" else "ItemBalanceDefinition"
    data = Row(BalanceDefinition=Asset(cls,path),
               Manufacturer=Asset("ManufacturerDefinition","Known.Torgue"),
               ElementalPartDefinition=Asset("WeaponPartDefinition","Known.Shock"))
    return Asset(name,DefinitionData=data,**attrs)


def stock_row(index,child=None,balance=None):
    base,weight,scale = ((0.,"1_Common",1.),(0.,"1_Common",.44999998807907104),
                         (0.,"2_Uncommon",3.5),(1.,"2_Uncommon",2.5),(1.,"2_Uncommon",2.))[index]
    entry = row(child,balance,base)
    entry.Probability.InitializationDefinition = Asset(
        "AttributeInitializationDefinition","GD_Balance.Weighting.Weight_"+weight)
    entry.Probability.BaseValueScaleConstant = scale
    return entry


def weapon_table(tier):
    path = "GD_Itempools.WeaponPools.Pool_Weapons_All_"+tier
    table = pool(path)
    suffix = {"04_Rare":"3_Rare","05_VeryRare":"4_VeryRare","05_VeryRare_Alien":"5_Alien"}[tier]
    for name,prefix,weight in (("Pistols","Pistol",100.),("AssaultRifles","AssaultRifle",80.),
                               ("SMG","SMG",80.),("Shotguns","Shotgun",80.),
                               ("SniperRifles","SniperRifles",55.),("Launchers","Launchers",20.)):
        child = pool(path.replace("_All_","_"+name+"_"))
        table.BalancedItems.append(row(child,weight=weight))
        names = ["Bandit","Tediore","Vladof","Maliwan"]
        if suffix!="5_Alien":
            names.append("Torgue")
        models = ("RL_"+maker for maker in names) if name=="Launchers" else ("Standard",)
        for model in models:
            bal = Asset("WeaponBalanceDefinition",f"GD_Weap_{prefix}.A_Weapons.{model}_{suffix}")
            child.BalancedItems.append(stock_row(0,balance=bal))
    return table


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.history = g.History()
        self.weapons = weapon_table("04_Rare")
        self.launchers = self.weapons.BalancedItems[-1].ItmPoolDefinition
        self.children = [self.weapons]+[pool("Stock"+str(i)) for i in range(4)]
        self.parent = pool("Stock",*(row(child) for child in self.children))
        self.detail = self.history.describe(item("GD_Weap_Pistol.A_Weapons.Pistol_04_Rare"))

    def prefer(self,stage=12,blocked=()):
        return self.history.prefer(self.parent,self.children,blocked,stage)

    def test_no_addresses_saved_and_unknown_rolls_never_get_inferred_tier(self):
        self.assertEqual(self.detail,g.Details("blue","pistol","known.torgue","known.shock"))
        actual = self.history.describe(item("GD_Weap_SMG.Unknown.A",RarityLevel=7))
        self.assertEqual(actual.rarity,"unknown")
        self.history.record("WillowWeapon",False,actual)
        self.assertEqual(self.history.totals["weapon_smg"],1)
        self.assertEqual(self.history.totals["rarity_unknown"],1)
        self.assertEqual(self.history.totals["rarity_blue"],0)
        self.assertEqual(self.history.describe(None),g.Details())

    def test_classifies_verified_final_color_and_weapon_family(self):
        for name,rarity,kind in (("Badaboom","orange","launcher"),("Interfacer","seraph","shotgun"),
                                 ("Avenger","pearl","smg"),("Ahab","seraph","launcher")):
            path = next(entry.path for entry in loot_catalog.SPECIALS if entry.name==name)
            observed = self.history.describe(item(path))
            self.assertEqual((observed.rarity,observed.family),(rarity,kind))
        for value,expect in (("Legendary","orange"),("Rare","blue"),("VeryRare","purple"),
                             ("Uncommon","green"),("Common","white"),("E-tech","etech")):
            observed = self.history.describe(item("Unknown",RarityLevel=Row(name=value)))
            self.assertEqual(observed.rarity,expect)

    def test_final_grenade_and_relic_balance_override_any_requested_pool_tier(self):
        for kind,path,rank,color in (
            ("WillowArtifact","GD_Artifacts.A_Item.A_AggressionB_Rare",3,"blue"),
            ("WillowArtifact","GD_Artifacts.A_Item.A_AllegianceC_Rare",3,"blue"),
            ("WillowGrenadeMod","GD_GrenadeMods.A_Item.GM_Singularity_4_VeryRare",4,"purple"),
            ("WillowGrenadeMod","GD_GrenadeMods.A_Item.GM_Transfusion_4_VeryRare",4,"purple"),
            ("WillowWeapon","GD_Weap_Launchers.A_Weapons.RL_Tediore_5_Alien",5,"etech"),
            ("WillowGrenadeMod","GD_Artifacts.A_Item.A_AggressionB_Rare",3,"unknown"),
            ("WillowArtifact","GD_Artifacts.A_Item.A_Unknown",3,"unknown"),
            ("WillowGrenadeMod","Quest.Grenades.Item_4_VeryRare",4,"unknown")):
            with self.subTest(path=path,kind=kind):
                self.assertEqual(self.history.describe(item(path,kind,RarityLevel=rank)).rarity,color)
        for kind,name,color in (("WillowArtifact","Sheriff's Badge","blue"),
                               ("WillowGrenadeMod","Fastball","orange"),
                               ("WillowShield","The Sham","orange")):
            path = next(entry.path for entry in loot_catalog.SPECIALS if entry.name==name)
            self.assertEqual(self.history.describe(item(path,kind)).rarity,color)

    def test_progressive_launcher_weight_counts_weapons_exclusively(self):
        for _ in range(4):
            self.history.record("WillowWeapon",False,g.Details("blue","smg"))
            self.history.record("WillowArtifact",False,g.Details("blue"))
        self.assertEqual(self.history.misses,4)
        with patch.object(g,"random",return_value=.08):
            self.assertIs(self.prefer(),self.parent)
            self.history.record("WillowWeapon",False,g.Details("blue","rifle"))
            self.assertIs(self.prefer(),self.launchers)
        with patch.object(g,"random",return_value=.90):
            self.assertIs(self.prefer(),self.parent)
            for _ in range(5):
                self.history.record("WillowWeapon",False,g.Details("blue","smg"))
            self.assertIs(self.prefer(),self.launchers)
        self.assertIs(self.prefer(stage=11),self.parent)
        self.history.record("WillowWeapon",True,g.Details("blue","launcher"))
        self.assertEqual(self.history.misses,0)

    def test_never_promotes_blocked_unknown_or_disabled_pool(self):
        self.history.misses = 10
        # Even a free parent could pick the blocked launcher family.
        pick = self.prefer(blocked=(self.launchers.ident,))
        self.assertNotIn(pick,(self.parent,self.weapons,self.launchers))
        with patch.object(self.launchers,"path","QuestItem"):
            self.assertIs(self.prefer(),self.parent)
        with patch.object(self.launchers,"bAutoReadyItems",True):
            self.assertIs(self.prefer(),self.parent)
        self.weapons.BalancedItems[-1].Probability.BaseValueScaleConstant = 0.
        self.assertIs(self.prefer(),self.parent)

    def test_variety_uses_past_part_observations_without_editing_rows(self):
        self.history.record("WillowWeapon",False,self.detail)
        self.history.record("WillowWeapon",False,self.detail)
        weights = [r.Probability.BaseValueConstant for r in self.weapons.BalancedItems]
        options = [r.ItmPoolDefinition for r in self.weapons.BalancedItems[1:]]
        self.assertIn(self.prefer(),options)
        self.assertEqual([r.Probability.BaseValueConstant for r in self.weapons.BalancedItems],weights)
        self.history.record("WillowShield",False,g.Details())
        self.history.record("WillowShield",False,g.Details())
        self.assertIsNot(self.prefer(),self.children[1])


class ReservedBranchTests(unittest.TestCase):
    def setUp(self):
        self.pc = player(world("Outwash_P"),35)
        self.tables = {}
        self.sdk = Row(find_object=lambda cls,path:self.tables.get(path))
        self.queue = d._RewardQueue()
        self.history = self.queue.rewards
        self.enterContext(patch.object(g,"random",return_value=.99))
        self.blue = weapon_table("04_Rare")
        self.purple = weapon_table("05_VeryRare")
        self.alien = weapon_table("05_VeryRare_Alien")
        self.tables[self.alien.path] = self.alien
        self.launcher = self.alien.BalancedItems[5].ItmPoolDefinition
        for tier,weapons in ((d._RARE,self.blue),(d._VERY_RARE,self.purple)):
            table = self.tables[tier] = pool(tier)
            for index,path in enumerate(d._boss_children(tier)):
                child = weapons if not index else pool(path)
                child.bAutoReadyItems = index in (1,3)
                entry = stock_row(index,child)
                if index==1:
                    entry.bDropOnDeath = False
                table.BalancedItems.append(entry)
        self.blocked = {self.purple.ident,self.blue.BalancedItems[5].ItmPoolDefinition.ident,
                        self.alien.BalancedItems[0].ItmPoolDefinition.ident}

    def select(self,tier="purple",stage=35):
        return self.queue._select(self.sdk,self.pc,tier,stage,self.blocked)

    def accessories(self,count):
        for i in range(count):
            kind = "WillowGrenadeMod" if i%2 else "WillowArtifact"
            self.history.record(kind,False,g.Details("purple"))

    def test_third_bonus_tries_normal_purple_then_blue_before_etech(self):
        self.accessories(2)
        self.assertEqual(self.history.misses,0)
        self.blocked.remove(self.purple.ident)
        self.assertEqual(self.select(),(self.purple,d._VERY_RARE))
        self.blocked.add(self.purple.ident)
        normal = [r.ItmPoolDefinition for r in self.blue.BalancedItems[:5]]
        for _ in range(12):
            picked,tier = self.select()
            self.assertIn(picked,normal)
            self.assertEqual(tier,d._RARE)
        self.blocked.add(self.blue.ident)
        free = [r.ItmPoolDefinition for r in self.alien.BalancedItems[1:]]
        for _ in range(12):
            picked,tier = self.select()
            self.assertIn(picked,free)
            self.assertIsNone(tier)
        self.assertEqual(self.history.no_weapon,2)
        self.history.record("WillowWeapon",False,g.Details("etech","rifle"))
        self.assertEqual(self.history.no_weapon,0)
        self.assertEqual(self.history.no_launcher,3)

    def test_tenth_miss_targets_only_an_unreserved_fully_checked_launcher(self):
        self.accessories(10)
        blue = self.blue.BalancedItems[5].ItmPoolDefinition
        self.blocked.remove(blue.ident)
        self.blocked.remove(self.purple.ident)
        self.assertEqual(self.select(),(self.purple.BalancedItems[5].ItmPoolDefinition,d._VERY_RARE))
        self.blocked.add(self.purple.ident)
        self.assertEqual(self.select(),(blue,d._RARE))
        self.blocked.add(blue.ident)
        self.assertEqual(self.select(),(self.launcher,None))
        self.assertEqual(self.history.misses,0)
        self.history.record("WillowWeapon",True,g.Details("etech","launcher"))
        self.assertEqual((self.history.no_launcher,self.history.misses,self.history.no_weapon),(0,0,0))

    def test_repeat_preserves_purple_alternatives_then_uses_only_safe_blue(self):
        self.history.record("WillowGrenadeMod",False,g.Details("purple"))
        purple = self.tables[d._VERY_RARE].BalancedItems
        blue = self.tables[d._RARE].BalancedItems
        with patch.object(g,"choice",side_effect=lambda options:options[0]):
            self.assertEqual(self.select(),(purple[4].ItmPoolDefinition,d._VERY_RARE))
            self.blocked.add(purple[4].ItmPoolDefinition.ident)
            self.assertEqual(self.select(),(self.blue.BalancedItems[0].ItmPoolDefinition,d._RARE))
            self.blocked.add(self.blue.ident)
            self.assertEqual(self.select(),(blue[4].ItmPoolDefinition,d._RARE))
            self.blocked.add(blue[4].ItmPoolDefinition.ident)
            self.assertEqual(self.select(),(purple[2].ItmPoolDefinition,d._VERY_RARE))
            self.assertEqual(self.select("blue"),(blue[2].ItmPoolDefinition,d._RARE))
        self.assertEqual((self.history.no_weapon,self.history.run),(1,1))

    def test_grenade_repeat_leaves_natural_etech_and_full_native_selector_intact(self):
        self.history.record("WillowGrenadeMod",False,g.Details("purple"))
        self.blocked.clear()
        purple = self.tables[d._VERY_RARE]
        for entry in purple.BalancedItems:
            entry.bDropOnDeath = True
            entry.ItmPoolDefinition.bAutoReadyItems = False
        with patch.object(g,"random",return_value=.119):
            self.assertEqual(self.select(),(self.alien,None))
        with patch.object(g,"random",return_value=.12):
            self.assertEqual(self.select(),(purple,d._VERY_RARE))

    def test_rejects_unsafe_launcher_rows_and_never_targets_restricted_root(self):
        self.accessories(10)
        leaf = self.launcher.BalancedItems[0]
        for obj,field,value in ((leaf.InvBalanceDefinition,"path","GD_Quest.Mission.RL_5_Alien"),
                                (leaf,"bDropOnDeath",False),
                                (leaf.Probability,"BaseValueScaleConstant",0.),
                                (leaf.Probability.InitializationDefinition,"path","Arbitrary"),
                                (self.launcher,"bAutoReadyItems",True)):
            with self.subTest(field=field),patch.object(obj,field,value):
                self.assertNotIn(self.select()[0],(self.alien,self.launcher,self.blue,self.purple))
        self.blocked.add(self.launcher.ident)
        self.assertNotIn(self.select()[0],(self.alien,self.launcher,self.blue,self.purple))

    def test_reserved_etech_root_falls_back_to_blue_without_protected_launcher(self):
        self.accessories(2)
        self.blocked.add(self.alien.ident)
        for _ in range(8):
            picked,tier = self.select()
            self.assertEqual(tier,d._RARE)
            self.assertIn(picked,[r.ItmPoolDefinition for r in self.blue.BalancedItems[:5]])
        self.blocked.add(self.blue.ident)
        picked,tier = self.select()
        self.assertEqual(tier,d._VERY_RARE)
        self.assertIn(picked,[self.tables[tier].BalancedItems[i].ItmPoolDefinition for i in (2,4)])

    def test_low_stage_unknown_weight_disabled_and_exhausted_pools(self):
        self.accessories(10)
        table = self.tables[d._VERY_RARE]
        self.assertIn(self.select(stage=11)[0],[table.BalancedItems[i].ItmPoolDefinition for i in (2,4)])
        self.blocked.add(self.alien.ident)
        self.tables[d._RARE].BalancedItems[0].Probability.InitializationDefinition.path = "Changed"
        table.BalancedItems[4].Probability.BaseValueScaleConstant = 0.
        self.assertEqual(self.select(),(self.tables[d._RARE].BalancedItems[4].ItmPoolDefinition,d._RARE))
        self.blocked.add(self.tables[d._RARE].BalancedItems[4].ItmPoolDefinition.ident)
        self.assertIs(self.select()[0],table.BalancedItems[2].ItmPoolDefinition)
        self.blocked.add(table.BalancedItems[2].ItmPoolDefinition.ident)
        self.blocked.add(self.tables[d._RARE].ident)
        self.assertIsNone(self.select()[0])

    def test_all_blue_families_reserved_no_promotion_even_after_ten_misses(self):
        self.blocked.update(r.ItmPoolDefinition.ident for r in self.blue.BalancedItems)
        self.blocked.update(r.ItmPoolDefinition.ident for r in self.tables[d._RARE].BalancedItems[1:])
        for count in (0,2,8):
            self.accessories(count)
            self.assertEqual(self.select("blue"),(None,d._RESERVED_BLUE))
        self.assertEqual(self.select(),(self.launcher,None))

    def test_only_verified_reserved_branches_count_as_protected(self):
        table = self.tables[d._RARE]
        self.blocked.update(r.ItmPoolDefinition.ident for r in table.BalancedItems)
        self.assertEqual(self.select("blue"),(None,d._RESERVED_BLUE))
        self.blocked.remove(self.blue.ident)
        self.blocked.update(r.ItmPoolDefinition.ident for r in self.blue.BalancedItems)
        with patch.object(self.blue.BalancedItems[0],"bDropOnDeath",False):
            self.assertEqual(self.select("blue"),(None,None))
        with patch.object(table.BalancedItems[0].Probability,"BaseValueScaleConstant",0.):
            self.assertEqual(self.select("blue"),(None,None))
        self.blocked.add(table.ident)
        self.assertEqual(self.select("blue"),(None,None))

    def test_only_free_launcher_family_never_forced_early(self):
        self.accessories(10)
        self.blocked.remove(self.blue.BalancedItems[-1].ItmPoolDefinition.ident)
        self.blocked.update(r.ItmPoolDefinition.ident for r in self.blue.BalancedItems[:5])
        self.blocked.update(r.ItmPoolDefinition.ident for r in self.tables[d._RARE].BalancedItems[1:])
        self.assertEqual(self.select("blue",11),(None,None))
        self.assertEqual(self.select("blue",12),(self.blue.BalancedItems[-1].ItmPoolDefinition,d._RARE))

    def test_partial_etech_does_not_route_through_foreign_or_disabled_leaf(self):
        self.accessories(2)
        self.blocked.add(self.blue.ident)
        for entry in self.alien.BalancedItems[1:]:
            leaf = entry.ItmPoolDefinition.BalancedItems[0]
            leaf.Probability.InitializationDefinition.path = "GD_Quest.Reward"
        chosen,tier = self.select()
        self.assertEqual(tier,d._VERY_RARE)
        self.assertIn(chosen,[self.tables[tier].BalancedItems[i].ItmPoolDefinition for i in (2,4)])

    def test_variety_on_reduced_selector_does_not_disable_other_safety_checks(self):
        self.history.record("WillowArtifact",False,g.Details("blue"))
        self.history.record("WillowArtifact",False,g.Details("blue"))
        self.blocked.update((self.blue.ident,self.alien.ident))
        self.assertIs(self.select()[0],self.tables[d._VERY_RARE].BalancedItems[2].ItmPoolDefinition)
        self.assertEqual(self.select("legendary"),
                         (self.tables[d._VERY_RARE].BalancedItems[2].ItmPoolDefinition,d._VERY_RARE))

    def test_missing_legendary_still_prefers_free_launcher_before_any_inventory_call(self):
        self.accessories(10)
        launcher = self.blue.BalancedItems[-1].ItmPoolDefinition
        self.blocked.remove(launcher.ident)
        self.assertEqual(self.select("legendary"),(launcher,d._RARE))

    def test_valid_special_is_chosen_before_any_fallback_or_preference(self):
        self.accessories(10)
        path = g._ORANGE[0]
        entry = next(item for item in loot_catalog.SPECIALS if item.name=="Badaboom")
        special = self.tables[path] = pool(path,row(balance=Asset(entry.cls,entry.path)))
        with patch.object(d,"_boss_table",side_effect=AssertionError), \
                patch.object(self.history,"request",side_effect=AssertionError):
            self.assertEqual(self.select("legendary"),(special,None))


class SpecialPoolTests(unittest.TestCase):
    def setUp(self):
        self.pc = player(world(),30)
        self.pools = {}
        self.sdk = Row(find_object=lambda cls,path:self.pools.get(path))
        self.history = g.History()
        self.enterContext(patch.object(g,"random",return_value=0.))

    def put(self,path,name):
        entry = next(item for item in loot_catalog.SPECIALS if item.name==name)
        balance = Asset(entry.cls,entry.path)
        result = self.pools[path] = pool(path,row(balance=balance))
        return result,balance

    def select(self,tier="legendary",stage=50,blocked=()):
        return g.special_pool(self.sdk,tier,stage,blocked,self.pc,self.history)

    def test_missing_or_not_loaded_never_uses_global_search(self):
        seen = []
        self.sdk.find_object = lambda cls,path:seen.append(path)
        self.assertIsNone(self.select())
        self.assertEqual(set(seen),{*g._ORANGE,g._PEARL})
        self.pc.WorldInfo.PreparingLevelNames.append("travel")
        self.assertIsNone(self.select())
        self.assertEqual(len(seen),5)

    def test_verified_legendary_only_and_no_untrusted_substitutions(self):
        parent,balance = self.put(g._ORANGE[0],"Badaboom")
        self.assertIs(self.select(),parent)
        for obj in (parent,balance):
            self.assertIsNone(self.select(blocked=(obj.ident,)))
        with patch.object(parent,"bShopsHaveInfiniteQuantity",True):
            self.assertIsNone(self.select())
        with patch.object(balance,"path","Mission.Reward.Legendary"):
            self.assertIsNone(self.select())
        with patch.object(parent.BalancedItems[0],"bDropOnDeath",False):
            self.assertIsNone(self.select())
        parent.BalancedItems[0].ItmPoolDefinition = parent
        self.assertIsNone(self.select())

    def test_nested_pool_must_match_exact_family_and_budget(self):
        parent,balance = self.put(g._ORANGE[0],"Badaboom")
        sub = pool(parent.path.replace("_All_","_Launchers_"),*parent.BalancedItems)
        parent.BalancedItems = [row(sub)]
        self.assertIs(self.select(),parent)
        self.assertIsNone(self.select(blocked=(sub.ident,)))
        with patch.object(sub,"path","Mission.Rare"):
            self.assertIsNone(self.select())
        sub.BalancedItems *= 72
        self.assertIsNone(self.select())

    def test_special_pool_refuses_cross_kind_disabled_and_wrong_class(self):
        parent,balance = self.put(g._ORANGE[0],"Badaboom")
        with patch.object(balance.Class,"Name","ItemBalanceDefinition"):
            self.assertIsNone(self.select())
        with patch.object(parent.BalancedItems[0].Probability,"BaseValueScaleConstant",0.):
            self.assertIsNone(self.select())
        self.put(g._ORANGE[0],"The Sham")
        self.assertIsNone(self.select())

    def redirected(self):
        """The live All_06 weapon root names six mixed families, even in TVHM."""
        parent = self.pools[g._ORANGE[0]] = pool(g._ORANGE[0])
        names = (("Hornet","Unforgiven"),("Veruc","Sawbar"),("Bitch","Avenger"),
                 ("Conference Call","Butcher"),("Invader","Storm"),("Bunny","Tunguska"))
        entries = {e.name:e for e in loot_catalog.SPECIALS}
        def weapon(label):
            e = entries[label]
            return stock_row(0,balance=Asset(e.cls,e.path))
        for (suffix,weight),(orange,pearl) in zip(g._WEAPONS,names):
            name = g._ORANGE[0].replace("_All_","_"+suffix+"_")
            self.pools[name] = pool(name,weapon(orange))
            path = g._PEARL.replace("_All_","_"+suffix+"_")
            child = pool(path.replace("LegendaryPlusPearl","Pearl"),weapon(pearl))
            link = stock_row(0,child)
            link.Probability.InitializationDefinition.path = "GD_Balance.Weighting.Weight_0_VeryCommon"
            parent.BalancedItems.append(row(pool(path,weapon(orange),link),weight=weight))
        return parent

    def test_tvhm_all_six_resident_pure_families_including_bunny(self):
        root = self.redirected()
        self.pc.GetCurrentPlaythrough = lambda:1
        for i,(suffix,_) in enumerate(g._WEAPONS):
            with self.subTest(family=suffix):
                blocked = {r.ItmPoolDefinition.ident for j,r in enumerate(root.BalancedItems) if j!=i}
                pure = self.pools[g._ORANGE[0].replace("_All_","_"+suffix+"_")]
                self.assertIs(self.select(stage=42,blocked=blocked),pure)
                self.assertIsNone(self.select(blocked=blocked|{pure.ident}))
                self.assertIsNone(self.select(blocked=blocked|{pure.BalancedItems[0].InvBalanceDefinition.ident}))
        self.assertIsNone(self.select(blocked=(root.ident,)))

    def test_mixed_family_only_on_uvhm_pearl_draw_and_checked_to_last_leaf(self):
        root = self.redirected()
        pure = self.pools[g._ORANGE[0].replace("_All_","_Pistols_")]
        mixed = root.BalancedItems[0].ItmPoolDefinition
        blocked = {r.ItmPoolDefinition.ident for r in root.BalancedItems[1:]}
        self.assertIs(self.select(stage=49,blocked=blocked),pure)
        self.assertIs(self.select(stage=50,blocked=blocked),mixed)
        with patch.object(g,"random",return_value=.25):
            self.assertIs(self.select(stage=50,blocked=blocked),pure)
        child = mixed.BalancedItems[-1].ItmPoolDefinition
        leaf = child.BalancedItems[0].InvBalanceDefinition
        for obj in (child,leaf):
            self.assertIsNone(self.select(blocked=blocked|{obj.ident}))
        with patch.object(leaf,"path","GD_Quest.Mission.Reward"):
            self.assertIsNone(self.select(blocked=blocked))
        with patch.object(child,"path",child.path.replace("Pistols","Launchers")):
            self.assertIsNone(self.select(blocked=blocked))

    def test_no_substitute_from_invalid_shop_or_unknown_weight(self):
        root = self.redirected()
        self.pc.GetCurrentPlaythrough = lambda:1
        for target,field,value in ((root,"bAutoReadyItems",True),
                                   (root.BalancedItems[0],"bDropOnDeath",False),
                                   (root.BalancedItems[4].Probability,"BaseValueConstant",54.)):
            with patch.object(target,field,value):
                self.assertIsNone(self.select())
        rifles = self.pools[g._ORANGE[0].replace("_All_","_AssaultRifles_")]
        for name in tuple(self.pools):
            if name!=g._ORANGE[0]:
                self.pools[name] = rifles
        self.assertIs(self.select(),rifles)
        rifles.BalancedItems[0].InvBalanceDefinition.path = next(
            e.path for e in loot_catalog.SPECIALS if e.name=="Bunny")
        self.assertIsNone(self.select())

    def test_nested_orange_family_in_legacy_pearl_root(self):
        parent,_ = self.put(g._PEARL,"Avenger")
        orange,_ = self.put(g._ORANGE[0],"Badaboom")
        launcher = pool(orange.path.replace("_All_","_Launchers_"),*orange.BalancedItems)
        orange.BalancedItems = [row(launcher)]
        parent.BalancedItems.append(row(orange))
        self.assertIs(self.select(),parent)
        self.assertIsNone(self.select(blocked=(launcher.ident,)))

    def test_etech_table_only_when_eligible(self):
        bal = Asset("WeaponBalanceDefinition","GD_Weap_SMG.A_Weapons.SMG_05_VeryRare_Alien")
        path = g._ETECH
        self.pools[path] = pool(path,row(balance=bal))
        self.assertIs(self.select("purple",12),self.pools[path])
        self.assertIsNone(self.select("purple",11))
        self.assertIsNone(self.select("blue",12))
        self.history.misses = 10
        self.assertIsNone(self.select("purple",12))

    def test_pearl_requires_uvhm_appropriate_level_and_resident_dlc_pool(self):
        parent,_ = self.put(g._PEARL,"Avenger")
        self.assertIsNone(self.select(stage=49))
        self.pc.GetCurrentPlaythrough = lambda:1
        self.assertIsNone(self.select(stage=50))
        self.pc.GetCurrentPlaythrough = lambda:2
        self.assertIs(self.select(stage=50),parent)
        parent,_ = self.put(g._PEARL,"Bekah")
        self.assertIsNone(self.select(stage=60))
        self.assertIs(self.select(stage=61),parent)

    def test_seraph_requires_a_valid_branch_in_the_corresponding_expansion(self):
        parent,_ = self.put(g._ORANGE[0],"Ahab")
        self.assertIsNone(self.select(stage=55))
        self.pc.WorldInfo = world("Orchid_Refinery_P")
        self.assertIsNone(self.select(stage=49))
        self.assertIs(self.select(stage=55),parent)
        self.pc.WorldInfo = world("Iris_City_P")
        self.assertIsNone(self.select(stage=55))
