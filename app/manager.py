"""Desktop launcher. The game-side panel is always a separate Python process."""
import ctypes
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
from threading import Thread
from tkinter import messagebox

from art import TILE, TEXT, DIM, GOLD, GREEN, LINE, QUIET, icon, mark, panorama
from controls import VERSION, PACKS
from deathtrap import PatchError
import console_config
import panel_install
import steam_bl2
from surface import Surface


PANEL_TITLE = f"BL2 Mod {VERSION}   •   F8   •   Borderlands 2"
_OLD_TITLES = (
    "BL2 Mod 0.6.0   •   F8   •   Borderlands 2",
    "BL2 Mod 0.5.7   •   F8   •   Borderlands 2",
    "BL2 Mod 0.5.6   •   F8   •   Borderlands 2",
    "BL2 Mod 0.5.5   •   F8   •   Borderlands 2",
    "BL2 Mod 0.5.4   •   F8   •   Borderlands 2",
    "BL2 Mod 0.5.3   •   F8   •   Borderlands 2",
    "BL2 Mod 0.5.2   •   F8   •   Borderlands 2",
    "BL2 Mod 0.5.1   •   F8   •   Borderlands 2",
    "BL2 Mod 0.5.0   •   F8   •   Borderlands 2",
    "BL2 Mod 0.4.2   •   Borderlands 2",
)
_LABELS = {
    "current": "Installazione verificata",
    "missing": "Da installare",
    "outdated": "Aggiornamento locale disponibile",
    "conflict": "File diversi dalla versione gestita",
    "unavailable": "Percorso Steam non disponibile",
}
_CONSOLE_LABELS = {
    "ready": "Configurata",
    "missing": "Da configurare",
    "conflict": "Impostazioni personalizzate",
    "unavailable": "WillowInput.ini non disponibile",
}
_CONSOLE_HINTS = {
    "ready": "Con il pannello in esecuzione, digita «bl2 stato» e premi F7. Evita Invio.",
    "missing": "Abilita F6 con una copia di sicurezza di WillowInput.ini.",
    "conflict": "Controlla il tasto F6 e le voci della console in WillowInput.ini.",
    "unavailable": "Avvia il gioco almeno una volta e controlla i permessi del file.",
}


def running():
    """Find this panel and known older versions, including minimized windows."""
    if os.name != "nt":
        return ""
    from ctypes import wintypes as w
    find = ctypes.WinDLL("user32").FindWindowW
    find.argtypes,find.restype = (w.LPCWSTR,w.LPCWSTR),w.HWND
    if find(None,PANEL_TITLE):
        return "current"
    if any(find(None,title) for title in _OLD_TITLES):
        return "old"
    return ""


def prepare(steam, install=False):
    """No updates to a running panel, and no use of unverified game-side files."""
    if running():
        raise PatchError("Chiudi il pannello BL2 Mod già aperto e riprova. Lascia aperto il gioco.")
    if install:
        panel_install.install(steam)
    if panel_install.inspect(steam) != "current":
        raise PatchError("Copia del pannello non verificata. Controlla l’installazione.")
    return panel_install.location(steam) / "app"


def launch(steam):
    path = prepare(steam)
    # No shell, launcher from the game directory or Python environment search.
    exe = Path(sys.executable)
    if exe.with_name("pythonw.exe").is_file():
        exe = exe.with_name("pythonw.exe")
    return subprocess.Popen([str(exe), "-I", "-B", "-X", "utf8", str(path)],
                            cwd=path.parent, close_fds=True)


class Manager(Surface):
    """One local source of updates and one copy of the active controls."""
    def __init__(self,root,scale,autostart=True):
        super().__init__(root,scale)
        root.title(f"Gestore BL2 Mod {VERSION}")
        self.steam,self.state,self.panel = {},"unavailable",""
        self.console = "unavailable"
        self.note = "Cerco Borderlands 2 su Steam…"
        self.pending,self.timer,self.child = False,None,None
        self.responses = Queue()
        self.attempted = None
        self.automatic = True
        self.manual = False
        self.closing = False
        root.protocol("WM_DELETE_WINDOW",self.back)
        if autostart:
            self.after(30,self.refresh_now)

    def back(self):
        if self.pending:
            self.closing = True
        else:
            self.root.destroy()

    def scroll(self,step):
        pass

    def toggle(self):
        self.automatic = not self.automatic
        if self.automatic:
            self.attempted = None
        self.refresh_now()
        self.draw()

    def refresh_now(self,install=False,console=None):
        if self.pending or self.closing:
            return
        if self.timer:
            self.after_cancel(self.timer)
            self.timer = None
        self.pending = True
        if install:
            self.note = "Verifica e copia dei file di BL2 Mod in corso…"
            self.draw()
        elif console:
            self.note = "Aggiornamento della console F6 in corso…"
            self.draw()

        def run():
            info,state,window,error = {},"unavailable","",""
            config,result = "unavailable",""
            try:
                info = steam_bl2.probe()
                window = running()
                if install:
                    prepare(info,install=True)
                state = panel_install.inspect(info)
                config = console_config.status()
                if console:
                    if info.get("pid") or window:
                        raise PatchError("Chiudi Borderlands 2 e il pannello F8 prima di modificare la console.")
                    if config!=console:
                        raise PatchError("La configurazione di F6 è cambiata. Verifica lo stato e riprova.")
                    if console=="missing":
                        result = console_config.install()
                    elif console=="ready":
                        result = console_config.restore()
                    config = console_config.status()
            except PatchError as exc:
                error = str(exc)
            except Exception:
                error = ("Controlla i permessi di WillowInput.ini." if console else
                         "Controllo non riuscito. Verifica Steam e i permessi della cartella.")
            self.responses.put((info,state,window,config,result,error))
        Thread(target=run,daemon=False).start()
        self.after(80,self.receive)

    def receive(self):
        previous = (self.steam.get("pid"),self.state,self.panel,self.console,self.note)
        try:
            self.steam,self.state,self.panel,self.console,result,error = self.responses.get_nowait()
        except Empty:
            self.after(80,self.receive)
            return
        self.pending = False
        if self.closing:
            self.root.destroy()
            return
        if self.child is not None and self.child.poll() is None:
            self.panel = "current"
        self.note = {
            "current":"Copia locale pronta. Le mod si attivano dal pannello F8.",
            "outdated":"Aggiorna la copia del gioco dai file di questo gestore.",
            "missing":"Installa il pannello nella sottocartella BL2 Mod del gioco.",
            "conflict":"Copia personalizzata rilevata. I file esistenti sono stati conservati.",
            "unavailable":"Verifica che il gioco sia installato e che Steam abbia finito gli aggiornamenti.",
        }[self.state]
        pid = self.steam.get("pid")
        if not pid and not error:
            self.attempted = None
        if error or result:
            self.note = error or result
        elif self.panel == "old":
            self.note = "Chiudi il vecchio pannello BL2 Mod. Puoi lasciare il gioco aperto."
        elif self.panel:
            self.note = ("Premi F8 nel gioco per mostrare o nascondere il pannello." if self.state=="current"
                         else "Chiudi il pannello F8 per aggiornare i file.")
            self.attempted = pid
        elif self.manual or (self.automatic and pid and self.attempted != pid and self.state=="current"):
            self.open_panel()
        self.manual = False
        if previous != (pid,self.state,self.panel,self.console,self.note):
            self.draw()
        self.timer = self.after(4000,self.refresh_now)

    def update_panel(self):
        if self.pending or self.panel or self.state not in ("missing","outdated"):
            return
        if messagebox.askokcancel("BL2 Mod",
                "Copiare il pannello e le mod locali in Borderlands 2\\BL2 Mod?\n\n"
                "Il gestore verifica i file prima dell’avvio. Non scarica componenti e "
                "mantiene i file originali del gioco.",parent=self.root,default="cancel"):
            self.manual = True
            self.refresh_now(install=True)

    def open_panel(self):
        if self.pending or self.state!="current" or self.panel:
            return
        self.attempted = self.steam.get("pid")
        try:
            self.child = launch(self.steam)
            self.panel = "current"
            self.note = "Pannello avviato. Premi F8 in Borderlands 2."
        except (PatchError,OSError) as exc:
            self.note = str(exc) if isinstance(exc,PatchError) else "Avvio non riuscito. Controlla Python e Tk."
        self.draw()

    def update_console(self):
        config = self.console
        if self.pending or self.panel or self.steam.get("pid") or config not in ("missing","ready"):
            return
        question = ("Configurare F6 per la console di Borderlands 2?\n\n"
                    "BL2 Mod crea una copia di sicurezza di WillowInput.ini e aggiunge i suggerimenti "
                    "per i comandi locali. Per eseguirli usa F7 con il pannello F8 avviato."
                    if config=="missing" else
                    "Disattivare la console F6?\n\n"
                    "BL2 Mod ripristina il tasto originale in WillowInput.ini e rimuove i propri "
                    "suggerimenti. Le altre impostazioni e il pannello F8 rimangono invariati.")
        # Tk processes scheduled refreshes even while the dialog is modal.
        # Keep a background poll from swallowing the confirmed action.
        if self.timer:
            self.after_cancel(self.timer)
            self.timer = None
        if messagebox.askokcancel("BL2 Mod · Console F6",question,parent=self.root,default="cancel"):
            self.refresh_now(console=config)
        else:
            self.timer = self.after(4000,self.refresh_now)

    def draw(self):
        if self.w < 800 or self.h < 500:
            return
        self.delete("all")
        self.zones = []
        end = self.w-36
        width = end-36
        panorama(self,0,self.w)
        mark(self,36,32)
        self.txt(85,50,"BL2 Mod",25,TEXT,"h")
        self.txt(37,103,"Gestore",35,TEXT,"h")
        self.txt(38,142,"STEAM    /    WINDOWS    /    V"+VERSION,12,GOLD,"b")
        y = 201
        self.txt(36,y,"Borderlands 2",23,TEXT,"h")
        self.tag(end,y,"Gioco avviato" if self.steam.get("pid") else "Gioco non avviato",
                 "green" if self.steam.get("pid") else "grey",end=True)
        self.txt(36,y+29,self.note,14,DIM,limit=width)
        y += 49
        extra = min(30,max(0,(self.h-650)//4))
        height,gap = 82+extra,8+extra//5

        def card(key,title,status,ready,hint):
            mid = y+height/2
            spacing = 21+extra//6
            self.box(36,y,width,height,TILE,12,LINE)
            self.box(54,mid-30,66,60,"#393022",10)
            self.txt(87,mid,key,27,GOLD,"h","center")
            self.txt(139,mid-spacing,title,18,TEXT,"b")
            self.txt(139,mid,status,14,GREEN if ready else GOLD,"b",limit=width-325)
            self.txt(139,mid+spacing,hint,14,DIM,limit=width-325)

        card("F8","Pannello di gioco",_LABELS[self.state],self.state=="current",
             "In finestra o senza bordi. Avvia BL2 da Steam.")
        if self.state in ("missing","outdated"):
            text,cmd = ("Installa" if self.state=="missing" else "Aggiorna"),self.update_panel
        else:
            text,cmd = ("Pannello aperto" if self.panel=="current" else "Apri pannello"),self.open_panel
        if self.panel or self.state in ("unavailable","conflict"):
            cmd = None
        self.button(end-199,y+height/2-22,180,text,cmd,"primary",None if not cmd else "arrow",h=44)
        y += height+gap
        ready = self.console=="ready"
        editable = self.console in ("missing","ready")
        status = _CONSOLE_LABELS[self.console]
        if editable and (self.steam.get("pid") or self.panel):
            status += "   ·   Per modificare chiudi il gioco e il pannello F8"
            editable = False
        card("F6","Console di gioco",status,ready,_CONSOLE_HINTS[self.console])
        self.button(end-199,y+height/2-22,180,"Ripristina" if ready else "Configura",
                    self.update_console if editable else None,h=44)
        y += height+gap
        height = 56+extra//2
        self.box(36,y,width,height,TILE,12,LINE)
        self.txt(54,y+height/2-11,"Apri il pannello quando rilevi il gioco",16,TEXT,"b")
        self.txt(54,y+height/2+11,"Vale finché il gestore resta aperto. Le mod partono spente.",14,DIM,limit=width-120)
        self.switch(end-69,y+height/2,self.automatic,self.toggle)
        y += height+21+extra//4
        self.txt(36,y,"Mod incluse",17,TEXT,"b")
        self.txt(end,y,"Aggiornamenti dai file locali",13,QUIET,"","e")
        gap = 12
        w = (width-2*gap)/3
        for i,p in enumerate(PACKS[:3]):
            x=36+i*(w+gap)
            self.box(x,y+21,w,60,TILE,9,LINE)
            icon(self,{"farm":"chest","deathtrap":"robot","party_gate":"party"}[p.kind],x+16,y+40,GOLD)
            self.txt(x+50,y+41,p.name,15,TEXT,"b",limit=w-66)
            self.txt(x+50,y+62,"v"+p.version,12,QUIET)
        self.txt(36,self.h-35,"Nessun download. I salvataggi non fanno parte dell’installazione.",13,QUIET)
        self.button(end-155,self.h-54,155,"Verifica file",self.refresh_now,"soft","refresh")
        self.focus_ring()
