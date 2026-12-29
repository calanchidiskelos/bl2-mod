"""Server-only equipment selection during a standard cash vendor's native refill."""
from copy import copy
from dataclasses import dataclass
from math import isfinite
from random import choice
from time import monotonic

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
_GEAR = (("WillowWeapon",),("WillowGrenadeMod",),("WillowShield","WillowClassMod"))
_MAX_SHOPS = 64


@dataclass
class _Pending:
    ref: object
    deadline: float
    stock: tuple | None = None
    attempts: int = 0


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


def _inventory(vm,kind):
    """Measure real merchandise, not the selected pools. Never count supplies or buybacks."""
    entries = vm.ShopInventory
    _require(0<len(entries)<=30)
    count = low = 0
    gap = False
    for item in entries:
        if item is None:
            gap = True
            continue
        _require(not gap)  # A hole before live stock may indicate a purchase.
        if item.Class.Name=="WillowUsableItem":
            continue
        _require(item.Class.Name in _GEAR[kind] and not item.bDeleteMe
                 and type(item.RarityLevel) is int and item.RarityLevel>0)
        count += 1
        low += item.RarityLevel<3
    offer = vm.FeaturedItem
    # A sold or not-yet-created featured item is never permission to refill.
    _require(count and offer is not None and not offer.bDeleteMe and offer.Class.Name in _GEAR[kind]
             and type(offer.RarityLevel) is int and offer.RarityLevel>0)
    return count,low,offer.RarityLevel


def _ready(pc,vm,user):
    # BL2 keeps buybacks on the player, outside ShopInventory. Also refuse
    # non-empty machine buybacks if another provider exposes such a list.
    if (pc.WorldInfo.NetMode!=2 or vm.bDeleteMe or getattr(vm,"BuyBackInventory",None)
            or pc.IsLoadingMoviePlaying() or pc.IsPaused()):
        return False
    found = user is None
    for pri in pc.WorldInfo.GRI.PRIArray:
        owner = pri.Owner
        if (pri.bDeleteMe or pri.bIsSaving or not pri.bSaveGameLoaded
                or owner is None or owner.bDeleteMe or owner.WorldInfo!=pc.WorldInfo
                or owner.bReturningToMenu or getattr(owner,"bIsShopping",False)
                or getattr(owner,"bIsTrading",False)
                or getattr(owner,"bUsingVendingMachine",False)
                or getattr(owner,"ActiveShop",None) is not None):
            return False
        # A backpack or ESC menu on another PC is not a shop. Require the
        # explicit shop indicators on builds where a menu is open.
        if ((pri.bGFxMenuOpen or getattr(owner,"CurrentThirdPersonMovie",None) is not None)
                and not all(hasattr(owner,k) for k in ("ActiveShop","bIsShopping","bUsingVendingMachine"))):
            return False
        if (user is not None and owner.Pawn is not None and user in (owner,owner.Pawn)
                and owner.Pawn.Controller==owner and not owner.Pawn.bDeleteMe):
            found = True
    return found


def _stamp(vm):
    value = vm.LastInventoryResetTime
    _require(type(value) in (float,int) and isfinite(value) and value>=0)
    return value


def _identity(vm):
    return (vm.FeaturedItem._get_address(),
            tuple(item._get_address() if item is not None else 0 for item in vm.ShopInventory))


class Vendors:
    """One frame per synchronous pair. Observe startup via weak refs, never scan actors."""
    def __init__(self):
        self._frames = []
        self._suspended = False
        self._reported = set()
        self._waiting = {}
        self._visited = {}
        self._next = 0.
        self._index = None
        self._seeds = {}
        self._zone = None

    def observe(self,index):
        """Consume each worker snapshot once, even across repeated status reports."""
        if index is None:
            self._seeds.clear()
            self._index = None
            return
        if (type(index) is not tuple or len(index)!=2 or type(index[1]) is not tuple
                or self._suspended or self._index==index):
            return
        session,rows = index
        self._index = index
        self._seeds = dict(rows[:_MAX_SHOPS])
        self._zone_for(session)

    def _zone_for(self,session):
        # Changing the host Pawn (revive) must never unlock old merchandise.
        zone = session[2:]
        if zone!=self._zone:
            self._zone = zone
            self._reported.clear()

    def _note(self,kind,text):
        if (kind,text) not in self._reported:
            self._reported.add((kind,text))
            return f"Distributori · {_LABELS[kind]} · {text}"

    def begin(self,vm,get_pc,sdk,rules,*,correcting=False):
        frame = []
        self._frames.append(frame)
        if self._suspended or len(self._frames)>1:
            return  # ResetInventory may call GenerateInventory itself.
        kind = None
        try:
            if not rules:
                return self._defer(vm,sdk)
            pc = get_pc()
            kind = _kind(vm,pc,rules)
            if kind is None:
                return self._defer(vm,sdk)
            self._zone_for(rules[0])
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
            if not correcting and (private is None or special is None):
                self._defer(vm,sdk)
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
                if not correcting:
                    self._defer(vm,sdk)
                return self._note(kind,"configurazione non verificata. Assortimento originale.")
            return self._defer(vm,sdk)

    def _defer(self,vm,sdk):
        # The map normally builds its shops before the host profile is ready.
        try:
            if (vm.Class.Name!="WillowVendingMachine" or vm.bDeleteMe or vm.FormOfCurrency!=0
                    or vm.ShopType not in (0,1,2)):
                return
            key = vm._get_address()
            current = self._waiting.get(key)
            if current is not None and current.ref()!=vm:
                del self._waiting[key]
            if key and key not in self._waiting and len(self._waiting)<_MAX_SHOPS:
                self._waiting[key] = _Pending(sdk.weak(vm),monotonic()+60.)
                return self._note(vm.ShopType,"controllo rinviato fino al caricamento della mappa")
        except Exception:
            return

    def pending(self,now):
        return bool((self._waiting or self._seeds) and not self._suspended and not self._frames and now>=self._next)

    def _discover(self,sdk,rules):
        # Hints are never authorization. Resolve a single actor on the game thread.
        if not self._seeds or not rules or rules[0]!=self._index[0]:
            return
        key,path = self._seeds.popitem()
        try:
            vm = sdk.find_object("WillowGame.WillowVendingMachine",path)
            if vm is not None and vm._get_address()==key and vm._path_name()==path:
                self._defer(vm,sdk)
        except Exception:
            pass  # Unloaded between the worker snapshot and this tick.

    def service(self,get_pc,sdk,rules):
        # At most one vendor per pass. Do not hold a UObject across frames.
        now = monotonic()
        if not self.pending(now):
            return
        self._next = now+.5
        self._discover(sdk,rules)
        if not self._waiting:
            return
        key = next(iter(self._waiting))
        entry = self._waiting.pop(key)
        try:
            vm = entry.ref()
            if vm is None or vm.bDeleteMe or vm._get_address()!=key:
                return
            if now>=entry.deadline:
                return self._note(vm.ShopType,"controllo scaduto, resta la verifica alla prima apertura")
            if not rules:
                self._waiting[key] = entry
                return
            pc = get_pc()
            if vm.WorldInfo!=pc.WorldInfo:
                return
            if _kind(vm,pc,rules) is None or not _ready(pc,vm,None):
                self._waiting[key] = entry
                return
            try:
                _inventory(vm,vm.ShopType)
            except Exception:
                self._waiting[key] = entry
                return
            return self._check(vm,None,get_pc,sdk,rules,entry)
        except Exception:
            return  # A first use can still check a machine that was not initialized.

    def opening(self,vm,user,get_pc,sdk,rules):
        """Only before the native UseObject. Never block the purchase UI."""
        if user is not None:
            return self._check(vm,user,get_pc,sdk,rules)

    def purchased(self,vm,sdk):
        """Never regenerate a shop after a purchase, even if UseObject was missed."""
        key = vm._get_address()
        self._waiting.pop(key,None)
        self._seeds.pop(key,None)
        if key in self._visited or len(self._visited)<_MAX_SHOPS:
            self._visited[key] = sdk.weak(vm),_stamp(vm)

    def _check(self,vm,user,get_pc,sdk,rules,entry=None):
        if self._suspended:
            return
        kind = None
        try:
            key = vm._get_address()
            self._seeds.pop(key,None)
            pending = self._waiting.pop(key,None)
            if entry is None and pending and pending.ref()==vm:
                entry = pending
            stamp = _stamp(vm)
            old = self._visited.get(key)
            if old and old[0]()==vm and old[1]==stamp:
                return
            if len(self._visited)>=_MAX_SHOPS:
                self._visited = {k:v for k,v in self._visited.items() if v[0]() is not None}
            if not key or len(self._visited)>=_MAX_SHOPS:
                return
            ref = sdk.weak(vm)
            _require(ref()==vm)
            # Even an unfiltered first use ends our right to refresh this stock.
            # Reopening, paying, buying back or respawning must never reroll it.
            if user is not None:
                self._visited[key] = ref,stamp
            if not rules or self._frames:
                if vm.ShopType in (0,1,2):
                    return self._note(vm.ShopType,"prima apertura durante il caricamento, merce conservata")
                return
            pc = get_pc()
            kind = _kind(vm,pc,rules)
            if kind is None or not _ready(pc,vm,user):
                if vm.ShopType in (0,1,2):
                    return self._note(vm.ShopType,"prima apertura non verificabile, merce conservata")
                return
            self._zone_for(rules[0])
            count,low,daily = _inventory(vm,kind)
            if not low and shop_pools.legendary(vm.FeaturedItem):
                self._visited[key] = ref,stamp
                return self._result(vm,kind)
            before = _identity(vm)
            if entry and entry.stock and entry.stock!=(stamp,before):
                self._visited[key] = ref,stamp
                return self._note(kind,"merce cambiata durante il controllo, assortimento conservato")
            self.begin(vm,get_pc,sdk,rules,correcting=True)
            try:
                # Require both substitutions before a corrective native refill.
                # The engine owns normal renewals, prices, stock and replication.
                if (ref()!=vm or _stamp(vm)!=stamp or self._suspended
                        or _kind(vm,get_pc(),rules)!=kind or not _ready(pc,vm,user)
                        or _inventory(vm,kind)!=(count,low,daily) or _identity(vm)!=before
                        or (user is None and self._visited.get(key)!=old)):
                    return self._note(kind,"rinnovo iniziale non sicuro. Merce invariata.")
                if len(self._frames[-1])!=2:
                    # No native call yet. Retry only untouched, unopened stock,
                    # without extending the deadline or consuming first use.
                    if user is None and entry and entry.attempts<4:
                        entry.stock = stamp,before
                        entry.attempts += 1
                        self._waiting[key] = entry
                        return self._note(kind,"tabelle incomplete, nuovo controllo in attesa")
                    return self._note(kind,"tabelle incomplete, merce conservata")
                self._visited[key] = ref,stamp
                vm.ResetInventory()
            finally:
                result = self.end()
                if ref()==vm and not vm.bDeleteMe and self._visited.get(key)==(ref,stamp):
                    self._visited[key] = ref,_stamp(vm)
            if self._suspended:
                return "Distributori · ripristino non confermato. Filtro sospeso."
            return result
        except Exception:
            if kind is not None:
                return self._note(kind,"controllo della merce non confermato")

    def _result(self,vm,kind):
        try:
            count,low,daily = _inventory(vm,kind)
            result = "leggendaria" if shop_pools.legendary(vm.FeaturedItem) else f"rarità {daily} non confermata"
            return self._note(kind,f"merce verificata · dal blu {count-low}/{count} · offerta {result}")
        except Exception:
            return self._note(kind,"merce non ancora verificabile")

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
            frame = self._frames.pop()
            vm = frame[0][0] if frame else None
            self._restore(frame)
            if active and self._suspended:
                return "Distributori · ripristino non confermato. Filtro sospeso."
            if vm is not None and not self._frames and not self._suspended:
                try:
                    return self._result(vm,vm.ShopType)
                except Exception:
                    pass

    def close(self):
        while self._frames:
            self.end()
        self._waiting.clear()
        self._visited.clear()
        self._seeds.clear()
        self._index = None
