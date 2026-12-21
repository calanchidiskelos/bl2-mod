"""Blue fallback routes for stock world equipment, planned before a draw.

This module only reads selectors already accepted by gear_pools. It returns
ordinary enemy_loot.Link records so authority checks, validation, rollback
and removal all use the same transaction. No pickup or inventory hooks.
"""
import bl2_objects as objects
import enemy_loot as enemy
import solo_bl2 as live


_CHEST = "gd_itempools.treasure_chestpools.pool_"
_GRENADES = "gd_itempools.grenademodpools.pool_grenademods"
_SHIELDS = "gd_itempools.shieldpools.pool_shields_all"
_CLASS = "gd_itempools.classmodpools.pool_classmod"
_TIERS = ("01_common", "02_uncommon", "04_rare", "05_veryrare", "06_legendary")
_GUNS = {
    "weapons_pistols": ("pistols",),
    "weapons_launchers": ("launchers",),
    "weapons_longguns": ("assaultrifles", "shotguns", "smg", "sniperrifles"),
}
_WEIGHTS = {
    1: "1_common_raremod", 2: "2_uncommon", 4: "4_rare", 5: "5_veryrare", 6: "6_legendary",
}


def _layouts():
    # Stock 9218157 layouts. A long-gun selector contains four separate
    # five-row families. A blue shotgun must never replace a low SMG.
    yield _GRENADES+"_all", (_GRENADES,), _TIERS, (1,2,4,5,6)
    for epic in (False,True):
        prefix = _CHEST + ("epicchest_" if epic else "weaponchest_")
        tiers = _TIERS[1:] if epic else _TIERS[:-1]
        weights = (2,4,5,6) if epic else (4,4,5,6)
        yield prefix+"grenademods", (_GRENADES,), tiers, weights
        mixed = (_SHIELDS,_GRENADES) if epic else (_SHIELDS,_GRENADES,_CLASS)
        yield prefix+"items", mixed, tiers, (2,4,5,6) if epic else (2,2,4,6)
        tiers = _TIERS[:4]+("05_veryrare_alien",)
        if epic:
            tiers = tiers[1:]+("07_legendarypluspearl",)
        weights = (2,4,5,5,6) if epic else (2,2,4,6,6)
        for suffix, families in _GUNS.items():
            yield prefix+suffix, tuple(enemy._WEAPON+f for f in families), tiers, weights


_STOCK = {name:(families,tiers,weights) for name,families,tiers,weights in _layouts()}


def _routes(s,pool,layout):
    families,tiers,weights = layout
    table = enemy._Table.read(s,pool.ptr,pool.cls)
    check = enemy._check
    check(table.ref.name==pool.name.casefold() and table.header[:2]==(pool.array,len(pool.children))
          and len(pool.children)==len(families)*len(tiers))
    links = []
    for group,family in enumerate(families):
        first = group*len(tiers)
        refs = []
        for i,(tier,weight) in enumerate(zip(tiers,weights,strict=True),first):
            name = family+"_"+tier
            if tier=="07_legendarypluspearl":
                name = name.replace("gd_itempools.","gd_gladiolus_itempools.")
            child = enemy._child(s,table,i,name)
            ref,_,base,att,init,scale,flags = table.row(s,i)
            check(ref==child.ptr and pool.children[i]==(ref,base,att,init,tier)
                  and flags==1 and not att and base in (0.,1.) and init
                  and s._class(init)=="AttributeInitializationDefinition"
                  and objects.path(s,init).casefold()=="gd_balance.weighting.weight_"+_WEIGHTS[weight]
                  and scale>0. and scale==pool.scales[i])
            refs.append(child)
        # Mixed chests can also contain auto-ready shields and class mods.
        # Check their layout, but never redirect those rows.
        if family in (_SHIELDS,_CLASS):
            continue
        rare = tiers.index("04_rare")
        witness = first+rare
        check(witness in pool.targets and not s._uint(refs[rare].ptr+0x4C)&2)
        for offset in range(rare):
            i = first+offset
            check(i in pool.low and not s._uint(refs[offset].ptr+0x4C)&2)
            _,balance,base,att,init,_,flags = table.row(s,i)
            # gear_pools zeros the weight before applying any links.
            fields = (balance,base,att,init,0.,flags)
            links.append(enemy.Link(table,i,refs[offset],refs[rare],table,witness,fields))
    return links


def plan(s,cls,guard,filtered):
    """Only add same-family links for fully recognized, non-mission draws."""
    try:
        enemy._layout(s,cls)
    except (KeyError,*live._ERRORS):
        return ()
    links = []
    for pool in filtered.values():
        layout = _STOCK.get(pool.name.casefold())
        if layout is None or pool.cls!=cls or pool.ptr in guard.blocked:
            continue
        try:
            links.extend(_routes(s,pool,layout))
        except (KeyError,*live._ERRORS):
            # A different layout is not evidence that the game is broken.
            # Keep its original weight filter without changing any references.
            continue
    return tuple(links)
