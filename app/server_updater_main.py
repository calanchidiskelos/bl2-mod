"""Portable updater. The running Monitor handles save and exit on a verified upgrade."""
import ctypes
import json
import os
from pathlib import Path
from queue import Empty, Queue
import sys
from threading import Thread
import tkinter as tk
from tkinter.scrolledtext import ScrolledText

import server_update as updates


BG, CARD, SOFT = "#10151d", "#192331", "#29394c"
TEXT, DIM, GOLD, GREEN = "#f4f7fc", "#b8c8db", "#ffcb58", "#69dfbd"
_ERROR = "Verifica la connessione, l’accesso al repository privato e i permessi della cartella."
_STATUS = {
    "check": ("Verifica in corso…", "Controllo il monitor locale e l’ultima versione su GitHub."),
    "install": ("Aggiornamento in corso…", "Scarico e verifico il monitor. Attendi prima di aprirlo."),
    "launch": ("Apertura del monitor…", "Verifico il file. Se è in corso un aggiornamento, attendo "
               "la conferma del salvataggio e della chiusura dell’host."),
    "new": ("Nuova versione disponibile", "Premi Aggiorna per installare la nuova versione accanto a quella attuale. "
            "Durante il download puoi lasciare aperti BL2 e il monitor."),
    "ready": ("Monitor aggiornato", "Con «Apri monitor», la versione precedente compatibile salva la partita, "
              "verifica il backup e chiude BL2. Se ci sono ospiti, l’operazione si ferma."),
    "older": ("Versione locale più recente", "Il monitor resta invariato. La versione su GitHub è precedente."),
}


def directory():
    # Setup.cs extracts Python to a temporary directory. Only the EXE owns the destination.
    exe = Path(os.environ.get("BL2_UPDATER_EXE", ""))
    if (not exe.is_absolute() or exe.name.casefold() != "updater-server.exe"
            or not exe.is_file() or exe.resolve(strict=True) != exe):
        raise updates.PatchError("Avvia Updater-Server.exe dalla cartella del monitor.")
    return exe.parent


def _worker(folder, job, offer, token, responses):
    """Keep Tk objects, credentials and raw exceptions out of the result queue."""
    try:
        if job == "check":
            result = updates.check(folder, token)
        elif job == "install" and offer.state == "new":
            result = updates.install(folder, offer, token)
            if result.state != "ready" or result.version != offer.version:
                raise ValueError
        elif job == "launch" and offer.state == "ready" and offer.current == offer.version:
            updates.launch(folder, offer)
            result = offer
        else:
            raise ValueError
        if (result.state not in ("new", "ready", "older") or not result.version
                or result.state == "ready" and result.current != result.version):
            raise ValueError
        responses.put((result, ""))
    except Exception as exc:
        message = str(exc) if isinstance(exc, updates.PatchError) else _ERROR
        responses.put((None, _ERROR if token and token in message else message or _ERROR))


class ServerUpdater:
    def __init__(self, window, folder):
        self.window, self.folder = window, folder
        self.responses = Queue()
        self.offer = None
        self.job = ""
        self.closing = self.launched = self.can_launch = self.use_token = False
        window.title("BL2 Mod Server  ·  Aggiornamenti")
        window.configure(bg=BG)
        window.resizable(False, False)
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.bind("<Escape>", lambda event: self.close())
        self.layout()
        self.start("check")

    def layout(self):
        window = self.window
        scale = max(.75, min(1.7, max(1, window.winfo_fpixels("1i") / 96),
                             (window.winfo_screenwidth() - 40) / 670,
                             (window.winfo_screenheight() - 100) / 640))

        def px(n):
            return round(scale * n)

        def label(parent, text="", color=DIM, size=15, bold=False, side="top"):
            item = tk.Label(parent, text=text, fg=color, bg=parent["bg"], anchor="w", justify="left",
                            font=("Segoe UI", -px(size), "bold" if bold else "normal"),
                            wraplength=px(596), padx=0, pady=0)
            item.pack(side=side, fill="x")
            return item

        def button(parent, text, command, side="right"):
            item = tk.Button(parent, text=text, command=command, bg=SOFT, fg=TEXT,
                             font=("Segoe UI", -px(15), "bold"), disabledforeground="#98a9bc",
                             relief="flat", borderwidth=0, activebackground="#ffe1a1",
                             activeforeground=BG, padx=px(16), pady=px(9), cursor="hand2")
            item.pack(side=side, padx=px(4))
            return item

        tk.Frame(window, width=px(658), height=px(3), bg=GOLD).pack(fill="x")
        main = tk.Frame(window, bg=BG, padx=px(26), pady=px(22))
        main.pack(fill="both")
        header = tk.Frame(main, bg=BG)
        header.pack(fill="x", pady=(0, px(10)))
        label(header, "BL2 MOD   /   SERVER", GOLD, 15, True, "left")
        license_button = button(header, "Licenze", self.licenses)
        license_button.configure(bg=BG, fg=TEXT, padx=px(7), pady=px(3))
        label(header, "GitHub privato    ·", DIM, 14, False, "right")
        self.title = label(main, color=TEXT, size=24, bold=True)
        card = tk.Frame(main, bg=CARD)
        card.pack(fill="x", pady=px(15))
        self.versions = []
        for i, caption in enumerate(("Installata sul server", "Disponibile su GitHub")):
            card.columnconfigure(i, weight=1, uniform="version")
            cell = tk.Frame(card, bg=CARD)
            cell.grid(row=0, column=i, sticky="ew", padx=px(18), pady=px(13))
            label(cell, caption)
            self.versions.append(label(cell, "—", GOLD if i else TEXT, 22, True))
        self.detail = label(main, color=TEXT, size=16)
        self.detail.configure(height=3, anchor="nw")
        label(main, "Il download lascia aperto BL2. Il nuovo Monitor gestisce l’aggiornamento delle mod.")
        label(main, str(self.folder), DIM, 14)
        tk.Frame(main, bg=SOFT, height=1).pack(fill="x", pady=px(15))
        auth = tk.Frame(main, bg=BG)
        auth.pack(fill="x")
        self.auth = button(auth, "Usa token temporaneo", self.toggle_token, "left")
        self.hint = label(auth, "   Accesso con GitHub CLI", side="left")
        self.credentials = tk.Frame(main, bg=BG)
        label(self.credentials, "Usa un token GitHub fine-grained limitato a calanchidiskelos/bl2-mod "
              "con Contents in sola lettura. Il token resta in memoria solo per questa operazione.")
        self.entry = tk.Entry(self.credentials, show="•", exportselection=False, relief="flat",
                              font=("Segoe UI", -px(16)), bg=CARD, fg=TEXT, insertbackground=GOLD,
                              disabledbackground=CARD, disabledforeground=DIM)
        self.entry.pack(fill="x", ipady=px(6), pady=(px(7), 0))
        self.entry.bind("<Return>", lambda event: self.start("check"))
        self.actions = tk.Frame(main, bg=BG)
        self.actions.pack(fill="x", pady=(px(18), 0))
        button(self.actions, "Chiudi", self.close, "left")
        self.open = button(self.actions, "Apri monitor", lambda: self.start("launch"))
        self.apply = button(self.actions, "Aggiorna", lambda: self.start("install"))
        self.verify = button(self.actions, "Verifica", lambda: self.start("check"))

    def controls(self):
        idle = not self.job and not self.closing
        state = self.offer.state if self.offer else ""
        self.verify.configure(state="normal" if idle else "disabled")
        self.auth.configure(state="normal" if idle else "disabled")
        self.entry.configure(state="normal" if idle and state != "new" else "disabled")
        for button, enabled in ((self.apply, state == "new"),
                                (self.open, state == "ready" and self.can_launch and not self.launched)):
            active = idle and enabled
            button.configure(state="normal" if active else "disabled",
                             bg=GOLD if active else SOFT, fg=BG if active else TEXT)

    def clear_token(self):
        self.entry.configure(state="normal")
        self.entry.delete(0, "end")

    def licenses(self):
        try:
            body = Path(__file__).with_name("licenses.txt").read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            body = "Licenze non disponibili. Verifica la copia di Updater-Server.exe."
        panel = tk.Toplevel(self.window)
        panel.title("Licenze e sorgenti")
        panel.transient(self.window)
        view = ScrolledText(panel, wrap="word", bg=CARD, fg=TEXT, padx=16, pady=16, font=("Segoe UI", 11))
        view.pack(fill="both", expand=True)
        view.insert("1.0", body)
        view.configure(state="disabled")
        panel.bind("<Escape>", lambda event: panel.destroy())
        view.focus_set()

    def toggle_token(self):
        if self.job or self.closing:
            return
        self.use_token = not self.use_token
        self.clear_token()
        self.offer = None
        if self.use_token:
            self.credentials.pack(before=self.actions, fill="x", pady=(10, 0))
            self.entry.focus_set()
        else:
            self.credentials.pack_forget()
        self.auth.configure(text="Torna a GitHub CLI" if self.use_token else "Usa token temporaneo")
        self.hint.configure(text="   Accesso temporaneo" if self.use_token else "   Accesso con GitHub CLI")
        self.title.configure(text="Verifica necessaria")
        self.detail.configure(text="Inserisci il token e premi Verifica." if self.use_token else
                              "Premi Verifica per usare il profilo di GitHub CLI.")
        self.controls()

    def start(self, job):
        if self.job or self.closing:
            return
        if job == "install" and (not self.offer or self.offer.state != "new"):
            return
        if job == "launch" and (self.launched or not self.can_launch or not self.offer
                               or self.offer.state != "ready"):
            return
        token = self.entry.get().strip() if self.use_token and job != "launch" else ""
        if self.use_token and not token and job != "launch":
            self.detail.configure(text="Inserisci il token oppure torna a GitHub CLI.")
            return
        if job == "check":
            self.offer = None
            if not self.use_token:
                self.hint.configure(text="   Accesso con GitHub CLI")
            for item in self.versions:
                item.configure(text="—")
        self.job, self.can_launch = job, False
        self.title.configure(text=_STATUS[job][0])
        self.detail.configure(text=_STATUS[job][1])
        self.controls()
        Thread(target=_worker, args=(self.folder, job, self.offer, token, self.responses),
               daemon=job == "check").start()
        self.window.after(80, self.receive)

    def receive(self):
        try:
            result, error = self.responses.get_nowait()
        except Empty:
            self.window.after(80, self.receive)
            return
        job, self.job, self.offer = self.job, "", result
        if not result or result.state != "new":
            self.clear_token()
        if self.closing:
            self.window.destroy()
            return
        if error:
            self.title.configure(text="Operazione non riuscita")
            self.detail.configure(text=error)
            if not self.use_token and job != "launch":
                self.hint.configure(text="   Alternativa se GitHub CLI non è disponibile")
        else:
            self.versions[0].configure(text=result.current or "Non installata")
            self.versions[1].configure(text=result.version)
            title, detail = _STATUS[result.state]
            if job == "install":
                self.launched = False
            if job == "launch" or self.launched and result.state == "ready":
                self.launched = True
                title, detail = "Monitor avviato", "Gestisci la partita dalla finestra di BL2 Mod Server."
            elif result.state == "ready" and not self.launched:
                # Never turn the update click into a launch, even on a double click.
                self.window.after(750, lambda: self.enable_launch(result))
            elif result.state == "new" and not result.current:
                title, detail = "Monitor da installare", ("Premi Aggiorna per installare il monitor in questa "
                                                          "cartella. Puoi tenere aperto BL2 durante il download.")
            self.title.configure(text=title)
            self.detail.configure(text=detail)
        self.controls()

    def enable_launch(self, verified):
        if self.offer is verified and not self.job and not self.closing and not self.launched:
            self.can_launch = True
            self.controls()

    def close(self):
        self.clear_token()
        self.closing = True
        if self.job in ("install", "launch"):
            self.detail.configure(text="Chiusura al termine dell’operazione…")
            self.controls()
        else:
            self.window.destroy()


def main(args=None):
    args = sys.argv[1:] if args is None else args
    if args == ["--check"]:
        try:
            import http.client
            import ssl
            offer = updates.check(directory())
            print(json.dumps(dict(installata=offer.current, github=offer.version, stato=offer.state)))
        except Exception:
            print(json.dumps(dict(errore=_ERROR)))
            return 1
        return 0
    if args:
        return 2
    if os.name == "nt":
        ctypes.windll.user32.SetProcessDPIAware()
    window = tk.Tk()
    ServerUpdater(window, directory())
    window.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
