"""Replay a Bandit Slaughter gathering check without BL2, SDK or input."""
from dataclasses import replace
from itertools import count
from pathlib import Path
import sys
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from ingame import arena_gather as arena


_MAP = "BanditSlaughter_Combat.TheWorld:PersistentLevel."
_SEQ = _MAP+"Main_Sequence."
_GATE = _SEQ+"SeqAct_IsInVolume_0"
_REGION = _MAP+"TriggerVolume_1"
_ROUND = "GD_Z1_BanditSlaughter.M_BanditSlaughter1"
_OBJECTIVE = _ROUND+":BanditSlaughter_Gather"


class Object:
    addresses = count(0x10000,0x100)

    def __init__(self,kind,path="",**fields):
        self.addr = next(self.addresses)
        self.Class = Record(Name=kind)
        self.path = path
        self.bDeleteMe = False
        self.__dict__.update(fields)

    def _get_address(self):
        return self.addr

    def _path_name(self):
        return self.path


class ArenaTests(unittest.TestCase):
    def setUp(self):
        self.level = Object("Level","BanditSlaughter_P.TheWorld:PersistentLevel")
        self.mission = Object("MissionDefinition",_ROUND)
        self.objective = Object("MissionObjectiveDefinition",_OBJECTIVE,Outer=self.mission)
        self.tracker = Object("MissionTracker",GetMissionStatus=Mock(return_value=1),
                              IsMissionObjectiveActive=Mock(return_value=True),
                              IsMissionObjectiveComplete=Mock(return_value=False),
                              GetObjectiveCount=Mock(return_value=0))
        self.local = Object("WillowPlayerReplicationInfo")
        self.guest = Object("WillowPlayerReplicationInfo")
        self.gri = Object("WillowGameReplicationInfo",MissionTracker=self.tracker,
                          PRIArray=[self.local,self.guest])
        self.world = Object("WorldInfo",GRI=self.gri,NetMode=2,PreparingLevelNames=[],
                            CommittedPersistentLevel=self.level)
        self.gri.WorldInfo = self.world
        self.pawn = Object("WillowPlayerPawn",WorldInfo=self.world,GetHealth=Mock(return_value=100.),
                           InjuredState=0,PlayerReplicationInfo=self.local)
        self.pc = Object("WillowPlayerController",WorldInfo=self.world,Pawn=self.pawn,
                         PlayerReplicationInfo=self.local,IsPaused=Mock(return_value=False))
        self.pawn.Controller = self.pc
        self.local.Owner = self.pc
        self.region = Object("TriggerVolume",_REGION,WorldInfo=self.world,Touching=[self.pawn],
                             Encompasses=Mock(return_value=True))
        self.pawn.Touching = [self.region]
        self.players = Object("SeqVar_Player",_SEQ+"SeqVar_Player_0",bAllPlayers=True)
        volume = Object("SeqVar_Object",_SEQ+"SeqVar_Object_18",ObjValue=self.region)
        self.pin = Record(bHasImpulse=False,bDisabled=False,QueuedActivations=0)
        self.gate = Object("SeqAct_IsInVolume",_GATE,bAllActorsInVolumes=False,bIsTrue=False,
                           bActive=False,bIsActivated=False,ActivateCount=4,InputLinks=[self.pin],
                           VariableLinks=[Record(LinkedVariables=[obj]) for obj in (self.players,volume)],
                           ForceActivateInput=Mock(),ForceActivateOutput=Mock())
        self.death = Object("SeqAct_IsInVolume",_SEQ+"SeqAct_IsInVolume_2",ForceActivateInput=Mock())
        self.condition = Object("SequenceEventEnableByMission",bIsObjectiveSpecific=True,
                                LinkedMission=self.mission,LinkedObjective=self.objective)
        self.link = Record(LinkedOp=self.gate,InputLinkIdx=0)
        self.output = Record(Links=[self.link],bDisabled=False,bHasImpulse=False)
        self.trigger = Object("SeqEvent_Touch",_SEQ+"SeqEvent_Touch_0",Originator=self.region,
                              TouchedList=[self.pawn],bEnabled=True,bRegistered=True,bPlayerOnly=True,
                              bAIOnly=False,bClientSideOnly=False,bAllowDeadPawns=False,bForceOverlapping=True,
                              OutputLinks=[self.output],CustomEnableCondition=self.condition)
        self.region.GeneratedEvents = [self.trigger]
        objects = {("TriggerVolume",_REGION):self.region,("SeqAct_IsInVolume",_GATE):self.gate}
        self.sdk = Record(find_object=Mock(side_effect=lambda kind,path:objects[(kind,path)]))
        host = (self.world.addr,self.gri.addr,self.pc.addr,self.local.addr)
        self.ticket = arena.Ticket(host,self.level.addr,self.pawn.addr,self.gate.addr,self.region.addr,4)

    def recheck(self,ticket=None):
        return arena.recheck(self.pc,self.sdk,self.ticket if ticket is None else ticket)

    def tearDown(self):
        self.gate.ForceActivateOutput.assert_not_called()
        self.death.ForceActivateInput.assert_not_called()

    def reject(self,variations):
        for obj,key,value in variations:
            with self.subTest(field=key,value=value),patch.object(obj,key,value):
                self.assertIs(self.recheck(),False)
                self.gate.ForceActivateInput.assert_not_called()

    def test_only_gather_input_rechecked_and_count_change_expires_ticket(self):
        self.assertIs(self.recheck(),True)
        self.gate.ForceActivateInput.assert_called_once_with(0)
        self.tracker.GetMissionStatus.assert_called_with(self.mission)
        self.tracker.IsMissionObjectiveActive.assert_called_with(self.objective)
        self.gate.ActivateCount += 1
        self.assertIs(self.recheck(),False)
        self.gate.ForceActivateInput.assert_called_once_with(0)

    def test_pandora_park_rescue_bloodwing_uses_direct_touch_for_current_mission(self):
        prefix = "PandoraPark_Dynamic.TheWorld:PersistentLevel."
        sequence = prefix+"Main_Sequence.Episode10."
        self.level.path = "PandoraPark_P.TheWorld:PersistentLevel"
        self.mission.path = "GD_Episode10.M_Ep10_BirdISTheWord"
        self.objective.path = self.mission.path+".RescueBloodWing"
        self.trigger.path = sequence+"SeqEvent_Touch_2"
        self.trigger.OutputLinks.append(self.output)
        self.gate.path = sequence+"SeqAct_IsInVolume_0"
        self.region.path = prefix+"TriggerVolume_1"
        self.players.path = sequence+"SeqVar_Player_4"
        variable = self.gate.VariableLinks[1].LinkedVariables[0]
        variable.path = sequence+"SeqVar_Object_9"
        self.sdk.find_object.side_effect = lambda kind,path:{
            ("SeqAct_IsInVolume",self.gate.path):self.gate,("TriggerVolume",self.region.path):self.region
        }[(kind,path)]
        self.ticket = replace(self.ticket,path=self.gate.path)
        self.reject(((self.players,"bAllPlayers",False),(variable,"ObjValue",None),
                     (self.pawn,"Touching",[]),(self.trigger,"path",_SEQ+"SeqEvent_Touch_0"),
                     (self.objective,"path",_OBJECTIVE),(self.link,"InputLinkIdx",1)))
        self.assertTrue(self.recheck())
        self.gate.ForceActivateInput.assert_called_once_with(0)

    def group(self,size):
        roster = self.gri.PRIArray = [self.local,self.guest]
        roster.extend(Object("WillowPlayerReplicationInfo") for _ in range(size-2))
        for pri in roster[1:]:
            pc = pri.Owner = Object("WillowPlayerController",PlayerReplicationInfo=pri)
            pc.Pawn = Object("WillowPlayerPawn",WorldInfo=self.world,Controller=pc,
                             PlayerReplicationInfo=pri,Touching=[])
        self.region.Encompasses.side_effect = lambda pawn:self.region in pawn.Touching

    def idle_host(self,size=2):
        self.group(size)
        self.pawn.Touching = []
        self.region.Touching = []
        self.trigger.TouchedList = []
        for pri in self.gri.PRIArray[1:]:
            pri.WorldInfo = self.world
            pri.bOnlySpectator = pri.bIsSpectator = pri.bBot = False
            pri.bIsInactive = pri.bFromPreviousLevel = False
            pri.Owner.WorldInfo = self.world
            pawn = pri.Owner.Pawn
            pawn.InjuredState = 0
            pawn.GetHealth = lambda:100.
            pawn.Touching = [self.region]
            self.region.Touching.append(pawn)
            self.trigger.TouchedList.append(pawn)
        return replace(self.ticket,guest=(pri.addr,pri.Owner.addr,pawn.addr))

    def test_idle_host_still_owns_toggle_and_counts_as_outside_on_off(self):
        self.trigger.OutputLinks.append(self.output)
        for size in (2,3,4):
            with self.subTest(players=size):
                guest = self.idle_host(size)
                self.gri.PRIArray.reverse()
                self.gate.ForceActivateInput.reset_mock()
                self.gate.bAllActorsInVolumes = self.gate.bIsTrue = False
                self.assertFalse(self.recheck())
                self.assertTrue(self.recheck(guest))
                self.gate.ForceActivateInput.assert_called_once_with(0)
                self.gate.ForceActivateInput.reset_mock()
                self.gate.bAllActorsInVolumes = self.gate.bIsTrue = True
                off = replace(guest,enabled=False)
                self.assertTrue(self.recheck(off))
                self.pawn.Touching = [self.region]
                self.region.Touching.append(self.pawn)
                self.assertFalse(self.recheck(off))
                self.gate.ForceActivateInput.assert_called_once_with(0)

    def test_guest_requires_same_live_identity_and_current_event(self):
        self.ticket = self.idle_host()
        pri = self.guest
        controller = pri.Owner
        pawn = controller.Pawn
        self.reject(((pri,"bOnlySpectator",True),(pri,"bIsSpectator",True),(pri,"bBot",True),
                     (pri,"bIsInactive",True),(pri,"bFromPreviousLevel",True),(pri,"WorldInfo",None),
                     (pri,"Owner",None),(controller,"WorldInfo",None),(controller,"Pawn",None),
                     (controller,"PlayerReplicationInfo",self.local),(controller,"bDeleteMe",True),
                     (pawn,"Controller",self.pc),(pawn,"PlayerReplicationInfo",self.local),
                     (pawn,"WorldInfo",None),(pawn,"InjuredState",1),(pawn,"GetHealth",lambda:0.),
                     (pawn,"bDeleteMe",True),(pawn,"Touching",[]),(self.region,"Touching",[]),
                     (self.trigger,"TouchedList",[]),(self.trigger,"bEnabled",False),
                     (self.world,"NetMode",3),(self.pc,"Pawn",pawn),(self.link,"LinkedOp",self.death),
                     (self.tracker,"GetObjectiveCount",lambda _:1)))
        for index in range(3):
            stale = list(self.ticket.guest)
            stale[index] += 1
            self.assertFalse(self.recheck(replace(self.ticket,guest=tuple(stale))))
        self.gate.ForceActivateInput.assert_not_called()

    def test_guest_leaving_during_objective_check_is_not_replaced_by_another(self):
        guest = self.idle_host(3)
        def disconnected(_):
            self.gri.PRIArray.pop()
            return 0
        self.tracker.GetObjectiveCount.side_effect = disconnected
        self.assertFalse(self.recheck(guest))
        self.gate.ForceActivateInput.assert_not_called()

    def test_off_only_rechecks_a_reversible_switch_before_progress(self):
        self.group(2)
        self.ticket = replace(self.ticket,enabled=False)
        self.assertFalse(self.recheck())
        self.gate.bAllActorsInVolumes = True
        self.assertFalse(self.recheck())
        self.gate.bIsTrue = True
        self.assertFalse(self.recheck())  # no Untouched link
        self.trigger.OutputLinks.append(self.output)
        self.reject(((self.gate,"bAllActorsInVolumes",False),(self.guest,"Owner",None),
                     (self.guest.Owner.Pawn,"Touching",[self.region]),
                     (self.guest.Owner.Pawn,"bDeleteMe",True),
                     (self.trigger,"OutputLinks",[self.output,Record(bDisabled=True)]),
                     (self.tracker,"GetObjectiveCount",lambda objective:1),
                     (self.tracker,"IsMissionObjectiveComplete",lambda objective:True)))
        self.assertTrue(self.recheck())
        self.gate.ForceActivateInput.assert_called_once_with(0)

    def test_two_to_four_members_only_one_missing_blocks_restored_button(self):
        self.trigger.OutputLinks.append(self.output)
        for size in (2,3,4):
            with self.subTest(players=size):
                self.group(size)
                self.gate.ForceActivateInput.reset_mock()
                self.region.Touching = [self.pawn]
                self.gate.bAllActorsInVolumes = self.gate.bIsTrue = False
                self.assertTrue(self.recheck())
                self.gate.ForceActivateInput.assert_called_once_with(0)
                self.gate.bAllActorsInVolumes = self.gate.bIsTrue = True
                off = replace(self.ticket,enabled=False)
                for pri in self.gri.PRIArray[1:-1]:
                    pri.Owner.Pawn.Touching.append(self.region)
                    self.region.Touching.append(pri.Owner.Pawn)
                self.gate.ForceActivateInput.reset_mock()
                self.assertTrue(self.recheck(off))
                self.gate.ForceActivateInput.assert_called_once_with(0)
                last = self.gri.PRIArray[-1].Owner.Pawn
                last.Touching.append(self.region)
                self.region.Touching.append(last)
                self.assertFalse(self.recheck(off))
                self.gate.ForceActivateInput.assert_called_once_with(0)

    def test_pause_must_belong_to_identical_live_host(self):
        self.assertFalse(arena.waiting(self.pc,self.ticket))
        self.pc.IsPaused.return_value = True
        self.assertTrue(arena.waiting(self.pc,self.ticket))
        self.assertFalse(arena.waiting(self.pc,replace(self.ticket,level=1)))
        self.world.NetMode = 3
        self.assertFalse(arena.waiting(self.pc,self.ticket))

    def test_unknown_path_or_incompatible_gate_class_cannot_be_activated(self):
        for path in ("Unknown.Main_Sequence.SeqAct_IsInVolume_0",
                     "Sanctuary_Dynamic.TheWorld:PersistentLevel.Main_Sequence.Episode_8.SeqAct_AllPlayersInVolume_1"):
            self.assertFalse(self.recheck(replace(self.ticket,path=path)))
        self.sdk.find_object.assert_not_called()
        self.gate.ForceActivateInput.assert_not_called()

    def test_one_enabled_touch_among_the_five_rounds(self):
        # GeneratedEvents is not sorted by the number of the current round.
        inactive = [Object("SeqEvent_Touch",_SEQ+f"SeqEvent_Touch_{i}",bEnabled=False,
                           Originator=self.region,bPlayerOnly=True,bRegistered=True)
                    for i in (4,5,6,1)]
        self.region.GeneratedEvents = [*inactive,self.trigger]
        self.assertIs(self.recheck(),True)
        self.gate.ForceActivateInput.assert_called_once_with(0)

    def test_round_specific_names_are_paired_with_their_own_trigger(self):
        for index,number,suffix in ((4,2,"Gather"),(5,3,"Gather"),(6,4,"Gatherobj"),(1,5,"Gather")):
            with self.subTest(round=number):
                self.gate.ForceActivateInput.reset_mock()
                self.trigger.path = _SEQ+f"SeqEvent_Touch_{index}"
                self.assertIs(self.recheck(),False)
                self.gate.ForceActivateInput.assert_not_called()
                self.mission.path = f"GD_Z1_BanditSlaughter.M_BanditSlaughter{number}"
                self.objective.path = self.mission.path+":"+suffix
                self.assertIs(self.recheck(),True)
                self.gate.ForceActivateInput.assert_called_once_with(0)

    def test_guest_solo_or_unavailable_host_cannot_trigger(self):
        self.reject(((self.world,"NetMode",3),(self.world,"NetMode",0),
                     (self.gri,"PRIArray",[self.local]),(self.pc,"PlayerReplicationInfo",self.guest),
                     (self.pc,"IsPaused",lambda:True),(self.pawn,"InjuredState",1),
                     (self.pawn,"GetHealth",lambda:0.),(self.pawn,"bDeleteMe",True),
                     (self.world,"PreparingLevelNames",["NextMap"])))

    def test_stale_level_controller_or_replaced_graph_objects(self):
        for key in ("level","pawn","gate","region","count"):
            with self.subTest(key=key):
                self.assertIs(self.recheck(replace(self.ticket,**{key:999})),False)
        for i in range(4):
            ids = list(self.ticket.host)
            ids[i] += 1
            with self.subTest(host_index=i):
                self.assertIs(self.recheck(replace(self.ticket,host=tuple(ids))),False)
        self.gate.ForceActivateInput.assert_not_called()

    def test_absence_or_other_players_touch_is_not_an_entry(self):
        other = Object("WillowPlayerPawn",WorldInfo=self.world)
        self.reject(((self.region,"Encompasses",lambda actor:False),
                     (self.region,"Touching",[other]),(self.trigger,"TouchedList",[other]),
                     (self.region,"GeneratedEvents",[]),(self.region,"GeneratedEvents",[self.trigger]*2)))

    def test_no_retry_of_running_completed_disabled_or_unmodified_check(self):
        self.reject(((self.gate,"bAllActorsInVolumes",True),(self.gate,"bIsTrue",True),
                     (self.gate,"bActive",True),(self.gate,"bIsActivated",True),
                     (self.pin,"bHasImpulse",True),(self.pin,"bDisabled",True),
                     (self.pin,"QueuedActivations",1),(self.output,"bHasImpulse",True),
                     (self.output,"bDisabled",True)))

    def test_never_seed_an_entry_before_the_game_checked_it(self):
        self.gate.ActivateCount = 0
        self.assertIs(self.recheck(replace(self.ticket,count=0)),False)
        self.gate.ForceActivateInput.assert_not_called()

    def test_disabled_touch_wrong_origin_death_branch_or_wrong_input(self):
        self.reject(((self.trigger,"bEnabled",False),(self.trigger,"bRegistered",False),
                     (self.trigger,"bPlayerOnly",False),(self.trigger,"Originator",None),
                     (self.trigger,"path",_SEQ+"SeqEvent_Touch_2"),
                     (self.trigger,"bAllowDeadPawns",True),(self.trigger,"bAIOnly",True),
                     (self.trigger,"bClientSideOnly",True),(self.output,"Links",[self.link]*2),
                     (self.link,"LinkedOp",self.death),(self.link,"InputLinkIdx",1)))

    def test_revalidate_input_and_authority_after_objective_query(self):
        for obj,key,value in ((self.world,"NetMode",3),(self.pin,"QueuedActivations",1),
                              (self.pawn,"InjuredState",1),(self.gate,"ActivateCount",5)):
            with self.subTest(key=key),patch.object(obj,key,getattr(obj,key)):
                def change(*_):
                    setattr(obj,key,value)
                    return 0
                self.tracker.GetObjectiveCount.side_effect = change
                self.assertIs(self.recheck(),False)
                self.gate.ForceActivateInput.assert_not_called()

    def test_different_mission_objective_or_state_is_never_advanced(self):
        self.reject(((self.condition,"bIsObjectiveSpecific",False),
                     (self.mission,"path","GD_Other.M_BanditSlaughter1"),
                     (self.objective,"path",_ROUND+":KillEnemies"),
                     (self.tracker,"GetMissionStatus",lambda mission:3),
                     (self.tracker,"IsMissionObjectiveActive",lambda objective:False),
                     (self.tracker,"IsMissionObjectiveComplete",lambda objective:True),
                     (self.tracker,"GetObjectiveCount",lambda objective:1)))
