"""Optional nearby BL2 consumable pickup. Call only in the verified solo session."""
from math import isfinite
from time import monotonic


RADIUS = 300
_INTERVAL = 0.25
_SCAN = 64
_ATTEMPTS = 6
_AMMO_TYPES = (
    "Assault_Rifle_Bullets", "Grenade_Protean", "Patrol_SMG_Clip",
    "Repeater_Pistol_Clip", "Shotgun_Shells", "Rocket_Launcher",
    "Sniper_Rifle_Cartridges",
)
_HEALTH = frozenset({
    "gd_buffdrinks.a_item.buffdrink_healingregen",
    "gd_buffdrinks.a_item.buffdrink_healinginstant",
})
_ALLOWED = _HEALTH | frozenset(path.casefold() for path in (
    *(f"GD_Ammodrops.Pickups.AmmoDrop_{name}" for name in _AMMO_TYPES),
    *(f"GD_Ammodrops.Pickups_BossOnly.AmmoDropBoss_{name}" for name in _AMMO_TYPES),
    *(f"GD_Currency.A_Item.{name}" for name in
      ("Currency", "Currency_Big", "Currency_Crystal", "EridiumStick", "EridiumBar")),
    *(f"GD_{pack}_SeraphCrystal.UsableItems.Pickup_SeraphCrystal"
      for pack in ("Orchid", "Iris", "Sage", "Aster")),
    "GD_Iris_TorgueToken.UsableItems.Pickup_TorgueToken",
))


def _eligible(pc, pawn, world, pickup):
    if (pickup is None or pickup.bDeleteMe or pickup.WorldInfo != world
            or pickup.bHidden or not pickup.bPickupable or pickup.PickedUpByActor is not None
            or pickup.bIsMissionItem or pickup.bIsMissionDirector or pickup.bCostsToPickUp):
        return False
    pos, origin = pickup.Location, pawn.Location
    distance2 = (pos.X-origin.X)**2 + (pos.Y-origin.Y)**2 + (pos.Z-origin.Z)**2
    if not isfinite(distance2) or distance2 > RADIUS ** 2:
        return False
    inventory = pickup.Inventory
    if inventory is None or str(inventory.Class.Name) != "WillowUsableItem":
        return False
    path = inventory.DefinitionData.ItemDefinition._path_name().casefold()
    if path not in _ALLOWED or (path in _HEALTH and pawn.GetHealth() >= pawn.GetMaxHealth()):
        return False
    # Keep normal gameplay restrictions. No direct currency/health edits, no
    # destruction of rejected pickups and no changes to shared definitions.
    return (pickup.Pickupable_IsEnabled() and not pickup.DenyPickupAttempt(pc)
            and not inventory.MissionDenyPickup() and pc.HasRoomInInventoryFor(pickup)
            and pawn.FastTrace(pos, origin))


class Collector:
    """Scan a rotating portion of the current level. Never hold actors between ticks."""

    def __init__(self):
        self.close()

    def close(self):
        self._next = 0.0
        self._offset = 0

    def tick(self, pc, world):
        now = monotonic()
        if now < self._next:
            return
        self._next = now + _INTERVAL
        try:
            pawn = pc.Pawn
            if (pawn is None or pc.IsPaused() or pawn.bDeleteMe or pawn.WorldInfo != world
                    or str(pawn.Class.Name) != "WillowPlayerPawn" or pawn.InjuredState
                    or pawn.GetHealth() <= 0):
                return
            live = pc.GetWillowGlobals().PickupList
            size = len(live)
            if not size:
                self._offset = 0
                return
            # BL2 removes a successful pickup from this array immediately.
            start = self._offset % size
            batch = [live[(start + i) % size] for i in range(min(size, _SCAN))]
        except (AttributeError, IndexError, ReferenceError, RuntimeError, TypeError, ValueError):
            return  # Map load, deleted actor or controller swap.
        attempted = 0
        for i, pickup in enumerate(batch):
            self._offset = (start + i + 1) % size
            try:
                if not _eligible(pc, pawn, world, pickup):
                    continue
                attempted += 1
                pc.PickupPickupable(pickup, False)
            except (AttributeError, IndexError, ReferenceError, RuntimeError, TypeError, ValueError):
                pass  # The game may have already picked it up on contact.
            if attempted >= _ATTEMPTS:
                break
