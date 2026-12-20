"""Entry point for BL2 Mod - Nemici. The setting is off on first launch."""
from mods_base import ENGINE, Game, CoopSupport, build_mod, get_pc
from . import mob_runtime, mod_config
from .mob_rules import Settings

_config = mod_config.Config("mobs", Settings)


def _active():
    settings = _config.tick()
    if (settings.enabled and settings.multiplier > 1 and
            mod_config.solo(ENGINE, get_pc) is not None):
        return settings
    return None


def _disable():
    try:
        mob_runtime.close()
    finally:
        _config.close()


mod = build_mod(
    name="BL2 Mod - Nemici", author="BL2 Mod", version="0.1.0",
    description="Rinforzi per soli gruppi comuni. Impostazioni dal pannello BL2 Mod.",
    supported_games=Game.BL2, coop_support=CoopSupport.HostOnly,
    hooks=mob_runtime.make_hooks(_active), on_disable=_disable, auto_enable=True,
)
if not mod.is_enabled and mod.settings_file and not mod.settings_file.exists():
    mod.enable()
