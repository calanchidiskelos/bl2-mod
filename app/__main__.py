"""BL2 Mod. Start with python -I -B app on Windows."""
import ctypes
import json
import os
import queue
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

import map_bl2
import bl2_sdk
import manager
import console_config
import admin_console
import panel_install
from overlay import Overlay
import steam_bl2
import deathtrap
import solo_bl2
from engine import EnginePanel
from teleport_ui import TeleportPanel
from mission_ui import MissionPanel
from gate_ui import GatePanel
from farm_ui import FarmPanel
from robot_ui import RobotPanel
from session_ui import SessionPanel
from art import BG, NAV, TILE, LINE, TEXT, DIM, QUIET, GOLD, GREEN, icon, mark, panorama
from controls import VERSION, PACKS, INVALID, summary
from surface import Surface

LEFT = 204
START = LEFT + 28
TOP = 168
CONFIG = Path(os.environ.get("LOCALAPPDATA","")) / "BL2 Mod" / "preferenze.local.json"
STATUS = {"missing":"Gioco non rilevato", "downloading":"Download Steam",
          "updating":"Aggiornamento Steam", "running":"Gioco in esecuzione",
          "installed":"Gioco installato"}
TITLES = ("Controlli", "Guida alla mod", "Registro", "Impostazioni", "Libreria mod",
          "Sessione", "Sblocco", "Guida a Sblocco", "Teletrasporto", "Missioni")
SRC = {"live":"Sessione corrente","manual":"Registro importato","history":"Ultima traccia",
       "none":"Mappa","package":"Mappa in uso","transition":"Cambio mappa",
       "estimate":"Ultima zona stimata"}


def now():
    return datetime.now().strftime("%H:%M:%S")


def num(n):
    return f"{n:.1f}".replace(".",",")


class Dashboard(EnginePanel, TeleportPanel, MissionPanel, SessionPanel, GatePanel, FarmPanel, RobotPanel, Surface):
    def __init__(self,root,scale=1,autostart=True):
        super().__init__(root,scale)
        self.page=4 if len(PACKS)>1 else 0
        self.entries=[]
        self.pack=PACKS[0]
        self.offset=0
        self.count=0
        self.visible=1
        self.manual_log=None
        self.folder=None
        self.pin=False
        self.last_check=""
        self.steam={}
        self.area={}
        self.notice=""
        self.notify_id=None
        self.busy=False
        self.inbox=queue.Queue()
        self.cycle=None
        self.revision=0
        self.init_robot()
        self.init_session()
        self.init_engine()
        self.init_teleport()
        self.init_farm()
        self.init_gate()
        self.read_config()
        self.add("Motore esterno avviato.")
        if autostart:
            self.after(30,self.poll)

    def read_config(self):
        try:
            data=json.loads(CONFIG.read_text(encoding="utf-8"))
            folder=data.get("folder")
            if isinstance(folder,str) and Path(folder).is_absolute() and not folder.startswith(("\\\\","//")):
                self.folder=folder
            self.pin=data.get("pin") is True
            self.root.attributes("-topmost",self.pin)
        except (OSError,ValueError,TypeError,AttributeError):
            pass

    def save_config(self):
        try:
            if not CONFIG.is_absolute() or CONFIG.resolve() != CONFIG:raise OSError
            CONFIG.parent.mkdir(parents=True,exist_ok=True)
            CONFIG.write_text(json.dumps({"folder":self.folder,"pin":self.pin},indent=2),encoding="utf-8")
        except OSError:
            self.add("Preferenze in memoria. Impossibile salvarle in questa cartella.")

    def add(self,text):
        self.entries.insert(0,(now(),text))
        self.entries=self.entries[:200]

    def tell(self,text):
        self.notice=text
        if self.notify_id:self.after_cancel(self.notify_id)
        self.notify_id=self.after(3200,self.clear_notice)
        self.draw()

    def clear_notice(self):
        self.notice=""
        self.notify_id=None
        self.draw()

    def refresh_now(self):
        if self.escaping or self.confirming or self.action_pending:return
        self._travel_refresh()
        if self.busy:self.revision+=1
        self.poll()
        self.tell("Aggiornamento in corso…")

    def poll(self):
        if self.busy or self.closing:return
        if self.cycle:
            self.after_cancel(self.cycle)
            self.cycle=None
        if self.confirming or self.escaping or self.action_pending:
            self.cycle=self.after(350,self.poll)
            return
        self.busy=True
        folder,log,revision=self.folder,self.manual_log,self.revision
        kind,page=self.pack.kind,self.page
        travel_mode=self._travel_begin()
        if self.travel_reading and self.travel is not None:
            self.draw()
        want_robot=kind=="deathtrap" and page in (0,1,2)
        need_session=want_robot or page in (6,7)
        def read():
            report=None
            try:
                s=steam_bl2.probe(folder)
                if getattr(self,"console_f6",False):
                    s["console_f6"]=True
                s["role"],s["character"]=bl2_sdk.session_info(s)
                report=self.engine.poll(s, observe=(kind=="farm" and page==0), travel=travel_mode,
                                        quests=page==9)
                a=map_bl2.detect(s.get("pid"),log,s.get("folder"))
                state=deathtrap.inspect_game(s) if self.robot_available else None
                live=solo_bl2.inspect(s,state,want_robot) if need_session else (None,"",False)
                network=self.read_network(s) if page==5 else None
                self.inbox.put((revision,s,a,state,live,network,report))
            except Exception:
                self.inbox.put((revision,None,None,None,(None,"Collegamento non disponibile.",False),None,report))
        threading.Thread(target=read,daemon=False).start()
        self.after(80,self.receive)

    def receive(self):
        try:
            message=self.inbox.get_nowait()
        except queue.Empty:
            self.after(80,self.receive)
            return
        rev,s,a,state,live,network,report=message
        self.busy=False
        # A previous page's poll can still have restored active game changes.
        if report is not None:
            self.engine_report(report)
        if rev!=self.revision:
            self.travel_reading=self.travel_checking=False
            self.poll()
            return
        # A partial or failed read must not leave the previous mission actionable.
        redraw=self._travel_receive(report.travel if self.page==8 and s is not None and report else None)
        if self.page==9 and not getattr(self.engine,"missions_active",False):
            menu=getattr(report,"quests",None) if s else None
            self.quest_list=menu.quests if menu else ()
            self.quest_status=menu.status if menu else "Lettura non disponibile. Premi F5."
            self.unknown_list=menu.unknown if menu else ()
            self.unknown_status=menu.unknown_status if menu else self.quest_status
        old_header=(self.steam.get("status"),self.steam.get("pid"),self.steam.get("role"),
                    self.steam.get("character"),self.area.get("map"))
        self.update_robot(state)
        self.update_live(live[0])
        self.escape_info,self.can_escape=live[1:]
        if self.page==5:
            self.steam_event,self.offline_info,self.can_offline=network or (
                None,"Sessione non disponibile. Riprova con F5.",False)
        if s is None:
            if not self.entries or self.entries[0][1]!="Lettura locale non riuscita.":
                self.add("Lettura locale non riuscita.")
            self.steam,self.area={},{}
        else:
            if s.get("status")!=self.steam.get("status"):
                self.add(STATUS.get(s.get("status"),"Stato sconosciuto"))
            if (a.get("source"),a.get("map"))!=(self.area.get("source"),self.area.get("map")):
                self.add(a.get("reason","")+("  "+a["map"] if a.get("map") else ""))
            self.steam,self.area=s,a
            self.last_check=now()
        if (self.steam.get("pid")!=getattr(self,"exit_key_pid",None)
                or self.steam.get("role") in ("guest","solo")):
            self.exit_key_pid=None
        missions=getattr(self.engine,"missions_active",False)
        header=(self.steam.get("status"),self.steam.get("pid"),self.steam.get("role"),
                self.steam.get("character"),self.area.get("map"))
        if redraw or old_header!=header or getattr(self,"_mission_indicator",False)!=missions:
            self.draw()
        self._mission_indicator=missions
        wait=600 if missions else 1500 if self.engine.active else 5000
        self.cycle=self.after(wait,self.poll)

    def reload_sources(self):
        self.revision+=1
        self.exit_key_pid=None
        self.init_teleport()
        self.steam,self.area={},{}
        self.last_check=""
        self.update_robot(None)
        self.update_live(None)
        self.can_escape=False
        self.escape_info="Verifica in corso…"
        self.poll()
        self.draw()

    def nav(self,page):
        if self.confirming or self.action_pending or self.escaping:return
        if page==9 and self.page!=9:
            self.quest_list=self.unknown_list=()
            self.quest_status=self.unknown_status="Controllo delle missioni…"
            self._quest_clear()
        refresh=page in (0,5,6,7,8,9) or self.page in (5,6,7,8,9)
        if page!=self.page and (page==8 or self.page==8):
            self.init_teleport()
        self.page=page
        self.offset=0
        self.keyboard=None
        self.notice=""
        if refresh:
            self.revision+=1
            self.can_offline=False
            self.can_escape=False
            self.offline_info="Verifica in corso…"
            self.escape_info="Verifica in corso…"
            self.poll()
        self.draw()

    def back(self):
        if self.page!=4:
            self.nav({1:0,7:6}.get(self.page,4))

    def scroll(self,d):
        if self.page not in (2,4):return
        n=max(0,min(self.count-self.visible,self.offset+d))
        if n!=self.offset:
            self.offset=n
            self.keyboard=None
            self.draw()

    def switch_pin(self):
        self.pin=not self.pin
        self.root.attributes("-topmost",self.pin)
        self.save_config()
        self.draw()

    def pick_folder(self):
        path=filedialog.askdirectory(parent=self.root,title="Seleziona la cartella di Borderlands 2")
        if not path:return
        if path.startswith(("//","\\\\")):
            self.tell("Scegli una cartella locale.")
            return
        if not (Path(path)/"Binaries"/"Win32"/"Borderlands2.exe").is_file():
            self.tell("Seleziona la cartella del gioco che contiene Binaries.")
            return
        self.folder=path
        self.save_config()
        self.add("Percorso di installazione selezionato manualmente.")
        self.reload_sources()

    def auto_folder(self):
        self.folder=None
        self.save_config()
        self.add("Rilevamento automatico delle librerie Steam.")
        self.reload_sources()

    def pick_log(self):
        if self.manual_log:
            self.manual_log=None
        else:
            path=filedialog.askopenfilename(parent=self.root,title="Apri un registro locale di Borderlands 2",
                                            filetypes=(("Registro di gioco","*.log"),("Testo","*.txt")))
            if not path:return
            if path.startswith(("//","\\\\")):
                self.tell("Scegli un file locale.")
                return
            self.manual_log=path
        self.reload_sources()

    def save_report(self):
        path=filedialog.asksaveasfilename(parent=self.root,title="Salva diagnosi",
              defaultextension=".json",initialfile=f"BL2-Mod-Diagnosi-{datetime.now():%Y%m%d-%H%M}.json",
              filetypes=(("Diagnosi","*.json"),))
        if not path:return
        try:
            data=summary(self.steam,self.area,(),self.entries,self.pack)
            data.pop("prove_selezionate",None)
            if self.pack.kind == "deathtrap":
                data["deathtrap"]=self.robot_report()
                data["modalita"]=self.robot_mode
            elif self.pack.kind == "farm":
                data["modalita"]=self.steam.get("role","waiting")
                data["nemici_e_bottino"]=self.farm_report()
            elif self.pack.kind == "party_gate":
                data["modalita"]="host_cooperativa"
                data["basta_uno"]=self.gate_report()
            Path(path).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
            self.add("Diagnosi salvata sul PC.")
            self.tell("Diagnosi salvata sul PC.")
        except (OSError,ValueError) as err:
            messagebox.showerror("BL2 Mod","Salvataggio non riuscito.\n"+str(err),parent=self.root)

    def draw(self):
        if self.w<800 or self.h<500:return
        self.delete("all")
        self.zones=[]
        self.sidebar()
        self.header()
        (self.control_view,self.guide_view,self.log_view,self.config_view,self.library_view,
         self.session_view,self.escape_view,lambda:self.escape_view(guide=True),self.teleport_view,
         self.mission_view)[self.page]()
        if self.notice:
            w=min(self.w-LEFT-38,self.size(self.notice,14,"b")+44)
            middle=(LEFT+self.w)/2
            self.box(middle-w/2,self.h-60,w,42,"#353c49",10,"#525b68")
            self.txt(middle,self.h-39,self.notice,14,TEXT,"b","center",limit=w-18)
        self.focus_ring()

    def sidebar(self):
        self.rect(0,0,LEFT,self.h,NAV)
        self.line(((LEFT,0),(LEFT,self.h)),LINE)
        mark(self,20,25)
        self.txt(66,42,"BL2 Mod",23,TEXT,"h")
        step=max(30,min(48,(self.h-370)//9))
        height=step-4
        self.txt(24,87,"MOD",11,QUIET,"b")
        self.txt(24,112+3*step,"STRUMENTI",11,QUIET,"b")
        for row,(i,k) in enumerate(((4,"library"),(0,"controls"),(1,"info"),(8,"crosshair"),
                                    (9,"logs"),(6,"flight"),(5,"ring"),(2,"logs"),(3,"settings"))):
            y=103+row*step+(27 if row>=3 else 0)
            mid=y+height/2
            active=i==self.page or (self.page==7 and i==6)
            if active:
                self.box(12,y,LEFT-24,height,"#362f24",9)
                self.box(12,mid-10,3,20,GOLD,1)
            icon(self,k,27,mid-9,GOLD if active else DIM,.85)
            self.txt(60,mid,TITLES[i],15,GOLD if active else DIM,"b")
            if (i==9 and self.engine.missions_active) or (i==6 and self.ghost_active):
                self.oval(172,mid-4,8,8,GREEN)
            if not (self.escaping or self.action_pending or self.confirming):
                self.hot(12,y,LEFT-24,height,lambda i=i:self.nav(i))
        y=self.h-231
        self.line(((22,y),(LEFT-22,y)),LINE)
        hero=self.steam.get("character")
        self.txt(24,y+31,"GIOCO",11,QUIET,"b")
        if hero:
            self.txt(LEFT-22,y+31,hero,14,GOLD,"b","e",limit=102)
        pid=self.steam.get("pid")
        self.oval(24,y+54,8,8,GREEN if pid else "#747d8c")
        role={"host":"Host · Cooperativa","guest":"Ospite · Sola lettura","solo":"In singolo"}
        self.txt(42,y+58,role.get(self.steam.get("role"),"Gioco avviato" if pid else "Gioco non avviato"),
                 14,TEXT,"b",limit=146)
        self.txt(24,y+94,SRC.get(self.area.get("source"),"Mappa"),12,QUIET)
        map_color={"package":GREEN,"live":GREEN,"estimate":GOLD}.get(self.area.get("source"),DIM)
        location=next((p for p in PACKS if p.kind=="party_gate"),self.pack).area_name(self.area)
        self.txt(24,y+116,location,14,map_color,"b",limit=162)
        self.txt(24,y+151,"Build prevista" if self.steam.get("target_build") and not self.steam.get("build") else "Build Steam",12,QUIET)
        self.txt(24,y+172,self.steam.get("build") or self.steam.get("target_build") or "—",14,DIM,"m")
        self.txt(24,self.h-23,"v"+VERSION+"   /   F8 · Pannello",12,QUIET,"b")

    def header(self):
        panorama(self,LEFT,self.w-LEFT)
        x=START
        self.txt(x,26,"STEAM     /     F8   MOSTRA O NASCONDI",11,GOLD,"b")
        self.txt(x-1,65,"Borderlands 2",39,TEXT,"h")
        s=self.steam
        state=s.get("status")
        downloading=state in ("downloading","updating")
        title=STATUS.get(state,"Rilevamento in corso…" if self.busy else "Stato non disponibile")
        if downloading:
            if s.get("paused"):title="Download in pausa"
            elif s.get("phase")=="staging":title="Installazione Steam"
        value=s.get("stage_progress") if s.get("phase")=="staging" else s.get("progress")
        self.oval(x,101,8,8,GOLD if downloading else GREEN if state in ("installed","running") else QUIET)
        self.txt(x+17,104,title,14,TEXT,"b")
        if downloading:
            width=254
            self.txt(x+width,104,(num(value)+"%") if value is not None else "—",14,GOLD,"b","e")
            self.box(x,120,width,6,"#4c4545",3)
            if value:self.box(x,120,max(width*value/100,4),6,GOLD,3)
            self.txt(x,142,"Ultimo dato di Steam",12,DIM)
            if s.get("target") and s.get("downloaded") is not None and s.get("phase")!="staging":
                self.txt(x+width,142,f"{num(s['downloaded']/1e9)} / {num(s['target']/1e9)} GB",12,DIM,"b","e")
        else:
            self.txt(x,133,"Lettura locale   ·   "+(self.last_check or "in attesa"),13,DIM)

    def title(self,title,description,badge=None):
        x=START
        self.txt(x,TOP+35,title,24,TEXT,"h",limit=self.w-START-423)
        if badge:self.tag(x+min(self.size(title,24,"h"),self.w-START-423)+14,TOP+36,badge)
        self.txt(x,TOP+68,description,14,DIM,limit=self.w-START-28)

    def pager(self,y,row_h,n,footer=18):
        self.count=n
        self.visible=max(1,int((self.h-y-footer)//row_h))
        self.offset=min(self.offset,max(0,n-self.visible))
        if n>self.visible:
            length=self.visible*row_h-9
            pos=y+length*self.offset/n
            self.box(self.w-15,y,4,length,"#21262f",2)
            self.box(self.w-15,pos,4,length*self.visible/n,"#606979",2)
            self.hot(self.w-22,y,18,max(0,pos-y),lambda:self.scroll(-self.visible))
            self.hot(self.w-22,pos+length*self.visible/n,18,max(0,length*(1-self.visible/n)),lambda:self.scroll(self.visible))
        return range(self.offset,min(n,self.offset+self.visible))

    def control_view(self):
        if self.pack.kind=="farm":
            return self.farm_view()
        if self.pack.kind=="deathtrap":
            return self.robot_view()
        return self.gate_view()

    def guide_view(self):
        if self.pack.kind=="farm":
            return self.farm_guide()
        if self.pack.kind=="deathtrap":
            return self.robot_info()
        return self.gate_guide()

    def choose_pack(self,pack):
        if self.escaping or self.action_pending or self.confirming:return
        self.pack=pack
        self.add("Aperta la mod "+pack.name+".")
        self.update_live(None)
        self.nav(0)

    def library_view(self):
        x,end=START,self.w-28
        self.title("Libreria mod","Apri una mod per regolarne le impostazioni e consultare la guida.")
        y=TOP+94
        footer=18 if not INVALID else 48
        step=max(94,min(165,(self.h-y-footer)//3))
        labels={
            "farm":("chest",GOLD,"#393022","Singolo o host"),
            "party_gate":("party","#7cc9ff","#1c344b","Host in cooperativa"),
            "deathtrap":("robot","#c3a1ff","#322848","Gaige in squadra"),
        }
        for i in self.pager(y,step,len(PACKS),footer):
            p=PACKS[i]
            row=y+step*(i-self.offset)
            h=step-12
            mid=row+h/2
            symbol,accent,shade,mode=labels[p.kind]
            active=(self.engine.farm_active if p.kind=="farm" else
                    self.engine.gate_active if p.kind=="party_gate" else False)
            self.box(x,row,end-x,h,TILE,12,"#326052" if active else LINE)
            self.box(x+18,mid-29,58,58,shade,13)
            icon(self,symbol,x+31,mid-16,accent,1.45)
            spacing=min(31,h*.25)
            self.txt(x+94,mid-spacing,p.name,20,TEXT,"h",limit=end-x-294)
            if active:
                self.tag(x+min(self.size(p.name,20,"h"),end-x-294)+110,mid-spacing,"Attiva","green")
            self.txt(x+94,mid,p.description,14,DIM,limit=end-x-224)
            self.txt(x+94,mid+spacing,mode,13,accent,"b")
            self.txt(x+110+self.size(mode,13,"b"),mid+spacing,"v"+p.version,12,QUIET)
            self.button(end-112,mid-19,94,"Apri",lambda p=p:self.choose_pack(p),"soft","arrow",h=38)
            self.zones[-1]=(x,row,end-x,h,self.zones[-1][-1])
        if INVALID:
            self.txt(x,self.h-32,f"Mod ignorate per formato non valido o non supportato   {INVALID}",13,GOLD)

    def log_view(self):
        x=START
        end=self.w-28
        self.title("Registro","Solo eventi della sessione corrente. La diagnosi esclude percorsi, account e testo dei log.")
        self.button(end-177,TOP+18,177,"Salva diagnosi",self.save_report,"soft","save")
        y=TOP+96
        self.box(x,y,end-x,94,TILE,11,LINE)
        self.txt(x+17,y+24,SRC.get(self.area.get("source"),"Mappa")+"   ·   "+(self.area.get("map") or "Non rilevata"),16,TEXT,"b",limit=end-x-212)
        self.txt(x+17,y+49,self.area.get("reason","Lettura locale in corso…"),13,DIM,limit=end-x-34)
        label={"estimate":"Ultimo accesso", "package":"Verifica dei file",
               "transition":"Verifica dei file"}.get(self.area.get("source"),"Modifica del registro")
        self.txt(x+17,y+71,label+"   "+(self.area.get("time") or "—"),12,QUIET)
        self.button(end-185,y+12,169,"Torna al log locale" if self.manual_log else "Importa log",self.pick_log,h=31)
        y+=110
        self.txt(x,y+10,"Eventi recenti",15,TEXT,"b")
        self.txt(end,y+10,"Ultimo controllo   "+(self.last_check or "—"),12,QUIET,"","e")
        y+=34
        for i in self.pager(y,41,len(self.entries),18):
            when,text=self.entries[i]
            yy=y+41*(i-self.offset)
            self.line(((x,yy),(end,yy)),LINE)
            self.txt(x,yy+20,when,13,QUIET,"m")
            self.txt(x+88,yy+20,text,14,DIM,limit=end-x-94)

    def config_view(self):
        x=START
        end=self.w-28
        self.title("Impostazioni","Scegli dove cercare il gioco e come visualizzare il pannello.")
        y=TOP+94
        self.box(x,y,end-x,126,TILE,11,LINE)
        self.txt(x+18,y+24,"Cartella di Borderlands 2",16,TEXT,"b")
        self.txt(x+18,y+50,self.steam.get("folder") or "Rilevamento automatico tramite Steam",13,DIM,"m",limit=end-x-35)
        self.button(x+18,y+75,142,"Scegli cartella",self.pick_folder)
        self.button(x+171,y+75,141,"Usa Steam",self.auto_folder if self.folder else None)
        self.button(end-157,y+75,140,"Aggiorna",self.refresh_now,"soft","refresh")
        y+=140
        self.box(x,y,end-x,72,TILE,11,LINE)
        self.txt(x+18,y+22,"Sempre in primo piano",16,TEXT,"b")
        self.txt(x+18,y+48,"Mantieni il pannello visibile sopra le altre finestre.",13,DIM)
        self.switch(end-65,y+36,self.pin,self.switch_pin)
        y+=86
        self.box(x,y,end-x,124,TILE,11,LINE)
        self.txt(x+18,y+24,"Motore esterno di BL2 Mod",16,TEXT,"b")
        self.tag(end-18,y+24,"Mod in uso" if self.engine.active else "In attesa",
                 "green" if self.engine.active else "grey",end=True)
        self.txt(x+18,y+46,"Premi F8 in BL2 in finestra. In cooperativa solo l’host può attivare le mod condivise. "
                 "Teletrasporto e Sblocco riguardano il solo personaggio dell’host.",
                 14,DIM,anchor="nw",wrap=end-x-36)
        self.txt(x+18,y+102,f"Python {sys.version.split()[0]}   ·   Tk {tk.TkVersion}   ·   Build Steam 9218157",
                 13,QUIET,limit=end-x-36)
        if self.h>682:
            self.txt(x,y+136,"Usa Tab e Invio per muoverti, Esc per tornare indietro e F5 per aggiornare.",13,QUIET,limit=end-x)


def make_window():
    if os.name=="nt":
        try:ctypes.windll.user32.SetProcessDPIAware()
        except OSError:pass
    root=tk.Tk()
    root.title(f"BL2 Mod {VERSION}   •   Borderlands 2")
    root.configure(bg=BG)
    sw,sh=root.winfo_screenwidth(),root.winfo_screenheight()
    scale=min(max(1,root.winfo_fpixels("1i")/96), (sw-32)/970,(sh-96)/650)
    scale=max(.7,scale)
    w,h=min(sw-32,round(1120*scale)),min(sh-96,round(798*scale))
    root.geometry(f"{w}x{h}+{max(0,(sw-w)//2)}+{max(0,(sh-h-50)//2)}")
    root.minsize(round(968*scale),round(650*scale))
    img=tk.PhotoImage(width=32,height=32)
    for y in range(32):
        for x in range(32):
            if abs(x-15.5)<14 and abs(y-15.5)+abs(x-15.5)*.51<16:
                bolt=(5<y<=16 and 21-.95*(y-5)<x<22-.36*(y-5)) or (13<=y<27 and 15-.31*(y-13)<x<24-.91*(y-13))
                img.put(NAV if bolt else GOLD,(x,y))
    root.iconphoto(True,img)
    root.mark=img
    return root,scale


def main():
    if sys.argv[1:] == ["--check"]:
        # Local preflight, safe for the console launcher and automated testing.
        if not PACKS:
            raise SystemExit("Nessuna mod valida nella cartella mods.")
        system = steam_bl2.probe()
        area = map_bl2.detect(system.get("pid"),folder=system.get("folder"))
        dt=deathtrap.inspect_game(system)
        print(json.dumps({"programma":"BL2 Mod", "versione":VERSION,
                          "python":sys.version.split()[0], "tk":tk.TkVersion,
                          "motore":"esterno indipendente", "controllo":"sola lettura",
                          "ruolo":"pannello F8" if panel_install.is_installed_copy() else "gestore",
                          "installazione":panel_install.inspect(system), "console_f6":console_config.status(),
                          "mod":[p.key for p in PACKS], "manifest_non_validi":INVALID,
                          "steam":system["status"], "fonte_mappa":area["source"],
                          "mappa":area["map"], "deathtrap":dt.detail,
                          "strumenti":["teletrasporto","missioni","sblocco","sessione"]}))
        valid=not INVALID and len(PACKS)==3 and {p.kind for p in PACKS}=={"farm","party_gate","deathtrap"}
        raise SystemExit(0 if valid else 1)
    if sys.argv[1:]:
        raise SystemExit("Comando non riconosciuto. Avvia il pannello senza argomenti o usa --check.")
    root,scale=make_window()
    if not PACKS:
        root.withdraw()
        messagebox.showerror("BL2 Mod","Nessuna mod valida. Verifica che la cartella mods si trovi accanto ad app.")
        root.destroy()
        return
    if not panel_install.is_installed_copy():
        manager.Manager(root,scale)
        root.mainloop()
        return
    active=manager.running()
    if active:
        root.withdraw()
        messagebox.showinfo("BL2 Mod","Chiudi il vecchio pannello per usare questa versione." if active=="old"
                            else "Pannello già aperto. Premi F8 in Borderlands 2.",parent=root)
        root.destroy()
        return
    root.title(manager.PANEL_TITLE)
    dashboard=Dashboard(root,scale)
    overlay=Overlay(root,dashboard)
    if console_config.status()=="ready":
        dashboard.console_f6=True
        overlay.admin=admin_console.Admin(overlay)
        dashboard.add("Console F6 pronta. Digita bl2 stato e premi F7. Evita Invio.")
    dashboard.return_to_game=overlay.return_to_game
    try:
        overlay.start()
        root.mainloop()
    finally:
        overlay.stop()
        dashboard.stop_ghost.set()
        if dashboard.ghost_worker is not None and dashboard.ghost_worker.is_alive():
            dashboard.ghost_worker.join()
        dashboard.engine.stop()


if __name__=="__main__":
    main()
