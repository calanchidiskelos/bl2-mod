"""Fixed-server reward policy against value-like inventory and lobby fixtures."""
from itertools import count
from pathlib import Path
import sys
from types import SimpleNamespace as Row
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from ingame import gear_rewards as g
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
    data = Row(BalanceDefinition=Asset("WeaponBalanceDefinition",path),
               Manufacturer=Asset("ManufacturerDefinition","Known.Torgue"),
               ElementalPartDefinition=Asset("WeaponPartDefinition","Known.Shock"))
    return Asset(name,DefinitionData=data,**attrs)


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.history = g.History()
        path = "GD_Itempools.WeaponPools.Pool_Weapons_All_04_Rare"
        self.weapons = pool(path,*(row(pool(path.replace("_All_","_"+family+"_")),weight=value)
                                   for family,value in g._WEAPONS))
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
        self.assertIs(self.prefer(blocked=(self.launchers.ident,)),self.parent)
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
