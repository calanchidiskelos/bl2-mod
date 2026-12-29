"""Server-only equipment selection during a standard cash vendor's native refill."""
from copy import copy
from dataclasses import dataclass
from math import isfinite
from random import choice, randint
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


def _minimum(count):
    # Two items out of five, rounded up separately in every shop.
    return (2*count+4)//5


def _count(kind,source,count):
    q = source.Quantity
    _require(q.BaseValueAttribute is None and q.BaseValueScaleConstant==1.)
    if q.InitializationDefinition is not None:
        # The ammo shop's only variable stock roll is 3..6. Keep a verified
        # first stock's size, or roll once on a new native replenishment.
        init = q.InitializationDefinition
        _require(kind==1 and q.BaseValueConstant==1.
                 and init.Class.Name=="AttributeInitializationDefinition"
                 and init._path_name().casefold()=="gd_balance.randomnumbers.random_03-06")
        if count is None:
            return randint(3,6)
        _require(type(count) is int and 3<=count<=6)
        return count
    n = q.BaseValueConstant
    _require(type(n) in (float,int) and 1<=n<=15 and n==int(n))
    # A missing last item does not leave a detectable hole after a purchase.
    _require(count is None or type(count) is int and count==n)
    return int(n)


def _resolve(vm,sdk,kind,source,tier):
    # Preserve the native weights and level gates within each colour.
    entries = []
    for original,(_,category,family) in zip(source.BalancedItems,_STOCK[kind]):
        pool = shop_pools.choose(sdk,category,False,family=family,tier=tier,owner=vm)
        if pool is None and family:
            pool = shop_pools.choose(sdk,category,False,tier=tier,owner=vm)
        if pool is None:
            return None
        entry = copy(original)
        _require(entry is not original)
        entry.ItmPoolDefinition = pool
        entries.append(entry)
    return entries


def _group(vm,sdk,source,entries,n):
    private = sdk.construct_object("ItemPoolDefinition",vm)
    _require(private is not None and private!=source and private.Class.Name=="ItemPoolDefinition"
             and private._get_address() and not private.BalancedItems)
    quantity = copy(source.Quantity)
    _require(quantity is not source.Quantity)
    quantity.BaseValueConstant = float(n)
    quantity.InitializationDefinition = None
    private.Quantity = quantity
    private.MinGameStageRequirement = source.MinGameStageRequirement
    private.MaxGameStageRequirement = source.MaxGameStageRequirement
    private.bAutoReadyItems = source.bAutoReadyItems
    private.BalancedItems = entries
    _require(private.Quantity.BaseValueConstant==n and private.Quantity.BaseValueScaleConstant==1.
             and private.Quantity.BaseValueAttribute is None and private.Quantity.InitializationDefinition is None
             and len(private.BalancedItems)==len(entries)
             and all(a.ItmPoolDefinition==b.ItmPoolDefinition for a,b in zip(private.BalancedItems,entries)))
    return private


def _plan(vm,sdk,kind,source,count=None):
    # Changing relative weights cannot force a quota: BL2 draws with replacement.
    # Split the same number of draws into disjoint, single-colour batches.
    expected = _STOCK[kind]
    _require(len(source.BalancedItems)==len(expected))
    for original,(name,_,_) in zip(source.BalancedItems,expected):
        _require(original.InvBalanceDefinition is None
                 and original.ItmPoolDefinition.Class.Name=="ItemPoolDefinition"
                 and original.ItmPoolDefinition._path_name().casefold()==name.casefold())
    total = _count(kind,source,count)
    required = _minimum(total)
    purple = _resolve(vm,sdk,kind,source,"purple")
    _require(purple)
    other = total-required
    alien = _resolve(vm,sdk,kind,source,"etech") if kind==0 and other else None
    blue = _resolve(vm,sdk,kind,source,"blue") if other>bool(alien) else None
    regular = other-int(bool(alien)) if blue else 0
    groups = [_group(vm,sdk,source,purple,total-regular-int(bool(alien)))]
    if regular:
        groups.append(_group(vm,sdk,source,blue,regular))
    if alien:
        groups.append(_group(vm,sdk,source,alien,1))
    _require(len({p._get_address() for p in groups})==len(groups))
    return tuple(groups)


def _certain(entry):
    p = entry.PoolProbability
    return (p.BaseValueConstant==1. and p.BaseValueScaleConstant==1.
            and p.BaseValueAttribute is None and p.InitializationDefinition is None
            and entry.AttachmentPointName in ("None",None))


def _append_group(vm,i,j,pool,frame):
    # WrappedArray can discard fields on extend. Fill one new row in place.
    # Never retain a borrowed reference into the array across a resize.
    rows = vm.Loot[i].ItemAttachments
    n = len(rows)
    _require(n<30 and _certain(rows[j]))
    try:
        if hasattr(rows,"emplace_struct"):
            rows.emplace_struct()
            extra = rows[n]
            extra.ItemPool = pool
            chance = extra.PoolProbability
            chance.BaseValueConstant = chance.BaseValueScaleConstant = 1.
            chance.BaseValueAttribute = chance.InitializationDefinition = None
        else:
            extra = copy(rows[j])
            _require(extra is not rows[j])
            extra.ItemPool = pool
            rows.append(extra)
        _require(len(rows)==n+1 and rows[n].ItemPool==pool and _certain(rows[n]))
    except Exception:
        if len(rows)==n+1:
            del rows[n]
        raise
    frame.append((vm,i,n,None,pool))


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


def _colours(vm):
    # An E-Tech sniper may share the numeric rarity of an ordinary epic.
    # Only verified balance definitions count toward the purple minimum.
    grades = [shop_pools.grade(item) for item in vm.ShopInventory
              if item is not None and item.Class.Name!="WillowUsableItem"]
    return grades.count("purple"),grades.count("etech")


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

    def begin(self,vm,get_pc,sdk,rules,*,correcting=False,count=None):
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
                groups = _plan(vm,sdk,kind,stock[2],count)
            except Exception:
                # A build can decline a private pool while still supporting
                # a direct reference for its single featured item.
                groups = ()
            if not correcting and (not groups or special is None):
                self._defer(vm,sdk)
            _require(groups or special is not None)
            _require(kind==_kind(vm,get_pc(),rules) and _slots(vm,kind)==(stock,offer))
            for (i,j,original),replacement in ((stock,groups[0] if groups else None),(offer,special)):
                if replacement is None:
                    continue
                _require(_get(vm,i,j).ItemPool==original)
                frame.append((vm,i,j,original,replacement))
                _get(vm,i,j).ItemPool = replacement
                _require(_get(vm,i,j).ItemPool==replacement)
            for group in groups[1:]:
                _append_group(vm,stock[0],stock[1],group,frame)
            if not groups:
                return self._note(kind,"offerta leggendaria, assortimento ordinario non verificato")
            return self._note(kind,"quota viola e offerta leggendaria predisposte" if special is not None
                              else "quota viola predisposta, offerta originale per tabella assente")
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
            purple,alien = _colours(vm)
            if (not low and purple>=_minimum(count) and (kind!=0 or alien)
                    and shop_pools.legendary(vm.FeaturedItem)):
                self._visited[key] = ref,stamp
                return self._result(vm,kind)
            before = _identity(vm)
            if entry and entry.stock and entry.stock!=(stamp,before):
                self._visited[key] = ref,stamp
                return self._note(kind,"merce cambiata durante il controllo, assortimento conservato")
            self.begin(vm,get_pc,sdk,rules,correcting=True,count=count)
            try:
                # Require both substitutions before a corrective native refill.
                # The engine owns normal renewals, prices, stock and replication.
                if (ref()!=vm or _stamp(vm)!=stamp or self._suspended
                        or _kind(vm,get_pc(),rules)!=kind or not _ready(pc,vm,user)
                        or _inventory(vm,kind)!=(count,low,daily) or _identity(vm)!=before
                        or (user is None and self._visited.get(key)!=old)):
                    return self._note(kind,"rinnovo iniziale non sicuro. Merce invariata.")
                if sum(original is not None for _,_,_,original,_ in self._frames[-1])!=2:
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
            purple,alien = _colours(vm)
            quota = "viola" if purple>=_minimum(count) else "quota viola non raggiunta"
            stock = f"dal blu {count-low}/{count} · {quota} {purple}/{count}"
            if kind==0:
                stock += f" · E-Tech {alien}"
            result = "leggendaria" if shop_pools.legendary(vm.FeaturedItem) else f"rarità {daily} non confermata"
            return self._note(kind,f"merce verificata · {stock} · offerta {result}")
        except Exception:
            return self._note(kind,"merce non ancora verificabile")

    def _restore(self,frame):
        while frame:
            vm,i,j,original,replacement = frame.pop()
            try:
                if vm.bDeleteMe:
                    continue
                # A synchronous third-party change no longer belongs to us.
                if original is None:
                    rows = vm.Loot[i].ItemAttachments
                    _require(len(rows)==j+1 and rows[j].ItemPool==replacement and _certain(rows[j]))
                    del rows[j]
                    _require(len(rows)==j)
                elif _get(vm,i,j).ItemPool==replacement:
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
