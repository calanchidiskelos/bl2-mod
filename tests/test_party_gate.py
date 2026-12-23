"""Synthetic, local-only BL2 host and Kismet fixtures. No game calls."""
from contextlib import contextmanager
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import party_gate as gate


_ZONE = "SandwormLair_Terrain.TheWorld:PersistentLevel.Main_Sequence."
_FIRST = _ZONE + "SeqAct_AllPlayersInVolume_1"
_SECOND = _ZONE + "SeqAct_IsInVolume_1"


class Fixture:
    pid = 123
    identity = (123, 2, 3, 4)
    handle = object()
    objects = 0x10000
    change = False
    reject = None

    def __init__(self):
        self.memory, self.kinds, self.names, self.paths = {}, {}, {}, {}
        self.calls, self.writes, self.entries = [], [], []
        self.engine = self.add("WillowGameEngine")
        player = self.add("LocalPlayer")
        self.pc = self.add("WillowPlayerController")
        self.world = self.add("WorldInfo")
        self.gri = self.add("WillowGameReplicationInfo")
        self.pri = self.add("WillowPlayerReplicationInfo")
        self.guest = self.add("WillowPlayerReplicationInfo")
        self.pawn = self.add("WillowPlayerPawn")
        self.memory.update({self.engine+0x48C: 0x11000, self.engine+0x490: 1, self.engine+0x494: 1,
                            0x11000: player, player+0x40: self.pc, self.pc+0x66C: player,
                            self.world+0x370: 2, self.world+0x36C: self.gri, self.gri+0x1C4: 0x12000,
                            self.gri+0x1C8: 2, self.gri+0x1CC: 4, 0x12000: self.pri,
                            0x12004: self.guest, self.pc+0x194: self.pri,
                            self.pri+0xA4: self.pc, self.pc+0x190: self.pawn,
                            self.pawn+0x1B0: self.pc, self.pawn+0x3EC: self.pri})
        for actor in (self.pc, self.gri, self.pri, self.guest, self.pawn):
            self.memory[actor+0xE0] = self.world
        seq = self.add("Class", "Engine.SequenceOp")
        array = self.field(seq, "VariableLinks", "ArrayProperty", 0x64)
        self.inner = self.add("StructProperty")
        struct = self.add("ScriptStruct", "SeqVarLink")
        self.memory.update({array+0x80:self.inner, self.inner+0x44:60, self.inner+0x80:struct})
        self.field(struct, "LinkedVariables", "ArrayProperty", 4)
        self.level = self.add("Level","SandwormLair_P.TheWorld.PersistentLevel")
        self.layer = self.add("Level","SandwormLair_Terrain.TheWorld:PersistentLevel")
        self.stream = self.add("LevelStreaming")
        self.memory.update({self.world+0x420:self.level, self.world+0x314:0x1E000,
                            self.world+0x318:1, self.world+0x31C:1, 0x1E000:self.stream,
                            self.stream+0x44:self.layer})
        self.first = self.node(_FIRST)
        self.second = self.node(_SECOND)
        self.flags = [self.first+0xB0, self.second+0xBC]

    @property
    def count(self):
        return len(self.entries)

    def add(self, kind, name=None):
        path = name or f"Object_{self.count}"
        if path in self.paths:
            return self.paths[path]
        parent = path.rpartition(".")[0]
        outer = self.add("Sequence", parent) if parent else 0
        addr = 0x20000 + self.count * 0x1000
        stem, _, suffix = path.rsplit(".", 1)[-1].rpartition("_")
        self.names[addr] = stem if suffix.isdigit() else path.rsplit(".", 1)[-1]
        self.paths[path] = addr
        self.kinds[addr] = kind
        self.memory[addr+0x20] = self.count
        self.memory[addr+0x28] = outer
        self.memory[addr+0x30] = int(suffix)+1 if suffix.isdigit() else 0
        self.entries.append(addr)
        return addr

    def field(self, cls, name, kind, offset):
        field = self.add(kind)
        self.names[field] = name
        self.memory.update({cls+0x4C:field, field+0x28:cls, field+0x60:offset})
        return field

    def node(self, name):
        kind, player, variable, volume = gate._GATES[name]
        package, prop, offset, mask = gate._FIELDS[kind]
        cls = self.add("Class", package+"."+kind)
        if not self._uint(cls+0x4C):
            field = self.field(cls, prop, "BoolProperty", offset)
            self.memory[field+0x80] = mask
        obj = self.add(kind, name)
        self.memory[obj+0x34] = cls
        self.memory[obj+0x40] = self.memory[obj+0x28]
        self.memory[obj+offset] = 0x83
        links = (player, variable) if player else (variable,)
        self.memory.update({obj+0x64:obj+0x200, obj+0x68:len(links), obj+0x6C:len(links)})
        for i, item in enumerate(links):
            row, ptr = obj+0x200+60*i, obj+0x400+4*i
            ref = self.add("SeqVar_Player" if item == player else "SeqVar_Object", item)
            self.memory.update({row+4:ptr, row+8:1, row+12:1, ptr:ref})
            if item == player:
                self.memory[ref+0x74] = 1
            else:
                region = self.add(volume.rsplit(".", 1)[1].split("_")[0], volume)
                self.memory[ref+0x58] = region
                self.memory[region+0xE0] = self.world
        return obj

    def _uint(self, p):
        return self.memory.get(p, 0)

    def _read(self, p, count):
        assert count == 1
        return bytes([self._uint(p)])

    def _class(self, p):
        return self.kinds[p]

    def _name(self, p):
        return self.names[p]

    def _object(self, i):
        return self.entries[i]

    def _path(self, p):
        path = gate.objects.path(self, p)
        if self._class(p)=="Level":
            return path.replace(".TheWorld:PersistentLevel",".TheWorld.PersistentLevel")
        return path

    def _unpack(self, fmt, p):
        if p == self.objects:
            return tuple(self.entries)
        count = int(fmt[:-1]) if re.fullmatch(r"[0-9]+I", fmt) else len(fmt)
        return tuple(self._uint(p+4*i) for i in range(count))

    def _put(self, handle, addr, data, count, written):
        assert self.change and handle is self.handle and count == len(data) == 1 and addr in self.flags
        if addr == self.reject:
            return False
        self.writes.append((addr, data[0]))
        self.memory[addr] = data[0]
        written._obj.value = 1
        return True

    @contextmanager
    def session(self, folder, change=False, *, serialize=True):
        assert not self.change and folder == "fixture"
        self.calls.append(change)
        self.change = change
        for key in ("_bl2_types", "_bl2_rows"):
            vars(self).pop(key, None)
        try:
            yield self
        finally:
            self.change = False


class HostTests(unittest.TestCase):
    def setUp(self):
        self.s = Fixture()
        self.steam = dict(pid=123, folder="fixture", status="running", build="9218157")
        self.enterContext(patch.object(gate.live, "_session", side_effect=self.s.session))
        self.enterContext(patch.object(gate, "_process", side_effect=lambda s:s.identity))
        self.enterContext(patch.object(gate.steam_bl2, "_process_id", return_value=self.s.pid))
        self.mod = gate.PartyGate()

    def test_only_explicit_start_and_only_two_flag_bits(self):
        s = self.s
        self.assertEqual(self.mod.tick(self.steam), gate._OFF)
        self.assertFalse(s.calls)
        self.assertIn("attiva", self.mod.start(self.steam))
        self.assertTrue(self.mod.active)
        self.mod.tick(self.steam)
        self.assertEqual(s.writes, [(s.flags[0], 0x81), (s.flags[1], 0x82)])
        s.memory[s.flags[0]] |= 0x20
        self.assertEqual(self.mod.stop(), gate._OFF)
        self.assertFalse(self.mod.active)
        self.assertEqual([s.memory[p] for p in s.flags], [0xA3, 0x83])
        self.mod.stop()
        self.assertEqual(len(s.writes), 4)

    def test_native_false_is_never_claimed(self):
        self.s.memory[self.s.flags[0]] = 0x81
        self.mod.start(self.steam)
        self.mod.stop()
        self.assertEqual(self.s.writes, [(self.s.flags[1], 0x82), (self.s.flags[1], 0x83)])

    def test_invalid_coop_context_before_writable_session(self):
        s = self.s
        for offset, value in ((s.gri+0x1C8, 1), (s.gri+0x1C8, 5), (s.world+0x370, 0),
                              (s.world+0x370, 3), (s.world+0x284, 0x80000), (s.pri+0xA4, 0),
                              (s.guest+0xE0, 0), (0x12004, s.pri), (s.pc+0x194, 0),
                              (s.pc+0x66C, 0), (s.engine+0x490, 2), (s.guest+0xB8, 0x10),
                              *((s.guest+0x1C4, mask) for mask in (2, 4, 0x40, 0x100, 0x200))):
            with self.subTest(offset=offset, value=value), patch.dict(s.memory, {offset:value}):
                self.mod.start(self.steam)
                self.assertFalse(self.mod.active)
        for data in (dict(pid=124), dict(build="old"), dict(pid=None), dict(status="updating")):
            self.mod.start(dict(self.steam, **data))
            self.assertFalse(self.mod.active)
        self.assertNotIn(True, s.calls)
        self.assertFalse(s.writes)

    def test_unknown_path_never_edited_and_loading_scanned_again(self):
        s = self.s
        s.memory[s.first+0x30] = 9999
        s.memory[s.second+0x30] = 9999
        self.assertIn("attesa", self.mod.start(self.steam))
        self.assertNotIn(True, s.calls)
        s.memory[s.first+0x30] = 2
        self.mod.tick(self.steam)
        self.assertEqual(s.writes, [(s.flags[0], 0x81)])
        self.mod.stop()

    def test_idle_ticks_validate_known_targets_without_scanning_objects_or_classes(self):
        s = self.s
        with patch.object(gate, "monotonic", return_value=100.) as clock:
            status = self.mod.start(self.steam)
            before = list(s.writes)
            with patch.object(gate.objects, "instances", side_effect=AssertionError("scan")), \
                    patch.object(gate.objects, "classes", side_effect=AssertionError("classes")), \
                    patch.object(gate, "_validate", wraps=gate._validate) as validate:
                for when in (100.6, 105., 111.99):
                    clock.return_value = when
                    self.assertEqual(self.mod.tick(self.steam), status)
                self.assertEqual([call.args[1] for call in validate.call_args_list], [_FIRST, _SECOND]*3)
            clock.return_value = 112.
            with patch.object(gate.objects, "instances", wraps=gate.objects.instances) as scan:
                self.assertEqual(self.mod.tick(self.steam), status)
                self.assertEqual(scan.call_count, len(gate._FIELDS))
            self.assertEqual(s.writes, before)

    def test_periodic_discovery_finds_a_late_spawn_in_an_initially_empty_layer(self):
        s = self.s
        s.memory[s.first+0x30] = s.memory[s.second+0x30] = 9999
        with patch.object(gate, "monotonic", return_value=10.) as clock:
            self.assertIn("attesa", self.mod.start(self.steam))
            flag = s.node(_ZONE+"SeqAct_IsInVolume_4")+0xBC
            s.flags.append(flag)
            with patch.object(gate.objects, "instances", side_effect=AssertionError("scan")):
                clock.return_value = 21.
                self.assertIn("attesa", self.mod.tick(self.steam))
                self.assertFalse(s.writes)
            clock.return_value = 22.
            self.assertIn("attiva", self.mod.tick(self.steam))
            self.assertEqual(s.writes, [(flag, 0x82)])
            self.assertEqual(self.mod.stop(), gate._OFF)
            self.assertEqual(s.memory[flag], 0x83)

    def test_skip_only_recognizable_unrelated_levels_and_scan_immediately_on_stream(self):
        s = self.s
        s.memory[s.stream+0x44] = s.add("Level", "Other_Combat.TheWorld.PersistentLevel")
        for separator in (".", ":"):
            self.assertFalse(gate._outside_layers("SandwormLair_Terrain.TheWorld"+separator+"PersistentLevel"))
            self.assertTrue(gate._outside_layers("Other_Combat.TheWorld"+separator+"PersistentLevel"))
        self.assertFalse(gate._outside_layers("Other_Combat.Unknown"))
        with patch.object(gate.objects, "instances", side_effect=AssertionError("scan")):
            self.assertIn("attesa", self.mod.start(self.steam))
            self.assertIn("attesa", self.mod.tick(self.steam))
            self.assertFalse(s.writes)
        s.memory[s.stream+0x44] = s.layer
        self.assertIn("attiva", self.mod.tick(self.steam))
        self.assertEqual(len(s.writes), 2)

    def test_load_and_stop_invalidate_discovery_even_if_zone_and_addresses_match(self):
        s = self.s
        self.mod.start(self.steam)
        with patch.object(gate.objects, "instances", wraps=gate.objects.instances) as scan:
            with patch.dict(s.memory, {s.world+0x418:1}):
                self.assertEqual(self.mod.tick(self.steam), gate._LOADING)
            self.assertIn("attiva", self.mod.tick(self.steam))
            self.assertEqual(scan.call_count, len(gate._FIELDS))
            self.assertEqual(self.mod.stop(), gate._OFF)
            self.assertIn("attiva", self.mod.start(self.steam))
            self.assertEqual(scan.call_count, 2*len(gate._FIELDS))

    def test_cached_gate_rechecks_sequence_layout_and_never_uses_stale_links(self):
        s = self.s
        self.mod.start(self.steam)
        before = list(s.writes)
        s.memory[s.inner+0x44] = 80
        self.assertEqual(self.mod.tick(self.steam), gate._INCOMPLETE)
        self.assertFalse(self.mod.active)
        self.assertEqual(s.writes, before)

    def test_newly_enabled_native_gate_requires_full_rediscovery_before_writing(self):
        s = self.s
        s.memory[s.flags[0]] = 0x81
        self.mod.start(self.steam)
        self.assertEqual(s.writes, [(s.flags[1], 0x82)])
        s.memory[s.flags[0]] = 0x83
        # A second object acquired the same path. The cached reference alone
        # must not authorize edits even though its own links are still valid.
        duplicate = s.node(_ZONE+"SeqAct_AllPlayersInVolume_2")
        s.memory[duplicate+0x30] = s._uint(s.first+0x30)
        self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(s.writes, [(s.flags[1], 0x82), (s.flags[1], 0x83)])

    def test_mismatch_reflection_or_player_volume(self):
        s = self.s
        cls = s._uint(s.first+0x34)
        field = s._uint(cls+0x4C)
        player = s.paths[_ZONE+"SeqVar_Player_3"]
        volume = s.paths[gate._GATES[_FIRST][3]]
        for address, value in ((field+0x60, 0xBC), (field+0x80, 1), (field+0x28, s.first),
                               (s.inner+0x44, 80), (s.second+0x68, 1), (player+0x74, 0),
                               (volume+0xE0, 0), (volume+0x30, 0), (s.first+0x40, 0)):
            with self.subTest(address=address), patch.dict(s.memory, {address:value}):
                self.mod.start(self.steam)
                self.assertFalse(self.mod.active)
        self.assertFalse(s.writes)
        self.assertNotIn(True, s.calls)

    def test_partial_failure_restores_first_owned_change(self):
        s = self.s
        s.reject = s.flags[1]
        self.mod.start(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(s.writes, [(s.flags[0], 0x81), (s.flags[0], 0x83)])

    def test_host_loss_undoes_only_existing_changes(self):
        self.mod.start(self.steam)
        self.s.memory[self.s.world+0x370] = 3
        self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual([self.s.memory[p] for p in self.s.flags], [0x83,0x83])

    def test_loading_with_missing_pawn_waits_without_writing(self):
        s = self.s
        self.mod.start(self.steam)
        before = list(s.writes)
        with patch.dict(s.memory,{s.world+0x418:1,s.pc+0x190:0}):
            self.mod.tick(dict(self.steam,role="waiting"))
            self.assertTrue(self.mod.active)
            self.assertEqual(s.writes,before)
        self.mod.tick(self.steam)
        self.assertTrue(self.mod.active)
        self.assertEqual(s.writes,before)
        self.assertEqual(self.mod.stop(),gate._OFF)
        self.assertEqual([s.memory[p] for p in s.flags],[0x83,0x83])

    def test_loading_cannot_authorize_initial_activation_or_undo_manual_stop(self):
        s = self.s
        s.memory[s.world+0x418] = 1
        self.mod.start(self.steam)
        self.assertFalse(self.mod.active)
        self.assertFalse(s.writes)
        s.memory[s.world+0x418] = 0
        self.mod.start(self.steam)
        self.assertTrue(self.mod.active)
        s.memory[s.world+0x418] = 1
        self.mod.tick(self.steam)
        self.assertEqual(self.mod.stop(),gate._OFF)
        s.memory[s.world+0x418] = 0
        self.assertEqual(self.mod.tick(self.steam),gate._OFF)
        self.assertEqual([s.memory[p] for p in s.flags],[0x83,0x83])

    def test_verified_driver_waits_until_on_foot(self):
        s = self.s
        self.mod.start(self.steam)
        before = list(s.writes)
        vehicle = s.add("WillowVehicle_WheeledVehicle")
        s.memory.update({vehicle+0x694:s.pawn,vehicle+0xE0:s.world,s.pc+0x190:vehicle})
        self.mod.tick(self.steam)
        self.assertTrue(self.mod.active)
        self.assertEqual(s.writes,before)
        s.memory[s.pc+0x190] = s.pawn
        self.mod.tick(self.steam)
        self.assertTrue(self.mod.active)
        self.assertEqual(s.writes,before)
        self.assertEqual(self.mod.stop(),gate._OFF)

    def test_new_committed_level_uses_only_its_active_layer_and_restores_on_stop(self):
        s = self.s
        self.mod.start(self.steam)
        self.assertEqual(len(s.writes),2)
        # A fast transition can complete between two polls. Kismet still lists
        # objects from the old zone, including a newly observed inactive gate.
        level = s.add("Level","TempleSlaughter_P.TheWorld.PersistentLevel")
        layer = s.add("Level","TempleSlaughter_Combat.TheWorld:PersistentLevel")
        active = s.node("TempleSlaughter_Combat.TheWorld:PersistentLevel.Main_Sequence.SeqAct_IsInVolume_0")+0xBC
        inactive = s.node(_ZONE+"SeqAct_IsInVolume_4")+0xBC
        s.flags.extend((active,inactive))
        s.memory.update({s.world+0x420:level,s.stream+0x44:layer})
        self.mod.tick(self.steam)
        self.assertTrue(self.mod.active)
        self.assertEqual([s.memory[p] for p in s.flags[:2]],[0x83,0x83])
        self.assertEqual(s.memory[active],0x82)
        self.assertEqual(s.memory[inactive],0x83)
        self.mod.tick(self.steam)
        self.assertEqual(self.mod.stop(),gate._OFF)
        self.assertFalse(self.mod.active)
        self.assertEqual(s.memory[active],0x83)
        self.assertEqual([(addr,b) for addr,b in s.writes if addr in (active,inactive)],
                         [(active,0x82),(active,0x83)])

    def test_lost_host_during_loading_never_resumes_on_its_own(self):
        s = self.s
        for field,value in ((s.world+0x370,3),(s.world+0x370,0),(s.gri+0x1C8,1)):
            with self.subTest(field=field,value=value),patch.dict(s.memory):
                self.mod.start(self.steam)
                self.assertTrue(self.mod.active)
                s.memory[s.world+0x418] = 1
                self.mod.tick(self.steam)
                self.assertTrue(self.mod.active)
                previous = s.memory[field]
                s.memory[field] = value
                self.mod.tick(self.steam)
                self.assertFalse(self.mod.active)
                s.memory.update({s.world+0x418:0,field:previous})
                self.assertEqual(self.mod.tick(self.steam),gate._OFF)

    def test_lost_node_without_zone_change_does_not_authorize_rebinding(self):
        s = self.s
        self.mod.start(self.steam)
        s.entries[s._uint(s.first+0x20)] = 0
        self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual([s.memory[p] for p in s.flags],[0x81,0x83])

    def test_unloaded_nodes_are_not_restored_into_new_level(self):
        s = self.s
        self.mod.start(self.steam)
        before = list(s.writes)
        with patch.dict(s.memory,{s.world+0x418:1,s.pc+0x190:0}):
            self.mod.tick(self.steam)
        for node in (s.first,s.second):
            s.entries[s._uint(node+0x20)] = 0
        s.memory[s.world+0x420] = s.add("Level","Glacial_P.TheWorld.PersistentLevel")
        s.memory[s.stream+0x44] = 0
        self.mod.tick(self.steam)
        self.assertTrue(self.mod.active)
        self.assertEqual(self.mod.stop(),gate._OFF)
        self.assertEqual(s.writes,before)

    def test_loading_timeout_is_bounded_even_across_repeated_polls(self):
        s = self.s
        with patch.object(gate,"monotonic",return_value=100.) as clock:
            self.mod.start(self.steam)
            s.memory.update({s.world+0x418:1,s.pc+0x190:0})
            self.mod.tick(self.steam)
            clock.return_value = 159.9
            self.mod.tick(self.steam)
            self.assertTrue(self.mod.active)
            self.assertEqual(len(s.writes),2)
            clock.return_value = 160.1
            self.mod.tick(self.steam)
            self.assertFalse(self.mod.active)
            s.memory.update({s.world+0x418:0,s.pc+0x190:s.pawn})
            self.assertEqual(self.mod.tick(self.steam),gate._OFF)

    def test_four_players_and_world_change_restore_only_original_nodes(self):
        s = self.s
        members = [s.pri, s.guest]
        for i in (2, 3):
            pri = s.add("WillowPlayerReplicationInfo")
            s.memory[0x12000+4*i] = pri
            s.memory[pri+0xE0] = s.world
            members.append(pri)
        s.memory[s.gri+0x1C8] = 4
        self.mod.start(self.steam)
        self.assertTrue(self.mod.active)
        new = s.add("WorldInfo")
        for actor in (*members, s.pc, s.pawn, s.gri):
            s.memory[actor+0xE0] = new
        s.memory.update({new+0x370:2, new+0x36C:s.gri})
        self.assertIn("Partita cambiata", self.mod.tick(self.steam))
        self.assertFalse(self.mod.active)
        self.assertEqual([s.memory[p] for p in s.flags], [0x83, 0x83])

    def test_host_loss_during_target_validation_never_writes(self):
        s = self.s
        validate = gate._validate
        def transition(session, *args):
            target = validate(session, *args)
            if session.change:
                session.memory[session.world+0x370] = 3
            return target
        with patch.object(gate, "_validate", side_effect=transition):
            self.mod.start(self.steam)
        self.assertFalse(self.mod.active)
        self.assertFalse(s.writes)

    def test_stop_after_travel_skips_released_slot_and_restores_surviving_target(self):
        s = self.s
        self.mod.start(self.steam)
        s.entries[s._uint(s.first+0x20)] = 0
        self.assertEqual(self.mod.stop(),gate._OFF)
        self.assertEqual([s.memory[p] for p in s.flags],[0x81,0x83])
        self.assertEqual(len(s.writes),3)

    def test_recycled_pointer_or_different_instance_never_restored(self):
        s = self.s
        self.mod.start(self.steam)
        s.memory[s.first+0x30] = 999
        self.assertEqual(self.mod.stop(), gate._INCOMPLETE)
        self.assertEqual([s.memory[p] for p in s.flags], [0x81, 0x83])
        self.mod.start(self.steam)
        s.identity = (123, 2, 3, 5)
        self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(s.memory[s.flags[1]], 0x82)

    def test_allowlist_is_frozen_and_omits_arena_resets(self):
        self.assertEqual(len(gate._GATES), 45)
        self.assertEqual(len({name.split(".")[0] for name in gate._GATES}), 24)
        self.assertNotIn(_ZONE+"SeqAct_AllPlayersInVolume_0", gate._GATES)
        with self.assertRaises(TypeError):
            gate._GATES[_FIRST] = None
