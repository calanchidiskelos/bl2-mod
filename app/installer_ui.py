"""One-shot desktop installer. The service owns all file and game checks."""
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from tkinter import filedialog, messagebox

from art import TILE, TEXT, DIM, GOLD, GREEN, LINE, QUIET, icon, mark, panorama
from controls import VERSION
from deathtrap import PatchError
from surface import Surface


_LABELS = {
    "missing": "Da installare", "current": "Installazione verificata",
    "outdated": "Aggiornamento disponibile", "damaged": "Riparazione necessaria",
    "conflict": "Conflitto tra i file", "unavailable": "Installazione non disponibile",
}
_ACTIONS = {"missing":"Installa", "outdated":"Aggiorna", "damaged":"Ripara"}
_EMPTY = dict(state="unavailable",busy=False,detail="",dependency="",path="")
_BUSY = "Chiudi Borderlands 2 e gli eventuali pannelli di BL2 Mod, poi premi Verifica."


def _allowed(info,action):
    if info["busy"] or not info["path"]:
        return False
    if action=="remove":
        return info["state"] in ("current","outdated")
    return action=="install" and info["state"] in _ACTIONS and not info["dependency"]


def _inspect(service,source):
    info = service.inspect(source)
    if (info["state"] not in _LABELS or type(info["busy"]) is not bool
            or any(not isinstance(info[k],str) for k in ("path","dependency","detail"))):
        raise PatchError("Stato dell’installazione non riconosciuto.")
    return info.copy()


def _work(service,source,previous,action):
    """Revalidate the confirmed destination and operation before delegating a change."""
    note = ""
    try:
        info = _inspect(service,source)
        if action:
            if (not _allowed(info,action) or info["path"]!=previous["path"]
                    or info["state"]!=previous["state"]):
                return info,source,_BUSY if info["busy"] else "Installazione cambiata. Verifica e riprova.",True
            note = service.remove() if action=="remove" else service.install(source)
            source = None
            info = _inspect(service,None)
        return info,source,note,False
    except Exception as exc:
        error = str(exc) if isinstance(exc,PatchError) else "Controlla Steam e i permessi della cartella."
        return _EMPTY,source,(note+"  "+error).strip(),True


class Installer(Surface):
    def __init__(self,root,scale,service,autostart=True):
        super().__init__(root,scale)
        root.title(f"Installazione BL2 Mod {VERSION}")
        root.protocol("WM_DELETE_WINDOW",self.back)
        self.service = service
        self.info,self.source = _EMPTY,None
        self.responses = Queue()
        self.pending = self.closing = self.error = False
        self.note = ""
        if autostart:
            self.after(30,self.refresh_now)

    def back(self):
        self.closing = True
        if self.pending:
            self.note = "Chiusura al termine dell’operazione…"
            self.draw()
        else:
            self.root.destroy()

    def scroll(self,step):
        pass

    def refresh_now(self):
        self._start(None)

    def _start(self,action):
        if self.pending or self.closing:
            return
        self.pending,self.error,self.keyboard = True,False,None
        self.note = "Aggiornamento dei file in corso…" if action else "Verifica dell’installazione in corso…"
        self.draw()
        args = self.service,self.source,self.info,action
        responses = self.responses
        Thread(target=lambda:responses.put(_work(*args)),daemon=False).start()
        self.after(75,self.receive)

    def receive(self):
        try:
            self.info,self.source,self.note,self.error = self.responses.get_nowait()
        except Empty:
            self.after(75,self.receive)
            return
        self.pending = False
        if self.closing:
            self.root.destroy()
        else:
            self.keyboard = None
            self.draw()

    def choose_zip(self):
        if self.pending or self.closing or not (self.info["dependency"] or self.source):
            return
        chosen = filedialog.askopenfilename(parent=self.root,title="Scegli un archivio ZIP locale",
                                            filetypes=[("Archivio ZIP","*.zip")])
        if not chosen:
            return
        path = Path(chosen)
        if not path.is_absolute() or path.suffix.lower()!=".zip" or str(path).startswith(("\\\\","//")):
            self.note,self.error = "Scegli un file .zip su un disco locale.",True
            self.draw()
            return
        self.source = path
        self.refresh_now()

    def change(self,action):
        if self.pending or self.closing or not _allowed(self.info,action):
            return
        verb = "Rimuovi" if action=="remove" else _ACTIONS[self.info["state"]]
        question = {"Installa":"Installare", "Aggiorna":"Aggiornare",
                    "Ripara":"Riparare", "Rimuovi":"Rimuovere"}[verb]
        prompt = f"{question} BL2 Mod in questa cartella?\n\n{self.info['path']}"
        if self.source and action=="install":
            prompt += f"\n\nArchivio selezionato\n{self.source}"
        if messagebox.askokcancel(f"BL2 Mod · {verb}",prompt,parent=self.root,default="cancel"):
            self._start(action)

    def draw(self):
        if self.w<800 or self.h<500:
            return
        self.delete("all")
        self.zones = []
        info = self.info
        state = info["state"]
        idle = not (self.pending or self.closing)
        end = self.w-36
        width = end-36
        panorama(self,0,self.w)
        mark(self,36,32)
        self.txt(85,50,"BL2 Mod",25,TEXT,"h")
        self.txt(36,103,"Installazione",35,TEXT,"h")
        self.txt(38,142,"STEAM    /    WINDOWS    /    V"+VERSION,12,GOLD,"b")
        self.txt(36,202,"Borderlands 2",23,TEXT,"h")
        self.txt(36,232,info["path"] or "Percorso Steam da verificare",14,DIM,limit=width-180)
        self.button(end-154,194,154,"Verifica",self.refresh_now if idle else None,"soft","refresh",42)

        y = 262
        height = 114 + min(54,max(0,(self.h-650)//4))
        ready = state=="current"
        accent = GREEN if ready else GOLD
        self.box(36,y,width,height,TILE,12,LINE)
        icon(self,"check" if ready else "info",56,y+20,accent)
        self.txt(92,y+30,_LABELS[state],19,TEXT,"b")
        if info["busy"]:
            self.tag(end-20,y+30,"File in uso","amber",end=True)
        detail = info["detail"] or "Premi Verifica per controllare i file di BL2 Mod."
        self.txt(92,y+53,detail,15,DIM,anchor="nw",wrap=width-82,limit=(width-82)*1.7)
        y += height+14
        if info["dependency"] or self.source:
            self.box(36,y,width,height,TILE,12,LINE)
            icon(self,"chest",56,y+20,GOLD)
            self.txt(92,y+30,self.source.name if self.source else "Archivio richiesto",17,TEXT,"b",limit=width-286)
            self.txt(92,y+53,info["dependency"] or "Archivio selezionato per questa installazione.",
                     14,DIM,anchor="nw",wrap=width-286,limit=(width-286)*1.7)
            self.button(end-195,y+height/2-21,174,"Cambia ZIP" if self.source else "Scegli ZIP",
                        self.choose_zip if idle else None,h=42)
        else:
            self.txt(36,y+25,"Installazione locale",16,TEXT,"b")
            self.txt(36,y+55,"Puoi chiudere l’installatore al termine dell’operazione.",
                     14,QUIET,limit=width)
        note = self.note or (_BUSY if info["busy"] else "")
        self.txt(36,y+height+15,note,14,GOLD if self.error or info["busy"] else DIM,
                 anchor="nw",wrap=width,limit=1.7*width)
        self.line([(36,self.h-84),(end,self.h-84)],LINE)
        y = self.h-64
        if state in ("current","outdated"):
            remove = lambda:self.change("remove")
            self.button(36,y,145,"Rimuovi",remove if idle and _allowed(info,"remove") else None,"plain",h=44)
        if state in _ACTIONS:
            install = lambda:self.change("install")
            self.button(end-180,y,180,_ACTIONS[state],install if idle and _allowed(info,"install") else None,
                        "primary","arrow",44)
            end -= 192
        self.button(end-140,y,140,"Chiudi",self.back if not self.closing else None,
                    "primary" if ready else "soft",h=44)
        self.focus_ring()
