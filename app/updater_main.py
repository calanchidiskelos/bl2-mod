"""Entry point for the standalone, manually launched Updater.exe."""
import ctypes
import json
import os
from pathlib import Path
from queue import Empty, Queue
import sys
from threading import Thread
import tkinter as tk

from deathtrap import PatchError
import folder_update as updates


BG, CARD, TEXT, DIM, GOLD = "#10151d", "#1a2431", "#eef4fb", "#b2c3d6", "#ffc451"


def directory():
    exe = Path(os.environ.get("BL2_UPDATER_EXE",""))
    if not exe.is_absolute() or exe.name.casefold()!="updater.exe" or exe.resolve(strict=True)!=exe:
        raise PatchError("Avvia Updater.exe dalla cartella BL2 MOD.")
    return exe.parent


def describe(plan):
    g = plan.game
    installed = g.get("installed_version")
    if g["busy"]:
        return "BL2 è aperto. Per aggiornare anche il gioco, chiudilo e premi Verifica."
    if plan.steam:
        return f"Menu installato in Steam  ·  {installed}. La scelta è facoltativa."
    if g["state"] in ("current","cleanup"):
        return "Il menu F8 installato è già aggiornato."
    if g["state"]=="missing":
        return "Per la prima installazione usa BL2-Mod-Setup."
    return "Apri BL2-Mod-Setup per verificare i file del gioco."


def _error(exc):
    return str(exc) if isinstance(exc,PatchError) else (
        "Verifica la cartella BL2 MOD, lo spazio e i permessi di accesso.")


class Updater:
    def __init__(self,window,root):
        self.window,self.root = window,root
        self.responses = Queue()
        self.pending = self.writing = self.closing = False
        self.plan = None
        window.title("BL2 Mod  ·  Aggiornamenti")
        window.configure(bg=BG)
        window.resizable(False,False)
        window.protocol("WM_DELETE_WINDOW",self.close)
        window.bind("<Escape>",lambda event:self.close())
        self.include = tk.BooleanVar(window,False)
        px = max(.85,min(1.7,window.winfo_fpixels("1i")/96))
        width = round(580*px)
        pad = round(24*px)
        tk.Frame(window,bg=GOLD,width=width,height=3).pack(fill="x")
        main = tk.Frame(window,bg=BG)
        main.pack(fill="both",padx=pad,pady=pad)
        def line(parent,text,color=DIM,large=False):
            label = tk.Label(parent,bg=parent["bg"],text=text,fg=color,justify="left",anchor="w",
                             font=("Segoe UI",15 if large else 10,"bold" if large else "normal"),
                             wraplength=width-2*pad-12)
            label.pack(fill="x",pady=2)
            return label
        line(main,"BL2 MOD     /     GITHUB PRIVATO",GOLD)
        self.title = line(main,"Aggiornamenti",TEXT,True)
        versions = tk.Frame(main,bg=CARD)
        versions.pack(fill="x",pady=14)
        self.versions = []
        for i,name in enumerate(("Cartella BL2 MOD","Release GitHub","Menu F8 in Steam")):
            cell = tk.Frame(versions,bg=CARD)
            versions.columnconfigure(i,weight=1,uniform="version")
            cell.grid(row=0,column=i,sticky="ew",padx=12,pady=10)
            line(cell,name)
            self.versions.append(line(cell,"—",GOLD if i==1 else TEXT,True))
        self.option = tk.Checkbutton(main,text="Aggiorna anche il menu F8 in Steam",
            font=("Segoe UI",11,"bold"),bg=BG,fg=TEXT,selectcolor=CARD,activebackground=BG,
            activeforeground=GOLD,disabledforeground=DIM,variable=self.include,anchor="w",
            command=self.buttons,highlightthickness=0,padx=0)
        self.option.pack(fill="x")
        self.note = line(main,"")
        self.note.configure(height=3,anchor="nw")
        tk.Frame(main,bg="#34475c",height=1).pack(fill="x",pady=11)
        self.path = line(main,str(root))
        actions = tk.Frame(main,bg=BG)
        actions.pack(fill="x",pady=(14,0))
        def button(label,command,side,primary=False):
            control = tk.Button(actions,text=label,command=command,font=("Segoe UI",10,"bold"),
                                bg=GOLD if primary else CARD,fg=BG if primary else TEXT,
                                relief="flat",bd=0,padx=17,pady=8,activebackground="#ffe1a1",
                                disabledforeground="#798493",cursor="hand2")
            control.pack(side=side,padx=3)
            return control
        button("Chiudi",self.close,"left")
        self.apply = button("Aggiorna",self.confirm,"right",True)
        self.refresh = button("Verifica",self.check,"right")
        self.check()

    def buttons(self):
        available = self.plan and not self.pending
        enabled = available and (self.plan.desktop or (self.plan.steam and self.include.get()))
        self.option.configure(state="normal" if available and self.plan.steam else "disabled")
        self.apply.configure(state="normal" if enabled else "disabled",bg=GOLD if enabled else CARD)
        self.refresh.configure(state="disabled" if self.pending else "normal")

    def close(self):
        if self.writing:
            self.closing = True
            self.note.configure(text="Chiusura al termine dell’aggiornamento.")
        else:
            self.window.destroy()

    def check(self):
        if self.pending:
            return
        self.plan = None
        self.include.set(False)
        self.title.configure(text="Verifica in corso…")
        self.note.configure(text="Controllo dei file locali e della release stabile su GitHub.")
        for label in self.versions:
            label.configure(text="—")
        self.start(False,lambda:updates.check(self.root))

    def confirm(self):
        plan = self.plan
        game = self.include.get()
        if self.pending or not plan or not (plan.desktop or game and plan.steam):
            return
        self.title.configure(text="Aggiornamento in corso…")
        self.note.configure(text="Scarico e verifico i file. Lascia BL2 chiuso per aggiornare Steam."
                            if game else "Scarico e verifico i file della cartella BL2 MOD.")
        self.start(True,lambda:updates.apply(self.root,plan,game))

    def start(self,writing,task):
        self.pending,self.writing = True,writing
        self.buttons()
        def worker():
            try:
                self.responses.put((task(),None))
            except Exception as exc:
                self.responses.put((None,_error(exc)))
        Thread(target=worker,daemon=not writing).start()
        self.window.after(80,self.receive)

    def receive(self):
        try:
            result,error = self.responses.get_nowait()
        except Empty:
            self.window.after(80,self.receive)
            return
        self.pending = self.writing = False
        if self.closing:
            self.window.destroy()
            return
        if error:
            self.plan = None
            self.title.configure(text="Verifica necessaria")
            self.note.configure(text=error)
        elif isinstance(result,str):
            self.versions[0].configure(text=self.plan.release.version)
            if self.include.get():
                self.versions[2].configure(text=self.plan.release.version)
            self.plan = None
            self.title.configure(text="Aggiornamento completato")
            self.note.configure(text=result)
        else:
            self.plan = result
            for label,value in zip(self.versions,(result.current,result.release.version,
                                                 result.game.get("installed_version") or "—")):
                label.configure(text=value)
            self.title.configure(text="Nuova versione disponibile" if result.desktop else
                                 "Menu F8 da aggiornare" if result.steam else "Cartella aggiornata")
            self.note.configure(text=describe(result))
        self.buttons()


def main(args):
    root = directory()
    if args==["--check"]:
        try:
            plan = updates.check(root)
            print(json.dumps(dict(cartella=plan.current,github=plan.release.version,
                                  steam=plan.game.get("installed_version"),gioco_aperto=plan.game["busy"],
                                  aggiorna_cartella=plan.desktop,aggiorna_gioco=plan.steam)))
        except Exception as exc:
            print(json.dumps(dict(errore=_error(exc))))
            return 1
        return 0
    if args:
        return 2
    ctypes.windll.user32.SetProcessDPIAware()
    window = tk.Tk()
    Updater(window,root)
    window.mainloop()
    return 0


if __name__=="__main__":
    raise SystemExit(main(sys.argv[1:]))
