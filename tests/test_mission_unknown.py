"""Synthetic BL2 status menu, list and journal. No game, files or input."""
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "app"))
from mission_unknown import Unknown, read


class Fixture:
    stack, client, world_rows, entries = 0x50000,0x51000,0x52000,0x53000
    labels, order, book, text = 0x54000,0x55000,0x56000,0x60000

    def __init__(self):
        self.memory = bytearray(0x80000)
        self.objects, self.classes = {}, {}
        self.pc,self.pawn,self.world = self.obj("WillowPlayerController"),self.obj("WillowPlayerPawn"),self.obj("WorldInfo")
        self.manager,self.movie,self.lst = self.obj("WillowGFxUIManager"),self.obj("StatusMenuExGFxMovie"),self.obj("GFxTextListContainer")
        gri,self.tracker = self.obj("WillowGameReplicationInfo"),self.obj("MissionTracker")
        self.side,self.other,self.plot = (self.obj("MissionDefinition") for _ in range(3))
        for obj,title in ((self.side,"Viaggio a nord"),(self.other,"Un’altra impresa"),(self.plot,"La storia")):
            self.put(obj+0x48,"III",*self.string(title))
        for address,value in (
                (self.pc+0x11C8,self.manager),(self.pc+0xAB4,0x4000000),
                (self.stack,self.movie),(self.movie+0x260,self.pc),(self.movie+0xC8,0x61673),
                (self.movie+0x760,self.lst),(self.lst+0x6C,self.movie),
                (self.world+0x36C,gri),(gri+0x354,self.tracker),(self.world+0x420,self.obj("Level")),
                (self.plot+0xA4,1)):
            self.put(address,"I",value)
        self.put(self.manager+0x58,"III",self.stack,1,1)
        self.put(self.movie+0x628,"BB",0,1)
        self.put(self.tracker+0x194,"III",self.book,3,3)
        for i,obj in enumerate((self.side,self.other,self.plot)):
            self.put(self.book+40*i,"IB31xI",obj,0,1)
        self.put(self.movie+0x608,"III",self.client,1,1)
        self.put(self.client,"IB3xI",self.side,0,0)
        self.put(self.movie+0x618,"III",self.world_rows,1,1)
        self.put(self.world_rows,"IB3xI",self.other,0,0)
        self.put(self.lst+0x48,"III",self.labels,2,2)
        self.put(self.labels,"III",*self.string("Zona A"))
        self.put(self.labels+12,"III",*self.string("Zona B"))
        self.put(self.lst+0x3C,"III",self.entries,2,2)
        self.put(self.lst+0x54,"III",self.order,2,2)
        self.entry(0,self.side)
        self.entry(1,self.other)
        self.put(self.order,"4I",0,1,0,self.other)
        self.put(self.order+16,"4I",0,0,1,self.side)

    def obj(self,kind):
        index = len(self.objects)+1
        ref = 0x10000+index*0x2000
        self.objects[index],self.classes[ref] = ref,kind
        self.put(ref+0x20,"I",index)
        return ref

    def string(self,text):
        address = self.text
        data = (text+chr(0)).encode("utf-16le")
        self.memory[address:address+len(data)] = data
        self.text += len(data)
        return address,len(data)//2,len(data)//2

    def entry(self,index,obj,title="Missione ignota",icon="undiscovered"):
        self.put(self.entries+44*index,"6I16xI",*self.string(title),*self.string(icon),obj)

    def put(self,addr,fmt,*args):
        struct.pack_into("<"+fmt,self.memory,addr,*args)

    def player(self):
        return self.pc,self.pawn,self.world

    def _object(self,index):
        return self.objects[index]

    def _class(self,obj):
        return self.classes[obj]

    def _unpack(self,fmt,addr):
        return struct.unpack_from("<"+fmt,self.memory,addr)

    def _uint(self,addr):
        return self._unpack("I",addr)[0]

    def _read(self,addr,size):
        return bytes(self.memory[addr:addr+size])

    def scan(self):
        return read(self,self.player())


class UnknownTests(unittest.TestCase):
    def test_southern_shelf_unknown_rows_exist_outside_both_started_lists(self):
        s = Fixture()
        s.put(s.movie+0x624,"I",1)
        s.put(s.client,"IB3xI",s.plot,1,0)
        s.put(s.world_rows,"IB3xI",s.plot,1,0)
        s.put(s.side+0xA4,"I",2)
        for i,mission in enumerate((s.side,s.other)):
            s.entry(i,mission,"(ignota)","undiscovered")
        before = bytes(s.memory)
        self.assertEqual(s.scan(),(Unknown(s.other,"Un’altra impresa","Zona A"),
                                   Unknown(s.side,"Viaggio a nord","Zona B")))
        self.assertEqual(before,bytes(s.memory))
        # A visible undiscovered icon, a matching sorted row and an eligible
        # journal record are all required, independently of localized text.
        s.entry(0,s.side,"(ignota)","inprogressMission")
        self.assertEqual([x.mission for x in s.scan()],[s.other])
        s.put(s.order+12,"I",0)
        self.assertEqual(s.scan(),())
        s.put(s.order+12,"I",s.other)
        s.put(s.book+44,"B",1)
        self.assertEqual(s.scan(),())

    def test_selected_list_only_joined_by_object_not_display_order(self):
        s = Fixture()
        before = bytes(s.memory)
        self.assertEqual(s.scan(),(Unknown(s.side,"Viaggio a nord","Zona B"),))
        self.assertEqual(bytes(s.memory),before)
        s.put(s.movie+0x624,"I",1)
        self.assertEqual(s.scan(),(Unknown(s.other,"Un’altra impresa","Zona A"),))
        s.put(s.movie+0x618,"III",s.world_rows,2,2)
        s.put(s.world_rows+12,"IB3xI",s.side,0,0)
        self.assertEqual([x.mission for x in s.scan()],[s.other,s.side])

    def test_open_log_with_no_unknowns_is_not_a_closed_log(self):
        s = Fixture()
        s.put(s.pc+0xAB4,"I",0)
        self.assertEqual(s.scan(),())
        s.put(s.pc+0xAB4,"I",0x4000000)
        s.put(s.movie+0x608,"III",s.client,14,14)
        s.put(s.lst+0x3C,"III",s.entries,14,14)
        s.put(s.lst+0x54,"III",s.order,14,14)
        for i in range(14):
            m = s.obj("MissionDefinition")
            s.put(s.client+i*12,"IB3xI",m,1 if i%2 else 4,0)
            s.entry(i,m,"Missione nota","inprogress" if i%2 else "complete")
            s.put(s.order+i*16,"4I",0,i,0,m)
        self.assertEqual(s.scan(),())
        s.put(s.manager+0x58,"III",0,0,0)
        self.assertIsNone(s.scan())

    def test_journal_alone_cannot_add_hidden_blocked_filtered_plot_or_completed_missions(self):
        for addr,fmt,value in (("journal","B",1),("journal","B",4),("initialized","I",0),
                               ("flags","I",1),("flags","I",2),("status","B",2),("plot","I",1)):
            with self.subTest(field=addr,value=value):
                s = Fixture()
                address = {"journal":s.book+4,"initialized":s.book+36,"flags":s.client+8,
                           "status":s.client+4,"plot":s.side+0xA4}[addr]
                s.put(address,fmt,value)
                self.assertEqual(s.scan(),())
        s = Fixture()
        s.put(s.lst+0x54,"III",s.order,1,1)
        self.assertEqual(s.scan(),())
        for icon in ("inprogressMission","complete","failed"):
            s = Fixture()
            s.entry(0,s.side,icon=icon)
            self.assertEqual(s.scan(),())

    def test_missing_display_name_falls_back_to_real_row_and_area_to_station(self):
        s = Fixture()
        s.put(s.side+0x48,"III",0,0,0)
        s.put(s.movie+0x628,"B",1)  # Sorted by status; a status is not a location.
        self.assertEqual(s.scan(),(Unknown(s.side,"Missione ignota",""),))
        station = s.obj("FastTravelStationDefinition")
        s.put(s.side+0x9C,"I",station)
        s.put(station+0x78,"III",*s.string("Santuario"))
        self.assertEqual(s.scan(),(Unknown(s.side,"Missione ignota","Santuario"),))

    def test_stale_indices_changed_tab_and_foreign_menu_rejected(self):
        for offset in ("tab","owner","parent","index","data","count","stack"):
            with self.subTest(field=offset):
                s = Fixture()
                address,value = {"tab":(s.movie+0x629,3),"owner":(s.movie+0x260,7),
                                 "parent":(s.lst+0x6C,5),"index":(s.order+20,0xFFFFFFFF),
                                 "data":(s.order+28,s.other),"count":(s.lst+0x40,0xFFFF),
                                 "stack":(s.manager+0x5C,2)}[offset]
                s.put(address,"I",value)
                self.assertIsNone(s.scan())

    def test_changing_journal_snapshot_is_never_returned(self):
        s = Fixture()
        original = s._read
        def mutate(addr,size):
            raw = original(addr,size)
            if addr == s.book:
                s.put(s.book+4,"B",1)
            return raw
        with patch.object(s,"_read",side_effect=mutate):
            self.assertIsNone(s.scan())
        with patch.object(s,"_read",side_effect=OSError):
            self.assertIsNone(s.scan())
