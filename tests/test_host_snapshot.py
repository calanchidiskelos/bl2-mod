"""Synthetic host, reflected fields and damage rules. Never open a process."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"app"))
import host_snapshot as snapshot
from test_party_gate import Fixture


class Host(Fixture):
    base = 0x400000
    _definition = snapshot.live._Session._definition

    def __init__(self):
        super().__init__()
        self.tag = self.add("Class", "Core.Class")
        self.pc_type = self.kind("WillowPlayerController")
        self.memory[self.pc+0x34] = self.pc_type
        self.game = self.actor("WillowCoopGameInfo")
        self.memory[self.world+0x398] = self.game
        self.memory[self.game+0x34] = self.kind("WillowCoopGameInfo",
                                             ("NumPlayers", "Int", 0x200),
                                             ("EffectiveNumPlayers", "Int", 0x204))
        self.game_type = self._uint(self.game+0x34)
        self.memory[self.game_type+0x48] = self.kind("GameInfo",
                                                    ("MaxPlayers", "Int", 0x208),
                                                    ("MaxPlayersAllowed", "Int", 0x20C))
        self.memory.update({self.game+0x208: 6, self.game+0x20C: 8})
        self.pri_type = self.kind("WillowPlayerReplicationInfo")
        self.memory[self.pri_type+0x48] = self.kind("PlayerReplicationInfo",
                                                  ("Team", "Object", 0x210), ("Ping", "Byte", 0x220))
        team_type = self.kind("TeamInfo", ("TeamIndex", "Int", 0x228))
        self.teams = [self.actor("WillowTeamInfo") for _ in range(3)]
        for index, team in enumerate(self.teams):
            self.memory.update({team+0x34: team_type, team+0x228: index})
        self.players = [self.guest, self.pri] + [self.actor("WillowPlayerReplicationInfo") for _ in range(3)]
        for i, pri in enumerate(self.players):
            pc = self.pc if pri == self.pri else self.actor("WillowPlayerController")
            self.memory.update({0x12000+4*i: pri, pri+0x34: self.pri_type, pri+0xA4: pc,
                                pc+0x194: pri, pri+0x210: self.teams[2 if pc == self.pc else 0],
                                pri+0x220: 10+i})
        self.memory.update({self.game+0x200: 5, self.game+0x204: 5,
                            self.gri+0x1C8: 5, self.gri+0x1CC: 5})
        self.definition = self.add(snapshot._KIND, snapshot._PATH)
        self.memory[self.definition+0x34] = self.kind(snapshot._KIND, ("ConditionalInitialization", "Struct", 0x50))
        self.table = self.definition+0x50
        self.rows = 0x200000
        self.memory.update({self.table: 1, self.table+4: self.rows, self.table+8: 16,
                            self.table+12: 16, self.table+28: 1.})
        self.values = [.65,.9,1.03,1.22,.74,1.,1.13,1.32,1.05,1.15,1.35,1.45,1.3,1.55,1.8,2.05]
        self.expressions = {}
        attrs = [self.add("AttributeDefinition", path) for path in snapshot._ATTRS]
        for i, base in enumerate(self.values):
            row, expr = self.rows+i*28, 0x210000+i*48
            self.memory.update({row: base, row+12: 1., row+16: expr, row+20: 3, row+24: 3})
            for j, number in enumerate((i%4+1, i//4%2, i//8+1)):
                op = 5 if j == 0 and i%4 == 3 else 0
                self.expressions[expr+16*j] = [attrs[j], op, 0, 0, float(number)]
        self.scans = 0

    def actor(self, name):
        ptr = self.add(name)
        self.memory[ptr+0xE0] = self.world
        return ptr

    def kind(self, name, *fields):
        cls = self.add("Class", "Engine."+name)
        self.memory[cls+0x34] = self.tag
        for key, typ, offset in fields:
            previous = self._uint(cls+0x4C)
            field = self.field(cls, key, typ+"Property", offset)
            self.memory[field+0x3C] = previous
        return cls

    def _unpack(self, fmt, ptr):
        if fmt == "IBB2xIf":
            return tuple(self.expressions[ptr])
        if ptr == self.objects:
            self.scans += 1
        return super()._unpack(fmt, ptr)


class EventMetadataTests(unittest.TestCase):
    tick = "Engine.PlayerController:PlayerTick"
    say = "Engine.PlayerController:ServerSay"
    drop = "WillowGame.WillowPawn:DropLootOnDeath"

    def setUp(self):
        self.s = s = Host()
        self.enterContext(patch.object(snapshot.live, "_session", side_effect=s.session))
        self.controller = s.kind("PlayerController")
        self.pawn = s.add("Class", "WillowGame.WillowPawn")
        s.memory[self.pawn+0x34] = s.tag
        self.child(self.controller, "PlayerTick")
        self.child(self.controller, "ServerSay")
        self.child(self.pawn, "DropLootOnDeath")

    def child(self, cls, name, kind="Function"):
        previous = self.s._uint(cls+0x4C)
        field = self.s.field(cls, name, kind, 0)
        self.s.memory[field+0x30] = 0  # No numbered suffix on a declaration.
        self.s.memory[field+0x3C] = previous
        return field

    def local_controller(self):
        s = self.s
        cls = s.add("Class", "WillowGame.WillowPlayerController")
        s.memory.update({cls+0x34: s.tag, s.pc+0x34: cls})
        return cls

    def test_long_host_controller_uses_direct_class_and_remains_bounded(self):
        cls = self.local_controller()
        names = ("WillowGame.WillowPlayerController:GetCoopPawns",)
        self.child(cls, "getCoopPawns")
        for i in range(2050):
            self.child(cls, f"Property{i}", "IntProperty")
        self.assertEqual(snapshot.inspect_events("fixture", names), names)
        for i in range(2050, 4100):
            self.child(cls, f"Property{i}", "IntProperty")
        self.assertEqual(snapshot.inspect_events("fixture", names), ())
        self.assertEqual(self.s.scans, 0)
        self.assertFalse(self.s.writes)

    def test_only_ascii_display_case_is_ignored(self):
        s = self.s
        cls = s.add("Class", "WillowGame.FrontEndGFxMovie")
        s.memory[cls+0x34] = s.tag
        names = ("WillowGame.FrontendGFxMovie:SharedHandleInputKey",)
        field = self.child(cls, "SharedHandleInputKEY")
        self.assertEqual(snapshot.inspect_events("fixture", names), names)
        s.names[field] = "SharedHandleInput\N{KELVIN SIGN}ey"
        self.assertEqual(snapshot.inspect_events("fixture", names), ())

    def test_inheritance_requires_expected_parent_and_no_shadowing(self):
        cls = self.local_controller()
        direct = "WillowGame.WillowPlayerController:PickupPickupable"
        inherited = "WillowGame.WillowPlayerController:TeamMessage"
        names = (inherited, direct)
        self.child(cls, "PickupPickupable")
        self.child(self.controller, "TeamMessage")
        self.child(self.pawn, "TeamMessage")
        for foreign in (self.pawn, cls, 0):
            self.s.memory[cls+0x48] = foreign
            self.assertEqual(snapshot.inspect_events("fixture", names), (direct,))
        self.s.memory[cls+0x48] = self.controller
        self.assertEqual(snapshot.inspect_events("fixture", names), names)
        self.child(cls, "teammessage", "IntProperty")
        self.assertEqual(snapshot.inspect_events("fixture", names), (direct,))

    def test_inheritance_link_must_stay_stable(self):
        cls = self.local_controller()
        self.s.memory[cls+0x48] = self.controller
        self.child(self.controller, "TeamMessage")
        names = ("WillowGame.WillowPlayerController:TeamMessage", self.drop)
        inspect = snapshot._declared

        def changed(s, owner, *args):
            result = inspect(s, owner, *args)
            if owner == self.controller:
                s.memory[cls+0x48] = self.pawn
            return result

        with patch.object(snapshot, "_declared", side_effect=changed):
            self.assertEqual(snapshot.inspect_events("fixture", names), (self.drop,))

    def test_single_read_only_session_returns_only_requested_names_in_input_order(self):
        self.child(self.controller, "PrivateUnusedMethod")
        names = (self.drop, "Engine.PlayerController:NoSuchMethod", self.tick,
                 "WillowGame.WillowUIInteraction:InputKey")
        self.assertEqual(snapshot.inspect_events("fixture", names), (self.drop, self.tick))
        self.assertEqual(self.s.scans, 1)
        self.assertEqual(self.s.calls, [False])
        self.assertFalse(self.s.writes)

    def test_invalid_requests_never_open_a_session(self):
        self.assertEqual(snapshot.inspect_events("fixture", ()), ())
        for names in ([self.tick], None, (self.tick,)*65, (None,), ("Engine.Actor:Tick",),
                      ("Private.PlayerController:PlayerTick",), ("WillowGame.PlayerController:PlayerTick",),
                      (self.tick+":X",), (self.tick+"\n",), ("Engine.PlayerController:1x",),
                      ("Engine.PlayerController:foo.bar",), ("Engine.PlayerController:méthode",),
                      ("Engine.PlayerController:"+"a"*97,)):
            with self.subTest(names=names), self.assertRaises(snapshot.PatchError):
                snapshot.inspect_events("fixture", names)
        self.assertFalse(self.s.calls)

    def test_require_exact_function_owner_kind_number_and_index(self):
        s = self.s
        other = s.kind("Other")
        self.child(other, "Inherited")
        s.memory[self.controller+0x48] = other
        self.child(self.controller, "NotFunction", "IntProperty")
        self.child(self.controller, "ServerSay")  # Ambiguous declaration.
        s.memory[self.child(self.controller, "Numbered")+0x30] = 1
        s.memory[self.child(self.controller, "Orphan")+0x20] = 0
        # A matching short class name in another package is unrelated.
        foreign = s.add("Class", "Other.PlayerController")
        s.memory[foreign+0x34] = s.tag
        self.child(foreign, "Private")
        names = tuple("Engine.PlayerController:"+key for key in
                      ("ServerSay","PlayerTick","Inherited","NotFunction","Numbered","Orphan","Private"))
        self.assertEqual(snapshot.inspect_events("fixture", names), (self.tick,))

    def test_foreign_child_or_cycle_skips_only_the_affected_class(self):
        s = self.s
        field = s._uint(self.controller+0x4C)
        for address, replacement in ((field+0x28, self.pawn), (field+0x3C, field)):
            with self.subTest(address=address), patch.dict(s.memory, {address: replacement}):
                self.assertEqual(snapshot.inspect_events("fixture", (self.tick, self.say, self.drop)),
                                 (self.drop,))

    def test_reject_guest_and_changes_to_roster_or_level_during_inspection(self):
        s = self.s
        with patch.dict(s.memory, {s.world+0x370: 3}), self.assertRaises(snapshot.PatchError):
            snapshot.inspect_events("fixture", (self.tick,))
        for field, value in ((s.pri+0x210, s.teams[0]), (s.world+0x420, s.layer), (s.world+0x418, 1)):
            def changed(*args):
                s.memory[field] = value
                return (self.tick,)
            with self.subTest(field=field), patch.dict(s.memory), \
                    patch.object(snapshot, "_event_members", side_effect=changed), self.assertRaises(snapshot.PatchError):
                snapshot.inspect_events("fixture", (self.tick,))
        self.assertFalse(s.writes)


class HostSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.s = Host()
        self.enterContext(patch.object(snapshot.live, "_session", side_effect=self.s.session))
        self.enterContext(patch.dict(snapshot.live._indices, clear=True))
        self.enterContext(patch.object(snapshot, "_class_hint", None))

    def test_five_players_no_runtime_no_writes_and_revalidated_hints(self):
        result = snapshot.read_host("fixture")
        self.assertEqual(result, dict(players=5, effective_players=5, host_slot=1,
                                      team_indices=[0,2,0,0,0], ping_ms=[40,0,48,52,56],
                                      max_players=6, max_players_allowed=8,
                                      damage_rules=self.s.values, damage_operators=[0,0,0,5]*4))
        scans = self.s.scans
        for expr in self.s.expressions.values():
            expr[1] = 0
        self.assertEqual(snapshot.read_host("fixture")["damage_operators"], [0]*16)
        self.assertEqual(self.s.scans, scans)
        self.assertEqual(self.s.calls, [False, False])
        self.assertFalse(self.s.writes)

    def test_solo_and_observed_effective_count(self):
        s = self.s
        s.memory.update({s.world+0x370: 0, s.gri+0x1C8: 1, 0x12000: s.pri, s.game+0x200: 1,
                         s.game+0x204: 4, s.pri+0x210: s.teams[0], s.game+0x208: 0, s.game+0x20C: 0})
        result = snapshot.read_host("fixture")
        self.assertEqual((result["players"], result["effective_players"], result["host_slot"]), (1,4,0))
        self.assertEqual((result["max_players"], result["max_players_allowed"]), (0, 0))

    def test_actual_four_player_capacity_and_extra_damage_coverage_are_independent(self):
        s = self.s
        s.memory.update({s.gri+0x1C8: 4, s.game+0x200: 4, s.game+0x204: 4,
                         s.pri+0x210: s.teams[0], s.game+0x208: 4})
        for expression in s.expressions.values():
            expression[1] = 0
        stock = snapshot.independent_lobby.inspect(snapshot.read_host("fixture"))
        self.assertTrue(stock["ok"])
        s.memory[s.game+0x208] = 6
        extended = snapshot.independent_lobby.inspect(snapshot.read_host("fixture"))
        self.assertTrue(extended["capacity_ok"])
        self.assertFalse(extended["damage_ok"])
        self.assertFalse(extended["ok"])
        self.assertEqual(s.calls, [False, False])
        self.assertFalse(s.writes)

    def test_reject_limit_changes_during_scan(self):
        s = self.s
        for address in (s.game+0x208, s.game+0x20C):
            def change_limit(*args):
                s.memory[address] = 5
                return [], []

            with self.subTest(field=address), patch.dict(s.memory), \
                    patch.object(snapshot, "_damage", side_effect=change_limit), self.assertRaises(snapshot.PatchError):
                snapshot.read_host("fixture")
        self.assertFalse(s.writes)

    def test_missing_limits_do_not_affect_ordinary_roster_checks(self):
        s = self.s
        s.memory.update({s.game_type+0x48: 0, s.gri+0x1C8: 2, s.game+0x200: 2,
                         s.game+0x204: 2, s.pri+0x210: s.teams[0]})
        self.assertEqual(snapshot._roster(s, snapshot._reader(s))[3], [0, 0])
        with self.assertRaises(snapshot.PatchError):
            snapshot.read_host("fixture")
        self.assertFalse(s.writes)

    def test_sixth_player_can_be_observed_without_writing(self):
        s = self.s
        pri = s.actor("WillowPlayerReplicationInfo")
        pc = s.actor("WillowPlayerController")
        s.memory.update({s.gri+0x1C8: 6, s.gri+0x1CC: 6, s.game+0x200: 6, s.game+0x204: 6,
                         0x12014: pri, pri+0x34: s.pri_type, pri+0xA4: pc, pc+0x194: pri,
                         pri+0x210: s.teams[2], pri+0x220: 19})
        result = snapshot.read_host("fixture")
        self.assertEqual((result["players"], result["effective_players"]), (6, 6))
        self.assertEqual((result["team_indices"][-1], result["ping_ms"][-1]), (2, 76))
        self.assertFalse(s.writes)

    def test_reject_client_transition_invalid_roster_and_bad_table(self):
        s = self.s
        for field, value in ((s.world+0x370, 3), (s.world+0x370, 0), (s.game+0x48C, 1),
                             (s.game+0x200, 4), (s.game+0x204, 7), (s.gri+0x1C8, 7),
                             (0x12000, s.pri), (s.guest+0xA4, s.pc), (s.guest+0x1C4, 2),
                             (s.table, 0), (s.table+8, 15), (s.rows, float("nan")), (s.rows+20, 2)):
            with self.subTest(field=field, value=value), patch.dict(s.memory, {field: value}):
                with self.assertRaises(snapshot.PatchError):
                    snapshot.read_host("fixture")
        self.assertFalse(s.writes)

    def test_reject_foreign_expression(self):
        s = self.s
        for field, value in ((0, s.expressions[0x210010][0]), (1, 5), (2, 1), (3, 8), (4, 4.)):
            bad = s.expressions[0x210000].copy()
            bad[field] = value
            with self.subTest(field=field), patch.dict(s.expressions, {0x210000: bad}):
                with self.assertRaises(snapshot.PatchError):
                    snapshot.read_host("fixture")

    def test_do_not_reuse_stale_definition_or_class(self):
        s = self.s
        snapshot.read_host("fixture")
        for target in (s.definition, s._uint(s.definition+0x34)):
            with self.subTest(target=target), patch.dict(s.names, {target: "Unrelated"}):
                with self.assertRaises(snapshot.PatchError):
                    snapshot.read_host("fixture")

    def test_reject_team_change_during_scan(self):
        s = self.s

        def change_team(*args):
            s.memory[s.pri+0x210] = s.teams[0]
            return [], []

        with patch.object(snapshot, "_damage", side_effect=change_team), self.assertRaises(snapshot.PatchError):
            snapshot.read_host("fixture")
