"""Guest-only side mission scans against synthetic minimap icons."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from test_mission_map import MapFixture, mm


class SideSources(unittest.TestCase):
    def setUp(self):
        self.s = s = MapFixture()
        s.icon(4,s.board,s.other,pos=(810.,285.,70.))
        self.npc,self.board = self.scan()

    def scan(self):
        return mm.travel_sources(self.s,self.s.actor,side_only=True)

    def changing(self,change,scan=None):
        """Change the icon array after its first read, before the next one."""
        s = self.s
        read = s._read
        count = 0
        def observe(address,size):
            nonlocal count
            data = read(address,size)
            if address==s.tracker+0x340:
                count += 1
                if count==1:
                    change()
            return data
        with patch.object(s,"_read",side_effect=observe):
            result = (scan or self.scan)()
        return count,result

    def test_newest_npc_position_and_order_without_ground_or_carrier_scan(self):
        s = self.s
        self.assertTrue(mm.side_npc(self.npc))
        self.assertFalse(mm.side_npc(self.board))
        moved = (s.position[0]+20,*s.position[1:])
        def swap():
            s.icon(0,s.board,s.other,pos=self.board.position)
            s.icon(4,s.source,s.side,pos=moved)
        with patch.object(mm,"_ground") as ground,patch.object(mm,"_enemies") as enemies:
            count,result = self.changing(swap)
            self.assertEqual(count,2)
            self.assertEqual(result,(self.board,replace(self.npc,position=moved)))
            ground.assert_not_called()
            enemies.assert_not_called()

    def test_motion_is_guest_only_and_does_not_relax_auto_accept_or_combined_scans(self):
        s = self.s
        def move():
            s.icon(0,s.source,s.side,pos=(s.position[0]+20,*s.position[1:]))
        for scan in (s.scan,lambda:mm.travel_sources(s,s.actor)):
            s.icon(0,s.source,s.side)
            self.assertEqual(self.changing(move,scan),(2,()))

    def test_only_offers_with_verified_eligibility_survive_the_recheck(self):
        s = self.s
        self.assertEqual(self.changing(lambda:s.journal((s.side,1,1),(s.other,0,1))),(2,(self.board,)))
        self.assertEqual(self.changing(lambda:s.put(s.world+0x418,"I",1)),(1,()))

    def test_bounded_three_dimensional_motion_is_exclusive_to_verified_npcs(self):
        npc,board = self.npc,self.board
        x,y,z = npc.position
        for offset,allowed in (((96,0,0),True),((96.01,0,0),False),((0,0,48),True),
                               ((0,0,-48.01),False),((80,0,48),True),((90,0,40),False)):
            dx,dy,dz = offset
            moved = replace(npc,position=(x+dx,y+dy,z+dz))
            with self.subTest(offset=offset):
                self.assertIs(mm.side_near(npc.position,moved.position),allowed)
                self.assertEqual(mm.stable_side((board,npc),(moved,board)),
                                 (moved,board) if allowed else (board,))
        shifted = replace(board,position=(810.01,285.,70.))
        self.assertEqual(mm.stable_side((npc,board),(shifted,npc)),(npc,))

    def test_coordinates_must_be_finite_bounded_numeric_tuples(self):
        for point in (None,(),[1,2,3],(1.,2.),(0,0,0),(True,1,2),(0,1,"2"),
                      (1,2,float("nan")),(float("inf"),3,4),(1,2,-1_000_000),(2**2048,0,1)):
            with self.subTest(point=point):
                self.assertFalse(mm.side_near(point,point))
                self.assertFalse(mm.side_near(self.npc.position,point))
                self.assertFalse(mm.side_near(point,self.npc.position))
                bad = replace(self.npc,position=point)
                self.assertFalse(mm.side_npc(bad))
                self.assertEqual(mm.stable_side((bad,),(bad,)),())

    def test_entire_source_identity_and_label_must_match(self):
        npc,board = self.npc,self.board
        changed = [replace(npc,label="New title"),replace(npc,landing=npc.position),
                   replace(npc,category="hidden"),replace(npc,key=npc.key[:-1])]
        for i,value in enumerate(npc.key):
            key = (*npc.key[:i],value+8,*npc.key[i+1:])
            changed.append(replace(npc,key=key))
        for other in changed:
            with self.subTest(other=other):
                self.assertEqual(mm.stable_side((npc,board),(board,other)),(board,))
        self.assertFalse(mm.side_npc(None))
        self.assertFalse(mm.side_npc(replace(npc,key=(0,)*11)))
        self.assertFalse(mm.side_npc(replace(npc,key=(*npc.key[:8],False,*npc.key[9:]))))

    def test_ambiguous_duplicate_or_competing_director_does_not_hide_another_offer(self):
        s = self.s
        npc,board = self.npc,self.board
        self.assertEqual(mm.stable_side((npc,board,npc),(board,npc)),(board,))
        self.assertEqual(mm.stable_side((npc,board),(board,npc,npc)),(board,))
        # A real second director for the board's mission must not be lost
        # to a dictionary's first-wins rule before the two snapshots agree.
        s.icon(7,s.source,s.other)
        self.assertEqual(self.scan(),(npc,))
        self.assertEqual(mm.travel_sources(s,s.actor),(npc,board))
