"""Server-only equipment selection during a standard cash vendor's native refill."""
from copy import copy
from random import choice

from . import shop_pools
from .session_tools import connections_ready


_ROOT = "GD_ItemPools_Shop."
_MODELS = (
    ("VendingMachine_Weapons_Definition","Items.Shoppool_Weapons_FlatChance",
     "WeaponPools.Shoppool_FeaturedItem_WeaponMachine",("weapon",)),
    ("InteractiveObj_VendingMachine_GrenadesAndAmmo","AmmoShop.VendingMachinePool_GrenadeMods",
     "AmmoShop.Shoppool_FeaturedItem_GrenadeMachine",("grenade",)),
    ("InteractiveObj_VendingMachine_HealthItems","HealthShop.HealthShop_Items",
     "HealthShop.HealthShop_FeaturedItem",("shield","classmod")),
)
_FAMILIES = ("AssaultRifles","Launchers","Pistols","Shotguns","SMG","SniperRifles")
_STOCK = (
    tuple((_ROOT+"WeaponPools.ShopPool_Weapons_"+family,"weapon",family) for family in _FAMILIES),
    tuple(("GD_Itempools.GrenadeModPools.Pool_GrenadeMods_"+tier,"grenade",None)
          for tier in ("01_Common","02_Uncommon")),
    tuple(("GD_Itempools."+prefix+tier,kind,None)
          for prefix,kind in (("ShieldPools.Pool_Shields_All_","shield"),("ClassModPools.Pool_ClassMod_","classmod"))
          for tier in ("01_Common","02_Uncommon")),
)
_LABELS = ("armi","granate","scudi e mod di classe")


def _require(ok):
    if not ok:
        raise ValueError


def _kind(vm,pc,rules):
    world = pc.WorldInfo
    if (vm.Class.Name!="WillowVendingMachine" or vm.bDeleteMe or vm.WorldInfo!=world
            or world.Game.Class.Name!="WillowCoopGameInfo" or pc.bReturningToMenu
            or not connections_ready(world,world.GRI.PRIArray)
            or rules[0]!=tuple(x._get_address() for x in (pc,pc.Pawn,world,world.CommittedPersistentLevel))
            or pc.PlayerReplicationInfo not in world.GRI.PRIArray
            or vm.FormOfCurrency!=0 or vm.FixedItemCost!=-1 or vm.FixedFeaturedItemCost!=-1
            or vm.InventoryConfigurationName!="Inventory" or vm.FeaturedItemConfigurationName!="FeaturedItem"):
        return None
    for i,(model,*_) in enumerate(_MODELS):
        if (vm.ShopType==i and vm.InteractiveObjectDefinition._path_name().casefold()==
                ("GD_Balance_Shopping.VendingMachines."+model).casefold()):
            return i


def _slots(vm,kind):
    # Address only the two verified attachments. Leave the health, ammo and
    # backpack upgrade slots, and all buyback and existing inventory, alone.
    found = {}
    _require(len(vm.Loot)==2)
    paths = dict(zip(("Inventory","FeaturedItem"),_MODELS[kind][1:3]))
    for i,config in enumerate(vm.Loot):
        key = config.ConfigurationName
        _require(key in paths and key not in found and 1<=len(config.ItemAttachments)<=32)
        for j,entry in enumerate(config.ItemAttachments):
            pool = entry.ItemPool
            if (pool is not None and pool.Class.Name=="ItemPoolDefinition"
                    and pool._path_name().casefold()==(_ROOT+paths[key]).casefold()):
                _require(key not in found and pool._get_address() and not pool.bShopsHaveInfiniteQuantity)
                found[key] = (i,j,pool)
    return found["Inventory"],found["FeaturedItem"]


def _stock(vm,sdk,kind,source):
    # Keep native quantity (including the random grenade count), relative
    # probabilities, and level gates. Never edit a shared ItemPoolDefinition.
    expected = _STOCK[kind]
    _require(len(source.BalancedItems)==len(expected))
    entries = []
    for original,(name,category,family) in zip(source.BalancedItems,expected):
        _require(original.InvBalanceDefinition is None
                 and original.ItmPoolDefinition.Class.Name=="ItemPoolDefinition"
                 and original.ItmPoolDefinition._path_name().casefold()==name.casefold())
        pool = shop_pools.choose(sdk,category,False,family=family)
        if pool is None and family:
            pool = shop_pools.choose(sdk,category,False)
        _require(pool is not None)
        entry = copy(original)
        _require(entry is not original)
        entry.ItmPoolDefinition = pool
        entries.append(entry)
    private = sdk.construct_object("ItemPoolDefinition",vm)
    _require(private is not None and private!=source and private.Class.Name=="ItemPoolDefinition"
             and private._get_address() and not private.BalancedItems)
    private.Quantity = copy(source.Quantity)
    private.MinGameStageRequirement = source.MinGameStageRequirement
    private.MaxGameStageRequirement = source.MaxGameStageRequirement
    private.bAutoReadyItems = source.bAutoReadyItems
    private.BalancedItems = entries
    _require(len(private.BalancedItems)==len(entries) and
             all(a.ItmPoolDefinition==b.ItmPoolDefinition for a,b in zip(private.BalancedItems,entries)))
    return private


def _get(vm,i,j):
    return vm.Loot[i].ItemAttachments[j]


class Vendors:
    """One frame per synchronous pre/post pair. No actor scans or refill requests."""
    def __init__(self):
        self._frames = []
        self._suspended = False
        self._reported = set()

    def _note(self,kind,text):
        if (kind,text) not in self._reported:
            self._reported.add((kind,text))
            return f"Distributori · {_LABELS[kind]} · {text}"

    def begin(self,vm,get_pc,sdk,rules):
        frame = []
        self._frames.append(frame)
        if self._suspended or not rules or len(self._frames)>1:
            return  # ResetInventory may call GenerateInventory itself.
        kind = None
        try:
            pc = get_pc()
            kind = _kind(vm,pc,rules)
            if kind is None:
                return
            stock,offer = _slots(vm,kind)
            _require(all(p._get_address() not in rules[3] for _,_,p in (stock,offer)))
            categories = _MODELS[kind][3]
            first = choice(categories)
            special = shop_pools.choose(sdk,first,True)
            if special is None and len(categories)>1:
                special = shop_pools.choose(sdk,next(k for k in categories if k!=first),True)
            try:
                private = _stock(vm,sdk,kind,stock[2])
            except Exception:
                # A build can decline a private pool while still supporting
                # a direct reference for its single featured item.
                private = None
            _require(private is not None or special is not None)
            _require(kind==_kind(vm,get_pc(),rules) and _slots(vm,kind)==(stock,offer))
            for (i,j,original),replacement in ((stock,private),(offer,special)):
                if replacement is None:
                    continue
                _require(_get(vm,i,j).ItemPool==original)
                frame.append((vm,i,j,original,replacement))
                _get(vm,i,j).ItemPool = replacement
                _require(_get(vm,i,j).ItemPool==replacement)
            if private is None:
                return self._note(kind,"offerta leggendaria, assortimento ordinario non verificato")
            return self._note(kind,"selezione blu o superiore e offerta leggendaria" if special is not None
                              else "selezione blu o superiore, offerta originale per tabella assente")
        except Exception:
            self._restore(frame)
            if self._suspended:
                return "Distributori · ripristino non confermato. Filtro sospeso."
            if kind is not None:
                return self._note(kind,"configurazione non verificata. Assortimento originale.")

    def _restore(self,frame):
        while frame:
            vm,i,j,original,replacement = frame.pop()
            try:
                if vm.bDeleteMe:
                    continue
                # A synchronous third-party change no longer belongs to us.
                if _get(vm,i,j).ItemPool==replacement:
                    _get(vm,i,j).ItemPool = original
                    _require(_get(vm,i,j).ItemPool==original)
            except Exception:
                self._suspended = True

    def end(self):
        if self._frames:
            active = not self._suspended
            self._restore(self._frames.pop())
            if active and self._suspended:
                return "Distributori · ripristino non confermato. Filtro sospeso."

    def close(self):
        while self._frames:
            self.end()
