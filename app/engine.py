"""One external BL2 session. Actions are opt-in and never loaded from settings."""
from dataclasses import dataclass
from queue import Queue, Empty
from threading import RLock, Thread
from tkinter import messagebox

import auto_collect
import den_scale
import gear_pools
import mob_observer
import mod_config
import party_gate
import save_backup
import solo_bl2 as live
from deathtrap import PatchError


@dataclass(frozen=True)
class FarmSettings:
    enemies: int = 3
    loot: int = 3
    randomize: bool = True
    variants: bool = True
    collect: bool = True

    def __post_init__(self):
        if any(type(x) is not int or x not in (1, 2, 3) for x in (self.enemies, self.loot)):
            raise ValueError("Scegli un moltiplicatore da ×1 a ×3.")
        if any(type(x) is not bool for x in (self.randomize, self.variants, self.collect)):
            raise ValueError("Selezione non valida.")


def read_farm():
    return mod_config.read("farm", FarmSettings)


def _backup():
    try:
        return save_backup.snapshot()
    except OSError as exc:
        raise OSError("Backup non disponibile. Controlla la cartella dei salvataggi e lo spazio libero.") from exc


@dataclass(frozen=True)
class Report:
    farm: dict
    gate: str
    info: str = ""
    travel: object = None
    message: str = ""


class Engine:
    """Coordinate mutually exclusive solo and host changes, including cleanup."""
    def __init__(self):
        from teleport import Navigator
        self.travel = Navigator()
        self._lock = RLock()
        self._mods = {"enemies": den_scale.DenScale(), "loot": gear_pools.GearPools(),
                      "collect": auto_collect.AutoCollect()}
        self._gate = party_gate.PartyGate()
        self._notes = {}
        self._gate_note = ""
        self._stats = ""

    @property
    def gate_active(self):
        return self._gate.active

    @property
    def farm_active(self):
        return any(m.active for m in self._mods.values())

    @property
    def active(self):
        return self.gate_active or self.farm_active

    def report(self, message="", travel=None):
        return Report(self._notes.copy(), self._gate_note, self._stats, travel, message)

    @staticmethod
    def _stop(mod):
        try:
            return mod.stop()
        except Exception:
            return "Ripristino non confermato. Riavvia BL2 prima della cooperativa."

    def _end_farm(self):
        for key, mod in reversed(tuple(self._mods.items())):
            if mod.active:
                self._notes[key] = self._stop(mod)
        return next((note for note in self._notes.values() if "Ripristino" in note),
                    "Nemici e bottino disattivata.")

    def farm(self, steam, choice):
        with self._lock:
            if choice is None:
                return self.report(self._end_farm())
            if type(choice) is not FarmSettings or self.active:
                raise PatchError("Disattiva prima la mod già in uso.")
            requests = {}
            if choice.enemies > 1:
                requests["enemies"] = (choice.enemies, choice.variants)
            if choice.loot > 1 or choice.randomize:
                requests["loot"] = (choice.loot, choice.randomize)
            if choice.collect:
                requests["collect"] = ()
            if not requests:
                raise PatchError("Scegli un aumento o attiva il filtro o la raccolta.")
            with live._session(steam.get("folder")) as session:
                if session.pid != steam.get("pid"):
                    raise PatchError("Partita cambiata. Premi F5.")
                session.player()
            backup = _backup()
            mod_config.write("farm", choice)
            self._notes = {}
            try:
                for key, args in requests.items():
                    mod = self._mods[key]
                    self._notes[key] = mod.start(steam, *args)
                    if "Ripristino" in self._notes[key]:
                        warning = self._notes[key]
                        self._end_farm()
                        return self.report(warning)
            except Exception:
                warning = self._end_farm()
                if "Ripristino" in warning:
                    raise PatchError(warning) from None
                raise
            if not self.farm_active:
                return self.report("Nessuna opzione attiva. Controlla i dettagli e riprova.")
            return self.report(backup)

    def gate(self, steam, enable):
        with self._lock:
            if enable and self.farm_active:
                raise PatchError("Disattiva Nemici e bottino prima di giocare in cooperativa.")
            self._gate_note = self._gate.start(steam) if enable else self._stop(self._gate)
            return self.report(self._gate_note)

    def poll(self, steam, observe=False, travel=False):
        with self._lock:
            notes = self._notes
            for key, mod in self._mods.items():
                if mod.active:
                    try:
                        notes[key] = mod.tick(steam)
                    except Exception:
                        notes[key] = self._stop(mod)
            if self.gate_active:
                try:
                    self._gate_note = self._gate.tick(steam)
                except Exception:
                    self._gate_note = self._stop(self._gate)
            if not steam.get("pid"):
                self._stats = ""
            elif observe:
                try:
                    with live._session(steam["folder"]) as s:
                        live._require(s.pid == steam["pid"])
                        _, _, world = s.player()
                        stats = mob_observer.observe(s, world)
                        self._stats = (f"Partita in singolo    ·    Personaggi IA caricati {stats.total}"
                                       f"    ·    Varianti comuni riconosciute {stats.common}")
                except live._ERRORS:
                    self._stats = "In attesa di una partita in singolo con personaggio a piedi."
            return self.report(travel=self.travel.inspect(steam) if travel else None)

    def jump(self, steam, point):
        with self._lock:
            if self.gate_active:
                raise PatchError("Teletrasporto disponibile solo in singolo.")
            if point is not None:
                _backup()
            msg = self.travel.move(steam, point)
            return self.report(msg, self.travel.inspect(steam))

    def stop(self):
        with self._lock:
            self._end_farm()
            if self.gate_active:
                self._gate_note = self._stop(self._gate)
            return self.report()


class EnginePanel:
    def init_engine(self):
        self.engine = Engine()
        self.action_pending = False
        self._actions = Queue()

    def engine_report(self, report):
        for key, note in report.farm.items():
            if note and self.farm_notes.get(key) != note:
                self.add(note)
        if report.gate and report.gate != self.gate_note:
            self.add(report.gate)
        self.farm_notes = report.farm
        self.farm_stats = report.info
        self.gate_note = report.gate
        if report.travel is not None:
            self.travel = report.travel
        if report.message and report.message != report.gate:
            self.add(report.message)

    def exit_app(self):
        if self.action_pending:
            self.closing = True
            return
        super().exit_app()

    def _action(self, title, prompt, func, argument):
        if self.action_pending or self.busy or self.escaping or self.confirming or self.closing:
            return
        self.confirming = True
        try:
            if prompt and not messagebox.askokcancel(title, prompt, parent=self.root, default="cancel"):
                return
        finally:
            self.confirming = False
        self.action_pending = True
        self.keyboard = None
        self.revision += 1
        context = self.steam.copy()
        self.draw()

        def run():
            try:
                report = func(context, argument)
                self._actions.put((report, ""))
            except Exception as exc:
                known = isinstance(exc, (ValueError, PatchError)) or (
                    isinstance(exc, OSError) and str(exc).startswith("Backup non disponibile."))
                error = str(exc) if known else "Operazione non confermata. Premi F5 e riprova."
                self._actions.put((self.engine.report(), error))

        Thread(target=run, daemon=False).start()
        self.after(90, self._receive_action)

    def _receive_action(self):
        try:
            report, error = self._actions.get_nowait()
        except Empty:
            self.after(90, self._receive_action)
            return
        self.action_pending = False
        self.engine_report(report)
        if self.closing:
            self.root.destroy()
            return
        if error:
            self.add(error)
            messagebox.showwarning("BL2 Mod", error, parent=self.root)
        elif report.message.startswith("Ripristino"):
            messagebox.showwarning("BL2 Mod", report.message, parent=self.root)
        elif report.message:
            if report.message.startswith("Backup"):
                self.farm_error = ""
                msg = "Backup verificato. Controlla l’esito di ogni opzione."
            else:
                msg = report.message
            self.tell(msg)
        self.draw()
        self.poll()

    def request_farm(self, choice):
        prompt = ""
        if choice is not None:
            flag = lambda x: "sì" if x else "no"
            prompt = (f"Nemici comuni ×{choice.enemies}  ·  Varianti casuali {flag(choice.variants)}\n"
                      f"Equipaggiamento ×{choice.loot}  ·  Dal blu in su {flag(choice.randomize)}\n"
                      f"Raccolta al contatto {flag(choice.collect)}\n\n"
                      "Il pannello crea una copia dell’ultimo salvataggio su disco. Le tabelle del bottino "
                      "possono essere condivise da più fonti. I risultati dipendono dalla mappa.\n\n"
                      "Prova in singolo. Prima della cooperativa disattiva la mod. Applicare ora?")
        self._action("Nemici e bottino", prompt, self.engine.farm, choice)

    def request_gate(self):
        enable = not self.engine.gate_active
        prompt = ("Se ospiti la partita, basterà un giocatore nei punti di raduno riconosciuti. "
                  "I compagni rimasti indietro potrebbero trovare una porta chiusa. Attivare Basta Uno?"
                  if enable else "")
        self._action("Basta Uno", prompt, self.engine.gate, enable)

    def request_travel(self, point):
        if self.page != 8 or not self.travel:
            return
        if point is None:
            if not self.travel.can_return:
                return
            prompt = "Tornare alla posizione iniziale in questa mappa?"
        else:
            if point not in self.travel.points or not point.allowed:
                return
            prompt = (f"{point.label} · {point.kind} · {point.distance} unità\n{point.reason}\n\n"
                      "Il terreno potrebbe essere ostruito e "
                      "saltare un passaggio può interrompere la missione. Il pannello salva una copia "
                      "dell’ultimo salvataggio su disco.\n\nSpostare il personaggio ora?")
        self._action("Teletrasporto sperimentale", prompt, self.engine.jump, point)
