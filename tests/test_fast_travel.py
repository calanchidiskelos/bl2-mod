"""Synthetic host exits only. No game, SDK or real timers."""
from pathlib import Path
import sys
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from ingame.fast_travel import FastTravel, FACTOR


def obj(address, **fields):
    return Record(_get_address=lambda: address, **fields)


class FastTravelTests(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch("ingame.fast_travel.monotonic", return_value=100.))
        self.fast = FastTravel()
        self.ticket = Record(identity=((11, 12, 13, "Shelf_P"), 14, 15, 16, 17),
                             level=12, game=18, station=(16, 12, 19, 20, 21, 22))
        self.game = game = obj(18, TravelStationDef=obj(22), TravelCountdownTime=4,
                               TravelPostCountdownTime=0)
        self.world = obj(16, Game=game, NetMode=2, PreparingLevelNames=[],
                         GRI=obj(17), CommittedPersistentLevel=obj(12))
        self.pc = obj(14, WorldInfo=self.world, Pawn=obj(15))
        self.get_pc = Mock(return_value=self.pc)
        game.TravelInstigator = self.pc
        self.timer = Record(TimerObj=game, FuncName="TravelCountdown", bPaused=False,
                            TimerTimeDilation=1., Rate=1.)
        game.Timers = [self.timer]
        game.IsTimerActive = Mock(return_value=True)

        def set_speed(name, speed, owner):
            for timer in game.Timers:
                if timer.FuncName == name and timer.TimerObj is owner:
                    timer.TimerTimeDilation = speed

        game.ModifyTimerTimeDilation = Mock(side_effect=set_speed)
        game.ResetTimerTimeDilation = Mock(side_effect=lambda name, owner: set_speed(name, 1., owner))

    def untouched(self):
        self.game.ModifyTimerTimeDilation.assert_not_called()
        self.game.ResetTimerTimeDilation.assert_not_called()

    def boost(self):
        self.fast.arm(self.ticket)
        self.untouched()
        self.fast.update(self.get_pc)
        self.game.IsTimerActive.assert_any_call("TravelCountdown", self.game)
        self.game.ModifyTimerTimeDilation.assert_called_once_with("TravelCountdown", FACTOR, self.game)
        self.assertEqual(self.timer.TimerTimeDilation, FACTOR)

    def test_idle_and_cancelled_tickets_cannot_accelerate_normal_travel(self):
        self.fast.update(self.get_pc)
        self.fast.arm(self.ticket)
        self.fast.cancel()
        self.fast.update(self.get_pc)
        self.untouched()

    def test_expired_request_never_accelerates_a_later_countdown(self):
        self.fast.arm(self.ticket)
        self.clock.return_value += .5
        self.fast.update(self.get_pc)
        self.untouched()

    def test_boost_timeout_restores_once_without_rearming(self):
        self.boost()
        self.clock.return_value += 1.1
        self.fast.update(self.get_pc)
        self.fast.update(self.get_pc)
        self.game.ResetTimerTimeDilation.assert_called_once_with("TravelCountdown", self.game)
        self.game.ModifyTimerTimeDilation.assert_called_once()
        self.assertEqual(self.timer.TimerTimeDilation, 1.)

    def test_boosts_once_and_only_restores_on_engine_update_after_cancel(self):
        self.boost()
        for remaining in (4, 3, 2, 1):
            self.game.TravelCountdownTime = remaining
            self.fast.update(self.get_pc)
            self.assertEqual(self.game.TravelCountdownTime, remaining)
            self.assertEqual(self.game.TravelPostCountdownTime, 0)
        self.fast.cancel()
        self.game.ResetTimerTimeDilation.assert_not_called()
        self.fast.update(self.get_pc)
        self.fast.update(self.get_pc)
        self.game.ModifyTimerTimeDilation.assert_called_once()
        self.game.ResetTimerTimeDilation.assert_called_once_with("TravelCountdown", self.game)
        self.assertEqual(self.timer.TimerTimeDilation, 1.)

    def test_exit_may_use_source_station_and_no_instigator(self):
        self.game.TravelInstigator = None
        self.game.TravelStationDef = obj(21)
        self.game.TravelCountdownTime = 5
        self.boost()

    def test_never_touches_post_countdown_or_other_timers(self):
        post = Record(TimerObj=self.game, FuncName="TravelPostCountdown", bPaused=False,
                      TimerTimeDilation=1., Rate=1.)
        self.game.Timers.insert(0, post)
        self.boost()
        self.assertEqual(post.TimerTimeDilation, 1.)
        self.fast.cancel()
        self.fast.update(self.get_pc)
        self.game.ResetTimerTimeDilation.assert_called_once_with("TravelCountdown", self.game)
        self.assertEqual(post.TimerTimeDilation, 1.)

    def test_require_the_same_host_world_level_and_station(self):
        for owner, field, value in (
                (self.pc, "Pawn", obj(51)), (self.world, "NetMode", 3),
                (self.world, "GRI", obj(52)), (self.world, "CommittedPersistentLevel", obj(53)),
                (self.world, "PreparingLevelNames", ["AnotherMap"]),
                (self.game, "_get_address", lambda: 54),
                (self.pc, "_get_address", lambda: 57),
                (self.world, "_get_address", lambda: 58),
                (self.game, "TravelStationDef", obj(55)), (self.game, "TravelStationDef", None),
                (self.game, "TravelInstigator", obj(56))):
            with self.subTest(field=field, case=str(value)), patch.object(owner, field, value):
                fast = FastTravel()
                fast.arm(self.ticket)
                fast.update(self.get_pc)
                self.untouched()

    def test_require_only_the_active_unpaused_travel_countdown(self):
        for owner, field, value in (
                (self.game, "TravelCountdownTime", 0), (self.game, "TravelCountdownTime", 6),
                (self.game, "TravelPostCountdownTime", 1), (self.game, "Timers", []),
                (self.game, "Timers", [self.timer, self.timer]),
                (self.game, "IsTimerActive", Mock(return_value=False)),
                (self.timer, "TimerObj", obj(61)), (self.timer, "FuncName", "TravelPostCountdown"),
                (self.timer, "bPaused", True), (self.timer, "TimerTimeDilation", 2.),
                (self.timer, "Rate", 0.)):
            with self.subTest(field=field), patch.object(owner, field, value):
                fast = FastTravel()
                fast.arm(self.ticket)
                fast.update(self.get_pc)
                self.untouched()

    def test_cancel_does_not_overwrite_another_change(self):
        self.boost()
        self.timer.TimerTimeDilation = 3.
        self.fast.cancel()
        self.fast.update(self.get_pc)
        self.game.ResetTimerTimeDilation.assert_not_called()
        self.assertEqual(self.timer.TimerTimeDilation, 3.)

    def test_cancel_after_travel_never_touches_the_new_map_timer(self):
        self.boost()
        self.world.CommittedPersistentLevel = obj(67)
        self.fast.cancel()
        self.fast.update(self.get_pc)
        self.game.ResetTimerTimeDilation.assert_not_called()
        self.game.ModifyTimerTimeDilation.assert_called_once()


if __name__ == "__main__":
    unittest.main()
