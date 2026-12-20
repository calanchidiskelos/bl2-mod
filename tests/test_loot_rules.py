"""Rule and hook simulations. No profiles, game process, or real pickups."""
import os
from pathlib import Path
import random
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import loot_rules as rules
import loot_runtime as runtime
from loot_catalog import POOLS, SPECIALS
import loot_install, mob_install, gate_install, mod_config


def obj(name, path=None, **values):
    return NS(Class=NS(Name=name), _path_name=lambda: path or name, **values)


class SettingsTests(unittest.TestCase):
    def test_validation(self):
        for kw in [{"level":81},{"level":-1},{"op":11},{"level":4,"op":1},
                   {"level":True},{"enabled":1},{"collect":"yes"},{"randomize":0},
                   {"level":0,"enabled":True},{"enemies":False,"chests":False,"enabled":True}]:
            with self.subTest(**kw), self.assertRaises(ValueError):
                rules.Settings(**kw)
        self.assertEqual(rules.Settings(op=10).stage(23),90)
        self.assertEqual(rules.Settings(level=0).stage(45),45)
        for cfg in [rules.Settings(), rules.Settings(collect=True, enabled=True, level=0),
                    rules.Settings(collect=True, enabled=True, enemies=False,chests=False)]:
            self.assertFalse(cfg.applies("enemy"))
        cfg=rules.Settings(enabled=True,level=31,chests=False)
        self.assertTrue(cfg.applies("enemy"))
        self.assertFalse(cfg.applies("chest"))
        self.assertFalse(cfg.applies("vendor"))
        self.assertEqual(cfg.stage(82),31)

    def test_source_kinds(self):
        world=object()
        pc=NS(Pawn=object(),WorldInfo=world)
        npc=obj("WillowAIPawn",WorldInfo=world,IsEnemy=lambda other: other is pc.Pawn)
        chest=obj("WillowInteractiveObject",WorldInfo=world,InteractiveObjectDefinition=obj("Chest"))
        self.assertEqual(runtime.source(npc,pc),"enemy")
        self.assertEqual(runtime.source(chest,pc),"chest")
        npc.IsEnemy=lambda _:False
        self.assertIsNone(runtime.source(npc,pc))
        for name in ("MissionChest", "VendorBox", "GoldenChest", "Bank", "PlayerStash"):
            chest.InteractiveObjectDefinition=obj(name)
            self.assertIsNone(runtime.source(chest,pc))

    def test_tier_distribution_and_dlc(self):
        rng=random.Random(3107)
        entries=[e for e in POOLS + SPECIALS if e.kind=="weapon"]
        count=dict.fromkeys(rules.TIERS,0)
        origin=set()
        for _ in range(10000):
            entry=rules.draw(entries,rng)
            count[entry.tier]+=1
            origin.add(entry.source)
        self.assertEqual(origin,{"base","boss","dlc"})
        for tier,percent in rules.TIERS.items():
            self.assertLess(abs(count[tier]/100-percent),1.6)
            self.assertGreater(count[tier],0)
        self.assertIsNone(rules.draw([],rng))
        self.assertEqual(rules.draw([entries[-1]],rng),entries[-1])

    def test_file_roundtrip_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,LOCALAPPDATA=d):
            for installer in [loot_install, mob_install, gate_install]:
                cfg=installer.Settings(enabled=True)
                self.assertFalse(installer.read_settings().enabled)
                installer.save_settings(cfg)
                self.assertEqual(installer.read_settings(),cfg)
            config=mod_config.Config("loot",rules.Settings)
            self.addCleanup(config.close)
            self.assertTrue(config.tick().enabled)
            mod_config._path("loot").write_text('{"enabled":true}',encoding="utf-8")
            config.next=0
            self.assertFalse(config.tick().enabled)
            self.assertTrue(gate_install.read_settings().enabled)

    def test_solo_guard(self):
        ident=object()
        world=NS(NetMode=2,GRI=NS(PRIArray=[ident]))
        pc=NS(bDeleteMe=False,WorldInfo=world,PlayerReplicationInfo=ident,
              Pawn=obj("WillowPlayerPawn",WorldInfo=world,bDeleteMe=False))
        engine=NS(GamePlayers=[object()], GetCurrentWorldInfo=lambda:world)
        self.assertIsNotNone(mod_config.solo(engine,lambda **kw:pc))
        world.GRI.PRIArray.append(object())
        self.assertIsNone(mod_config.solo(engine,lambda **kw:pc))
        world.GRI.PRIArray=[ident]
        world.NetMode=3
        self.assertIsNone(mod_config.solo(engine,lambda **kw:pc))


def gear(pc, quality=2, level=13, code="WillowWeapon", visible=True):
    balance=obj("WeaponBalanceDefinition","weapon"+str(quality),DlcItemSet=None,BaseDefinition=None)
    parts=runtime._WEAPON if code=="WillowWeapon" else runtime._ITEM
    data=NS(**{key:None for key in parts},ManufacturerDefinition=None,ManufacturerGradeIndex=level,
            GameStage=level,UniqueId=quality*5,BalanceDefinition=balance)
    inv=obj(code,WorldInfo=pc.WorldInfo,DefinitionData=data,bDeleteMe=False,Owner=None,
            MissionDenyPickup=lambda:False,IsMissionWeapon=lambda:False,Destroy=Mock(),
            IsDLCRequirementMet=lambda _:visible)
    inv.GetRarityLevel=lambda:inv.DefinitionData.UniqueId//5
    def load(definition,source,force):
        inv.DefinitionData=definition
    inv.InitializeFromDefinitionData=Mock(side_effect=load)
    return inv


class RollTests(unittest.TestCase):
    def setUp(self):
        self.pc=NS(Pawn=object(),WorldInfo=object())
        self.sdk=Mock()
        self.sdk.make_struct.side_effect=lambda name,**kwargs:NS(**kwargs)
        self.roller=runtime.Roller(self.sdk)
        self.cfg=rules.Settings(enabled=True,level=80,op=3,randomize=True)

    def attached(self, name="Toilet", uid=1):
        prefix = "GD_Balance_Treasure.InteractiveObjects.InteractiveObj_"
        chest = obj("WillowInteractiveObject", WorldInfo=self.pc.WorldInfo,
                    InteractiveObjectDefinition=obj("InteractiveObjectDefinition", prefix+name))
        inv = gear(self.pc, 1)
        inv._path_name = lambda: f"World.Weapon_{uid}"
        pickup = obj("WillowPickup", f"World.Pickup_{uid}", Base=chest, Inventory=inv,
                     bDeleteMe=False, bIsPickupAttachedToSomething=True, InventoryRarityLevel=1,
                     bCostsToPickUp=False, bIsMissionItem=False, bIsMissionDirector=False,
                     WorldInfo=self.pc.WorldInfo, PickedUpByActor=None,
                     DestroyPickupParticles=Mock(), SpawnPickupParticles=Mock())
        inv.Base = pickup
        return pickup

    def test_white_door_weapon_and_cooler_actually_change_once(self):
        for i, name in enumerate(("Toilet", "Bandit_Cooler", "DahlWeaponChest", "TreasureChest")):
            with self.subTest(container=name):
                router = runtime.Drops(self.sdk, lambda: (self.cfg, self.pc))
                pickup = self.attached(name, i)
                replacement = gear(self.pc, 4, level=83)
                with patch.object(router.roller, "_replacement",
                                  return_value=replacement.DefinitionData) as choose:
                    router.attached(pickup)
                    router.attached(pickup)
                    choose.assert_called_once()
                self.assertIs(pickup.Inventory.DefinitionData, replacement.DefinitionData)
                self.assertEqual(pickup.Inventory.GetRarityLevel(), 4)
                self.assertEqual(pickup.InventoryRarityLevel, 4)
                pickup.SpawnPickupParticles.assert_called_once()
                pickup.DestroyPickupParticles.assert_called_once()

    def test_attached_native_fallback_only_for_new_pickups(self):
        self.pc.WorldInfo = obj("WorldInfo", "SouthernShelf.WorldInfo")
        pickup = self.attached(uid=1)
        new = self.attached(uid=2)
        pickups = [pickup]
        self.pc.GetWillowGlobals = lambda: NS(PickupList=pickups)
        router = runtime.Drops(self.sdk, lambda: (self.cfg, self.pc))
        with patch.object(router.roller, "_replacement", return_value=gear(self.pc, 3, level=83).DefinitionData), \
                patch.object(runtime.time, "monotonic", return_value=100) as clock:
            router.scan_attached(self.pc, self.pc.WorldInfo)
            pickups.append(new)
            clock.return_value += .4
            router.scan_attached(self.pc, self.pc.WorldInfo)
            clock.return_value += 6
            router.scan_attached(self.pc, self.pc.WorldInfo)
        pickup.Inventory.InitializeFromDefinitionData.assert_not_called()
        new.Inventory.InitializeFromDefinitionData.assert_called_once()
        self.assertEqual(new.InventoryRarityLevel, 3)

    def test_special_or_unowned_source_not_touched(self):
        router = runtime.Drops(self.sdk, lambda: (self.cfg, self.pc))
        excluded = [self.attached(name) for name in
                    ("TreasureChest_Golden", "MissionChest", "VendingMachine", "Unknown")]
        for name, value in (("bIsMissionDirector", True), ("bCostsToPickUp", True),
                            ("bIsMissionItem", True), ("bIsPickupAttachedToSomething", False),
                            ("PickedUpByActor", self.pc.Pawn), ("Base", None)):
            pickup = self.attached()
            setattr(pickup, name, value)
            excluded.append(pickup)
        owned = self.attached()
        owned.Inventory.Owner = self.pc.Pawn
        excluded.append(owned)
        with patch.object(router.roller, "apply") as apply:
            for pickup in excluded:
                router.attached(pickup)
                pickup.SpawnPickupParticles.assert_not_called()
            apply.assert_not_called()

    def test_no_fake_recolour_or_double_roll_after_early_generation(self):
        router = runtime.Drops(self.sdk, lambda: (self.cfg, self.pc))
        pickup = self.attached()
        with patch.object(router.roller, "_replacement", return_value=gear(self.pc, 5, level=83).DefinitionData) as choose:
            router.enter(pickup.Base)
            router.visit(pickup.Inventory)
            router.leave()
            router.attached(pickup)
            choose.assert_called_once()
            self.assertEqual(pickup.InventoryRarityLevel, 5)
        unchanged = self.attached(uid=2)
        with patch.object(router.roller, "_replacement", return_value=None):
            router.attached(unchanged)
            self.assertEqual(unchanged.InventoryRarityLevel, 1)
            unchanged.SpawnPickupParticles.assert_not_called()

    def test_raw_rarity_works_during_attachment(self):
        inv = gear(self.pc, 1)
        inv.GetRarityLevel = lambda: 0
        inv.RarityLevel = 1
        self.assertEqual(runtime._quality(inv), 1)
        for quality in range(506, 517):
            self.assertIn(quality, runtime._RARE)

    def test_only_new_unowned_attached_low_after_valid_roll_may_be_filtered(self):
        router = runtime.Drops(self.sdk, lambda: (self.cfg, self.pc))
        pickup = self.attached()
        pickup.Behavior_Destroy = Mock()
        with patch.object(router.roller, "_available", return_value=[SPECIALS[0]]), \
                patch.object(router.roller, "_lookup", return_value=object()), \
                patch.object(router.roller, "_generate", side_effect=TypeError) as generate:
            router.attached(pickup, fresh=True)
            pickup.Behavior_Destroy.assert_not_called()
            generate.side_effect = None
            generate.return_value = [gear(self.pc, 2)]
            router.attached(pickup)
            pickup.Behavior_Destroy.assert_not_called()
            router.attached(pickup, fresh=True)
            pickup.Behavior_Destroy.assert_called_once()

    def test_fixed_only_preserves_gear_identity(self):
        for cls in ("WillowWeapon","WillowGrenadeMod","WillowClassMod","WillowArtifact","WillowShield"):
            inv=gear(self.pc,2,code=cls)
            balance=inv.DefinitionData.BalanceDefinition
            result=self.roller.apply(inv,self.pc,rules.Settings(enabled=True,level=50),"enemy")
            self.assertEqual(result,"changed")
            self.assertEqual(inv.DefinitionData.ManufacturerGradeIndex,50)
            self.assertEqual(inv.DefinitionData.GameStage,50)
            self.assertIs(inv.DefinitionData.BalanceDefinition,balance)
            self.assertEqual(inv.DefinitionData.UniqueId,10)
        self.sdk.find_class.assert_not_called()

    def test_blue_and_specials_can_appear_from_both_sources(self):
        for quality in (3,4,5,6,500,501,506):
            for source in ("enemy","chest"):
                with self.subTest(quality=quality,source=source):
                    inv=gear(self.pc)
                    candidate=gear(self.pc,quality)
                    with patch.object(self.roller,"_available",return_value=[SPECIALS[0]]), \
                         patch.object(self.roller,"_lookup",return_value=object()), \
                         patch.object(self.roller,"_generate",return_value=[candidate]):
                        result=self.roller.apply(inv,self.pc,self.cfg,source)
                    self.assertEqual(result,"changed")
                    self.assertEqual(inv.GetRarityLevel(),quality)
                    self.assertEqual(runtime._level(inv),83)
                    candidate.Destroy.assert_called_once()
                    inv.Destroy.assert_not_called()

    def test_all_seven_effervescent_weapons_from_enemies_and_chests(self):
        rainbow = [item for item in SPECIALS if item.tier == "effervescent"]
        self.assertEqual(len(rainbow), 12)
        weapons = [item for item in rainbow if item.kind == "weapon"]
        self.assertEqual({item.name for item in weapons}, {
            "Hot Mama", "Infection Cleaner", "Nirvana", "Peak Opener",
            "Toothpick", "Unicornsplosion", "World Burn",
        })
        for item in weapons:
            for source in ("enemy", "chest"):
                with self.subTest(weapon=item.name, source=source):
                    drop = gear(self.pc, quality=1)
                    candidate = gear(self.pc, quality=506)
                    balance = obj(item.cls, item.path, DlcItemSet=NS(CanUse=lambda pc: pc is self.pc),
                                  BaseDefinition=None)
                    candidate.DefinitionData.BalanceDefinition = balance
                    self.sdk.find_object.return_value = balance
                    pool = self.sdk.find_class.return_value.ClassDefaultObject
                    spawn = pool.SpawnBalancedInventoryFromInventoryBalanceDefinition
                    spawn.return_value = (True, [candidate])
                    self.roller.close()
                    with patch.object(runtime, "SPECIALS", (item,)), patch.object(runtime, "POOLS", ()):
                        self.assertEqual(self.roller.apply(drop, self.pc, self.cfg, source), "changed")
                    spawn.assert_called_with(balance, 1, 83, 0, self.pc, [])
                    self.assertIs(drop.DefinitionData.BalanceDefinition, balance)
                    self.assertEqual(drop.GetRarityLevel(), 506)
                    candidate.Destroy.assert_called_once()
                    drop.Destroy.assert_not_called()

    def test_dlc_denial_rejected_before_roll(self):
        definition=obj("WeaponBalanceDefinition",SPECIALS[0].path,
                       DlcItemSet=NS(CanUse=lambda pc:False),BaseDefinition=None)
        self.sdk.find_object.return_value=definition
        self.assertIsNone(self.roller._lookup(SPECIALS[0],self.pc))

    def test_missing_dlc_or_low_roll_never_substituted(self):
        for quality,allowed in [(3,False),(1,True),(2,True),(502,True)]:
            inv=gear(self.pc)
            with patch.object(self.roller,"_available",return_value=[SPECIALS[0]]), \
                 patch.object(self.roller,"_lookup",return_value=object()), \
                 patch.object(self.roller,"_generate",return_value=[gear(self.pc,quality,visible=allowed)]):
                self.assertEqual(self.roller.apply(inv,self.pc,self.cfg,"chest"),"low")
            inv.InitializeFromDefinitionData.assert_not_called()

    def test_mission_owner_and_resource_guards(self):
        for field,value in [("Owner",self.pc.Pawn),("bDeleteMe",True),("IsMissionWeapon",lambda:True),
                            ("MissionDenyPickup",lambda:True),("Class",NS(Name="WillowUsableItem"))]:
            inv=gear(self.pc)
            setattr(inv,field,value)
            self.assertEqual(self.roller.apply(inv,self.pc,self.cfg,"enemy"),"skip")
            inv.InitializeFromDefinitionData.assert_not_called()

    def test_only_new_unprotected_low_drop_is_filtered(self):
        inv=gear(self.pc)
        pickup=NS(bIsMissionItem=False,bIsMissionDirector=False,bCostsToPickUp=False,bDeleteMe=False,
                  Inventory=inv,PickedUpByActor=None,Behavior_Destroy=Mock())
        router=runtime.Drops(self.sdk,lambda:(self.cfg,self.pc))
        router.stack.append("chest")
        with patch.object(router.roller,"_available",return_value=[]):
            router.visit(inv,pickup)
        pickup.bIsMissionItem=True
        router.finish_pickup(pickup,inv)
        pickup.Behavior_Destroy.assert_not_called()
        pickup.bIsMissionItem=False
        router.finish_pickup(pickup,inv)
        pickup.Behavior_Destroy.assert_called_once()

    def test_nested_spawn_only_once_and_disabled_source(self):
        cfg=rules.Settings(enabled=True,level=65,chests=False)
        router=runtime.Drops(self.sdk,lambda:(cfg,self.pc))
        inv=gear(self.pc)
        router.enter(obj("WillowAIPawn",WorldInfo=self.pc.WorldInfo,IsEnemy=lambda _:True))
        router.enter(None)
        router.visit(inv)
        router.leave()
        router.visit(inv)
        router.leave()
        router.visit(inv)
        inv.InitializeFromDefinitionData.assert_called_once()
        self.assertEqual(router.seen,{})
        self.assertFalse(router.stack)
