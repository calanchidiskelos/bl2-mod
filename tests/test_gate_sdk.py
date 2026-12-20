"""Replay representative Kismet links against the archived mod and a fake SDK."""
import importlib
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch
from weakref import ref

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import gate_install


class Fixture:
    def __init__(self, **fields):
        vars(self).update(fields)


def op(kind, *links, **fields):
    return Fixture(Class=NS(Name=kind), OutputLinks=[NS(Links=[NS(LinkedOp=x) for x in links])],
                   **fields)


def variable(name, item):
    return NS(PropertyName=name, LinkDesc="", LinkedVariables=[item])


def warning():
    return op("SeqAct_DisplayTrainingMessage", Key="PartyToContinueGeneral")


class GateTests(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        archive = tmp / "bl2_mod_gate.sdkmod"
        archive.write_bytes(gate_install.package())
        self.host, self.guest = Fixture(), Fixture()
        self.world = self.make_world()
        self.pc = Fixture(WorldInfo=self.world, PlayerReplicationInfo=self.host, bDeleteMe=False)
        self.engine = NS(GamePlayers=[NS(Actor=self.pc)], GetCurrentWorldInfo=lambda: self.world)
        self.nodes = []
        self.players = op("SeqVar_Player", bAllPlayers=True)
        self.find_all = Mock(side_effect=lambda kind, exact: [
            node for node in self.nodes if node.Class.Name == kind and exact])
        build = Mock(return_value=NS(is_enabled=True))
        base = NS(ENGINE=self.engine, get_pc=lambda **kw: self.pc, hook=lambda name: lambda fn: fn,
                  Game=NS(BL2=2), CoopSupport=NS(HostOnly=1), build_mod=build)
        self.enterContext(patch.dict(sys.modules, {
            "mods_base": base, "unrealsdk": NS(find_all=self.find_all),
            "unrealsdk.unreal": NS(WeakPointer=ref),
        }))
        self.enterContext(patch.object(sys, "path", [str(archive)] + sys.path))
        self.mod = importlib.import_module("bl2_mod_gate")
        self.assertEqual(build.call_args.kwargs["hooks"], [self.mod._tick])
        self.assertEqual(build.call_args.kwargs["coop_support"], 1)
        self.assertEqual(self.mod._config.name, "gate")
        self.mod._config = Mock()
        self.time = 0.0
        self.mod.time = NS(monotonic=lambda: self.time)

    def make_world(self):
        return Fixture(NetMode=2, GRI=Fixture(PRIArray=[self.host, self.guest]))

    def gate(self, *outputs, all_players=False, zone="Map", volume=0, seq="", world=None):
        root = zone + ".TheWorld:PersistentLevel."
        vol = op("TriggerVolume", WorldInfo=world or self.world, bDeleteMe=False,
                 _path_name=lambda: root + "TriggerVolume_" + str(volume))
        variables = [variable("Volumes", op("SeqVar_Object", ObjValue=vol))]
        kind = "SeqAct_AllPlayersInVolume" if all_players else "SeqAct_IsInVolume"
        if not all_players:
            variables.append(variable("Actors", self.players))
        path = root + "Main_Sequence." + seq + kind + "_" + str(len(self.nodes))
        node = op(kind, *outputs, _path_name=lambda: path, VariableLinks=variables,
                  bCheckForAllPlayers=all_players, bAllActorsInVolumes=not all_players)
        self.nodes.append(node)
        return node

    def tick(self, enabled=True, after=2.0):
        self.time += after
        self.mod._config.tick.return_value = self.mod.Settings(enabled)
        self.mod._tick(None, None, None, None)

    def test_default_off_and_host_only_with_real_other_player(self):
        self.assertFalse(self.mod.Settings().enabled)
        with self.assertRaises(ValueError):
            self.mod.Settings(1)
        gate = self.gate(warning())
        self.tick(False)
        for mode in (0, 1, 3):
            self.world.NetMode = mode
            self.tick()
        self.world.NetMode = 2
        for players in ([self.host], [self.host, self.host], [self.guest, Fixture()],
                        [self.host, Fixture(bOnlySpectator=True), Fixture(bBot=True),
                         Fixture(bFromPreviousLevel=True), Fixture(bIsInactive=True)]):
            self.world.GRI.PRIArray = players
            self.tick()
        self.find_all.assert_not_called()
        self.world.GRI.PRIArray = [self.host, self.guest]
        self.tick()
        self.assertFalse(gate.bAllActorsInVolumes)
        self.world.GRI.PRIArray.remove(self.guest)
        self.tick(after=.01)
        self.assertTrue(gate.bAllActorsInVolumes)

    def test_all_loaded_zones_companions_and_reversible_flags(self):
        direct = self.gate(warning(), all_players=True, zone="SandwormLair_Terrain")
        companion = self.gate(op("SeqCond_CompareBool"), zone="SandwormLair_Terrain")
        other = self.gate(op("SeqCond_CompareBool"), zone="SandwormLair_Terrain", volume=1)
        unrelated = self.gate(op("SeqCond_CompareBool"), zone="SandwormLair_Terrain", seq="Other.")
        relay = self.gate(op("WillowSeqCond_MultiplePlayersInGame", warning()), zone="Map_Boss")
        gather = self.gate(op("SeqAct_Log", op("WillowSeqAct_MissionCustomEvent",
                                                EventName="Stage_Gathered")), zone="Map_Combat")
        original = self.gate(warning())
        original.bAllActorsInVolumes = False
        self.tick()
        self.tick()
        self.assertFalse(direct.bCheckForAllPlayers)
        self.assertTrue(other.bAllActorsInVolumes and unrelated.bAllActorsInVolumes)
        self.assertTrue(self.players.bAllPlayers)
        for node in (companion, relay, gather):
            self.assertFalse(node.bAllActorsInVolumes)
        self.tick(False, after=.01)
        self.assertTrue(direct.bCheckForAllPlayers)
        self.assertFalse(original.bAllActorsInVolumes)
        for node in (companion, relay, gather):
            self.assertTrue(node.bAllActorsInVolumes)
        self.assertFalse(self.mod._owned)

    def test_resets_failures_nonplayers_and_unproven_gates_untouched(self):
        self.gate(warning(), op("SeqAct_ActivateRemoteEvent", EventName="RE_BossRESET"))
        self.gate(warning(), op("SeqAct_ActivateRemoteEvent", EventName="AllPlayerDead"))
        self.gate(warning(), op("SeqAct_Log", op("WillowSeqAct_MissionCustomEvent", EventName="Failed")))
        self.gate(warning(), op("SeqAct_ModifyHealth"))
        self.gate(warning(), zone="Default__Map")
        self.gate(warning(), seq="OutOfBounds.")
        self.gate(warning(), world=self.make_world())
        self.gate(warning()).VariableLinks.pop(0)
        self.gate(warning()).VariableLinks[1] = variable("Actors", op("SeqVar_Object"))
        self.gate(warning()).VariableLinks[1] = variable("Actors", op("SeqVar_Player", bAllPlayers=False))
        self.gate(op("SeqAct_SetBool"))
        self.gate(op("SeqAct_DisplayTrainingMessage", Key="UnrelatedHint"))
        self.gate(None)
        self.tick()
        self.assertTrue(all(node.bAllActorsInVolumes for node in self.nodes))
        self.assertFalse(self.mod._owned)

    def test_streaming_and_world_change_restore_by_identity(self):
        original = self.gate(warning())
        self.tick()
        streamed = self.gate(warning(), zone="New_Sublevel")
        self.tick(after=.1)
        self.assertTrue(streamed.bAllActorsInVolumes)
        self.tick()
        self.assertFalse(streamed.bAllActorsInVolumes)
        self.nodes.remove(original)
        replacement = self.gate(warning())
        replacement._path_name = original._path_name
        replacement.bAllActorsInVolumes = False
        self.tick()
        self.assertTrue(original.bAllActorsInVolumes)
        self.world = self.pc.WorldInfo = self.make_world()
        fresh = self.gate(warning())
        self.tick(after=.01)
        self.assertTrue(streamed.bAllActorsInVolumes)
        self.assertFalse(fresh.bAllActorsInVolumes)
        self.mod._disable()
        self.assertTrue(fresh.bAllActorsInVolumes)
        self.assertFalse(replacement.bAllActorsInVolumes)
        self.mod._config.close.assert_called_once()
