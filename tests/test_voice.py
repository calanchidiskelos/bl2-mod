"""Simulate UE3 per-player voice filters without a game, network or audio device."""
from pathlib import Path
import sys
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from ingame import voice


class Actor:
    def __init__(self,kind,**kwargs):
        self.Class = Record(Name=kind)
        self.bDeleteMe = False
        self.__dict__.update(kwargs)

    def _get_address(self):
        return id(self)


def net(number):
    return Record(Uid=Record(A=number,B=-1),ShiftId=tuple(number.to_bytes(16,"little")))


class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch.object(voice,"monotonic",return_value=0.))
        self.world = Actor("WorldInfo",NetMode=2,PreparingLevelNames=[],
                           GRI=Actor("WillowGameReplicationInfo",PRIArray=[]),
                           Game=Actor("WillowCoopGameInfo",NumPlayers=0,TravelCountdownTime=0))
        self.pc = self.add(101)
        self.get_pc = Mock(return_value=self.pc)
        self.mod = voice.Voice()

    def add(self,number):
        pc = Actor("WillowPlayerController",WorldInfo=self.world,bHasVoiceHandshakeCompleted=True,bReturningToMenu=False,
                   GameplayVoiceMuteList=[],VoiceMuteList=[],VoicePacketFilter=[])
        pc.Pawn = Actor("WillowPlayerPawn",WorldInfo=self.world,Controller=pc)
        pc.Player = Actor("LocalPlayer" if not self.world.Game.NumPlayers else "NetConnection",Actor=pc)
        pri = pc.PlayerReplicationInfo = Actor("WillowPlayerReplicationInfo",WorldInfo=self.world,
                 Owner=pc,UniqueId=net(number),bIsInactive=False,bFromPreviousLevel=False,
                 bIsSpectator=False,bOnlySpectator=False,bBot=False,bSaveGameLoaded=True,bIsSaving=False)
        self.world.GRI.PRIArray.append(pri)
        self.world.Game.NumPlayers += 1
        def mute(value):
            for items in (pc.GameplayVoiceMuteList,pc.VoicePacketFilter):
                if value not in items:
                    items.append(value)
        def unmute(value):
            pc.GameplayVoiceMuteList.remove(value)
            peer = next((p.Owner for p in self.world.GRI.PRIArray if p.UniqueId==value),None)
            if (peer and value not in pc.VoiceMuteList and pri.UniqueId not in peer.VoiceMuteList
                    and value in pc.VoicePacketFilter):
                pc.VoicePacketFilter.remove(value)
        pc.GameplayMutePlayer = Mock(side_effect=mute)
        pc.GameplayUnmutePlayer = Mock(side_effect=unmute)
        return pc

    def tick(self,enabled=True,elapsed=2.1):
        self.clock.return_value += elapsed
        return self.mod.update(self.get_pc,enabled)

    def test_idle_throttled_join_and_immediate_disable(self):
        self.assertIsNone(self.tick(False))
        self.get_pc.assert_not_called()
        self.assertEqual(self.tick(),voice._ALONE)
        guest = self.add(202)
        for _ in range(20):
            self.assertIsNone(self.tick(elapsed=.05))
        self.get_pc.assert_called_once()
        self.assertIn("2 giocatori",self.tick())
        self.assertIsNone(self.tick())
        self.pc.GameplayMutePlayer.assert_called_once_with(guest.PlayerReplicationInfo.UniqueId)
        guest.GameplayMutePlayer.assert_called_once_with(self.pc.PlayerReplicationInfo.UniqueId)
        self.assertEqual(self.tick(False,0.),voice._OFF)
        for pc in (self.pc,guest):
            self.assertEqual(pc.GameplayVoiceMuteList,[])
            self.assertEqual(pc.VoicePacketFilter,[])
        self.get_pc.reset_mock()
        self.assertIsNone(self.tick(False))
        self.get_pc.assert_not_called()

    def test_five_players_all_twenty_directions_and_no_self_mute(self):
        team = [self.pc]+[self.add(n) for n in range(200,204)]
        self.assertIn("5 giocatori",self.tick())
        self.assertIsNone(self.tick())
        for pc in team:
            self.assertEqual(pc.GameplayMutePlayer.call_count,4)
            self.assertEqual(pc.VoicePacketFilter,[p.PlayerReplicationInfo.UniqueId for p in team if p!=pc])
            self.assertFalse(pc.VoiceMuteList)
        self.assertEqual(self.tick(False),voice._OFF)
        for pc in team:
            self.assertFalse(pc.GameplayVoiceMuteList)
            self.assertEqual(pc.GameplayUnmutePlayer.call_count,4)

    def test_shared_qword_different_shift_ids_including_disconnect(self):
        guest,other = self.add(202),self.add(303)
        for pc in (guest,other):
            pc.PlayerReplicationInfo.UniqueId.Uid = self.pc.PlayerReplicationInfo.UniqueId.Uid
        team = (self.pc,guest,other)
        self.assertIn("3 giocatori",self.tick())
        self.assertIsNone(self.tick())
        for pc in team:
            self.assertEqual(pc.GameplayMutePlayer.call_count,2)
            self.assertEqual(pc.VoicePacketFilter,[p.PlayerReplicationInfo.UniqueId for p in team if p!=pc])
        self.world.GRI.PRIArray.pop()
        self.world.Game.NumPlayers -= 1
        self.assertEqual(self.tick(False),voice._OFF)
        other.GameplayUnmutePlayer.assert_not_called()
        for pc in team[:2]:
            self.assertFalse(pc.GameplayVoiceMuteList)
            self.assertEqual(pc.GameplayUnmutePlayer.call_count,2)

    def test_shared_qword_protects_preexisting_and_manual_mutes(self):
        guest,other = self.add(202),self.add(303)
        g,o = guest.PlayerReplicationInfo.UniqueId,other.PlayerReplicationInfo.UniqueId
        g.Uid = o.Uid = self.pc.PlayerReplicationInfo.UniqueId.Uid
        self.pc.VoiceMuteList.append(g)
        self.pc.VoicePacketFilter.append(g)
        guest.VoicePacketFilter.append(self.pc.PlayerReplicationInfo.UniqueId)
        self.assertIn("3 giocatori",self.tick())
        self.pc.GameplayMutePlayer.assert_called_once_with(o)
        self.assertEqual(self.tick(False),voice._OFF)
        self.pc.GameplayUnmutePlayer.assert_called_once_with(o)
        self.assertEqual(self.pc.VoiceMuteList,[g])
        self.assertEqual(self.pc.VoicePacketFilter,[g])

    def test_missing_or_duplicate_shift_id_cannot_disambiguate(self):
        guest = self.add(202)
        host_id,guest_id = self.pc.PlayerReplicationInfo.UniqueId,guest.PlayerReplicationInfo.UniqueId
        with patch.object(guest_id,"ShiftId",host_id.ShiftId):
            self.assertEqual(self.tick(),voice._WAIT)
        guest_id.Uid = host_id.Uid
        for value in (host_id,guest_id):
            with patch.object(value,"ShiftId",(0,)*16):
                self.tick()
        for pc in (self.pc,guest):
            pc.GameplayMutePlayer.assert_not_called()
        self.assertIn("2 giocatori",self.tick())

    def test_ambiguous_personal_entry_blocks_restore_until_resolved(self):
        guest = self.add(202)
        self.tick()
        partial = net(202)
        partial.ShiftId = (0,)*16
        self.pc.VoiceMuteList.append(partial)
        self.assertEqual(self.tick(False),voice._RESTORE)
        self.pc.GameplayUnmutePlayer.assert_not_called()
        self.assertEqual(self.pc.VoiceMuteList,[partial])
        self.pc.VoiceMuteList.clear()
        self.assertEqual(self.tick(False),voice._OFF)
        self.pc.GameplayUnmutePlayer.assert_called_once_with(guest.PlayerReplicationInfo.UniqueId)

    def test_static_shift_array_and_both_qword_representations(self):
        value = net(101)
        number = (0xffffffff << 32) + 101
        self.assertEqual(voice._uid(value),voice._uid(Record(Uid=number,ShiftId=value.ShiftId)))
        self.assertEqual(voice._uid(value),voice._uid(Record(Uid=number-(1<<64),ShiftId=value.ShiftId)))
        guest = self.add(202)
        guest.PlayerReplicationInfo.UniqueId.Uid = 0x123456789abcdef0
        self.assertIn("2 giocatori",self.tick())
        self.assertEqual(self.tick(False),voice._OFF)

    def test_steady_state_reads_each_controller_once_and_detects_changed_filters(self):
        self.add(202)
        self.add(303)
        self.tick()
        with patch.object(self.mod,"_pair",wraps=self.mod._pair) as pair:
            self.assertIsNone(self.tick())
            pair.assert_not_called()
            self.pc.VoicePacketFilter.pop()
            self.assertIsNone(self.tick())
            pair.assert_called_once()
            self.assertEqual(len(self.pc.VoicePacketFilter),2)
            self.assertEqual(len(self.pc.GameplayVoiceMuteList),2)

    def test_never_claim_a_preexisting_mute_or_unmute_personal_choices(self):
        guest = self.add(202)
        third = self.add(303)
        host_id,guest_id = self.pc.PlayerReplicationInfo.UniqueId,guest.PlayerReplicationInfo.UniqueId
        self.pc.GameplayVoiceMuteList.append(guest_id)
        self.pc.VoicePacketFilter.append(guest_id)
        third.VoiceMuteList.append(guest_id)
        third.VoicePacketFilter.append(guest_id)
        guest.VoicePacketFilter.append(third.PlayerReplicationInfo.UniqueId)
        self.assertIn("3 giocatori",self.tick())
        # The guest independently mutes the host after activation.
        guest.VoiceMuteList.append(host_id)
        self.assertEqual(self.tick(False),voice._OFF)
        self.assertEqual(self.pc.GameplayVoiceMuteList,[guest_id])
        self.assertEqual(self.pc.VoicePacketFilter,[guest_id])
        self.assertEqual(third.VoiceMuteList,[guest_id])
        self.assertEqual(guest.VoiceMuteList,[host_id])
        self.assertIn(host_id,guest.VoicePacketFilter)
        guest.GameplayUnmutePlayer.assert_called_once_with(host_id)

    def test_missing_unsafe_or_ambiguous_roster_cannot_mute_anyone(self):
        guest = self.add(202)
        pri = guest.PlayerReplicationInfo
        for obj,name,value in ((guest,"bDeleteMe",True),(pri,"bIsInactive",True),
                (pri,"bFromPreviousLevel",True),(pri,"bIsSpectator",True),(pri,"bBot",True),
                (pri,"Owner",self.pc),(pri,"WorldInfo",None),(self.world,"NetMode",3),
                (self.world,"NetMode",0),(self.world,"PreparingLevelNames",["NewMap"]),
                (self.world.Game,"NumPlayers",3),(self.world.Game,"TravelCountdownTime",3),
                (self.world.Game.Class,"Name","Menu"),(pri,"UniqueId",net(101)),
                (pri.UniqueId,"ShiftId",()),(pri.UniqueId,"Uid",Record(A=0,B=0)),
                (self.get_pc,"return_value",None)):
            with self.subTest(field=name),patch.object(obj,name,value):
                self.tick()
                self.pc.GameplayMutePlayer.assert_not_called()
                guest.GameplayMutePlayer.assert_not_called()
        for i in range(4):
            self.add(300+i)
        self.tick()
        self.pc.GameplayMutePlayer.assert_not_called()

    def test_waits_for_handshake_without_delaying_ready_peers(self):
        guest,joining = self.add(202),self.add(303)
        joining.bHasVoiceHandshakeCompleted = False
        self.assertEqual(self.tick(),voice._PARTIAL)
        self.assertIsNone(self.tick())
        joining.GameplayMutePlayer.assert_not_called()
        self.assertEqual(guest.GameplayMutePlayer.call_count,1)
        joining.bHasVoiceHandshakeCompleted = True
        self.assertIn("3 giocatori",self.tick())
        self.assertEqual(joining.GameplayMutePlayer.call_count,2)

    def test_transient_shift_identity_never_leaves_an_unrestorable_qword(self):
        self.tick()
        guest = self.add(202)
        guest.PlayerReplicationInfo.UniqueId.ShiftId = (0,)*16
        self.assertEqual(self.tick(),voice._PARTIAL)
        for pc in (self.pc,guest):
            pc.GameplayMutePlayer.assert_not_called()
        guest.PlayerReplicationInfo.UniqueId = net(202)
        self.assertIn("2 giocatori",self.tick())
        self.pc.GameplayMutePlayer.assert_called_once_with(net(202))
        self.assertEqual(self.tick(False,0.),voice._OFF)
        self.assertFalse(self.mod._owned)
        for pc in (self.pc,guest):
            self.assertFalse(pc.GameplayVoiceMuteList)
            self.assertFalse(pc.VoicePacketFilter)

    def test_stable_qword_only_players_remain_supported_without_delay_for_ready_pairs(self):
        guest,joining = self.add(202),self.add(303)
        joining.PlayerReplicationInfo.UniqueId.ShiftId = (0,)*16
        self.assertEqual(self.tick(),voice._PARTIAL)
        guest.GameplayMutePlayer.assert_called_once_with(self.pc.PlayerReplicationInfo.UniqueId)
        joining.GameplayMutePlayer.assert_not_called()
        joining.PlayerReplicationInfo.UniqueId.Uid.A += 1
        self.tick()
        joining.GameplayMutePlayer.assert_not_called()
        self.assertIn("3 giocatori",self.tick())
        self.assertEqual(joining.GameplayMutePlayer.call_count,2)
        self.assertEqual(self.tick(False,0.),voice._OFF)
        self.assertFalse(self.mod._unlinked)

    def test_waits_for_qword_only_roster_across_travel_and_handshake_changes(self):
        guest = self.add(202)
        for pc in (self.pc,guest):
            pc.PlayerReplicationInfo.UniqueId.ShiftId = (0,)*16
        self.tick()
        with patch.object(self.world.Game,"TravelPostCountdownTime",1,create=True):
            self.assertEqual(self.tick(),voice._WAIT)
        self.tick()
        with patch.object(guest,"bHasVoiceHandshakeCompleted",False):
            self.tick()
        self.tick()
        guest.GameplayMutePlayer.assert_not_called()
        self.assertIn("2 giocatori",self.tick())
        self.assertEqual(self.tick(False,0.),voice._OFF)

    def test_pending_closing_or_travelling_connections_defer_native_calls(self):
        guest = self.add(202)
        self.world.NetDriver = Record(ClientConnections=[guest.Player])
        for obj,name,value in ((self.world.Game,"NumPendingPlayers",1),
                               (self.world.Game,"NumTravellingPlayers",1),
                               (self.world.Game,"TravelPostCountdownTime",1),
                               (self.world.NetDriver,"ClientConnections",[]),
                               (self.world.NetDriver,"ClientConnections",[guest.Player,object()])):
            with self.subTest(name=name),patch.object(obj,name,value,create=True):
                self.tick()
                self.pc.GameplayMutePlayer.assert_not_called()
                guest.GameplayMutePlayer.assert_not_called()
        self.assertIn("2 giocatori",self.tick())
        self.world.NetDriver.ClientConnections.clear()
        self.assertEqual(self.tick(False,0.),voice._RESTORE)
        self.pc.GameplayUnmutePlayer.assert_not_called()
        guest.GameplayUnmutePlayer.assert_not_called()
        self.world.NetDriver.ClientConnections.append(guest.Player)
        self.assertEqual(self.tick(False),voice._OFF)

    def test_not_ready_character_never_receives_a_native_call_or_blocks_ready_peers(self):
        guest,joining = self.add(202),self.add(303)
        pri = joining.PlayerReplicationInfo
        for obj,name,value in ((joining,"bReturningToMenu",True),(joining,"bIsInHolding",True),
                               (pri,"bSaveGameLoaded",False),(pri,"bIsSaving",True),
                               (joining,"Player",None),(joining.Player,"Actor",None),
                               (joining,"Pawn",None),(joining.Pawn,"Controller",None),
                               (joining.Pawn,"bDeleteMe",True),(joining.Pawn,"WorldInfo",None)):
            with self.subTest(name=name),patch.object(obj,name,value,create=True):
                self.tick()
                guest.GameplayMutePlayer.assert_called_once_with(self.pc.PlayerReplicationInfo.UniqueId)
                self.pc.GameplayMutePlayer.assert_called_once_with(guest.PlayerReplicationInfo.UniqueId)
                joining.GameplayMutePlayer.assert_not_called()
        self.assertIn("3 giocatori",self.tick())
        self.assertEqual(joining.GameplayMutePlayer.call_count,2)

    def test_connection_can_close_during_the_first_direction(self):
        guest = self.add(202)
        mute = self.pc.GameplayMutePlayer.side_effect
        def closing(uid):
            mute(uid)
            guest.Player = None
        self.pc.GameplayMutePlayer.side_effect = closing
        self.assertEqual(self.tick(),voice._PARTIAL)
        guest.GameplayMutePlayer.assert_not_called()
        self.assertEqual(self.tick(False),voice._RESTORE)
        self.pc.GameplayUnmutePlayer.assert_not_called()

    def test_failed_mute_after_native_insertion_and_failed_restore_are_recoverable(self):
        guest = self.add(202)
        insert = guest.GameplayMutePlayer.side_effect
        def uncertain(netid):
            insert(netid)
            raise RuntimeError("secret 202")
        guest.GameplayMutePlayer.side_effect = uncertain
        self.assertEqual(self.tick(),voice._PARTIAL)
        self.assertIn("2 giocatori",self.tick())
        guest.GameplayMutePlayer.assert_called_once()
        with patch.object(guest,"GameplayUnmutePlayer",side_effect=ValueError("secret")):
            self.assertEqual(self.tick(False,0.),voice._RESTORE)
            self.assertIsNone(self.tick(False))
        self.assertEqual(self.tick(False),voice._OFF)
        self.assertFalse(guest.GameplayVoiceMuteList)
        self.pc.GameplayUnmutePlayer.assert_called_once()

    def test_disabled_during_travel_retries_without_writing_into_a_new_session(self):
        guest = self.add(202)
        self.tick()
        self.get_pc.side_effect = RuntimeError("secret")
        self.assertEqual(self.tick(False,0.),voice._RESTORE)
        self.get_pc.side_effect = None
        self.world.GRI = Actor("WillowGameReplicationInfo",PRIArray=self.world.GRI.PRIArray)
        self.assertEqual(self.tick(False),voice._OFF)
        guest.GameplayUnmutePlayer.assert_not_called()
        self.pc.GameplayUnmutePlayer.assert_not_called()

    def test_disconnect_never_calls_departed_controller_and_rejoin_recovers(self):
        guest = self.add(202)
        self.tick()
        self.world.GRI.PRIArray.pop()
        self.world.Game.NumPlayers -= 1
        self.assertEqual(self.tick(),voice._ALONE)
        other = self.add(202)
        self.assertIn("2 giocatori",self.tick())
        self.assertEqual(self.tick(False),voice._OFF)
        self.pc.GameplayMutePlayer.assert_called_once()
        other.GameplayUnmutePlayer.assert_called_once()
        guest.GameplayUnmutePlayer.assert_not_called()

    def test_disconnect_before_disable_releases_only_our_remaining_gameplay_entry(self):
        guest = self.add(202)
        self.tick()
        self.world.GRI.PRIArray.pop()
        self.world.Game.NumPlayers -= 1
        self.assertEqual(self.tick(False),voice._OFF)
        self.assertFalse(self.pc.GameplayVoiceMuteList)
        guest.GameplayUnmutePlayer.assert_not_called()

    def test_native_noop_and_unconfirmed_packet_filter_never_count_as_success(self):
        guest = self.add(202)
        guest.GameplayMutePlayer.side_effect = None
        self.assertEqual(self.tick(),voice._PARTIAL)
        guest.GameplayVoiceMuteList.append(self.pc.PlayerReplicationInfo.UniqueId)
        self.assertIsNone(self.tick())
        self.assertEqual(self.tick(False),voice._OFF)
        guest.GameplayUnmutePlayer.assert_not_called()
