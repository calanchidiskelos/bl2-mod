"""Offline catalogue simulations only. The live game uses gear_pools and its own RNG."""
from dataclasses import dataclass

TIERS = {"blue": 50, "purple": 32, "legendary": 12,
         "pearlescent": 2, "seraph": 3, "effervescent": 1}
KINDS = ("weapon", "shield", "grenade", "classmod", "relic")


@dataclass(frozen=True)
class Settings:
    enabled: bool = False
    level: int = 80
    op: int = 0
    randomize: bool = False
    enemies: bool = True
    chests: bool = True
    collect: bool = False

    def __post_init__(self):
        if any(type(x) is not bool for x in
               (self.enabled, self.randomize, self.enemies, self.chests, self.collect)):
            raise ValueError("Interruttore non valido")
        if type(self.level) is not int or not 0 <= self.level <= 80:
            raise ValueError("Livello non valido")
        if type(self.op) is not int or not 0 <= self.op <= 10 or (self.op and self.level != 80):
            raise ValueError("OP richiede il livello 80")
        if self.enabled and not self.collect and not ((self.chests or self.enemies)
                                                     and (self.level or self.randomize)):
            raise ValueError("Nessuna modifica selezionata")

    def applies(self, source):
        return bool(self.enabled and (self.randomize or self.level) and
                    ((source == "enemy" and self.enemies) or (source == "chest" and self.chests)))

    def stage(self, original):
        return self.level + self.op if self.level else original


def draw(entries, rng):
    """Choose tier before item. Missing tiers redistribute their share proportionally.

    Within an ordinary tier, give standard pools and dedicated items separate
    draws, so adding a DLC cannot crowd normal drops out of the rotation.
    """
    groups = {}
    for entry in entries:
        groups.setdefault(entry.tier, []).append(entry)
    tiers = [tier for tier in TIERS if tier in groups]
    if not tiers:
        return None
    tier = rng.choices(tiers, [TIERS[x] for x in tiers], k=1)[0]
    options = groups[tier]
    common = [x for x in options if x.cls == "ItemPoolDefinition" and x.source == "base"]
    dedicated = [x for x in options if x not in common]
    if common and dedicated:
        options = common if rng.random() < .80 else dedicated
    return rng.choice(options)
