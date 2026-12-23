"""Synthetic item pools only, including the stock mixed chest layouts."""
import unittest
from unittest.mock import patch

from test_enemy_loot import Drops, Fixture, gp


_BASE = "GD_Itempools."
_CHEST = _BASE+"Treasure_ChestPools.Pool_"
_GUN = _BASE+"WeaponPools.Pool_Weapons_"
_GRENADE = _BASE+"GrenadeModPools.Pool_GrenadeMods"
_SHIELD = _BASE+"ShieldPools.Pool_Shields_All"
_CLASS = _BASE+"ClassModPools.Pool_ClassMod"
_RARE = "04_Rare"
_TIERS = ("01_Common","02_Uncommon",_RARE,"05_VeryRare","06_Legendary")
_LONG = ("AssaultRifles","Shotguns","SMG","SniperRifles")


class WorldDrops(Drops):
    def __init__(self):
        super().__init__()
        group = self.make("Weighting","Package",self.make("GD_Balance","Package"))
        self.weights = {}
        for key,name,value in ((1,"Common_RareMod",100.),(2,"Uncommon",10.),(4,"Rare",1.),
                               (5,"VeryRare",.1),(6,"Legendary",.01)):
            ptr = self.make(f"Weight_{key}_{name}","AttributeInitializationDefinition",group)
            self.put(ptr+0x40,"IfIIf",1,value,0,0,1.)
            self.weights[key] = ptr

    def draw(self,parent,kinds,tiers,weights):
        children = []
        for kind in kinds:
            for tier in tiers:
                root = kind.replace(_BASE,"GD_Gladiolus_Itempools.") if tier.startswith("07") else kind
                children.append(root+"_"+tier)
        p = self.selector(parent,children,(1.,)*len(children))
        for i,key in enumerate(weights*len(kinds)):
            self.put(self.arrays[p]+28*i+8,"fII",0.,0,self.weights[key])
        return p

    def chest(self,epic=False,suffix="Pistols"):
        families = _LONG if suffix=="LongGuns" else (suffix,)
        tiers = (*_TIERS[:4],"05_VeryRare_Alien")
        kind = "EpicChest" if epic else "WeaponChest"
        if epic:
            tiers = (*tiers[1:],"07_LegendaryPlusPearl")
        return self.draw(_CHEST+kind+"_Weapons_"+suffix,tuple(_GUN+f for f in families),tiers,
                         (2,4,5,5,6) if epic else (2,2,4,6,6))


class FilterTests(unittest.TestCase):
    def setUp(self):
        s = self.s = WorldDrops()
        self.steam = {"pid":s.pid,"build":"9218157","status":"running","folder":"fixture"}
        self.mod = gp.GearPools()
        self.enterContext(patch.object(gp.live,"_session",side_effect=s.session))
        self.enterContext(patch.object(gp.live,"authority",side_effect=Fixture.authority))
        self.enterContext(patch.object(gp.live,"party_size",side_effect=Fixture.party_size))
        self.enterContext(patch.object(gp,"_process",side_effect=lambda s:s.owner))
        self.enterContext(patch.object(gp.steam_bl2,"_process_id",return_value=s.pid))

    def test_normal_epic_and_each_long_gun_family_with_restore(self):
        s = self.s
        s.role = "host"
        pools = {(epic,kind):s.chest(epic,kind) for epic in (False,True)
                 for kind in ("Pistols","Launchers","LongGuns")}
        old = bytes(s.memory)
        before = {p:s.children(p) for p in pools.values()}
        status = self.mod.start(self.steam,3,True)
        self.assertIn("Armi 0/7",status)
        self.assertIn("Mix 6",status)
        self.assertFalse(s.refs)
        for (epic,kind),p in pools.items():
            self.assertEqual(s.children(p),before[p])
            # Epic chests lack white. Ordinary chests lack legendary.
            shares = ((3/7,2/7,7/70,7/70,6/70) if epic
                      else (2/9,3/9,4/9*50/85,4/9*17.5/85,4/9*17.5/85))
            copies = len(before[p])//5
            for first in range(0,len(before[p]),5):
                start = s.arrays[p]+28*first
                for i,share in enumerate(shares):
                    init,scale = s._unpack("If",start+28*i+16)
                    factor = s._unpack("f",init+0x44)[0]
                    self.assertAlmostEqual(scale*factor,share/copies)
        s.players = 4
        self.assertIn("×6",self.mod.tick(self.steam))
        self.assertEqual(self.mod.stop(),gp._STOP)
        self.assertEqual(bytes(s.memory),old)

    def test_mixed_chests_only_redirect_grenades_not_auto_ready_gear(self):
        s = self.s
        grenade = s.draw(_GRENADE+"_All",(_GRENADE,),_TIERS,(1,2,4,5,6))
        normal = s.draw(_CHEST+"WeaponChest_Items",(_SHIELD,_GRENADE,_CLASS),_TIERS[:-1],(2,2,4,6))
        epic = s.draw(_CHEST+"EpicChest_Items",(_SHIELD,_GRENADE),_TIERS[1:],(2,4,5,6))
        plain = s.draw(_CHEST+"WeaponChest_GrenadeMods",(_GRENADE,),_TIERS[:-1],(4,4,5,6))
        high = s.draw(_CHEST+"EpicChest_GrenadeMods",(_GRENADE,),_TIERS[1:],(2,4,5,6))
        wanted = {grenade:(0,2),normal:(4,6),epic:(4,5),plain:(0,2),high:(0,1)}
        for p in (normal,epic):
            for i,child in enumerate(s.children(p)):
                if not 4<=i<8:
                    s.put(child+0x4C,"I",6)
        old = bytes(s.memory)
        expected = {p:s.children(p) for p in wanted}
        self.assertIn("Casse e granate · 5",self.mod.start(self.steam,1,True))
        for p,(first,rare) in wanted.items():
            expected[p][first:rare] = [expected[p][rare]]*(rare-first)
            self.assertEqual(s.children(p),expected[p])
        self.assertEqual(self.mod.stop(),gp._STOP)
        self.assertEqual(bytes(s.memory),old)

    def test_protected_and_unrecognized_tables_keep_original_references(self):
        s = self.s
        direct,alt,shop,auto,custom,weight,disabled,broken = [s.chest() for _ in range(8)]
        s.rewards((direct,),(alt,))
        s.put(shop+0x4C,"I",8)
        s.put(s.children(auto)[1]+0x4C,"I",2)
        s.put(s.arrays[custom],"I",s.item_pool(_GUN+"SMG_01_Common"))
        s.put(s.arrays[weight]+16,"I",s.weights[1])
        s.put(s.arrays[disabled]+20,"f",0.)
        s.put(s.arrays[broken]+56+20,"f",0.)
        old = bytes(s.memory)
        self.mod.start(self.steam,1,True)
        self.assertTrue(self.mod.active)
        self.assertFalse(s.refs)
        for p in (direct,alt):
            a = s.arrays[p]
            self.assertEqual(s.memory[a:a+140],old[a:a+140])
        self.mod.stop()
        self.assertEqual(bytes(s.memory),old)

    def test_no_links_if_blue_disabled_or_guest_and_rollback_on_host_loss(self):
        s = self.s
        s.draw(_GRENADE+"_All",(_GRENADE,),_TIERS,(1,2,4,5,6))
        old = bytes(s.memory)
        self.mod.start(self.steam,3,False)
        self.mod.stop()
        s.role = "guest"
        self.mod.start(self.steam,3,True)
        self.assertFalse(s.refs)
        s.role = "host"
        write = s._put
        def lose_authority(*args):
            result = write(*args)
            s.role = "guest"
            return result
        with patch.object(s,"_put",side_effect=lose_authority):
            self.mod.start(self.steam,3,True)
        self.assertFalse(self.mod.active)
        self.assertEqual(len(s.refs),2)
        self.assertEqual(bytes(s.memory),old)

    def test_dumpster_and_lockers_are_read_only_routes(self):
        s = self.s
        tables = s.containers()
        guns = [tables[_GUN+"Pistols"],tables[_GUN+"SMG"]]
        for kind in ("Shotguns","AssaultRifles","SniperRifles"):
            guns.append(s.draw(_GUN+kind,(_GUN+kind,),_TIERS,(1,2,4,5,6)))
        dumpster = s.selector(_BASE+"LootablePools.Pool_Dumpster_Guns",guns)
        old = bytes(s.memory)
        status = self.mod.start(self.steam,3,True)
        self.assertIn("Armi nei cassonetti ✓",status)
        self.assertIn("armadietti ✓",status)
        for p in [dumpster,*(p for name,p in tables.items() if "Locker" in name)]:
            a = s.arrays[p]
            self.assertEqual(s.memory[a:a+140],old[a:a+140])
        s.put(s.arrays[dumpster],"I",guns[1])
        self.assertIn("cassonetti parziali",self.mod.tick(self.steam))
        self.mod.stop()
        self.assertEqual(s.children(dumpster)[0],guns[1])

    def test_junk_pile_two_hop_route_is_read_only_and_checked_each_tick(self):
        s = self.s
        guns = s.weighted()
        other = s.item_pool(_BASE+"AmmoAndResourcePools.Pool_Money_1or2")
        gear = s.selector(_BASE+"GeneralItemPools.Pool_GunsAndGear",[guns]+[other]*11,(1.,)*12)
        nest = s.selector(_BASE+"Treasure_NestPools.Pool_Nest_Items",[other,other,gear,other,other],
                          (1.,.5,2.5,1.,1.))
        old = bytes(s.memory)
        self.assertIn("Armi nei mucchi ✓",self.mod.start(self.steam,3,True))
        for p,row,original in ((nest,2,gear),(gear,0,guns)):
            address = s.arrays[p]+row*28
            self.assertEqual(s.memory[s.arrays[p]:s.arrays[p]+336],old[s.arrays[p]:s.arrays[p]+336])
            s.put(address,"I",other)
            self.assertIn("Armi nei mucchi parziali",self.mod.tick(self.steam))
            s.put(address,"I",original)
            self.assertIn("Armi nei mucchi ✓",self.mod.tick(self.steam))
        self.mod.stop()
        self.assertEqual(bytes(s.memory),old)

    def test_unknown_junk_layout_or_protected_weapon_route_is_partial(self):
        s = self.s
        guns = s.weighted()
        s.chest()
        gear = s.selector(_BASE+"GeneralItemPools.Pool_GunsAndGear",[guns]*12,(1.,)*12)
        nest = s.selector(_BASE+"Treasure_NestPools.Pool_Nest_Items",[gear]*5)
        s.put(nest+0x54,"I",4)
        self.assertIn("Armi nei mucchi parziali",self.mod.start(self.steam,1,True))
        self.mod.stop()
        s.put(nest+0x54,"I",5)
        s.rewards((guns,))
        old = bytes(s.memory)
        self.assertIn("Armi nei mucchi parziali",self.mod.start(self.steam,1,True))
        self.mod.stop()
        self.assertEqual(bytes(s.memory),old)
