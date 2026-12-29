"""Exercise the portable driver contract against inert Python objects only."""
from collections import Counter
from importlib import import_module
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

app = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(app))
# Keep the generated version stub separate from the normal gameplay imports.
package = ModuleType("_inventory_test")
package.__path__ = [str(app / "ingame")]
with patch.dict(sys.modules, {package.__name__: package, "_inventory_test.version": SimpleNamespace(VERSION="test")}):
    diagnostic = import_module("_inventory_test.diagnostic")

Phase = diagnostic.Phase
PRE, POST, ALWAYS = Phase.PRE, Phase.POST, Phase.POST_UNCONDITIONAL
_LIST = "WillowGame.WillowScrollingList:"
_TITLE = "WillowGame.WillowGFxMoviePressStart:"
_PICKUP = "WillowGame.WillowPlayerController:PickupPickupable"
_DAMAGE = "WillowGame.WillowAIPawn:TakeDamage"
_INTERACTIVE = "WillowGame.WillowInteractiveObject:"


class Driver:
    """No game objects, logger, loader or input source."""

    def __init__(self):
        self.routes = {}
        self.commands = {}
        self.watched = []
        self.forgotten = []
        self.emitted = []
        self.invoked = []
        self.released = []
        self.reject = None

    def watch(self, name, phase, ident, deliver):
        key = name, phase, ident
        if name == self.reject or key in self.routes:
            return False
        self.routes[key] = deliver
        self.watched.append(key)
        return True

    def forget(self, *key):
        del self.routes[key]
        self.forgotten.append(key)

    def claim(self, name, deliver):
        if name in self.commands:
            return False
        self.commands[name] = deliver
        return True

    def release(self, name):
        del self.commands[name]
        self.released.append(name)

    def emit(self, name, phase, obj, args):
        self.emitted.append((name, phase))
        for (event, when, _), deliver in self.routes.items():
            if event == name and when is phase:
                return deliver(obj, args)
        raise KeyError(name)

    def invoke(self, name, line, length):
        self.invoked.append((name, line, length))
        return self.commands[name](line, length)


class DriverInventoryTests(unittest.TestCase):
    def setUp(self):
        self.driver = Driver()
        self.monitor = self.enterContext(patch.object(diagnostic.server_frontend.TitleScreen, "advance",
                                                      side_effect=AssertionError("No live title interaction")))

    def tearDown(self):
        self.monitor.assert_not_called()
        self.assertFalse(self.driver.routes)
        self.assertFalse(self.driver.commands)
        self.assertEqual(self.driver.forgotten, self.driver.watched[::-1])

    def test_manifest_keeps_all_gameplay_and_paired_frontend_observers(self):
        rows = diagnostic.inventory()
        self.assertIsInstance(rows, tuple)
        self.assertEqual(rows, diagnostic.inventory())
        self.assertEqual(len(rows), 68)
        self.assertEqual(len(set(rows)), 68)
        self.assertEqual(len({name for name, _, _ in rows}), 58)
        self.assertEqual(Counter(p for _, p, _ in rows), {"PRE": 40, "POST": 18, "POST_UNCONDITIONAL": 10})
        self.assertTrue(all(type(name) is str and ":" in name and ident.startswith("bl2_mod.")
                            for name, _, ident in rows))
        self.assertEqual({(n, p) for n, p, _ in rows if n.startswith((_LIST, _TITLE))}, {
            (_LIST+"ClearListItems", "PRE"), (_LIST+"AddListItem", "PRE"),
            (_TITLE+"HandleInputKey_AtTitle", "PRE"), (_TITLE+"extContinue", "PRE"),
            (_TITLE+"OnClose", "PRE"), (_TITLE+"extBeginWait", "POST")})
        self.assertEqual([(p, ident) for n, p, ident in rows if n.endswith(":PostRender")],
                         [("POST", "bl2_mod._frame")])
        self.assertEqual([(p, ident) for n, p, ident in rows if n == _DAMAGE],
                         [("POST_UNCONDITIONAL", "bl2_mod._after_damage"), ("PRE", "bl2_mod._before_damage")])
        self.assertEqual([p for n, p, _ in rows if n == _INTERACTIVE+"UseObject"], ["PRE"])
        self.assertNotIn("bl2", {name for name, _, _ in rows})
        self.assertNotIn("host.roster", {name for name, _, _ in rows})

    def test_all_unconditional_cleanup_handlers_have_a_matching_pre(self):
        rows = diagnostic.inventory()
        paired = {n for n, p, _ in rows if p == "POST_UNCONDITIONAL"}
        self.assertEqual(paired, {
            _PICKUP, _DAMAGE, "WillowGame.WillowPlayerController:CloneAndGiveToCoopPawns",
            "WillowGame.WillowVendingMachine:GenerateInventory","WillowGame.WillowVendingMachine:ResetInventory",
            _INTERACTIVE+"SetGameStage",
            "WillowGame.WillowPawn:DropLootOnDeath", "WillowGame.WillowGameInfo:TravelCountdown",
            "WillowGame.WillowGameInfo:CheckMapChangeConditions", "WillowGame.WillowGameInfo:InitiateTravel"})
        for name in paired:
            self.assertEqual({p for n, p, _ in rows if n == name}, {"PRE", "POST_UNCONDITIONAL"})

    def test_named_gameplay_targets_cannot_be_silently_replaced_at_equal_count(self):
        expected = {
            "WillowGame.WillowGameViewportClient": "PostRender InputKey InputAxis",
            "WillowGame.WillowUIInteraction": "InputAxis InputKey",
            "WillowGame.FrontendGFxMovie": "SharedHandleInputKey",
            "WillowGame.StatusMenuExGFxMovie": "HandleMapInputKey",
            "WillowGame.FastTravelStationGFxMovie": "extActivate",
            "Engine.PlayerController": "PlayerTick ServerSay ServerTeamSay ServerMove DualServerMove",
            "WillowGame.WillowVendingMachine": "GenerateInventory ResetInventory PlayerBuyItem",
            "WillowGame.WillowInteractiveObject": "UseObject SetGameStage",
            "Engine.GameInfo": "Broadcast BroadcastTeam",
            "Engine.BroadcastHandler": "BroadcastText",
            "WillowGame.WillowPlayerController": (
                "HandleBadassSkillActivation SetBadassSkillDisabled ServerSetBadassSkillDisabled "
                "SetBadassRewardsEarned ServerSetBadassRewardsEarned ServerAwardBadassReward "
                "ServerUnpackBadassRewardsEarned TeamMessage ServerInitClientFlags "
                "PickupPickupable CloneAndGiveToCoopPawns GetCoopPawns ShortServerMove ServerPerformReload"),
            "WillowGame.WillowPlayerPawn": "SetupPlayerInjuredState SetInjuredState ClearPlayerInjuredState KilledEnemy WeaponChanged",
            "WillowGame.WillowWeapon": "TimeWeaponReload",
            "WillowGame.TextChatGFxMovie": "AddChatMessage",
            "WillowGame.WillowAIPawn": "PostBeginPlay Died TakeDamage",
            "WillowGame.WillowGameInfo": "CheckMapChangeConditions InitiateTravel TravelCountdown Killed",
            "WillowGame.WillowCoopGameInfo": "PostLogin",
            "WillowGame.WillowPawn": "DropLootOnDeath SetSecondWindReason",
        }
        self.assertEqual({name for name, _, _ in diagnostic.inventory() if not name.startswith((_TITLE, _LIST))},
                         {owner+":"+method for owner, methods in expected.items() for method in methods.split()})

    def test_driver_registers_manifest_exercises_all_phases_and_releases_everything(self):
        result = diagnostic.driver_test(self.driver)
        self.assertEqual(json.loads(json.dumps(result)), dict(handlers=68, events=58, commands=1,
                                                               pre=40, post=18, post_unconditional=10))
        self.assertEqual(tuple((n, p.name, i) for n, p, i in self.driver.watched), diagnostic.inventory())
        self.assertEqual(self.driver.invoked, [("bl2", "bl2 stato", 3)])
        self.assertEqual(self.driver.released, ["bl2"])
        self.assertEqual({p for _, p in self.driver.emitted}, {PRE, POST, ALWAYS})
        self.assertEqual([p for n, p in self.driver.emitted if n == _PICKUP], [PRE, ALWAYS])
        self.assertEqual([p for n, p in self.driver.emitted if n == _DAMAGE], [PRE, ALWAYS])
        self.assertEqual(self.driver.emitted.count(("WillowGame.FrontendGFxMovie:SharedHandleInputKey", PRE)), 3)
        for name in ("ServerSay", "ServerTeamSay"):
            self.assertIn(("Engine.PlayerController:"+name, PRE), self.driver.emitted)
        self.assertIn(("WillowGame.WillowAIPawn:PostBeginPlay", POST), self.driver.emitted)

    def test_legacy_replay_keeps_its_original_scope(self):
        result = diagnostic.self_test()
        self.assertEqual(result["handlers"], 62)
        self.assertEqual(result["simulated"], ["ServerSay", "ServerTeamSay", "F8", "PostBeginPlay", "TakeDamage"])
        self.assertEqual(result["preset"], list(diagnostic._PLAN))

    def test_damage_callbacks_pass_through_when_monitor_is_inactive(self):
        with diagnostic._session(self.driver) as session:
            self.assertTrue(session.ui.damage_available)
            self.assertIsNone(session.ui._frames.start)
            self.assertIsNone(self.driver.emit(_DAMAGE, PRE, None, None))
            self.assertIsNone(self.driver.emit(_DAMAGE, ALWAYS, None, None))

    def test_missing_required_optional_and_monitor_handlers_fail_with_cleanup(self):
        for name in ("Engine.PlayerController:PlayerTick", "WillowGame.WillowGameViewportClient:InputAxis",
                     _LIST+"AddListItem", _TITLE+"extBeginWait", _DAMAGE):
            with self.subTest(event=name):
                self.driver = Driver()
                self.driver.reject = name
                with self.assertRaises(RuntimeError):
                    diagnostic.driver_test(self.driver)
                self.assertFalse(self.driver.routes)
                self.assertFalse(self.driver.commands)
                self.assertEqual(self.driver.forgotten, self.driver.watched[::-1])

    def test_dropped_messages_keys_unconditional_cleanup_and_command_are_detected(self):
        for skip in (("Engine.PlayerController:ServerSay", PRE),
                     ("WillowGame.WillowUIInteraction:InputKey", PRE),
                     ("WillowGame.WillowAIPawn:PostBeginPlay", POST), (_PICKUP, ALWAYS),
                     (_DAMAGE, PRE), (_DAMAGE, ALWAYS),
                     (_TITLE+"extBeginWait", POST), (_LIST+"ClearListItems", PRE), "bl2"):
            with self.subTest(skip=skip):
                self.driver = driver = Driver()
                emit = driver.emit
                driver.emit = lambda name, phase, *args: None if (name, phase) == skip else emit(name, phase, *args)
                if skip == "bl2":
                    driver.invoke = lambda *_: None
                with self.assertRaises(RuntimeError):
                    diagnostic.driver_test(driver)
                self.assertEqual(driver.released, ["bl2"])
                self.assertEqual(driver.forgotten, driver.watched[::-1])


if __name__ == "__main__":
    unittest.main()
