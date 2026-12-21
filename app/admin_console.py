"""BL2 Mod commands for the native WillowConsole. No shell or script interpreter."""
from queue import Empty, Queue
from threading import Thread
from time import monotonic
import tkinter as tk

from controls import PACKS, VERSION
from deathtrap import PatchError
import solo_bl2 as live
import willow_console

# UE3 reads these entries from [Engine.Console]. ASCII keeps existing INI
# encodings intact. BL2 owns the edit line. F7 never simulates Enter.
_COMMANDS = (
    ("stato", "Stato della sessione e delle mod"),
    ("aiuto", "F7 legge il comando locale. Evita Invio in cooperativa"),
    ("farm on", "Attiva Nemici e bottino con i valori del pannello"),
    ("farm off", "Disattiva Nemici e bottino"),
    ("basta on", "Attiva Basta Uno per il gruppo"),
    ("basta off", "Disattiva Basta Uno"),
    ("loot", "Mostra le tabelle di bottino attive"),
    ("farm", "Apri le impostazioni di Nemici e bottino"),
    ("deathtrap", "Apri i controlli di Deathtrap"),
    ("teleport", "Apri le destinazioni del teletrasporto"),
    ("missioni", "Apri le missioni secondarie"),
    ("sblocco", "Apri i controlli di Noclip"),
    ("sessione", "Apri la gestione della sessione"),
    ("registro", "Apri il registro dei comandi"),
)
SUGGESTIONS = tuple(("bl2 "+key, "BL2 Mod | F7 | "+hint) for key,hint in _COMMANDS)
_VALID = frozenset(command for command,_ in SUGGESTIONS)
_PAGES = {"registro":2, "sessione":5, "sblocco":6, "teleport":8, "missioni":9}
_CHANGES = {"farm on", "farm off", "basta on", "basta off"}
_WAIT = "Apri F6, digita bl2 stato o bl2 aiuto e premi F7. Evita Invio."
_HELP = ("bl2 stato  ·  loot  ·  farm on/off  ·  basta on/off\n"
         "bl2 farm  ·  deathtrap  ·  teleport  ·  missioni\n"
         "bl2 sblocco  ·  sessione  ·  registro\n"
         "F7 esegue. Evita Invio. Esc cancella la riga.")


def _read(steam):
    """Only sample the native edit line for a physical F7 request."""
    pid = steam.get("pid")
    if not pid or steam.get("status")!="running" or steam.get("build")!="9218157":
        raise PatchError("Attendi Borderlands 2 su Steam.")
    with live._session(steam["folder"],serialize=False) as s:
        live._require(s.pid==pid and live.in_foreground(pid))
        line = willow_console.command(s,_VALID)
        if not line:
            raise PatchError(_WAIT)
        key = line[4:]
        token = None
        if key in _CHANGES:
            import auto_collect
            from engine import Engine
            player = live.authority(s)
            zone = Engine._loaded_zone(s,player)
            live._require(zone,"Attendi il caricamento della mappa e torna a piedi.")
            count = live.party_size(s,player)
            if key.startswith("basta ") and count < 2:
                raise PatchError("Basta Uno richiede un host e almeno un compagno.")
            token = (auto_collect._process(s),player,zone,count)
            live._require(willow_console.command(s,_VALID)==line)
        live._require(live.in_foreground(pid))
        return key,token


def _state(d):
    role = {"solo":"Singolo","host":"Host","guest":"Ospite"}.get(
        d.steam.get("role"),"Menu o caricamento")
    def flag(value):
        return "ON" if value else "OFF"
    return (f"{role}  ·  Steam {d.steam.get('build')}\n"
            f"Nemici e bottino {flag(d.engine.farm_active)}  ·  Basta Uno {flag(d.engine.gate_active)}\n"
            f"Automazione missioni {flag(d.engine.missions_active)}  ·  bl2 aiuto")


def _preview(key,choice,count):
    if key=="farm on":
        enemies = live.group_multiplier(choice.enemies,count)
        loot = live.group_multiplier(choice.loot,count)
        flags = [label for label,value in (("blu+",choice.randomize),("raccolta",choice.collect),
                 ("varianti",choice.variants and enemies>1)) if value]
        text = f"Nemici ×{enemies}  ·  Bottino ×{loot}  ·  Backup del salvataggio"
        if flags:
            text += "\n" + "  ·  ".join(flags)
    elif key=="basta on":
        text = "Basta Uno può lasciare i compagni dietro una porta chiusa."
    else:
        text = "Disattiva " + ("Nemici e bottino" if key=="farm off" else "Basta Uno")
    if count>1:
        text += f"\nEffetto sul gruppo di {count} giocatori."
    return text+"\nPremi ancora F7 entro 6 s per confermare."


class Notice:
    """Non-interactive result over windowed BL2. Never activate or type in BL2."""
    def __init__(self,overlay):
        self.overlay = overlay
        self.window = self.timer = None

    def hide(self):
        if self.timer:
            self.overlay.root.after_cancel(self.timer)
            self.timer = None
        if self.window:
            self.window.withdraw()

    def show(self,text):
        o = self.overlay
        self.hide()
        if not self.window:
            top = tk.Toplevel(o.root,bg="#ffc952",takefocus=False)
            top.withdraw()
            top.overrideredirect(True)
            top.attributes("-disabled",True,"-topmost",True)
            frame = tk.Frame(top,bg="#161c26",padx=16,pady=12)
            frame.pack(fill="both",expand=True,padx=(3,0))
            tk.Label(frame,text=f"BL2 Mod  {VERSION}     /     F6   CONSOLE",bg="#161c26",
                     fg="#ffcf63",font=("Segoe UI",10,"bold")).pack(anchor="w")
            self.body = tk.Label(frame,bg="#161c26",fg="#f2f6fc",justify="left",
                                 font=("Segoe UI",11))
            self.body.pack(anchor="w",pady=(4,0))
            self.window = top
        left,top,right,bottom = o._api.rect(o._game)
        self.body.configure(text=text[:420],wraplength=max(200,min(510,right-left-80)))
        self.window.update_idletasks()
        width,height = self.window.winfo_reqwidth(),self.window.winfo_reqheight()
        x,y = max(left+10,right-width-24),max(top+32,bottom-height-44)
        self.window.geometry(f"{width}x{height}+{x}+{y}")
        if not o._ready(o._game):
            return False
        self.window.deiconify()
        self.timer = o.root.after(6000,self.hide)
        return True


class Admin:
    """Tk owns confirmation, selection and feedback. Reads never block its event loop."""
    def __init__(self,overlay):
        self.overlay = overlay
        self.d = overlay.dashboard
        self.notice = Notice(overlay)
        self.generation = 0
        self.pending = self.reading = None

    def cancel(self):
        self.generation += 1
        self.pending = None
        self.notice.hide()

    def _active(self,pid):
        o = self.overlay
        return (o._pid==pid and self.d.steam.get("pid")==pid and not o._blocked()
                and o._game and o._ready(o._game))

    def _show(self,text):
        self.d.add("Console F6 · "+text.replace("\n","  ·  "))
        try:
            return self.notice.show(text)
        except (tk.TclError,OSError):
            return False

    def exit_key(self,pid):
        # The existing E worker checks the native state on its own handle.
        if self._active(pid):
            self.d.request_exit_key()

    def execute(self,pid):
        if self.reading is not None or not self._active(pid):
            return
        steam = self.d.steam.copy()
        revision = self.generation
        results = self.reading = Queue()
        def run():
            try:
                results.put((*_read(steam),""))
            except Exception as exc:
                results.put(("",None,str(exc) if isinstance(exc,PatchError) else _WAIT))
        def receive():
            try:
                key,token,error = results.get_nowait()
            except Empty:
                self.overlay.root.after(25,receive)
                return
            self.reading = None
            if revision!=self.generation or not self._active(pid):
                self.pending = None
                return
            if error:
                self.pending = None
                self._show(error)
                return
            self._dispatch(key,token,pid)
        Thread(target=run,daemon=True).start()
        self.overlay.root.after(25,receive)

    def _dispatch(self,key,token,pid):
        d,o = self.d,self.overlay
        pending,self.pending = self.pending,None
        if key=="stato":
            self._show(_state(d))
        elif key=="aiuto":
            self._show(_HELP)
        elif key=="loot":
            report = d.engine.report()
            self._show(report.farm.get("loot","Nessuna tabella di bottino attivata.")
                       if d.engine.farm_active else "Nemici e bottino disattivata.")
        elif key in _PAGES or key in ("farm","deathtrap"):
            self.cancel()
            o._open(o._game,True)
            if key in _PAGES:
                d.nav(_PAGES[key])
            else:
                pack = next((p for p in PACKS if p.kind==key),None)
                if pack:
                    d.choose_pack(pack)
        elif key in _CHANGES and token:
            farm,enable = key.startswith("farm "),key.endswith(" on")
            choice = d.farm_draft if farm and enable else None
            if (d.engine.farm_active if farm else d.engine.gate_active)==enable:
                self._show("Mod già attiva." if enable else "Mod già disattivata.")
                return
            ticket = key,token,choice
            now = monotonic()
            if not pending or pending[0]!=ticket or not 0.25 <= now-pending[1] <= 6:
                if self._show(_preview(key,choice,token[-1])):
                    self.pending = ticket,now
                return
            revision = self.generation
            def change(steam,argument):
                with d.engine._lock:
                    if (_read(steam)!=(key,token) or revision!=self.generation
                            or monotonic()-pending[1]>6 or not live.in_foreground(pid)):
                        raise PatchError("Conferma scaduta o partita cambiata. Riprova.")
                    return d.engine.farm(steam,argument) if farm else d.engine.gate(steam,argument)
            def done(report,error):
                if error:
                    d.add(error)
                if self._active(pid):
                    self._show(error or report.message or _state(d))
            self._show("Verifica di "+key+" in corso…")
            d._action("Console F6","",change,choice if farm else enable,complete=done)
