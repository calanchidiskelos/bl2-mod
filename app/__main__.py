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
import file_sync
import steam_bl2
import deathtrap
import solo_bl2
import offline_component
from robot_ui import RobotPanel
from session_ui import SessionPanel
from art import BG, NAV, TILE, LINE, TEXT, DIM, QUIET, GOLD, GREEN, icon, mark, panorama
from controls import VERSION, PACKS, INVALID, simulated, export, summary
from surface import Surface

LEFT = 204
START = LEFT + 28
TOP = 168
CONFIG = Path(__file__).resolve().parent.parent / "preferenze.local.json"
STATUS = {"missing":"Gioco non rilevato", "downloading":"Download Steam",
          "updating":"Aggiornamento Steam", "running":"Gioco in esecuzione",
          "installed":"Gioco installato"}
TITLES = ("Controlli", "Prova gruppo", "Registro", "Impostazioni", "Libreria mod", "Sessione")
SRC = {"live":"Sessione corrente","manual":"Registro importato","history":"Ultima traccia",
       "none":"Mappa","package":"Mappa in uso","transition":"Cambio mappa",
       "estimate":"Ultima zona stimata"}


def now():
    return datetime.now().strftime("%H:%M:%S")


def num(n):
    return f"{n:.1f}".replace(".",",")


class Dashboard(SessionPanel, RobotPanel, Surface):
    def __init__(self,root,scale=1,autostart=True):
        super().__init__(root,scale)
        self.page=4 if len(PACKS)>1 else 0
        self.entries=[]
        self.choices={p.key:set() for p in PACKS}
        self.selected=self.choices[PACKS[0].key]
        self.pack=PACKS[0]
        self.current=next(iter(self.pack.profiles),None)
        self.init_robot()
        self.init_session()
        self.party,self.inside=3,1
        self.filter=0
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
        self.read_config()
        self.auto_files=file_sync.enabled()
        self.sync_note=""
        self.sync_key=None
        self.add("Sessione locale avviata.")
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
        if self.escaping or self.confirming:return
        self.sync_key=None
        if not self.busy:
            self.poll()
        self.tell("Aggiornamento dei dati locali in corso")

    def poll(self):
        if self.busy or self.confirming or self.escaping:return
        if self.cycle:
            self.after_cancel(self.cycle)
            self.cycle=None
        self.busy=True
        folder,log,revision=self.folder,self.manual_log,self.revision
        want_robot=self.pack.kind=="deathtrap" and self.page in (0,1,2)
        want_network=self.page==5
        network_mode=self.offline_mode
        previous_key=self.sync_key
        auto=self.auto_files
        need_session=want_robot or (self.pack.kind=="unstuck" and not want_network)
        def read():
            try:
                s=steam_bl2.probe(folder)
                key=(s.get("folder"),s.get("status"),s.get("build"))
                note=file_sync.sync(s) if auto and previous_key!=key else ""
                a=map_bl2.detect(s.get("pid"),log,s.get("folder"))
                state=deathtrap.inspect_game(s) if self.robot_available else None
                live=solo_bl2.inspect(s,state,want_robot) if need_session else (None,"",False)
                network=self.read_network(s,network_mode) if want_network else None
                self.inbox.put((revision,s,a,state,live,network,key,note))
            except Exception:
                self.inbox.put((revision,None,None,None,(None,"Collegamento non disponibile.",False),None,None,""))
        threading.Thread(target=read,daemon=not auto).start()
        self.after(80,self.receive)

    def receive(self):
        try:
            rev,s,a,state,live,network,key,note=self.inbox.get_nowait()
        except queue.Empty:
            self.after(80,self.receive)
            return
        self.busy=False
        if self.auto_files and note:
            self.add("Automazione · "+note)
            self.sync_note=note
            self.sync_key=key
        if rev!=self.revision:
            if not self.confirming:self.poll()
            return
        self.sync_key=key
        self.update_robot(state)
        self.update_live(live[0])
        self.escape_info,self.can_escape=live[1:]
        if self.page==5:
            self.steam_event,self.offline_info,self.can_offline,self.offline_component=network or (
                None,"Sessione non disponibile. Riprova con F5.",False,None)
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
        self.draw()
        self.cycle=self.after(7000,self.poll)

    def reload_sources(self):
        self.revision+=1
        self.steam,self.area={},{}
        self.last_check=""
        self.update_robot(None)
        self.update_live(None)
        self.can_escape=False
        self.escape_info="Verifica in corso…"
        self.poll()
        self.draw()

    def nav(self,page):
        if self.offline_pending or (page==5 and self.escaping):return
        refresh_session=page==5 or self.page==5
        self.page=page
        self.offset=0
        self.keyboard=None
        self.notice=""
        if refresh_session:
            self.revision+=1
            self.can_offline=False
            self.offline_component=None
            self.offline_info="Verifica in corso…"
            self.poll()
        self.draw()

    def back(self):
        if self.page:
            self.nav(0)
        elif self.filter:
            self.select_filter(0)

    def scroll(self,d):
        if self.page==0 and self.pack.kind != "party_gate":return
        if self.page not in (0,2,4):return
        n=max(0,min(self.count-self.visible,self.offset+d))
        if n!=self.offset:
            self.offset=n
            self.keyboard=None
            self.draw()

    def toggle(self,p):
        if not p.selectable:
            self.detail(p)
            return
        if p.key in self.selected:
            self.selected.remove(p.key)
            state="Squadra intera"
        else:
            self.selected.add(p.key)
            state="Un giocatore"
        self.add(f"{p.boss} · {p.point}  —  {state} in prova")
        self.draw()

    def reset(self):
        self.selected.clear()
        self.filter=0
        self.offset=0
        self.add("Ripristinati tutti i valori di prova.")
        self.tell("Prove ripristinate")

    def select_filter(self,f):
        self.filter=f
        self.offset=0
        self.keyboard=None
        self.draw()

    def detail(self,p):
        self.current=p
        self.nav(1)

    def shift_profile(self,delta):
        self.current=self.pack.profiles[(self.pack.profiles.index(self.current)+delta)%len(self.pack.profiles)]
        self.draw()

    def people(self,party,inside):
        self.party=max(1,min(4,party))
        self.inside=max(0,min(self.party,inside))
        self.draw()

    def switch_pin(self):
        self.pin=not self.pin
        self.root.attributes("-topmost",self.pin)
        self.save_config()
        self.draw()

    def switch_files(self):
        if self.busy or self.confirming or self.escaping:return
        enable=not self.auto_files
        if enable and not messagebox.askokcancel(
            "Automazione locale",
            "Creare i file mancanti del componente Offline nella cartella Steam di BL2? "
            "Il controllo parte all’avvio, al cambio di stato del gioco e con F5.\n\n"
            "Se metti anche l’archivio ufficiale 3.8 in componenti\\willow2-sdk.zip, "
            "il programma ne verifica l’impronta SHA-256 e installa i file mancanti a gioco chiuso. "
            "Non scarica nulla e non sovrascrive i file esistenti.",
            parent=self.root,default="cancel"):
            return
        try:
            file_sync.set_enabled(enable)
        except deathtrap.PatchError as exc:
            self.tell(str(exc))
            return
        self.auto_files=enable
        self.sync_key=None
        self.sync_note=""
        self.add("Automazione dei file attivata." if enable else "Automazione dei file disattivata.")
        self.poll()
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

    def save(self,report=False):
        if not report and not self.selected:return
        ext=".json" if report else ".zip"
        name="Diagnosi" if report else "Prove"
        path=filedialog.asksaveasfilename(parent=self.root,title="Salva "+name.lower(),
              defaultextension=ext,initialfile=f"BL2-Mod-{name}-{datetime.now():%Y%m%d-%H%M}{ext}",
              filetypes=((name,"*"+ext),))
        if not path:return
        try:
            if report:
                data=summary(self.steam,self.area,self.selected,self.entries,self.pack)
                if self.pack.kind == "deathtrap":
                    data["deathtrap"]=self.robot_report()
                    data["modalita"]=self.robot_mode
                Path(path).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
                msg="Diagnosi salvata sul PC."
            else:
                export(path,self.selected,self.pack)
                msg="File di prova e ripristino esportati. Il gioco è rimasto invariato."
            self.add(msg)
            self.tell(msg)
        except (OSError,ValueError) as err:
            messagebox.showerror("BL2 Mod","Esportazione non riuscita.\n"+str(err),parent=self.root)

    def draw(self):
        if self.w<800 or self.h<500:return
        self.delete("all")
        self.zones=[]
        self.sidebar()
        self.header()
        (self.control_view,self.sim_view,self.log_view,self.config_view,self.library_view,
         self.session_view)[self.page]()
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
        self.txt(24,103,"PANNELLO",11,QUIET,"b")
        for row,(i,k) in enumerate(((4,"library"),(0,"controls"),(1,"party"),(2,"logs"),
                                    (3,"settings"),(5,"ring"))):
            y=127+row*48
            active=i==self.page
            if active:
                self.box(12,y,LEFT-24,43,"#362f24",9)
                self.box(12,y+10,3,23,GOLD,1)
            icon(self,k,27,y+12,GOLD if active else DIM,.85)
            label="Guida alla mod" if i==1 and self.pack.kind!="party_gate" else TITLES[i]
            self.txt(60,y+21,label,15,GOLD if active else DIM,"b")
            if not self.offline_pending and not (self.escaping and i==5):
                self.hot(12,y,LEFT-24,43,lambda i=i:self.nav(i))
        y=self.h-231
        self.line(((22,y),(LEFT-22,y)),LINE)
        self.txt(24,y+31,"GIOCO",11,QUIET,"b")
        pid=self.steam.get("pid")
        self.oval(24,y+54,8,8,GREEN if pid else "#747d8c")
        self.txt(42,y+58,"Gioco avviato" if pid else "Gioco non avviato",14,TEXT,"b")
        self.txt(24,y+94,SRC.get(self.area.get("source"),"Mappa"),12,QUIET)
        map_color={"package":GREEN,"live":GREEN,"estimate":GOLD}.get(self.area.get("source"),DIM)
        self.txt(24,y+116,self.pack.area_name(self.area),14,map_color,"b",limit=162)
        self.txt(24,y+151,"Build prevista" if self.steam.get("target_build") and not self.steam.get("build") else "Build Steam",12,QUIET)
        self.txt(24,y+172,self.steam.get("build") or self.steam.get("target_build") or "—",14,DIM,"m")
        self.txt(24,self.h-23,"v"+VERSION+"   /   Locale",12,QUIET,"b")

    def header(self):
        panorama(self,LEFT,self.w-LEFT)
        x=START
        self.txt(x,26,"STEAM     /     COOPERATIVA",11,GOLD,"b")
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
        if self.pack.kind=="unstuck":
            return self.escape_view()
        if self.pack.kind=="deathtrap":
            return self.robot_view()
        x=START
        end=self.w-28
        self.title(self.pack.name,self.pack.description+" Il gioco resta invariato.","Simulazione")
        self.button(end-266,TOP+18,125,"Ripristina",self.reset if self.selected else None,"soft","reset")
        self.button(end-132,TOP+18,132,"Esporta ZIP",self.save if self.selected else None,"primary","save")
        group=[p for p in self.pack.available if p.key in self.selected]
        lists=[self.pack.profiles,group,self.pack.review,self.pack.nearby(self.area)]
        left=x
        self.line(((x,TOP+128),(end,TOP+128)),LINE)
        for i,title in enumerate(("Tutti","Selezionati","Da verificare","In zona")):
            label=f"{title}   {len(lists[i])}"
            tw=self.size(label,14,"b")
            self.txt(left,TOP+104,label,14,GOLD if self.filter==i else QUIET,"b")
            if self.filter==i:self.rect(left,TOP+126,tw,3,GOLD)
            self.hot(left-3,TOP+85,tw+8,43,lambda i=i:self.select_filter(i))
            left+=tw+30
        rows=lists[self.filter]
        if not rows:
            label="Nessuna prova selezionata"
            note="Attiva un interruttore per simulare l’ingresso con un solo giocatore."
            if self.filter==3:
                if self.area.get("source") in {"live","package","estimate"}:
                    label=self.pack.area_name(self.area)
                    note="La mod aperta non contiene ancora profili per questa zona."
                else:
                    label="Mappa da confermare"
                    note="Apri una mappa in partita e attendi il rilevamento automatico."
            elif self.filter==2:
                label="Nessun incontro da verificare"
                note="Per questa mod tutti i profili dispongono di una prova."
            self.txt((x+end)/2,TOP+213,label,20,TEXT,"b","center")
            self.txt((x+end)/2,TOP+249,note,14,DIM,"","center")
            self.button((x+end)/2-83,TOP+280,166,"Mostra tutti",lambda:self.select_filter(0))
            return
        y=TOP+143
        rh=74
        for i in self.pager(y,rh,len(rows),38):
            p=rows[i]
            on=p.key in self.selected
            row=y+(i-self.offset)*rh
            mid=row+32
            self.box(x,row,end-x,65,("#25251f" if on else TILE),11,("#675533" if on else LINE))
            self.box(x+13,row+12,41,41,"#393022" if on else "#2a2f39",9)
            icon(self,p.image,x+23,mid-10,GOLD if on else "#c4ccda",.95)
            self.txt(x+69,row+21,p.boss,16,TEXT,"b")
            self.txt(x+69,row+43,p.point,13,DIM,limit=end-x-343)
            self.hot(x,row,end-x-82,65,lambda p=p:self.detail(p))
            if p.selectable:
                self.txt(end-95,mid,"Un giocatore" if on else "Squadra intera",13,GOLD if on else DIM,"b","e")
                self.switch(end-63,mid,on,lambda p=p:self.toggle(p))
                icon(self,"arrow",end-224,mid-7,QUIET,.75)
            else:
                self.tag(end-54,mid,"Da verificare","grey",True)
                icon(self,"arrow",end-38,mid-7,QUIET,.74)
                self.hot(end-84,row,84,65,lambda p=p:self.detail(p))
        self.txt(x,self.h-22,"Apri una riga per vedere come funziona la prova.",12,QUIET)
        if self.count>self.visible:
            self.txt(end-83,self.h-22,f"{self.offset+1}–{min(self.offset+self.visible,len(rows))} di {len(rows)}",13,DIM,"b","e")
            for i,step in enumerate((-1,1)):
                pos=end-68+i*36
                self.box(pos,self.h-35,31,26,TILE,6,LINE)
                icon(self,"back" if i==0 else "arrow",pos+8,self.h-29,DIM,.7)
                self.hot(pos,self.h-35,31,26,lambda step=step:self.scroll(step*self.visible))

    def sim_view(self):
        if self.pack.kind=="unstuck":
            return self.escape_view(guide=True)
        if self.pack.kind=="deathtrap":
            return self.robot_info()
        p=self.current
        x=START
        end=self.w-28
        w=end-x
        self.title("Prova gruppo","Scegli quanti giocatori sono vicini al punto di attivazione. I risultati sono simulati.","Simulazione")
        self.button(end-144,TOP+18,144,"Tutti i controlli",lambda:self.nav(0),"soft","back")
        y=TOP+94
        self.box(x,y,w,97,TILE,11,LINE)
        self.box(x+16,y+17,48,48,"#352f23",10)
        icon(self,p.image,x+28,y+29,GOLD,1.1)
        self.txt(x+80,y+25,p.boss,19,TEXT,"b")
        self.txt(x+80,y+50,p.point,14,DIM)
        self.txt(x+80,y+75,p.area+"   ·   "+p.zone,12,QUIET,"m")
        for i,d in enumerate((-1,1)):
            a=end-98+42*i
            self.box(a,y+29,35,36,"#292e38",8,LINE)
            icon(self,"back" if i==0 else "arrow",a+8,y+38,TEXT,.86)
            self.hot(a,y+29,35,36,lambda d=d:self.shift_profile(d))
        y+=111
        if not p.selectable:
            self.tag(x,y+15,"Da verificare","grey")
            self.txt(x,y+47,p.explanation,16,DIM,"","nw",wrap=w-8)
            self.button(x,y+152,182,"Apri il registro",lambda:self.nav(2),"soft","logs")
            return
        enabled=p.key in self.selected
        self.box(x,y,w,142,TILE,11,LINE)
        mid=x+w/2
        for j,(label,val) in enumerate((("Giocatori nel gruppo",self.party),("Presenti in zona",self.inside))):
            a=x+21+j*w/2
            self.txt(a,y+23,label,14,DIM,"b")
            values=range(1,5) if j==0 else range(0,self.party+1)
            for i,n in enumerate(values):
                xx=a+i*48
                self.box(xx,y+43,39,34,GOLD if n==val else "#303641",8)
                self.txt(xx+19.5,y+60,n,16,BG if n==val else TEXT,"b","center")
                self.hot(xx,y+42,39,36,(lambda n=n:self.people(n,self.inside)) if j==0 else (lambda n=n:self.people(self.party,n)))
        self.line(((x+18,y+92),(end-18,y+92)),LINE)
        self.txt(x+21,y+116,"Basta un giocatore",15,TEXT,"b")
        self.switch(x+186,y+116,enabled,lambda:self.toggle(p))
        ok=simulated(self.party,self.inside,enabled)
        self.tag(end-18,y+116,"Passaggio consentito" if ok else "In attesa del gruppo","green" if ok else "amber",True)
        y+=161
        self.txt(x,y,p.explanation,14,DIM,"","nw",wrap=w)
        y+=51
        self.txt(x,y,"Valori di prova",14,TEXT,"b")
        for i,(_,field) in enumerate(p.targets):
            self.txt(x,y+25+21*i,field+" = "+str(not enabled),13,GOLD if enabled else DIM,"m")
        self.button(end-149,y+8,149,"Esporta ZIP",self.save if self.selected else None,"primary","save")

    def choose_pack(self,pack):
        if self.escaping:return
        self.pack=pack
        self.selected=self.choices[pack.key]
        self.current=next(iter(pack.profiles),None)
        self.filter=0
        self.add("Aperta la mod "+pack.name+".")
        self.nav(0)
        self.revision+=1
        self.can_escape=False
        self.escape_info="Verifica in corso…"
        self.update_live(None)
        self.poll()
        self.draw()

    def library_view(self):
        x,end=START,self.w-28
        self.title("Libreria mod","Le mod locali condividono il pannello. Ogni mod mantiene le proprie impostazioni di prova.")
        y=TOP+94
        for i in self.pager(y,119,len(PACKS),22 if not INVALID else 55):
            p=PACKS[i]
            row=y+119*(i-self.offset)
            self.box(x,row,end-x,108,TILE,11,LINE)
            self.box(x+18,row+20,50,50,"#393022",11)
            robot=p.kind=="deathtrap"
            icon(self,"robot" if robot else "flight" if p.kind=="unstuck" else "party",x+30,row+32,GOLD,1.15)
            self.txt(x+85,row+24,p.name,19,TEXT,"b",limit=end-x-234)
            self.txt(x+85,row+51,p.description,14,DIM,limit=end-x-230)
            text=(f"v{p.version}   /   3 parametri   /   In partita o a gioco chiuso" if robot else
                  f"v{p.version}   /   2 modalità   /   In partita" if p.kind=="unstuck" else
                  f"v{p.version}   /   {len(p.available)} prove   /   {len(p.review)} da verificare")
            self.txt(x+85,row+81,text,13,QUIET)
            self.button(end-110,row+35,92,"Apri",lambda p=p:self.choose_pack(p),"primary")
        if INVALID:
            self.txt(x,self.h-32,f"Mod ignorate per formato non valido o non supportato   {INVALID}",13,GOLD)

    def log_view(self):
        x=START
        end=self.w-28
        self.title("Registro","Solo eventi della sessione corrente. La diagnosi esclude percorsi, account e testo dei log.")
        self.button(end-177,TOP+18,177,"Salva diagnosi",lambda:self.save(True),"soft","save")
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
        self.title("Impostazioni","Il pannello usa dati locali. Solo il comando offline senza menu richiede PythonSDK.")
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
        self.box(x,y,end-x,109,TILE,11,LINE)
        self.txt(x+18,y+23,"Automazione dei file Offline",16,TEXT,"b")
        self.switch(end-65,y+36,self.auto_files,self.switch_files)
        self.txt(x+18,y+41,"Prepara i file mancanti all’avvio e quando chiudi il gioco. F5 ripete il controllo. "
                 "Puoi fornire PythonSDK 3.8 in componenti\\willow2-sdk.zip.",14,DIM,anchor="nw",wrap=end-x-120)
        self.txt(x+18,y+90,self.sync_note or ("Controllo attivo" if self.auto_files else "Controllo automatico disattivato"),
                 13,GOLD if self.auto_files else QUIET,limit=end-x-36)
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
    if sys.argv[1:] == ["--abilita-automazione"]:
        try:
            file_sync.set_enabled(True)
            print(file_sync.sync(steam_bl2.probe()) or "Automazione attiva. In attesa dell’installazione Steam.")
        except deathtrap.PatchError as exc:
            raise SystemExit(str(exc))
        return
    if sys.argv[1:] == ["--prepara-offline"]:
        try:
            print(offline_component.prepare(steam_bl2.probe()["folder"]))
        except deathtrap.PatchError as exc:
            raise SystemExit(str(exc))
        except OSError:
            raise SystemExit("Impossibile creare il componente. Verifica la cartella di Borderlands 2.")
        return
    if sys.argv[1:] == ["--check"]:
        # Local preflight, safe for the console launcher and automated testing.
        if not PACKS:
            raise SystemExit("Nessuna mod valida nella cartella mods.")
        system = steam_bl2.probe()
        area = map_bl2.detect(system.get("pid"),folder=system.get("folder"))
        dt=deathtrap.inspect_game(system)
        try:
            direct=offline_component.inspect(system).title
        except (OSError,deathtrap.PatchError):
            direct="Componente non verificato."
        print(json.dumps({"programma":"BL2 Mod", "versione":VERSION,
                          "python":sys.version.split()[0], "tk":tk.TkVersion,
                          "mod":[p.key for p in PACKS], "manifest_non_validi":INVALID,
                          "steam":system["status"], "fonte_mappa":area["source"],
                          "mappa":area["map"], "in_zona":[p.key for p in PACKS[0].nearby(area)],
                          "deathtrap":dt.detail,"offline_diretto":direct,
                          "automazione":file_sync.enabled()}))
        raise SystemExit(1 if INVALID else 0)
    root,scale=make_window()
    if not PACKS:
        root.withdraw()
        messagebox.showerror("BL2 Mod","Nessuna mod valida. Verifica che la cartella mods si trovi accanto ad app.")
        root.destroy()
        return
    Dashboard(root,scale)
    root.mainloop()


if __name__=="__main__":
    main()
