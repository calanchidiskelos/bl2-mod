"""BL2 Mod - Bottino. Hooks only act on newly produced loot, not on saves."""
from time import monotonic

import unrealsdk as sdk
from mods_base import ENGINE, Game, CoopSupport, build_mod, get_pc, hook
from unrealsdk.hooks import Type
from . import mod_config
from .loot_rules import Settings
from .loot_collect import Collector
from .loot_runtime import Drops

_config = mod_config.Config("loot", Settings)
_collector = Collector()
_failures = set()
_last_player_tick = 0.


def _context():
    settings = _config.tick()
    if not settings.enabled or not (settings.level or settings.randomize):
        return None
    local = mod_config.solo(ENGINE, get_pc)
    return (settings, local[0]) if local else None


_drops = Drops(sdk, _context)
_hooks = []


def _register(target, phase, handler):
    # Unique identifiers even for closures that share a Python qualified name.
    name = f"bl2_mod_loot.{len(_hooks)}"

    def run(caller, args, _ret, _func):
        try:
            handler(caller, args)
        except Exception as exc:
            code = (target, type(exc).__name__)
            if code not in _failures:
                _failures.add(code)
                print(f"[Bottino] {code[0]} - {code[1]}")
        # Always leave the original return value and out parameters intact.
        return None

    _hooks.append(hook(target, phase, hook_identifier=name)(run))


def _update(caller=None):
    settings = _config.tick()
    chests = settings.applies("chest")
    if not chests:
        _drops.forget_pickups()
    if not settings.enabled or not settings.collect:
        _collector.close()
        if not chests:
            return
    local = mod_config.solo(ENGINE, get_pc)
    if not local:
        _drops.forget_pickups()
        return
    if caller is not None and caller != local[0]:
        return
    _drops.roller.report("Partita in singolo riconosciuta")
    if settings.collect:
        _collector.tick(*local)
    if chests and not _drops.stack and not _drops.roller.busy:
        _drops.scan_attached(*local)


def _player_tick(caller, _args):
    global _last_player_tick
    _last_player_tick = monotonic()
    _update(caller)


def _tick(_caller, _args):
    # Keep the panel responsive at the menu and while the player is paused.
    _config.tick()
    if monotonic() - _last_player_tick > 1:
        _update()


def _scope(target, mode):
    def begin(caller, args):
        actor = caller if mode in ("enemy", "chest") else getattr(args, "ContextObject", None)
        _drops.enter(actor)
        if mode == "place" and _drops.stack[-1]:
            for entry in args.SpawnedLoot:
                _drops.visit(entry.Inv)

    def end(_caller, args):
        try:
            if mode == "chest" and _drops.stack and _drops.stack[-1]:
                for item in args.SpawnedLoot:
                    _drops.visit(item.Inv)
        finally:
            _drops.leave()

    _register("WillowGame." + target, Type.PRE, begin)
    _register("WillowGame." + target, Type.POST_UNCONDITIONAL, end)


def _drop_item(caller, _args):
    if _drops.stack and _drops.stack[-1]:
        _drops.visit(caller)


def _pickup(caller, args):
    _drops.visit(args.InInv, caller, args.InInstigator)


def _after_pickup(caller, args):
    _drops.finish_pickup(caller, args.InInv)


def _attached(caller, _args):
    _drops.attached(caller)


def _disable():
    _collector.close()
    _config.close()
    _drops.reset()
    _failures.clear()


_register("WillowGame.WillowGameViewportClient:Tick", Type.POST, _tick)
_register("WillowGame.WillowPlayerController:PlayerTick", Type.POST, _player_tick)
for _key in ("WillowAIPawn:Died", "WillowPawn:DropLootOnDeath"):
    _scope(_key, "enemy")
for _key in ("WillowInteractiveObject:GetDroppedLoot", "WillowInteractiveObject:GetAttachedLoot"):
    _scope(_key, "chest")
for _key in ("Behavior_AttachItems", "Behavior_SpawnItems", "Behavior_SpawnLoot", "Behavior_DropItems"):
    _scope(_key + ":ApplyBehaviorToContext", "behavior")
for _key in ("Behavior_SpawnLoot", "Behavior_SpawnLootAroundPoint", "Behavior_SpawnLootAtPoints"):
    _scope(_key + ":PlaceSpawnedItems", "place")
for _key in ("Engine.WillowInventory:CreatePickup", "Engine.WillowInventory:GetPickup",
             "WillowGame.WillowGrenadeMod:GetPickup",
             "WillowGame.WillowWeapon:DropFrom", "WillowGame.WillowItem:DropFrom"):
    _register(_key, Type.PRE, _drop_item)
_register("WillowGame.WillowPickup:InitializeFromInventory", Type.PRE, _pickup)
_register("WillowGame.WillowPickup:InitializeFromInventory", Type.POST, _after_pickup)
_register("WillowGame.WillowPickup:AttachPickupToWorldBody", Type.POST, _attached)

mod = build_mod(
    name="BL2 Mod - Bottino", author="BL2 Mod", version="0.1.1",
    description="Livello, bottino casuale e raccolta risorse. Impostazioni dal pannello BL2 Mod.",
    supported_games=Game.BL2, coop_support=CoopSupport.HostOnly,
    hooks=_hooks, on_disable=_disable, auto_enable=True,
)
if not mod.is_enabled and mod.settings_file and not mod.settings_file.exists():
    mod.enable()
