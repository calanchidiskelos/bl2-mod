"""Optional nearby BL2 consumable pickup. Call only in the verified solo session."""
from math import isfinite
from time import monotonic


RADIUS = 300
_INTERVAL = 0.25
_SCAN = 64
_ATTEMPTS = 6
_ERIDIUM = frozenset({"gd_currency.a_item.eridiumstick", "gd_currency.a_item.eridiumbar"})
_ERRORS = (AttributeError, IndexError, ReferenceError, RuntimeError, TypeError, ValueError)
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


def _eligible(pc, pawn, world, pickup, report=None):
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
    definition = inventory.DefinitionData.ItemDefinition
    path = definition._path_name().casefold()
    if path not in _ALLOWED and hasattr(definition, "GetFullDefinitionName"):
        path = str(definition.GetFullDefinitionName()).rsplit(" ", 1)[-1].casefold()
    if path not in _ALLOWED or (path in _HEALTH and pawn.GetHealth() >= pawn.GetMaxHealth()):
        return False
    eridium = path in _ERIDIUM
    if inventory.MissionDenyPickup():
        if eridium and report:
            report("Eridio · raccolta bloccata dalla missione")
        return False
    # Currency does not occupy a backpack slot. Let BL2's own pickup action
    # decide whether it can be credited. Never adjust currency or remove it.
    if not eridium and (not pickup.Pickupable_IsEnabled() or pickup.DenyPickupAttempt(pc)
                        or not pc.HasRoomInInventoryFor(pickup)):
        return False
    # A trace from the centre of the pawn may hit the rim of an open chest.
    if not pawn.FastTrace(pos, origin):
        eye = getattr(pc, "CalcViewActorLocation", None)
        if (eye is None or not (eye.X-origin.X)**2+(eye.Y-origin.Y)**2+(eye.Z-origin.Z)**2 <= 200**2
                or not pawn.FastTrace(pos, eye)):
            if eridium and report:
                report("Eridio · visuale ostruita")
            return False
    return path


class Collector:
    """Scan a rotating portion of the current level. Never hold actors between ticks."""

    def __init__(self):
        self._reported = set()
        self.close()

    def report(self, event):
        if event not in self._reported:
            self._reported.add(event)
            print("[Bottino] " + event)

    def close(self):
        self._next = 0.0
        self._offset = 0
        self._attempts = {}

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
                self._attempts.clear()
                return
            self.report("Raccolta · lista degli oggetti disponibile")
            # BL2 removes a successful pickup from this array immediately.
            start = self._offset % size
            batch = [live[(start + i) % size] for i in range(min(size, _SCAN))]
        except _ERRORS as exc:
            self.report("Lettura risorse · " + type(exc).__name__)
            return  # Map load, deleted actor or controller swap.
        self._attempts = {key: retry for key, retry in self._attempts.items() if retry > now}
        attempted = 0
        for i, pickup in enumerate(batch):
            self._offset = (start + i + 1) % size
            try:
                path = _eligible(pc, pawn, world, pickup, self.report)
                if not path:
                    continue
                if path in _ERIDIUM:
                    key = pickup._path_name()
                    if key in self._attempts:
                        continue
                    self._attempts[key] = now + 2.
                attempted += 1
                pc.PickupPickupable(pickup, False)
                if path in _ERIDIUM:
                    self.report("Eridio · richiesta di raccolta inviata al gioco")
            except _ERRORS as exc:
                self.report("Raccolta risorse · " + type(exc).__name__)
            if attempted >= _ATTEMPTS:
                break
