"""Gear cleanup at a level boundary. All data is synthetic."""
import unittest
from unittest.mock import patch

from test_enemy_loot import Drops, Fixture, gp


class GearTravelTests(unittest.TestCase):
    def setUp(self):
        s = self.s = Drops()
        self.steam = dict(pid=s.pid,folder="fixture",status="running",build="9218157")
        self.mod = gp.GearPools(fixed=True)
        self.enterContext(patch.object(gp.live,"_session",side_effect=s.session))
        self.enterContext(patch.object(gp.live,"authority",side_effect=Fixture.authority))
        self.enterContext(patch.object(gp.live,"party_size",side_effect=Fixture.party_size))
        self.enterContext(patch.object(gp,"_process",side_effect=lambda s:s.owner))
        self.enterContext(patch.object(gp.steam_bl2,"_process_id",return_value=s.pid))
        self.keep = s.shields()

    def start(self):
        s = self.s
        self.original = bytes(s.memory)
        self.mod.start(self.steam,2,True)
        self.assertTrue(self.mod.active)
        s.put(s.actor[2]+0x420,"I",0x4D000)
        s.writes.clear()
        s.refs.clear()

    def discard(self,ptr):
        s = self.s
        index = s._uint(ptr+0x20)
        s.put(s.objects+index*4,"I",0)
        return index

    def session(self):
        s = self.s
        pc = s.make("Local","WillowPlayerController")
        world = s.make("Map","WorldInfo")
        s.count += 4
        game = s.make("Game","WillowCoopGameInfo")
        s.count += 4
        s.actor = (pc,2,world)
        s.put(pc+0xE0,"I",world)
        s.put(game+0xE0,"I",world)
        s.put(world+0x370,"I",2)
        s.put(world+0x398,"I",game)
        s.put(world+0x420,"I",0x4C000)
        self.steam["role"] = "host"
        self.mod.start(self.steam,2,True)
        self.assertTrue(self.mod.active)
        s.writes.clear()
        return world,game

    def test_travel_during_read_only_poll_does_not_open_a_writer(self):
        world,game = self.session()
        s = self.s
        for addr in (world+0x418,game+0x48C,game+0x490):
            s.put(addr,"I",1)
            with patch.object(gp.live,"authority",side_effect=gp.PatchError("in viaggio")):
                self.assertIn("Caricamento",self.mod.tick(self.steam))
            self.assertTrue(self.mod.active)
            self.assertFalse(s.writes)
            s.put(addr,"I",0)
        s.put(world+0x420,"I",0x4D000)
        self.assertIn("Caricamento",self.mod.tick(self.steam))
        self.assertEqual(self.mod._guard.level,0x4C000)
        self.assertFalse(s.writes)
        self.assertEqual(self.mod.stop(),gp._STOP)
        self.assertEqual(len(s.writes),3)

    def test_guest_identity_never_uses_the_host_transition_delay(self):
        world,game = self.session()
        self.s.put(game+0x48C,"I",1)
        self.s.put(world+0x370,"I",3)
        with patch.object(gp.live,"authority",side_effect=gp.PatchError("ospite")):
            self.assertEqual(self.mod.tick(self.steam),gp._STOP)
        self.assertFalse(self.mod.active)

    def test_unloaded_mixed_owners_never_dereferenced_and_live_rows_restored(self):
        s = self.s
        gear = s.shields()
        launcher = s.weapon_draw("02_Uncommon")
        s.extra("04_rare")
        extra = s.extra("01_common")
        self.start()
        self.assertTrue(self.mod._links and self.mod._launchers)
        retired = (gear,launcher,extra)
        for ptr in retired:
            self.discard(ptr)
        unpack = s._unpack
        def guarded(fmt,address):
            for ptr in retired:
                self.assertFalse(ptr<=address<ptr+0x70)
                self.assertFalse(s.arrays[ptr]<=address<s.arrays[ptr]+0x100)
            return unpack(fmt,address)
        with patch.object(s,"_unpack",side_effect=guarded):
            self.assertEqual(self.mod.stop(),gp._STOP)
        self.assertIn("scaricate da BL2 3",self.mod.restore_detail)
        self.assertFalse(s.refs)
        self.assertEqual(len(s.writes),3)
        self.assertEqual(s._unpack("f",self.keep+0x5C),(1.,))
        self.assertEqual(s._unpack("f",gear+0x5C),(2.,))
        self.assertFalse(self.mod.active)
        self.mod.start(self.steam,2,True)
        self.assertTrue(self.mod.active)
        self.assertEqual(self.mod.restore_detail,"")

    def test_new_object_at_reused_index_is_untouched(self):
        s = self.s
        self.start()
        index = self.discard(self.keep)
        new = s.item_pool("GD_NewMap.Loot.Pool_Example")
        self.discard(new)
        s.put(new+0x20,"I",index)
        s.put(s.objects+index*4,"I",new)
        changed = bytes(s.memory)
        self.assertEqual(self.mod.stop(),gp._STOP)
        self.assertEqual(s.memory,changed)

    def test_address_registered_at_another_index_remains_ambiguous(self):
        s = self.s
        self.start()
        self.discard(self.keep)
        s.put(s.objects+s.count*4,"I",self.keep)
        s.count += 1
        self.assertEqual(self.mod.stop(),gp._RESTART)
        self.assertIn("equipaggiamento",self.mod.restore_detail)
        self.assertFalse(s.writes)

    def test_unreadable_object_table_is_not_proof_of_unloading(self):
        s = self.s
        self.start()
        self.discard(self.keep)
        unpack = s._unpack
        def fail(fmt,address):
            if address==s.objects and fmt==f"{4*s.count}s":
                raise gp.PatchError("unreadable")
            return unpack(fmt,address)
        with patch.object(s,"_unpack",side_effect=fail):
            self.assertEqual(self.mod.stop(),gp._RESTART)
        self.assertFalse(s.writes)
        self.assertNotIn("unreadable",self.mod.restore_detail)

    def test_reloaded_stock_selector_with_new_array_requires_no_write(self):
        s = self.s
        self.start()
        old,new = s.arrays[self.keep],0x45000
        s.memory[new:new+140] = self.original[old:old+140]
        s.put(self.keep+0x50,"I",new)
        s.put(self.keep+0x5C,"f",1.)
        changed = bytes(s.memory)
        self.assertEqual(self.mod.stop(),gp._STOP)
        self.assertEqual(s.memory,changed)
        self.assertFalse(s.writes)

    def test_relocated_active_rows_are_not_new_write_targets(self):
        s = self.s
        self.start()
        old,new = s.arrays[self.keep],0x45000
        s.memory[new:new+140] = s.memory[old:old+140]
        s.put(self.keep+0x50,"I",new)
        changed = bytes(s.memory)
        self.assertEqual(self.mod.stop(),gp._RESTART)
        self.assertEqual(s.memory,changed)
        self.assertFalse(s.writes)

    def test_reset_launcher_table_can_move_without_rewriting_old_or_new_storage(self):
        s = self.s
        weapon = s.weapon_draw("01_Common")
        old,new = s.arrays[weapon],0x45000
        self.start()
        self.assertEqual(len(self.mod._launchers),1)
        s.memory[new:new+168] = self.original[old:old+168]
        s.put(weapon+0x50,"I",new)
        previous = bytes(s.memory[old:old+168])
        self.assertEqual(self.mod.stop(),gp._STOP)
        self.assertEqual(s.memory[old:old+168],previous)
        self.assertEqual(s.memory[new:new+168],self.original[old:old+168])
        self.assertEqual(len(s.writes),3)

    def test_missing_child_of_live_selector_is_not_edited(self):
        s = self.s
        self.start()
        addr = s.arrays[self.keep]
        self.discard(s._uint(addr))
        self.assertEqual(self.mod.stop(),gp._RESTART)
        self.assertNotIn(addr+20,[a for a,_,_ in s.writes])
        self.assertEqual(len(s.writes),2)

    def test_reset_enemy_link_does_not_require_unloaded_temporary_target(self):
        s = self.s
        s.extra("04_rare")
        s.extra("01_common")
        self.start()
        first = self.mod._links[0]
        self.discard(first.target.ptr)
        s.put(first.table.header[0]+28*first.row,"I",first.original.ptr)
        self.assertEqual(self.mod.stop(),gp._STOP)
        self.assertEqual(len(s.refs),3)

    def test_active_redirect_cannot_restore_a_missing_original(self):
        s = self.s
        s.extra("04_rare")
        s.extra("01_common")
        self.start()
        first = self.mod._links[0]
        self.discard(first.original.ptr)
        self.assertEqual(self.mod.stop(),gp._RESTART)
        self.assertIn("collegamenti",self.mod.restore_detail)
        self.assertEqual(len(s.refs),3)
        self.assertEqual(s._uint(first.table.header[0]+28*first.row),first.target.ptr)

    def test_live_conflict_is_not_hidden_by_an_unloaded_table(self):
        s = self.s
        removed = s.weighted()
        self.start()
        self.discard(removed)
        s.put(self.keep+0x5C,"f",6.)
        self.assertEqual(self.mod.stop(),gp._RESTART)
        self.assertIn("equipaggiamento",self.mod.restore_detail)
        self.assertEqual(s._unpack("f",self.keep+0x5C),(6.,))
        self.assertEqual(len(s.writes),2)
