"""Fictional pawn lists only. The session double has no write methods."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import mob_observer as mobs
from deathtrap import PatchError


class Fixture:
    def __init__(self):
        self.memory, self.kinds, self.names, self.objects = {}, {}, {}, {}
        self.world = self.add("WorldInfo")
        self.head = self.world + 0x3B8
        self.memory[self.head] = 0

    def add(self, name):
        i = len(self.objects)
        obj = self.objects[i] = 0x20000 + i * 0x2000
        self.kinds[obj] = name
        self.memory[obj + 0x20] = i
        return obj

    def pawn(self, name="WillowAIPawn", path=None):
        obj = self.add(name)
        self.memory[obj + 0xE0] = self.world
        self.memory[obj + 0x1B4] = self.memory[self.head]
        self.memory[self.head] = obj
        balance = self.add("AIPawnBalanceDefinition") if path else 0
        self.memory[obj + 0x680] = balance
        if balance:
            self.names[balance] = path
            self.memory[balance + 0x30] = self.memory[balance + 0x54] = 0
        return obj

    def _uint(self, address):
        return self.memory[address]

    def _object(self, index):
        return self.objects[index]

    def _class(self, obj):
        return self.kinds[obj]

    def _path(self, obj):
        return self.names[obj]

    def player(self):
        return 1, 2, self.world


class ObserverTests(unittest.TestCase):
    def setUp(self):
        self.s = Fixture()

    def read(self):
        return mobs.observe(self.s, self.s.world)

    def test_only_exact_ai_pawns_and_common_balances(self):
        self.assertEqual(self.read(), mobs.Stats(0, 0, ()))
        for kind in ("WillowPlayerPawn", "WillowVehicle_Turret", "DeployableTurretActor"):
            self.s.pawn(kind)
        for path in mobs._COMMON:
            self.s.pawn(path=path.upper())
        self.s.pawn()
        self.s.pawn(path="GD_Population_Loader.Balance.PawnBalance_LoaderGUN_Badass")
        self.s.pawn(path="GD_Population_Boss.Balance.PawnBalance_Rakk")
        self.assertEqual(self.read(), mobs.Stats(27, 24, tuple(sorted(mobs._FAMILIES))))

    def test_champions_and_numbered_copies_are_not_common(self):
        for offset in (0x30, 0x54):
            actor = self.s.pawn(path="GD_Population_Rakk.Balance.PawnBalance_Rakk")
            self.s.memory[self.s.memory[actor + 0x680] + offset] = 1
        self.assertEqual(self.read(), mobs.Stats(2, 0, ()))

    def test_host_can_observe_without_a_solo_player(self):
        self.s.pawn()
        with patch.object(self.s,"player",side_effect=PatchError("Cooperativa")), \
                patch.object(mobs.live,"authority",return_value=(1,2,self.s.world)):
            self.assertEqual(self.read(),mobs.Stats(1,0,()))

    def test_cycles_and_limits_fail_closed(self):
        first = self.s.pawn()
        second = self.s.pawn()
        with patch.object(mobs, "_LIMIT", 1), self.assertRaises(PatchError):
            self.read()
        self.s.memory[first + 0x1B4] = second
        with self.assertRaises(PatchError):
            self.read()

    def test_foreign_world_class_or_stale_object_is_rejected(self):
        actor = self.s.pawn()
        for address, value in ((actor + 0xE0, 0), (actor + 0x20, 0), (actor + 0x680, actor),
                               (self.s.head, 1), (actor + 0x1B4, 0xDEAD0000)):
            with self.subTest(address=address), patch.dict(self.s.memory, {address: value}), self.assertRaises(PatchError):
                self.read()
        self.s.kinds[actor] = "WillowPickup"
        with self.assertRaises(PatchError):
            self.read()

    def test_map_or_link_change_invalidates_whole_observation(self):
        actor = self.s.pawn()
        with patch.object(self.s, "player", return_value=(1, 2, 0xB0000)), self.assertRaises(PatchError):
            self.read()
        self.s._uint = lambda a: self.s.memory.pop(a) if a == actor + 0x1B4 else self.s.memory[a]
        with self.assertRaises(PatchError):
            self.read()
