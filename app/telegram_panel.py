"""Telegram setup for the server monitor. The service owns I/O and credentials."""
import re
import secrets
from time import monotonic
import tkinter as tk
from tkinter import messagebox


BG, CARD, SOFT = "#10151d", "#192331", "#29394c"
TEXT, DIM, GOLD, GREEN = "#f4f7fc", "#b8c8db", "#ffcb58", "#69dfbd"
_WAIT = {"pair": "Cerco il comando nella chat privata…",
         "test": "Invio del messaggio di prova…", "forget": "Disattivazione delle notifiche…"}
_ERROR = "Operazione non riuscita. Controlla la configurazione e riprova."


class Panel:
    def __init__(self, root, service):
        self.root, self.service = root, service
        self.window = self.timer = self.pending = None
        self.job = self.code = ""
        self.deadline = 0.
        self.scale = max(.7, min(1.7, max(1, root.winfo_fpixels("1i") / 96),
                                 (root.winfo_screenwidth() - 40) / 620,
                                 (root.winfo_screenheight() - 100) / 610))

    def px(self, n):
        return round(n * self.scale)

    def show(self):
        if self.window is not None and self.window.winfo_exists():
            if self.enabled != self.service.enabled or self.problem != self.service.problem:
                self._draw()
            self.window.deiconify()
            self.window.lift()
            self.window.focus_set()
            return
        win = self.window = tk.Toplevel(self.root)
        win.title("BL2 Mod Server  ·  Telegram")
        win.configure(bg=BG)
        win.transient(self.root)
        win.resizable(False, False)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda event: self.close())
        self._draw()

    def _cancel_timer(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None

    def close(self):
        self._cancel_timer()
        if self.window is not None:
            self.window.destroy()
            self.window = None

    def _row(self, parent, gap=0, pad=0):
        row = tk.Frame(parent, bg=CARD if pad else parent["bg"], padx=self.px(pad), pady=self.px(pad))
        row.pack(fill="x", pady=(self.px(gap), 0))
        return row

    def _line(self, parent, text, size=16, color=DIM, bold=False, gap=0, side="top"):
        label = tk.Label(parent, text=text, bg=parent["bg"], fg=color, justify="left", anchor="w",
                         font=("Segoe UI", -self.px(size), "bold" if bold else "normal"),
                         wraplength=self.px(530), padx=0, pady=0)
        label.pack(side=side, fill="x", pady=(self.px(gap), 0))
        return label

    def _button(self, parent, text, command, primary=False, side="right"):
        control = tk.Button(parent, text=text, command=command, font=("Segoe UI", -self.px(15), "bold"),
                            bg=GOLD if primary else SOFT, fg=BG if primary else TEXT,
                            activebackground="#ffe1a1", activeforeground=BG, disabledforeground=DIM,
                            cursor="hand2", relief="flat", borderwidth=0, padx=self.px(14), pady=self.px(8))
        control.pack(side=side, padx=self.px(3))
        return control

    def _draw(self, message="", success=False):
        self._cancel_timer()
        win = self.window
        for item in win.winfo_children():
            item.destroy()
        self.enabled, self.problem = self.service.enabled, self.service.problem
        tk.Frame(win, width=self.px(610), height=self.px(3), bg=GOLD).pack(fill="x")
        main = tk.Frame(win, bg=BG, padx=self.px(22), pady=self.px(20))
        main.pack(fill="x")
        header = self._row(main)
        self._line(header, "BL2 MOD   /   SERVER", 15, GOLD, True, side="left")
        self._line(header, "Attive" if self.enabled else "Disattivate", 15,
                   GREEN if self.enabled else DIM, True, side="right")
        self._line(main, "Notifiche Telegram", 24, TEXT, True, 6)
        self._line(main, "Ricevi avvisi sull’avvio della partita, sui problemi e sui ripristini. "
                   "La chat non permette di controllare il server.", gap=6)
        if not self.job:
            if self.enabled:
                self.code = ""
                self._line(self._row(main, 15, 16), "Bot collegato alla chat privata", 17, GREEN, True)
            else:
                self._setup(main)
            self._line(main, "Il monitor salva il token in Gestione credenziali di Windows "
                       "per questo account dopo il collegamento.", 14, gap=12)

        self.notice = self._line(main, "", 15, gap=12)
        self.notice.configure(height=2, anchor="nw")
        if self.job:
            self.notice.configure(text=_WAIT[self.job], fg=GOLD)
        else:
            self._notice(message or self.problem, success)
        actions = self._row(main, 8)
        self._button(actions, "Chiudi", self.close, side="left")
        if self.job:
            return
        if self.enabled:
            self._button(actions, "Invia prova", lambda: self._submit("test"), True)
            self._button(actions, "Scollega", self._forget)
        else:
            self.pair_button = self._button(actions, "Collega e attiva", lambda: self._submit("pair"), True)
            self._countdown()
            self.token.focus_set()

    def _setup(self, main):
        form = self._row(main, 15, 15)
        self._line(form, "1. Incolla il token del tuo bot dedicato, ricevuto da @BotFather.", 15, TEXT, True)
        self.token = tk.Entry(form, show="•", exportselection=False, relief="flat", bg=BG, fg=TEXT,
                              insertbackground=GOLD, font=("Segoe UI", -self.px(16)))
        self.token.pack(fill="x", ipady=self.px(6), pady=(self.px(8), 0))
        self._line(form, "2. Invia questo comando nella chat privata del tuo bot.", 15, TEXT, True, 15)
        command = self._row(form, 8)
        self.copy = self._button(command, "Copia", self._copy)
        self.command = tk.Entry(command, state="readonly", readonlybackground=BG, fg=TEXT,
                                relief="flat", exportselection=False, font=("Consolas", -self.px(17)))
        self.command.pack(fill="x", expand=True, ipady=self.px(6))
        validity = self._row(form, 8)
        self._button(validity, "Nuovo codice", self._renew)
        self.remaining = self._line(validity, "", 15, side="left")
        if not self.code:
            self.code, self.deadline = secrets.token_hex(6), monotonic() + 600

    def _countdown(self):
        self.timer = None
        left = self.deadline - monotonic()
        if left <= 0:
            self.remaining.configure(text="Codice scaduto. Generane uno nuovo.", fg=GOLD)
            self.pair_button.configure(state="disabled", bg=SOFT)
            self.copy.configure(state="disabled")
            return
        minutes, seconds = divmod(int(left + .999), 60)
        if self.command.get() != "/start " + self.code:
            self.command.configure(state="normal")
            self.command.delete(0, "end")
            self.command.insert(0, "/start " + self.code)
            self.command.configure(state="readonly")
        self.remaining.configure(text=f"Codice valido ancora per {minutes}:{seconds:02d}", fg=DIM)
        self.timer = self.root.after(1000, self._countdown)

    def _renew(self):
        self._cancel_timer()
        self.code, self.deadline = secrets.token_hex(6), monotonic() + 600
        self.pair_button.configure(state="normal", bg=GOLD)
        self.copy.configure(state="normal")
        self._notice("Invia il nuovo comando nella chat privata del bot.")
        self._countdown()

    def _copy(self):
        if monotonic() >= self.deadline:
            self._notice("Codice scaduto. Premi Nuovo codice.")
            return
        try:
            self.window.clipboard_clear()
            self.window.clipboard_append("/start " + self.code)
            self._notice("Comando copiato. Invialo al bot, poi premi Collega e attiva.", True)
        except tk.TclError:
            self._notice("Seleziona il comando e copialo con Ctrl+C.")

    def _notice(self, message, success=False):
        # Never surface a bot credential, even if a service error contains an API URL.
        if re.search(r"\d+:[\w-]{15,}|api\.telegram\.org", message, re.I):
            message, success = _ERROR, False
        self.notice.configure(text=message, fg=GREEN if success else GOLD)

    def _forget(self):
        if messagebox.askokcancel("Scollega Telegram", "Disattivare gli avvisi e rimuovere le credenziali "
                                  "del bot da questo account Windows?", parent=self.window, default="cancel"):
            self._submit("forget")

    def _submit(self, job):
        if self.job or self.window is None:
            return
        if self.service.enabled != (job != "pair"):
            self._draw()
            return
        if job == "pair":
            if monotonic() >= self.deadline:
                self._notice("Codice scaduto. Premi Nuovo codice.")
                return
            token = self.token.get().strip()
            self.token.delete(0, "end")
            if not token:
                self._notice("Inserisci il token che hai ricevuto da @BotFather.")
                return
        self.job = job
        request = self.pending = object()
        self._draw()

        def done(success, message):
            if self.pending is not request:
                return
            self.pending, self.job = None, ""
            if self.service.enabled:
                self.code = ""
            if self.window is not None and self.window.winfo_exists():
                self._draw(message, success)

        try:
            if job == "pair":
                self.service.pair(token, self.code, done)
            elif job == "test":
                self.service.test(done)
            elif job == "forget":
                self.service.forget(done)
        except Exception:
            done(False, _ERROR)
