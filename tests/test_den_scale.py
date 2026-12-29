"""Synthetic solo and co-op dens with no process, SDK or game input."""
from contextlib import contextmanager
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import den_scale as ds
from deathtrap import PatchError


class Fixture:
    pid, handle = 55, object()

    def __init__(self):
        self.memory, self.kinds, self.names, self.table, self.arrays = {}, {}, {}, {}, {}
        self.meta, self.schema, self.writes = {}, {}, []
        self.change = False
        self.role = "solo"
        self.players = 2
        self.identity = (self.pid, 12, 42, 0, 5)
        self.reject = None
        self.player_obj = self.make("WillowPlayerPawn")
        self.world = self.make("WorldInfo")
        self.actor = self.make("WillowAIPawn")
        self.team = self.make("PawnAllegiance")
        self.memory[self.actor + 0x4FC] = self.team
        self.memory[self.player_obj + 0x4FC] = self.make("PawnAllegiance")
        self.den = d = self.make(ds._DEN, "SouthernShelf_P.TheWorld:PersistentLevel.PopulationOpportunityDen_6")
        self.editable = {d}
        self.pop = self.make("WillowPopulationDefinition", "GD_Population_Rakk.Population.PopDef_Rakk")
        self.point = self.make("WillowPopulationPoint")
        self.memory[d+0xE0] = self.memory[self.point+0xE0] = self.world
        self.memory[d+0x194], self.memory[d+0x214], self.memory[d+0x254] = 1, self.pop, self.team
        self.original = (8, 1, 3, 1)
        self.memory.update({d+k: v for k, v in zip((0x250,0x1F4,0x1F8,0x270), self.original)})
        self.arrays[d+0x198] = [self.point]
        self.bal = self.variant("Rakk", "Rakk")
        self.layout()
        self.memory[self.den + 0x34] = self.schema[ds._DEN]

    def make(self, kind, path=""):
        i = len(self.table)
        obj = 0x20000 + i * 0x2000
        self.memory[obj + 0x20] = i
        self.table[i], self.kinds[obj], self.names[obj] = obj, kind, path
        return obj

    def variant(self, family, name):
        obj = self.make("AIPawnBalanceDefinition", f"GD_Population_{family}.Balance.PawnBalance_{name}")
        factory = self.make("PopulationFactoryBalancedAIPawn")
        self.memory[factory + 0xAC] = obj
        self.memory[obj + 0x50] = self.actor
        self.arrays.setdefault(self.pop + 0x40, []).append(factory)
        return obj

    def table_for(self,bal,kind="StandardEnemyGunsAndGear"):
        schema = self.meta[self.schema["AIPawnBalanceDefinition"]]
        if "DefaultItemPoolIncludedLists" not in schema:
            field = self.make("ArrayProperty")
            inner = self.make("ObjectProperty")
            self.memory[inner+0x44] = 4
            self.memory[field+0x80] = inner
            self.memory[field+0x60] = 0xB8
            schema["DefaultItemPoolIncludedLists"] = field
        table = self.make("ItemPoolListDefinition","GD_Itempools.ListDefs."+kind)
        self.arrays[bal+0xB8] = [table]
        return table

    def second_playthrough(self,bal,*kinds):
        self.arrays[bal+0x44] = [0,0]
        address = 0x900000+bal+0x44+80+0x1C
        actions = self.arrays[address] = [self.make(kind) for kind in kinds]
        for action in actions:
            self.memory[action+0x28] = bal
        return actions

    def layout(self):
        def schema(name, **props):
            owner = self.make("Class", "WillowGame."+name)
            self.schema[name] = owner
            self.meta[owner] = {}
            for key, details in props.items():
                kind, offset, extra = details if isinstance(details, tuple) else ("Object", details, 0)
                field = self.make(kind+"Property")
                self.meta[owner][key] = field
                self.memory[field + 0x60] = offset
                self.memory[field + 0x80] = extra
            return owner

        def array(offset, stride=4, record=0):
            inner = self.make("StructProperty" if record else "ObjectProperty")
            self.memory[inner+0x44], self.memory[inner+0x80] = stride, record
            return "Array", offset, inner

        data = schema("PopulationOptionDenSpawnData", MaxActiveActors=("Int",12,0),
                      NumTotalActors=("Int",16,0), NumActiveActors=("Int",20,0),
                      NumTotalExternalActors=("Int",28,0), NumActiveExternalActors=("Int",32,0))
        row = schema("PopulationActor", SpawnFactory=0)
        play = schema("AIPawnPlaythroughData", OnSpawnCustomizations=array(0x1C), TransformedNames=array(0x10))
        self.kinds[data] = self.kinds[row] = self.kinds[play] = "ScriptStruct"
        schema(ds._DEN, MaxTotalActors=("Int",0x250,0), MaxActiveActorsIsNormal=("Int",0x1F4,0),
               MaxActiveActorsThreatened=("Int",0x1F8,0), SpawnData=("Struct",0x264,data),
               ParentEncounter=0x20C, PopulationDef=0x214, OverrideAllegiance=0x248, Allegiance=0x254,
               bIsCriticalActor=("Bool",0x21C,1), bNeutral=("Bool",0x21C,32),
               bKeepLeader=("Bool",0x21C,256), SpawnedDenMembers=array(0x258))
        schema("PopulationOpportunity", IsEnabled=("Bool",0x194,1), bNoRespawning=("Bool",0x194,2),
               SpawnPoints=array(0x198), SequenceActionLink=0x1B0, Aspect=0x1C0, Aspects=array(0x1C4))
        schema("PopulationPoint", bDisableAfterUse=("Bool",0x1A4,4), OnSpawnCustomizations=array(0x1B8))
        schema("WillowPopulationPoint", AssociatedChallenge=0x238)
        schema("PopulationDefinition", ActorArchetypeList=array(0x40,40,row))
        schema("PopulationFactory", bIsCriticalActor=("Bool",0x50,1), OnActorSpawn=array(0x40))
        schema("PopulationFactoryWillowAIPawn", FlagsToSet=array(0x7C))
        schema("PopulationFactoryBalancedAIPawn", PawnBalanceDefinition=0xAC, bUseInstigatorLevel=("Bool",0xB0,1))
        schema("AIPawnBalanceDefinition", Champion=("Bool",0x54,1),
               bUnlockOnDeathAchievementForAllPlayers=("Bool",0x54,2), CanSpawnIf=0x40,
               BalanceModifier=0xB0, PlayThroughs=array(0x44,80,play), Grades=array(0xA0), AIPawnArchetype=0x50)
        schema("Pawn", Allegiance=0x4FC)
        schema("PawnAllegiance", DefaultOpinion=("Byte",0x3C,0), bForceAllOtherOpinions=("Bool",0x58,1),
               MyOpinions=array(0x40), OtherOpinions=array(0x4C))
        schema("WillowAIPawn", MissionDirectives=0x11A4)
        schema("WillowPawn", MissionObjectiveToUpdateOnDeath=0xE04)

    def _uint(self, address):
        return self.memory.get(address, 0)

    def _class(self, ptr):
        return self.kinds[ptr]

    def _path(self, ptr):
        return self.names[ptr]

    def _name(self, ptr):
        return self.names[ptr].rsplit(".", 1)[-1]

    def _object(self, idx):
        return self.table[idx]

    @property
    def count(self):
        return len(self.table)

    def _read(self, addr, length):
        assert length == 1
        return bytes([self._uint(addr)])

    def _unpack(self, fmt, addr):
        if fmt=="fff":
            return tuple(self.memory.get(addr+4*i,0.) for i in range(3))
        if fmt == "III":
            seq = self.arrays.get(addr, ())
            for i, value in enumerate(seq):
                stride = 40 if addr == self.pop + 0x40 else 4
                self.memory[0x900000 + addr + i*stride] = value
            return (0x900000 + addr, len(seq), len(seq))
        return tuple(self._uint(addr+4*i) for i in range(int(fmt[:-1])))

    def _put(self, handle, addr, payload, length, count):
        assert self.change and handle is self.handle and len(payload) == length == 4
        assert any(addr - den in (0x1F4, 0x1F8, 0x250, 0x270) for den in self.editable)
        if addr == self.reject:
            return False
        count._obj.value = 4
        self.memory[addr] = int.from_bytes(payload, "little")
        self.writes.append(addr)
        return True

    @contextmanager
    def session(self, folder, change=False):
        assert folder == "fixture" and not self.change
        self.change = change
        try:
            yield self
        finally:
            self.change = False

    def authority(self):
        if self.role not in ("solo", "host"):
            raise PatchError("Partita da ospite.")
        return (12, self.player_obj, self.world)

    def party_size(self,player):
        if self.authority() != player:
            raise PatchError("Personaggio cambiato.")
        return 1 if self.role == "solo" else self.players


class DenTests(unittest.TestCase):
    def setUp(self):
        self.s = s = Fixture()
        self.steam = {"folder":"fixture", "pid":s.pid, "build":"9218157", "status":"running"}
        self.enterContext(patch.object(ds.live, "_session", side_effect=s.session))
        self.enterContext(patch.object(ds.live, "authority", side_effect=Fixture.authority))
        self.enterContext(patch.object(ds.live, "party_size", side_effect=Fixture.party_size))
        self.enterContext(patch.object(ds, "_process", side_effect=lambda s: s.identity))
        self.enterContext(patch.object(ds.steam_bl2, "_process_id", return_value=s.pid))
        self.scan = self.enterContext(patch.object(ds.objects, "instances", return_value=[s.den]))
        self.enterContext(patch.object(ds.objects, "classes", return_value=s.schema))
        self.enterContext(patch.object(ds.objects, "properties", side_effect=lambda s,k: s.meta[k].items()))
        self.enterContext(patch.object(ds.objects, "path", side_effect=lambda s,k: s._path(k)))
        self.clock = self.enterContext(patch.object(ds,"monotonic",return_value=0.))
        self.mod = ds.DenScale()

    def members(self,living,spawned=None,*,den=None):
        den = den or self.s.den
        self.s.memory[den+0x274] = living if spawned is None else spawned
        self.s.memory[den+0x278] = living

    def advance(self,elapsed=1.):
        self.clock.return_value += elapsed
        return self.mod.tick(self.steam)

    def test_schema_reuse_only_in_one_read_scan_and_never_for_live_values(self):
        s = self.s
        cls, key = "PopulationOpportunity", "IsEnabled"
        prop = s.meta[s.schema[cls]][key]
        with patch.object(s, "_put", None):
            fields = ds._Fields(s)
            with patch.object(s, "_class", wraps=s._class) as kind, \
                    patch.object(s, "_uint", wraps=s._uint) as read:
                self.assertTrue(fields.flag(s.den, cls, key))
                s.memory[s.den+0x194] = 0
                self.assertFalse(fields.flag(s.den, cls, key))
                kind.assert_called_once_with(prop)
                self.assertEqual(sum(c.args == (prop+0x60,) for c in read.call_args_list), 1)
            with self.assertRaises(PatchError):
                fields.at(cls, key, "IntProperty")
            with patch.dict(s.kinds, {prop:"IntProperty"}), self.assertRaises(PatchError):
                ds._Fields(s).flag(s.den, cls, key)
        with s.session("fixture", change=True):
            fields = ds._Fields(s)
            self.assertFalse(fields.flag(s.den, cls, key))
            with patch.dict(s.memory, {prop+0x60:1}), self.assertRaises(PatchError):
                fields.flag(s.den, cls, key)
            with patch.dict(s.kinds, {prop:"IntProperty"}), self.assertRaises(PatchError):
                fields.flag(s.den, cls, key)
        self.assertFalse(s.writes)

    def test_explicit_x3_then_x2_then_restore(self):
        self.mod.tick(self.steam)
        self.assertFalse(self.s.writes)
        self.assertIn("×3", self.mod.start(self.steam,3,False))
        self.assertEqual(ds._limits(self.s,self.s.den), (24,1,3,1))
        self.mod.tick(self.steam)
        self.assertEqual(self.s.writes,[self.s.den+0x250])
        self.assertIn("×2", self.mod.start(self.steam,2,True))
        self.assertEqual(ds._limits(self.s,self.s.den), (16,1,3,1))
        self.mod.start(self.steam,1,False)
        self.assertFalse(self.mod.active)
        self.assertEqual(ds._limits(self.s,self.s.den), self.s.original)

    def test_dynamic_host_scales_from_stock_without_repeated_discovery(self):
        s = self.s
        s.role = "host"
        self.assertEqual(self.mod.start(self.steam,1,True),ds._OFF)
        self.assertFalse(s.writes)
        for base in (2,3):
            self.scan.reset_mock()
            for players in (2,4,5,4,3,1,4,1):
                with self.subTest(base=base,players=players):
                    s.players = players
                    scale = base+players-1
                    status = self.mod.start(self.steam,base,True)
                    self.assertIn(f"×{scale}",status)
                    self.assertEqual(ds._limits(s,s.den),(8*scale,1,3,1))
                    writes = len(s.writes)
                    self.mod.tick(self.steam)
                    self.assertEqual(len(s.writes),writes)
            self.scan.assert_called_once()
            self.assertEqual(self.mod.stop(),ds._OFF)
            self.assertEqual(ds._limits(s,s.den),s.original)

    def test_alert_growth_reaches_party_target_one_slot_at_a_time_and_resets_on_restart(self):
        s = self.s
        s.role = "host"
        s.memory[s.den+0x270] = 3
        for players in range(1,6):
            with self.subTest(players=players):
                s.players = players
                factor = 2+players
                self.members(3)
                self.mod.start(self.steam,3,True)
                self.assertEqual(ds._limits(s,s.den),(8*factor,1,3,3))
                for n in range(3,3*factor):
                    self.members(n)
                    self.advance(.75)
                    self.assertEqual(ds._limits(s,s.den)[3],n)
                    self.advance(.25)
                    self.assertEqual(ds._limits(s,s.den)[3],n+1)
                self.members(3*factor)
                self.advance(4.)
                self.assertEqual(ds._limits(s,s.den),(8*factor,factor,3*factor,3*factor))
                self.assertEqual(self.mod.stop(),ds._OFF)
                self.assertEqual(ds._limits(s,s.den),(8,1,3,3))

    def test_late_discovery_during_fight_has_no_immediate_burst_or_delayed_catchup(self):
        s = self.s
        s.role = "host"
        s.memory[s.den+0x194] = 0
        self.mod.start(self.steam,3,True)
        s.memory[s.den+0x194] = 1
        s.memory[s.den+0x270] = 3
        self.members(3,6)
        self.advance(19.5)
        self.assertEqual(ds._limits(s,s.den),(8,1,3,3))
        self.advance(1.)
        self.assertEqual(ds._limits(s,s.den),(32,1,3,3))
        self.advance(30.)
        self.assertEqual(ds._limits(s,s.den),(32,2,4,4))
        self.members(4,7)
        self.advance(.5)
        self.assertEqual(ds._limits(s,s.den),(32,2,4,4))
        self.advance(.5)
        self.assertEqual(ds._limits(s,s.den),(32,3,5,5))
        self.assertEqual((s.memory[s.den+0x274],s.memory[s.den+0x278]),(7,4))

    def test_empty_and_underfilled_groups_do_not_bank_slots(self):
        s = self.s
        second = self.two_groups()
        self.advance(60.)
        self.assertEqual(ds._limits(s,s.den),(32,1,3,1))
        self.members(1)
        self.advance(10.)
        self.assertEqual(ds._limits(s,s.den),(32,1,3,1))
        self.advance()
        self.advance(20.)
        self.assertEqual(ds._limits(s,s.den),(32,2,4,2))
        self.assertEqual(ds._limits(s,second),(32,1,3,1))
        self.members(0,5)
        self.advance()
        self.assertEqual(ds._limits(s,s.den),(32,1,3,1))
        self.members(1,6)
        self.advance(20.)
        self.assertEqual(ds._limits(s,s.den),(32,1,3,1))
        self.advance()
        self.assertEqual(ds._limits(s,s.den),(32,2,4,2))

    def test_calm_and_alert_transitions_keep_the_stock_gap_without_banking_alert_slots(self):
        s = self.s
        self.members(1)
        self.mod.start(self.steam,3,True)
        self.advance()
        self.members(2)
        self.advance()
        self.members(3)
        self.advance(30.)
        self.assertEqual(ds._limits(s,s.den),(24,3,5,3))
        s.memory[s.den+0x270] = 5
        self.advance()
        self.assertEqual(ds._limits(s,s.den),(24,3,5,5))
        self.members(5)
        self.advance()
        self.assertEqual(ds._limits(s,s.den),(24,3,6,6))
        s.memory[s.den+0x270] = 3
        self.advance()
        self.assertEqual(ds._limits(s,s.den),(24,3,5,3))
        self.assertEqual(s.memory[s.den+0x278],5)
        self.assertEqual(self.mod.stop(),ds._OFF)
        self.assertEqual(ds._limits(s,s.den),s.original)

    def test_simultaneous_limits_stay_verifiable_without_lowering_the_total_budget(self):
        s = self.s
        s.role,s.players = "host",5
        for off,value in zip(ds._LIMITS,(25,19,20,20)):
            s.memory[s.den+off] = value
        self.members(20)
        self.mod.start(self.steam,3,True)
        for n in range(20,129):
            self.members(n)
            self.advance()
        self.assertEqual(ds._limits(s,s.den),(175,127,128,128))
        s.memory[s.den+0x270] = 127
        self.advance()
        self.assertEqual(ds._limits(s,s.den),(175,127,128,127))
        # The guard on the actual array must still reject an excessive count.
        s.arrays[s.den+0x258] = [0]*129
        self.assertEqual(self.advance(),ds._STALE)
        self.assertFalse(self.mod.active)
        self.assertEqual(ds._limits(s,s.den),(25,19,20,19))

    def test_departure_preserves_spawned_count_and_threat_switch(self):
        s = self.s
        s.role,s.players = "host",4
        s.memory[s.den+0x270] = 3
        self.members(3)
        self.assertIn("×6",self.mod.start(self.steam,3,True))
        for count in range(3,18):
            self.members(count)
            self.advance()
        self.assertEqual(ds._limits(s,s.den),(48,6,18,18))
        self.members(12,38)
        s.role = "solo"
        self.assertIn("8 → 38",self.mod.tick(self.steam))
        self.assertEqual(ds._limits(s,s.den),(38,3,9,9))
        s.role = "host"
        self.assertIn("×6",self.advance())
        self.assertEqual(ds._limits(s,s.den),(48,6,10,10))
        self.assertEqual(self.mod.stop(),ds._OFF)
        self.assertEqual(ds._limits(s,s.den),(8,1,3,3))
        self.assertEqual((s.memory[s.den+0x274],s.memory[s.den+0x278]),(38,12))

    def test_roster_change_during_discovery_uses_the_newest_valid_count(self):
        s = self.s
        def find(*args):
            s.role,s.players = "host",4
            return [s.den]
        self.scan.side_effect = find
        self.assertIn("×6",self.mod.start(self.steam,3,True))
        self.assertEqual(ds._limits(s,s.den),(48,1,3,1))
        self.assertEqual(s.writes,[s.den+0x250])
        self.assertEqual(self.mod.stop(),ds._OFF)
        self.assertEqual(ds._limits(s,s.den),s.original)

    def test_partial_resize_restores_original_or_current_threat_on_every_write_failure(self):
        s = self.s
        for fail in ds._LIMITS:
            with self.subTest(offset=fail):
                s.role = "solo"
                s.memory[s.den+0x270] = 1
                self.members(1)
                self.mod.start(self.steam,3,True)
                self.advance()
                self.assertEqual(ds._limits(s,s.den),(24,2,4,2))
                s.memory[s.den+0x270] = 4
                self.members(4)
                s.role,s.players = "host",4
                put = s._put
                def reject_once(*args):
                    if args[1] == s.reject:
                        s.reject = None
                        return False
                    return put(*args)
                s.reject = s.den+fail
                with patch.object(s,"_put",side_effect=reject_once):
                    self.advance()
                self.assertFalse(self.mod.active)
                self.assertIsNone(s.reject)
                self.assertEqual(ds._limits(s,s.den),(8,1,3,3))

    def test_foreign_limit_preserved_even_if_it_arrives_during_resize(self):
        s = self.s
        self.mod.start(self.steam,3,True)
        s.role = "host"
        put = s._put
        def mutate(*args):
            result = put(*args)
            if args[1] == s.den+0x250:
                s.memory[s.den+0x1F8] = 76
            return result
        with patch.object(s,"_put",side_effect=mutate):
            self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(ds._limits(s,s.den),(8,1,76,1))

    def test_eligibility_checked_again_before_resizing(self):
        s = self.s
        bad = self.bandits()
        self.members(1)
        self.mod.start(self.steam,2,True)
        self.advance()
        self.assertEqual(len(s.writes),4)
        s.role = "host"
        s.names[bad] = "GD_Population_Psycho.Balance.PawnBalance_Boss"
        self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(ds._limits(s,s.den),s.original)
        self.assertEqual(len(s.writes),8)

    def test_role_loss_in_resize_restores_all_owned_values(self):
        s = self.s
        s.role = "host"
        self.mod.start(self.steam,3,True)
        s.players = 4
        put = s._put
        def lose(*args):
            result = put(*args)
            s.role = "guest"
            return result
        with patch.object(s,"_put",side_effect=lose):
            self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(ds._limits(s,s.den),s.original)

    def test_foreign_change_preserved_and_threat_switch_restored(self):
        self.members(1)
        self.mod.start(self.steam,3,True)
        self.advance()
        self.s.memory[self.s.den+0x270] = 4
        self.s.memory[self.s.den+0x250] = 77
        self.mod.stop()
        self.assertEqual(ds._limits(self.s,self.s.den), (77,1,3,3))

    def test_idle_den_with_zero_calm_limit_restores_threatened_quota(self):
        self.s.memory[self.s.den+0x1F4] = self.s.memory[self.s.den+0x270] = 0
        self.mod.start(self.steam,3,True)
        self.s.memory[self.s.den+0x270] = 3
        self.members(3)
        self.advance()
        self.advance()
        self.assertEqual(ds._limits(self.s,self.s.den),(24,0,4,4))
        self.mod.stop()
        self.assertEqual(ds._limits(self.s,self.s.den), (8,0,3,3))

    def test_throttle_discovery_but_validate_existing_groups_every_tick(self):
        with patch.object(ds, "monotonic", return_value=100.) as clock:
            self.mod.start(self.steam,2,True)
            for now in range(101,115):
                clock.return_value = now
                self.mod.tick(self.steam)
            self.scan.assert_called_once()
            clock.return_value = 121.
            self.mod.tick(self.steam)
            self.assertEqual(self.scan.call_count, 2)
            self.s.memory[self.s.den+0x20C] = self.s.actor
            self.mod.tick(self.steam)
            self.assertFalse(self.mod.active)
            self.assertEqual(self.scan.call_count, 2)
            self.assertEqual(ds._limits(self.s,self.s.den), self.s.original)

    def two_groups(self):
        s = self.s
        s.role = "host"
        second = s.make(ds._DEN,"SouthernShelf_P.TheWorld:PersistentLevel.PopulationOpportunityDen_8")
        s.editable.add(second)
        for offset in (0x34,0xE0,0x194,0x214,0x254,*ds._LIMITS):
            s.memory[second+offset] = s.memory[s.den+offset]
        s.arrays[second+0x198] = [s.point]
        self.scan.return_value = [s.den,second]
        self.assertIn("Gruppi compatibili 2",self.mod.start(self.steam,3,True))
        for den in s.editable:
            self.assertEqual(ds._limits(s,den),(32,1,3,1))
        return second

    def test_global_turns_are_fair_after_delays_and_never_change_fixed_totals(self):
        s = self.s
        first, second = s.den, self.two_groups()
        self.mod.stop()
        self.mod = ds.DenScale(fixed=True)
        s.players = 5
        for den in (first,second):
            s.memory[den+0x270] = 3
            self.members(3,den=den)
        self.scan.return_value = [second,first]
        self.mod.start(self.steam,2,True)
        self.assertEqual(self.mod.metrics(),(2,0.))
        # Discovery order must not monopolize turns. A long delay never
        # releases accumulated turns in a single poll.
        for turn,expected in enumerate(((4,3),(4,4),(5,4),(5,5),(6,5),(6,6))):
            self.advance(90. if turn==0 else 1.)
            self.assertEqual(self.mod.metrics()[0],1 if turn<5 else 0)
            for den,active in zip((first,second),expected):
                self.assertEqual(ds._limits(s,den)[0],16)
                self.assertEqual(ds._limits(s,den)[3],active)
                self.members(active,den=den)
            self.advance(0.)
            self.assertEqual(tuple(ds._limits(s,d)[3] for d in (first,second)),expected)
        self.assertEqual(self.mod.metrics(),(0,0.))
        self.assertEqual(self.mod.stop(),ds._OFF)
        for d in (first,second):
            self.assertEqual(ds._limits(s,d),(8,1,3,3))

    def test_pressure_delays_global_and_local_grants_and_recovers_without_bursts(self):
        s = self.s
        other = self.two_groups()
        for level in (-1,True,1.,3,None):
            with self.assertRaises(ValueError):
                self.mod.set_pressure(level)
        for den in s.editable:
            self.members(1,den=den)
        self.mod.set_pressure(2)
        self.advance(0.)
        self.advance(2.)
        self.assertEqual(self.mod.metrics()[0],2)
        self.assertEqual(len(s.writes),2)
        self.advance(.5)
        self.assertEqual(ds._limits(s,s.den),(32,2,4,2))
        self.members(2)
        self.mod.set_pressure(1)
        self.advance(1.)
        self.assertEqual(ds._limits(s,other),(32,1,3,1))
        self.advance(.5)
        self.assertEqual(ds._limits(s,other),(32,2,4,2))
        self.mod.set_pressure(0)
        self.advance(.5)
        self.assertEqual(ds._limits(s,s.den)[3],2)
        self.advance(.5)
        self.assertEqual(ds._limits(s,s.den)[3],3)

    def combat(self,*rows,stamp=None,players=None):
        s = self.s
        self.mod.set_combat((self.clock.return_value if stamp is None else stamp,
                             s.authority(),s.players if players is None else players,tuple(rows)))

    def start_monitored(self,alert=True):
        s = self.s
        s.role = "host"
        self.mod = ds.DenScale(fixed=True)
        s.memory[s.point+0x60] = 100.
        s.memory[s.den+0x270] = 3 if alert else 1
        self.members(3 if alert else 1)
        self.combat((150.,100.,0.,False))
        self.mod.start(self.steam,2,True)

    def test_close_alerted_den_counts_its_own_guests_and_keeps_x2(self):
        self.start_monitored()
        s = self.s
        self.assertEqual(self.mod.combat_metrics(),dict(active_enemies=3,fighting=1,dens=[1,0,0,0,0,0,0,0]))
        self.advance(1.5)
        self.assertEqual(ds._limits(s,s.den),(16,1,3,3))
        self.advance(.2)
        self.assertEqual(ds._limits(s,s.den),(16,2,4,4))
        self.assertEqual(self.mod.combat_metrics(),dict(active_enemies=3,fighting=1,dens=[1,0,0,0,0,0,0,0]))
        self.clock.return_value = 10.
        self.assertEqual(self.mod.combat_metrics(),{})
        self.mod.stop()
        self.assertEqual(ds._limits(s,s.den),(8,1,3,3))

    def test_calm_group_requires_nearby_combat_and_rechecks_height(self):
        self.start_monitored(alert=False)
        s = self.s
        for contact in ((150.,100.,0.,False),(200.,100.,1800.,True),
                        (4700.,100.,0.,True),(float("nan"),100.,0.,True)):
            self.combat(contact)
            self.advance(2.)
            self.assertEqual(ds._limits(s,s.den),(16,1,3,1))
        # Time out of range gives no immediate turn.
        self.combat((150.,100.,0.,True))
        self.advance(.1)
        self.assertEqual(ds._limits(s,s.den),(16,1,3,1))
        self.advance(1.7)
        self.assertEqual(ds._limits(s,s.den),(16,2,4,2))

    def test_no_free_slot_when_host_is_alone_or_telemetry_is_stale(self):
        self.start_monitored()
        s = self.s
        self.advance(3.5)
        self.assertEqual(self.mod.combat_metrics(),dict(active_enemies=3,dens=[1,0,0,0,0,0,0,0]))
        for sample in (None,(self.clock.return_value,s.authority(),2,()),
                       (self.clock.return_value,(1,2,3),2,((120.,100.,10.,True),))):
            self.mod.set_combat(sample)
            self.advance(.5)
        s.players = 1
        self.combat()
        self.advance(2.)
        self.assertEqual(ds._limits(s,s.den),(16,1,3,3))
        self.assertEqual(self.mod.combat_metrics(),dict(active_enemies=3,fighting=0,dens=[1,0,0,0,0,0,0,0]))

    def test_pressure_releases_only_vacant_bonus_slots_and_never_changes_budget(self):
        self.start_monitored()
        s = self.s
        self.advance(1.8)
        self.members(4)
        self.mod.set_pressure(2)
        self.combat((150.,100.,0.,False))
        self.advance(2.)
        self.assertEqual(ds._limits(s,s.den),(16,2,4,4))
        self.members(3,4)
        self.advance(.2)
        self.assertEqual(ds._limits(s,s.den),(16,1,3,3))
        self.assertEqual(s.memory[s.den+0x274],4)
        self.assertEqual(s.memory[s.den+0x278],3)
        self.mod.set_pressure(0)
        self.combat((150.,100.,0.,False))
        self.advance(.5)
        self.assertEqual(ds._limits(s,s.den)[3],3)
        self.advance(1.8)
        self.assertEqual(ds._limits(s,s.den)[3],4)

    def test_recheck_before_grant_on_guest_departure_even_when_mult_is_fixed(self):
        self.start_monitored()
        s = self.s
        self.enterContext(patch.object(ds.live,"party_size",side_effect=[2,1]))
        self.advance(2.)
        self.assertEqual(ds._limits(s,s.den),(16,1,3,3))
        self.assertNotIn("fighting",self.mod.combat_metrics())

    def test_nearby_enemy_already_validated_by_den_can_follow_team(self):
        self.start_monitored()
        s = self.s
        s.arrays[s.den+0x258] = [s.actor]
        s.memory[s.actor+0xE0] = s.world
        s.memory[s.actor+0x680] = s.bal
        s.memory[s.point+0x60] = 20000.
        s.memory[s.actor+0x60] = 100.
        self.advance(2.)
        self.assertEqual(ds._limits(s,s.den)[3],4)
        s.memory[s.actor+0xB8] = 16
        self.advance(.5)
        self.assertEqual(ds._limits(s,s.den)[3],3)

    def test_queued_den_is_rechecked_on_every_poll_and_cannot_grant_after_disable(self):
        s = self.s
        other = self.two_groups()
        for den in s.editable:
            self.members(1,den=den)
        self.advance(0.)
        self.advance()
        self.assertEqual(self.mod.metrics()[0],1)
        self.members(2)
        s.memory[other+0x194] = 0
        self.advance()
        self.assertEqual(ds._limits(s,other),s.original)
        self.assertEqual(ds._limits(s,s.den),(32,3,5,3))
        self.assertEqual(self.mod.metrics()[0],0)
        self.members(3)
        self.advance(.25)
        self.assertEqual(self.mod.metrics()[0],1)
        s.memory[s.den+0x20C] = s.actor
        self.assertEqual(self.advance(.25),ds._STALE)
        self.assertEqual(ds._limits(s,s.den),s.original)
        self.assertEqual(self.mod.metrics(),(0,0.))

    def test_worker_discovery_is_bounded_and_restarts_from_a_fresh_table(self):
        s = self.s
        s._class_hints = {}
        windows = []
        def page(session,kind,*,window):
            self.assertFalse(session.change)
            self.assertEqual(kind,ds._DEN)
            start,end = window
            self.assertLessEqual(end,session.count)
            windows.append(window)
            self.clock.return_value += .03
            return [s.den] if start <= s.memory[s.den+0x20] < end else []
        self.scan.side_effect = page
        self.mod.set_pressure(2)
        width = (s.count+3)//4
        with patch.object(ds,"_BLOCK",width):
            self.mod.start(self.steam,2,True)
            self.assertEqual(windows,[(s.count-width,s.count)])
            self.assertEqual(self.mod.metrics(),(0,30.))
            self.assertFalse(s.writes)
            self.mod.set_pressure(0)
            self.advance()
            self.assertEqual(len(windows),4)
            self.assertEqual(self.mod.metrics(),(0,90.))
            self.assertEqual([i for a,b in reversed(windows) for i in range(a,b)],list(range(s.count)))
            self.assertEqual(ds._limits(s,s.den),(16,1,3,1))
            self.advance()
            self.assertEqual(len(windows),4)
            self.assertEqual(self.mod.metrics(),(0,0.))
            s.make("Unrelated")
            self.advance(20.)
            self.assertEqual(windows[4],(s.count-width,s.count))
            self.assertIsNotNone(self.mod._scan_until)
            self.mod.stop()
            self.assertIsNone(self.mod._scan_until)
            self.assertEqual(self.mod.metrics(),(0,0.))
            self.assertEqual(ds._limits(s,s.den),s.original)

    def test_batched_discovery_caps_work_even_without_a_timer_and_rechecks_authority(self):
        s = self.s
        s._class_hints = {}
        self.scan.return_value = []
        with patch.object(ds,"_BLOCK",1):
            self.mod.start(self.steam,2,True)
            self.assertEqual(self.scan.call_count,ds._DISCOVERY_BLOCKS[0])
            self.mod.set_pressure(2)
            self.advance()
            self.assertEqual(self.scan.call_count,ds._DISCOVERY_BLOCKS[0]+ds._DISCOVERY_BLOCKS[2])
            s.role = "guest"
            self.advance()
            self.assertFalse(self.mod.active or s.writes)
            self.assertIsNone(self.mod._scan_until)

    def test_busy_worker_resumes_at_next_page_and_keeps_checked_den_grants(self):
        self.start_monitored()
        s = self.s
        s._class_hints = {}
        self.mod._scan_at = 0.
        pages = []
        def page(session,kind,*,window):
            pages.append(window)
            self.clock.return_value += .013
            return []
        self.scan.side_effect = page
        with patch.object(ds,"_BLOCK",8):
            self.mod.set_discovery(2,lambda:len(pages)<1)
            self.advance(1.7)
            self.assertEqual(pages,[(s.count-2,s.count)])
            self.assertEqual(ds._limits(s,s.den),(16,2,4,4))
            self.advance(.1)
            self.assertEqual(len(pages),1)
            self.mod.set_discovery(2,lambda:True)
            self.advance(.1)
            self.assertEqual(self.mod.metrics()[1],26.)
            self.assertEqual(pages[1:],[(s.count-4,s.count-2),(s.count-6,s.count-4)])
            self.mod.set_discovery(0,lambda:True)
            self.advance(.1)
            self.assertEqual(pages[3],(s.count-14,s.count-6))
            s.role = "guest"
            self.advance(.1)
            self.assertFalse(self.mod.active)
            self.assertEqual(ds._limits(s,s.den),(8,1,3,3))

    def test_disabled_den_only_restores_its_limits_and_can_return_after_rescan(self):
        s = self.s
        with patch.object(ds,"monotonic",return_value=100.) as clock:
            second = self.two_groups()
            self.members(1,den=second)
            self.mod.tick(self.steam)
            clock.return_value += 1.
            self.mod.tick(self.steam)
            self.assertEqual(ds._limits(s,second),(32,2,4,2))
            before = len(s.writes)
            s.memory[second+0x194] = 0
            s.memory[second+0x270] = 4
            self.members(0,5,den=second)
            self.assertIn("Gruppi compatibili 1",self.mod.tick(self.steam))
            self.assertEqual(ds._limits(s,s.den),(32,1,3,1))
            self.assertEqual(ds._limits(s,second),(8,1,3,3))
            self.assertEqual(s.memory[second+0x274],5)
            self.assertEqual(s.writes[before:],[second+off for off in ds._LIMITS])
            s.memory[second+0x194] = 1
            self.mod.tick(self.steam)
            self.scan.assert_called_once()
            clock.return_value = 121.
            self.assertIn("Gruppi compatibili 2",self.mod.tick(self.steam))
            self.assertEqual(ds._limits(s,second),(32,1,3,3))
            self.assertEqual(self.mod.stop(),ds._OFF)
            self.assertEqual(ds._limits(s,s.den),s.original)
            self.assertEqual(ds._limits(s,second),(8,1,3,3))

    def test_last_den_disabled_keeps_watching_for_new_groups(self):
        s = self.s
        self.mod.start(self.steam,3,True)
        s.memory[s.den+0x194] = 0
        self.assertIn("In attesa",self.mod.tick(self.steam))
        self.assertTrue(self.mod.active)
        self.assertEqual(ds._limits(s,s.den),s.original)
        self.assertEqual(self.mod.stop(),ds._OFF)

    def test_deleted_den_does_not_cancel_healthy_group_on_roster_resize(self):
        s = self.s
        second = self.two_groups()
        s.memory[second+0xB8] = 16
        s.editable.remove(second)
        s.players = 4
        self.assertIn("×6 · Gruppi compatibili 1",self.mod.tick(self.steam))
        self.assertEqual(ds._limits(s,s.den),(48,1,3,1))
        self.assertEqual(self.mod.stop(),ds._OFF)
        self.assertEqual(ds._limits(s,s.den),s.original)
        self.assertEqual(ds._limits(s,second),(32,1,3,1))

    def test_recycled_slot_is_not_adopted_on_the_retirement_pass(self):
        s = self.s
        with patch.object(ds,"monotonic",return_value=100.) as clock:
            second = self.two_groups()
            s.editable.remove(second)
            new = s.make(ds._DEN,"SouthernShelf_P.TheWorld:PersistentLevel.PopulationOpportunityDen_9")
            for offset in (0x20,0x34,0xE0,0x194,0x214,0x254):
                s.memory[new+offset] = s.memory[second+offset]
            for offset,value in zip(ds._LIMITS,s.original):
                s.memory[new+offset] = value
            s.arrays[new+0x198] = [s.point]
            s.table[s.memory[second+0x20]] = new
            self.scan.return_value = [s.den,new]
            clock.return_value = 121.
            self.assertIn("Gruppi compatibili 1",self.mod.tick(self.steam))
            self.assertEqual(len(s.writes),2)
            self.assertEqual(self.mod.stop(),ds._OFF)

    def test_removal_between_scan_and_restore_never_writes_to_old_address(self):
        s = self.s
        second = self.two_groups()
        s.memory[second+0x194] = 0
        s.editable.remove(second)
        def transition(session,player):
            if session.change:
                session.table[session.memory[second+0x20]] = 0
            return session.party_size(player)
        with patch.object(ds.live,"party_size",side_effect=transition):
            self.assertIn("Gruppi compatibili 1",self.mod.tick(self.steam))
        self.assertEqual(len(s.writes),2)
        self.assertEqual(self.mod.stop(),ds._OFF)

    def test_disabled_den_with_foreign_limit_still_stops_and_preserves_it(self):
        s = self.s
        second = self.two_groups()
        s.memory[second+0x194] = 0
        s.memory[second+0x250] = 59
        self.assertEqual(self.mod.tick(self.steam),ds._STALE)
        self.assertFalse(self.mod.active)
        self.assertEqual(ds._limits(s,s.den),s.original)
        self.assertEqual(ds._limits(s,second),(59,1,3,1))

    def test_unconfirmed_disabled_den_restore_still_stops_all_groups(self):
        s = self.s
        second = self.two_groups()
        s.memory[second+0x194] = 0
        s.reject = second+0x250
        self.assertEqual(self.mod.tick(self.steam),ds._INCOMPLETE)
        self.assertFalse(self.mod.active)
        self.assertEqual(ds._limits(s,s.den),s.original)
        self.assertEqual(ds._limits(s,second),(32,1,3,1))

    def test_foreign_edit_during_retirement_is_preserved_and_flagged(self):
        s = self.s
        second = self.two_groups()
        s.memory[second+0x194] = 0
        put = s._put
        def intervene(*args):
            result = put(*args)
            if args[1] == second+0x250:
                s.memory[second+0x1F8] = 77
            return result
        with patch.object(s,"_put",side_effect=intervene):
            self.assertEqual(self.mod.tick(self.steam),ds._INCOMPLETE)
        self.assertFalse(self.mod.active)
        self.assertEqual(ds._limits(s,s.den),s.original)
        self.assertEqual(ds._limits(s,second),(8,1,77,1))

    def test_disabled_den_with_new_mission_link_still_stops_all_groups(self):
        s = self.s
        second = self.two_groups()
        s.memory[second+0x194] = 0
        s.memory[second+0x20C] = s.actor
        self.assertEqual(self.mod.tick(self.steam),ds._STALE)
        self.assertFalse(self.mod.active)
        for den in s.editable:
            self.assertEqual(ds._limits(s,den),s.original)

    def fixed_pair(self):
        second = self.two_groups()
        self.mod.stop()
        self.mod = ds.DenScale(fixed=True)
        self.s.players = 5
        self.s.writes.clear()
        return self.s.den,second

    def test_server_mission_link_only_retires_affected_den(self):
        s = self.s
        first,second = self.fixed_pair()
        for den,limits in ((first,(2,2,2,2)),(second,(5,3,3,3))):
            s.memory.update({den+k:v for k,v in zip(ds._LIMITS,limits)})
        self.members(3,den=second)
        self.mod.start(self.steam,2,True)
        self.mod.set_combat(None)
        self.assertIn("7 → 14",self.advance())
        s.memory[second+0x194] = 0
        s.memory[second+0x20C] = s.actor
        self.assertIn("2 → 4",self.advance())
        self.assertEqual(ds._limits(s,first),(4,2,2,2))
        self.assertEqual(ds._limits(s,second),(5,3,3,3))
        self.assertEqual(self.mod.diagnostics(),(1,0,0))
        self.assertEqual(self.mod.combat_metrics()["dens"],[1,0,0,1,0,0,0,0])
        s.memory[second+0x194] = 1
        self.advance(21.)
        self.assertEqual(ds._limits(s,second),(5,3,3,3))
        self.assertEqual(self.mod.diagnostics(),(1,0,0))
        self.assertEqual(self.mod.stop(),ds._OFF)
        self.assertEqual(ds._limits(s,first),(2,2,2,2))
        self.assertEqual(self.mod.diagnostics(),(0,0,0))

    def test_server_isolation_rechecks_writable_snapshot_and_cannot_adopt_scripted_den(self):
        s = self.s
        first,second = self.fixed_pair()
        s.memory[second+0x194] = 0
        self.mod.start(self.steam,2,True)
        s.memory[second+0x194] = 1
        def transition(session,player):
            if session.change:
                session.memory[second+0x20C] = s.actor
            return session.party_size(player)
        with patch.object(ds.live,"party_size",side_effect=transition):
            self.advance()
        self.assertEqual(self.mod.diagnostics(),(0,0,0))
        self.assertEqual(ds._limits(s,first),(16,1,3,1))
        self.assertEqual(ds._limits(s,second),s.original)
        self.assertEqual(self.mod.combat_metrics()["dens"],[1,0,0,1,0,0,0,0])
        s.memory[second+0x20C] = 0
        self.advance(21.)
        s.memory[second+0x194] = 0
        with patch.object(ds.live,"party_size",side_effect=transition):
            self.advance()
        self.assertEqual(self.mod.diagnostics(),(1,0,0))
        self.assertEqual(ds._limits(s,first),(16,1,3,1))
        self.assertEqual(ds._limits(s,second),s.original)

    def test_server_uncertain_isolation_still_stops_globally(self):
        s = self.s
        first,second = self.fixed_pair()
        for failure in ("foreign","rollback","authority","population"):
            with self.subTest(failure=failure),patch.dict(s.memory):
                self.mod.start(self.steam,2,True)
                s.memory[second+0x20C] = s.actor
                if failure=="foreign":
                    s.memory[second+0x250] = 71
                elif failure=="rollback":
                    s.reject = second+0x250
                elif failure=="population":
                    s.memory[second+0x214] = s.actor
                def transition(session,player):
                    if session.change and failure=="authority":
                        raise PatchError("not host")
                    return session.party_size(player)
                with patch.object(ds.live,"party_size",side_effect=transition):
                    note = self.advance()
                s.reject = None
                self.assertFalse(self.mod.active)
                self.assertEqual(ds._limits(s,first),s.original)
                if failure=="foreign":
                    self.assertEqual(ds._limits(s,second)[0],71)
                elif failure=="rollback":
                    self.assertEqual(note,ds._INCOMPLETE)
                elif failure=="population":
                    self.assertEqual(ds._limits(s,second)[0],16)
                self.assertEqual(self.mod.diagnostics(),(0,0,0))

    def test_disabled_slot_rechecked_before_rescan_with_one_admission_per_poll(self):
        s = self.s
        first,second = self.fixed_pair()
        self.scan.reset_mock()
        for den in (first,second):
            s.memory[den+0x194] = 0
        self.mod.start(self.steam,2,True)
        for den in (first,second):
            s.memory[den+0x194] = 1
            self.members(1,den=den)
        self.mod.set_discovery(2,lambda:False)
        self.advance()
        self.assertFalse(s.writes)
        self.mod.set_discovery(2,lambda:True)
        self.advance()
        self.assertEqual(self.mod.diagnostics(),(0,1,0))
        self.assertEqual(ds._limits(s,first),(16,1,3,1))
        self.assertEqual(ds._limits(s,second),s.original)
        self.advance()
        self.assertEqual(self.mod.diagnostics(),(0,2,0))
        self.assertEqual(ds._limits(s,second),(16,1,3,1))
        self.scan.assert_called_once()
        self.assertEqual(self.mod.combat_metrics()["dens"],[2,0,0,0,0,0,0,0])

    def test_quick_checks_rotate_and_drop_a_recycled_slot(self):
        s = self.s
        first,second = self.fixed_pair()
        for den in (first,second):
            s.memory[den+0x194] = 0
        self.mod.start(self.steam,2,True)
        s.memory[second+0x194] = 1
        with patch.object(ds,"_WATCH_CHECKS",(1,1,1)):
            self.advance()
            self.assertFalse(s.writes)
            self.advance()
            self.assertEqual(ds._limits(s,second)[0],16)
        s.table[s.memory[first+0x20]] = s.actor
        s.memory[first+0x194] = 1
        self.advance()
        self.assertEqual(ds._limits(s,first),s.original)
        self.assertFalse(self.mod._watch)
        self.assertEqual(self.mod.diagnostics(),(0,1,0))

    def test_quick_checks_share_a_wall_time_budget_and_bound_retained_slots(self):
        s = self.s
        first,second = self.fixed_pair()
        for den in (first,second):
            s.memory[den+0x194] = 0
        self.mod.start(self.steam,2,True)
        s.memory[second+0x194] = 1
        self.mod.set_pressure(2)
        resolve = s._object
        def delayed(slot):
            self.clock.return_value += ds._WATCH_SECONDS[2]+.0001
            return resolve(slot)
        with patch.object(s,"_object",side_effect=delayed):
            self.advance()
        self.assertFalse(s.writes)
        self.advance()
        self.assertEqual(ds._limits(s,second)[0],16)
        for slot in range(1000,1000+ds._WATCH_LIMIT*2):
            self.mod._classify(slot,ds._DISABLED)
        self.assertEqual(len(self.mod._watch),ds._WATCH_LIMIT)
        self.mod.stop()
        self.assertFalse(self.mod._watch)

    def test_server_diagnostics_clamp_counts_without_truncating_to_zero(self):
        self.mod = ds.DenScale(fixed=True)
        self.mod._diagnostics = (65534,65534,65534)
        for i in range(3):
            self.mod._count(i)
            self.mod._count(i)
        self.assertEqual(self.mod.diagnostics(),(65535,65535,65535))

    def test_exhausted_at_first_eligible_sighting_is_counted_once_without_reopening(self):
        s = self.s
        first,second = self.fixed_pair()
        s.memory[first+0x194] = 0
        self.mod.start(self.steam,2,True)
        s.memory[first+0x194] = 1
        s.memory[second+0x194] = 0
        for den in (first,second):
            self.members(0,8,den=den)
        self.advance()
        self.assertEqual(self.mod.diagnostics(),(0,0,1))
        s.memory[second+0x194] = 1
        for _ in range(3):
            self.advance(21.)
            self.assertEqual(self.mod.diagnostics(),(0,0,1))
            for den in (first,second):
                self.assertEqual(ds._limits(s,den),s.original)
                self.assertEqual(s.memory[den+0x274],8)
        self.assertTrue(self.mod.active)
        self.mod.stop()
        self.assertEqual(self.mod.diagnostics(),(0,0,0))
        self.assertFalse(self.mod._watch or self.mod._examined)

    def test_reject_wrong_build_guest_and_invalid_settings(self):
        for value in (0, True, 4, 1.5):
            self.mod.start(self.steam, value, False)
        self.mod.start(dict(self.steam,build="unknown"), 2, False)
        self.s.role = "guest"
        self.mod.start(self.steam, 2, False)
        self.assertFalse(self.mod.active or self.s.writes)

    def test_host_loses_authority_during_activation(self):
        self.s.role = "host"
        put = self.s._put

        def lose_host(*args):
            result = put(*args)
            self.s.role = "guest"
            return result

        with patch.object(self.s, "_put", side_effect=lose_host):
            self.mod.start(self.steam, 2, False)
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s.writes, [self.s.den+0x250]*2)
        self.assertEqual(ds._limits(self.s,self.s.den), self.s.original)

    def test_abort_new_discovery_when_host_becomes_guest(self):
        self.s.role = "host"
        self.scan.return_value = []
        with patch.object(ds, "monotonic", return_value=100.) as clock:
            self.mod.start(self.steam, 2, False)
            self.assertTrue(self.mod.active)
            self.assertFalse(self.s.writes)

            def lose_host(*args):
                self.s.role = "guest"
                return [self.s.den]

            self.scan.side_effect = lose_host
            clock.return_value = 121.
            self.mod.tick(self.steam)
            self.assertEqual(self.scan.call_count, 2)
        self.assertFalse(self.mod.active or self.s.writes)

    def test_stop_on_authority_loss_and_rollback_on_write_error(self):
        self.s.reject = self.s.den + 0x1F8
        self.members(1)
        self.mod.start(self.steam, 2, False)
        self.advance()
        self.assertFalse(self.mod.active)
        self.assertEqual(ds._limits(self.s,self.s.den), self.s.original)
        self.s.reject = None
        self.mod.start(self.steam, 2, False)
        self.s.role = "host"
        self.mod.tick(self.steam)
        self.assertTrue(self.mod.active)
        self.s.role = "guest"
        self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(ds._limits(self.s,self.s.den), self.s.original)

    def test_never_restore_to_reused_slot(self):
        self.members(1)
        self.mod.start(self.steam, 2, False)
        self.advance()
        self.s.table[self.s.memory[self.s.den+0x20]] = self.s.actor
        self.mod.stop()
        self.assertEqual(len(self.s.writes),4)

    def test_process_stamp_change_never_writes(self):
        self.members(1)
        self.mod.start(self.steam, 2, False)
        self.advance()
        self.s.identity += (0,)
        self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(len(self.s.writes),4)

    def test_wrong_reflected_offset(self):
        field = self.s.meta[self.s.schema[ds._DEN]]["MaxTotalActors"]
        self.s.memory[field + 0x60] = 0x244
        self.assertIn("non riconosciuta", self.mod.start(self.steam, 2, False))
        self.assertFalse(self.s.writes)

    def test_only_stock_rakk_second_playthrough_size_adjustment(self):
        s = self.s
        action = s.make("Behavior_ChangeScale")
        s.memory[action + 0x28] = s.bal
        s.arrays[s.bal+0x44] = [0, 0]
        row = 0x900000 + s.bal + 0x44
        s.arrays[row + 80 + 0x1C] = [action]
        self.assertIn("×2", self.mod.start(self.steam,2,True))
        self.mod.stop()
        s.writes.clear()
        for data, replacements in ((s.kinds,{action:"Behavior_SpawnItems"}),
                                   (s.memory,{action+0x28:s.actor}),
                                   (s.arrays,{row+0x1C:[action]}),
                                   (s.arrays,{row+80+0x1C:[action,action]})):
            with patch.dict(data,replacements):
                self.mod.start(self.steam,2,True)
                self.mod.stop()
                self.assertFalse(s.writes)

    def test_reject_mission_aspects_modifications_and_mission_members(self):
        s = self.s
        for header in (s.den+0x1C4, s.point+0x1B8):
            with patch.dict(s.arrays, {header:[s.actor]}):
                self.mod.start(self.steam,3,True)
                self.mod.stop()
                self.assertFalse(s.writes)
        s.arrays[s.den+0x258] = [s.actor]
        s.memory[s.actor+0x680] = s.bal
        s.memory[s.actor+0xE0] = s.world
        s.memory[s.actor+0x11A4] = s.actor
        self.mod.start(self.steam,3,True)
        self.assertFalse(s.writes)

    def test_no_scripted_mixed_special_friendly_or_exhausted_dens(self):
        s, d = self.s, self.s.den
        for address, value in ((d+0x194,3),(d+0x1B0,1),(d+0x20C,1),(d+0x21C,32),(d+0x21C,1),
                               (d+0x248,1),(d+0x250,1),(d+0x250,129),(d+0x274,8),(d+0x280,1),
                               (s.point+0x238,1),(s.bal+0x54,1),(s.bal+0x40,1),(s.team+0x3C,2)):
            with self.subTest(address=address), patch.dict(s.memory, {address:value}):
                self.mod.start(self.steam,3,True)
                self.mod.stop()
                self.assertFalse(s.writes)
        s.variant("Rakk","RakkBadass")
        self.mod.start(self.steam,3,True)
        self.assertFalse(s.writes)

    def test_den_diagnostics_deduplicate_and_expire_even_with_no_adoptions(self):
        s = self.s
        self.mod = ds.DenScale(fixed=True)
        self.scan.return_value = [s.den,s.den]
        for code,source,change in (
            (1,s.memory,{s.den+0x194:0}),
            (2,s.names,{s.den:"DLC_RaidBoss_P.TheWorld:PersistentLevel.PopulationOpportunityDen_1"}),
            (3,s.memory,{s.den+0x1B0:s.actor}),
            (3,s.arrays,{s.point+0x1B8:[s.actor]}),
            (4,s.memory,{s.den+0x21C:1}),
            (5,s.names,{s.bal:"GD_Population_Rakk.Balance.PawnBalance_RakkOther"}),
            (6,s.arrays,{s.den+0x198:[0]}),
        ):
            with self.subTest(code=code),patch.dict(source,change):
                self.mod.start(self.steam,2,True)
                expected = [int(i==code) for i in range(8)]
                self.assertEqual(self.mod.combat_metrics(),dict(dens=expected))
                self.mod.combat_metrics()["dens"][0] = 77
                self.assertEqual(self.mod.combat_metrics()["dens"],expected)
                self.clock.return_value += 6.
                self.assertEqual(self.mod.combat_metrics(),{})
                self.mod.stop()
                self.assertFalse(s.writes)
        self.mod.start(self.steam,2,True)
        self.assertEqual(self.mod.combat_metrics()["dens"],[1,0,0,0,0,0,0,0])
        s.memory[s.den+0x194] = 0
        self.advance()
        self.assertEqual(self.mod.combat_metrics()["dens"],[0,1,0,0,0,0,0,0])
        self.assertEqual(ds._limits(s,s.den),s.original)
        s.memory[s.den+0x194] = 1
        self.advance(20.)
        self.assertEqual(self.mod.combat_metrics()["dens"],[1,0,0,0,0,0,0,0])

    def test_partial_scan_flag_and_duplicate_exclusions_across_pages(self):
        s = self.s
        self.mod = ds.DenScale(fixed=True)
        s._class_hints = {}
        s.memory[s.den+0x194] = 0
        self.scan.side_effect = lambda *a,**k:(s.den,s.den)
        with patch.object(ds,"_BLOCK",s.count//2+1),patch.object(ds,"_DISCOVERY_BLOCKS",(1,1,1)):
            self.mod.start(self.steam,2,True)
            self.assertEqual(self.mod.combat_metrics()["dens"],[0,1,0,0,0,0,0,1])
            self.advance()
            self.assertEqual(self.mod.combat_metrics()["dens"],[0,1,0,0,0,0,0,0])
            self.assertFalse(s.writes)
            self.mod.stop()
            self.assertEqual(self.mod.combat_metrics(),{})

    def test_new_streaming_areas_require_stock_tables_and_matching_family(self):
        s = self.s
        s.names[s.den] = "Aster_Forest_P.TheWorld:PersistentLevel.PopulationOpportunityDen_22"
        s.names[s.pop] = "GD_Aster_Population_Rakk.Population.PopDef_Rakk"
        table = s.table_for(s.bal)
        self.mod.start(self.steam,2,True)
        self.assertFalse(s.writes)
        self.mod.stop()
        self.mod = ds.DenScale(fixed=True)
        for source,change in (
            (s.names,{s.pop:"GD_Aster_Population_Loader.Population.PopDef_LoaderEXP"}),
            (s.names,{s.pop:"GD_Aster_Population_Rakk.Population.PopDef_RakkMission"}),
            (s.names,{table:"GD_Itempools.ListDefs.Reward"}),
            (s.arrays,{s.bal+0xB8:[table,table]}),
            (s.memory,{s.point+0x238:s.actor}),
            (s.memory,{s.team+0x3C:1}),
        ):
            with self.subTest(change=change),patch.dict(source,change):
                self.mod.start(self.steam,2,True)
                self.mod.stop()
                self.assertFalse(s.writes)
        self.mod.start(self.steam,2,True)
        self.assertEqual(ds._limits(s,s.den),(16,1,3,1))
        s.memory[s.den+0x1B0] = s.actor
        self.advance()
        # Even the last group is retired locally on a server. Continue to
        # discover other groups without keeping any grant on a scripted den.
        self.assertTrue(self.mod.active)
        self.assertFalse(self.mod._records)
        self.assertEqual(self.mod.diagnostics(),(1,0,0))
        self.assertEqual(ds._limits(s,s.den),s.original)

    def test_outwash_hyperion_mix_requires_all_variants_and_checked_native_action(self):
        s = self.s
        s.names[s.den] = "Outwash_Dam.TheWorld:PersistentLevel.PopulationOpportunityDen_6"
        s.names[s.pop] = "GD_Population_Hyperion.Population.PopDef_HyperionMix_Grass"
        s.names[s.bal] = "GD_Population_Loader.Balance.PawnBalance_LoaderGUN"
        s.table_for(s.bal)
        for family,name in (("Loader","LoaderEXP"),("Loader","LoaderSGT"),("Engineer","Engineer"),
                            ("Probe","ProbeRepair"),("Loader","LoaderBadass"),("Loader","LoaderSuperBadass"),
                            ("Probe","ProbeRepairBadass")):
            bal = s.variant(family,name)
            s.memory[bal+0x54] = int(name.endswith("Badass"))
            table = ("SuperBadassEnemyGunsAndGear" if name.endswith("SuperBadass") else
                     "BadassEnemyGunsAndGear" if name.endswith("Badass") else
                     "StandardEnemyHealthCashAmmoOnly" if family=="Probe" else "StandardEnemyGunsAndGear")
            s.table_for(bal,table)
        action, = s.second_playthrough(bal,"Behavior_ChangeScale")
        self.mod = ds.DenScale(fixed=True)
        for source,change in (
            (s.kinds,{action:"Behavior_SpawnItems"}),
            (s.memory,{action+0x28:s.bal}),
            (s.names,{s.bal:"GD_Population_Skag.Balance.PawnBalance_SkagPup"}),
            (s.names,{bal:"GD_Population_Probe.Balance.Unique.PawnBalance_ProbeRepairBadass"}),
        ):
            with self.subTest(change=change),patch.dict(source,change):
                self.mod.start(self.steam,2,True)
                self.mod.stop()
                self.assertFalse(s.writes)
        self.start_monitored()
        self.assertEqual(ds._limits(s,s.den),(16,1,3,3))
        self.advance(1.7)
        self.assertEqual(ds._limits(s,s.den),(16,2,4,4))
        self.mod.stop()
        self.assertEqual(ds._limits(s,s.den),(8,1,3,3))

    def test_thresher_fire_badass_inside_native_mix_only(self):
        s = self.s
        s.names[s.den] = "Outwash_P.TheWorld:PersistentLevel.PopulationOpportunityDen_5"
        s.names[s.pop] = "GD_Population_Thresher.Population.PopDef_ThresherMix_Regular"
        s.names[s.bal] = "GD_Population_Thresher.Balance.PawnBalance_ThresherSmall"
        s.table_for(s.bal)
        s.second_playthrough(s.bal,"Behavior_ChangeInstanceDataSwitch")
        bad = s.variant("Thresher","ThresherBadassFire")
        s.memory[bad+0x54] = 1
        s.table_for(bad,"BadassEnemyGunsAndGear")
        self.mod = ds.DenScale(fixed=True)
        with patch.dict(s.arrays,{s.den+0x198:[0]}):
            self.mod.start(self.steam,2,True)
            self.assertFalse(s.writes)
            self.mod.stop()
        self.mod.start(self.steam,2,True)
        self.assertEqual(ds._limits(s,s.den),(16,1,3,1))
        self.mod.stop()
        s.writes.clear()
        s.arrays[s.pop+0x40].pop(0)
        self.mod.start(self.steam,2,True)
        self.assertFalse(s.writes)

    def test_stalker_mix_protects_unique_and_chubby_and_checks_action_order(self):
        s = self.s
        s.names[s.den] = "Outwash_Combat.TheWorld:PersistentLevel.PopulationOpportunityDen_9"
        s.names[s.pop] = "GD_Population_Stalker.Population.PopDef_StalkerMix_Needle"
        s.names[s.bal] = "GD_Population_Stalker.Balance.PawnBalance_StalkerNeedle"
        s.table_for(s.bal)
        first,second = s.second_playthrough(s.bal,"Behavior_ChangeInstanceDataSwitch","Behavior_SetAIFlag")
        other = s.variant("Stalker","StalkerSlagged")
        s.table_for(other)
        self.mod = ds.DenScale(fixed=True)
        for source,change in (
            (s.names,{other:"GD_Population_Stalker.Balance.Unique.PawnBalance_StalkerRabid"}),
            (s.names,{other:"GD_Population_Stalker.Balance.PawnBalance_StalkerChubby"}),
            (s.kinds,{first:s.kinds[second],second:s.kinds[first]}),
        ):
            with self.subTest(change=change),patch.dict(source,change):
                self.mod.start(self.steam,2,True)
                self.mod.stop()
                self.assertFalse(s.writes)
        self.mod.start(self.steam,2,True)
        self.assertEqual(ds._limits(s,s.den),(16,1,3,1))

    def test_variety_allows_only_native_choices_of_same_family(self):
        s = self.s
        s.names[s.den] = "Ice_Combat.TheWorld:PersistentLevel.PopulationOpportunityDen_1"
        s.names[s.pop] = "GD_Population_Marauder.Population.PopDef_Marauder"
        s.names[s.bal] = "GD_Population_Marauder.Balance.PawnBalance_MarauderGrunt"
        s.variant("Marauder","MarauderRegular")
        self.mod.start(self.steam,3,False)
        self.assertFalse(s.writes)
        self.assertIn("×3", self.mod.start(self.steam,3,True))
        self.mod.stop()
        s.writes.clear()
        s.variant("Rakk","Rakk")
        self.mod.start(self.steam,3,True)
        self.assertFalse(s.writes)

    def bandits(self):
        s = self.s
        s.names[s.den] = "Ice_Dynamic.TheWorld:PersistentLevel.PopulationOpportunityDen_6"
        s.names[s.pop] = "GD_Population_Bandit.Population.PopDef_BanditMix_Ice"
        s.names[s.bal] = "GD_Population_Nomad.Balance.PawnBalance_Nomad"
        bad = s.variant("Psycho","PsychoBadass")
        s.memory[bad+0x54] = 1
        return bad

    def test_badass_only_inside_verified_normal_bandit_mix_with_variants(self):
        s = self.s
        bad = self.bandits()
        s.arrays[bad+0x44] = [0]
        s.arrays[0x900000 + bad + 0x44 + 0x10] = [s.actor]
        self.mod.start(self.steam,3,False)
        self.assertFalse(s.writes)
        self.mod.stop()
        status = self.mod.start(self.steam,3,True)
        self.assertIn("8 → 24",status)
        self.assertEqual(ds._limits(s,s.den),(24,1,3,1))
        self.mod.stop()
        self.assertEqual(ds._limits(s,s.den),s.original)

    def test_exclude_unique_boss_mission_and_unknown_mixed_groups(self):
        s = self.s
        bad = self.bandits()
        for data,override in (
                (s.names,{bad:"GD_Population_Psycho.Balance.Unique.PawnBalance_PsychoBadass"}),
                (s.names,{bad:"GD_Population_Psycho.Balance.PawnBalance_Boss"}),
                (s.names,{s.pop:"GD_Population_Bandit.Population.PopDef_BanditMix_Mission"}),
                (s.names,{s.pop:"GD_Population_Bandit.Population.PopDef_NomadBadass"}),
                (s.memory,{s.den+0x20C:s.actor}),(s.memory,{s.den+0x1B0:s.actor}),
                (s.memory,{s.den+0x21C:1}),(s.memory,{bad+0x54:3})):
            with self.subTest(override=override),patch.dict(data,override):
                self.mod.start(self.steam,3,True)
                self.mod.stop()
                self.assertFalse(s.writes)

    def test_extra_champion_requires_matching_stock_mixed_family_and_table(self):
        s = self.s
        s.names[s.den] = "Ice_Combat.TheWorld:PersistentLevel.PopulationOpportunityDen_1"
        s.names[s.pop] = "GD_Population_Loader.Population.PopDef_LoaderMix"
        s.names[s.bal] = "GD_Population_Loader.Balance.PawnBalance_LoaderGUN"
        champion = s.variant("Loader","LoaderSuperBadass")
        s.memory[champion+0x54] = 1
        table = s.table_for(champion,"SuperBadassEnemyGunsAndGear")
        self.mod.start(self.steam,2,True)
        self.assertFalse(s.writes)
        self.mod.stop()
        self.mod = ds.DenScale(fixed=True)
        for data,change in ((s.memory,{champion+0x54:0}),
                            (s.names,{s.pop:"GD_Population_Loader.Population.PopDef_LoaderMix_Mission"}),
                            (s.names,{champion:"GD_Population_Nomad.Balance.PawnBalance_NomadSuperBadass"}),
                            (s.names,{table:"GD_Itempools.ListDefs.BadassEnemyGunsAndGear"}),
                            (s.arrays,{champion+0xB8:[table,table]}),
                            (s.arrays,{s.pop+0x40:s.arrays[s.pop+0x40][1:]})):
            with self.subTest(change=change),patch.dict(data,change):
                self.mod.start(self.steam,2,True)
                self.assertFalse(s.writes)
                self.mod.stop()
        self.mod.start(self.steam,2,False)
        self.assertFalse(s.writes)
        self.mod.stop()
        self.mod.start(self.steam,2,True)
        self.assertEqual(ds._limits(s,s.den),(16,1,3,1))
        self.mod.stop()
        self.assertEqual(ds._limits(s,s.den),s.original)
