"""Load the actual local .sdkmod archives with synthetic game objects."""
import importlib
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch, Mock
from weakref import ref

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "app"))
import game_install


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.hooks = {}
        self.world = NS(NetMode=2, GRI=NS(PRIArray=[object()]))
        pawn = NS(Class=NS(Name="WillowPlayerPawn"),WorldInfo=self.world,bDeleteMe=False)
        self.pc = NS(WorldInfo=self.world,bDeleteMe=False,Pawn=pawn,
                     PlayerReplicationInfo=self.world.GRI.PRIArray[0])
        engine = NS(GamePlayers=[NS(Actor=self.pc)], GetCurrentWorldInfo=lambda:self.world)

        def hook(target, phase=1, **kwargs):
            def bind(fn):
                self.hooks[target,phase] = fn
                return fn
            return bind

        self.build = Mock(return_value=NS(is_enabled=True))
        base = NS(ENGINE=engine, Game=NS(BL2=2), CoopSupport=NS(HostOnly=1),
                  get_pc=lambda **kw:self.pc, hook=hook, build_mod=self.build)
        hooks = NS(Type=NS(PRE=1,POST=2,POST_UNCONDITIONAL=3),Block=object())
        self.sdk = NS(find_all=Mock(return_value=[]),make_struct=lambda name,**kw:NS(**kw))
        self.enterContext(patch.dict(sys.modules, {"mods_base":base,"unrealsdk":self.sdk,
              "unrealsdk.unreal":NS(WeakPointer=ref),"unrealsdk.hooks":hooks}))

    def load(self, name):
        archive=Path(self.temp)/f"bl2_mod_{name}.sdkmod"
        archive.write_bytes(game_install.package(name))
        self.enterContext(patch.object(sys,"path",[str(archive)]+sys.path))
        mod=importlib.import_module(f"bl2_mod_{name}")
        self.addCleanup(mod._disable)
        self.assertEqual(len(self.build.call_args.kwargs["hooks"]),len(self.hooks))
        return mod

    def test_loot_context_and_unconditional_cleanup(self):
        mod=self.load("loot")
        target="WillowGame.WillowInteractiveObject:GetAttachedLoot"
        dispatch=lambda phase: self.hooks[target,phase](chest,args,None,None)
        chest=NS(Class=NS(Name="WillowInteractiveObject"),WorldInfo=self.world,
                 InteractiveObjectDefinition=NS(_path_name=lambda:"GD_Balance_Treasure.Chest"))
        fake=NS(_path_name=lambda:"Transient.NewItem_1")
        args=NS(SpawnedLoot=[NS(Inv=fake)])
        cfg=mod.Settings(enabled=True,level=34)
        with patch.object(mod._config,"tick",return_value=cfg), patch.object(
                mod._drops.roller,"apply",return_value="changed") as apply:
            dispatch(1)
            dispatch(3)
            self.assertEqual(apply.call_args.args,(fake,self.pc,cfg,"chest",None))
            self.assertFalse(mod._drops.stack)
            self.world.GRI.PRIArray.append(object())
            dispatch(1)
            dispatch(3)
            apply.assert_called_once()
            self.assertFalse(mod._drops.stack)
        self.assertFalse(mod._failures)

    def test_attach_behavior_enters_and_leaves_chest_scope(self):
        mod = self.load("loot")
        cfg = mod.Settings(enabled=True, randomize=True)
        definition = NS(_path_name=lambda:"GD_Balance_Treasure.InteractiveObjects.InteractiveObj_Toilet")
        chest = NS(Class=NS(Name="WillowInteractiveObject"), WorldInfo=self.world,
                   InteractiveObjectDefinition=definition)
        args = NS(ContextObject=chest)
        hook = "WillowGame.Behavior_AttachItems:ApplyBehaviorToContext"
        with patch.object(mod._config, "tick", return_value=cfg):
            self.hooks[hook, 1](None, args, None, None)
            self.assertEqual(mod._drops.stack, ["chest"])
            self.hooks[hook, 3](None, args, None, None)
        self.assertEqual(mod._drops.stack, [])
        self.assertIn(("WillowGame.WillowPickup:AttachPickupToWorldBody", 2), self.hooks)
        self.assertIn(("Engine.WillowInventory:CreatePickup", 1), self.hooks)
        self.assertFalse(mod._failures)

    def test_collect_only_at_local_player_tick_stops_on_coop(self):
        mod = self.load("loot")
        cfg = mod.Settings(enabled=True,level=0,collect=True)
        tick = self.hooks["WillowGame.WillowPlayerController:PlayerTick", 2]
        with patch.object(mod._config, "tick", return_value=cfg), patch.object(
                mod._collector, "tick") as collect:
            tick(self.pc, None, None, None)
            self.world.GRI.PRIArray.append(object())
            tick(self.pc, None, None, None)
            collect.assert_called_once_with(self.pc, self.world)
        self.assertFalse(mod._failures)

    def test_real_catalogue_calls_both_native_pool_methods(self):
        mod=self.load("loot")
        pool=NS(SpawnBalancedInventoryFromPool=Mock(return_value=(True,["standard"])),
                SpawnBalancedInventoryFromInventoryBalanceDefinition=Mock(return_value=(True,["unique"])))
        self.sdk.find_class=lambda name:NS(ClassDefaultObject=pool)
        generate=mod._drops.roller._generate
        self.assertEqual(generate(11,NS(cls="ItemPoolDefinition"),50,self.pc),("standard",))
        self.assertEqual(generate(22,NS(cls="WeaponBalanceDefinition"),50,self.pc),("unique",))
        self.assertEqual(pool.SpawnBalancedInventoryFromPool.call_args.args[:5],(11,50,0,self.pc,[]))
        pool.SpawnBalancedInventoryFromInventoryBalanceDefinition.assert_called_once_with(22,1,50,0,self.pc,[])

    def test_common_enemies_enabled_only_for_solo(self):
        mod=self.load("mobs")
        choice=mod.Settings(enabled=True, multiplier=3, randomize=True)
        with patch.object(mod._config,"tick",return_value=choice):
            self.assertEqual(mod._active(),choice)
            self.world.GRI.PRIArray.append(object())
            self.assertIsNone(mod._active())
        self.assertIn(("WillowGame.PopulationOpportunityDen:PostBeginPlay",2),self.hooks)
