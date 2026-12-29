"""Translate local monitor events into a small set of anonymous Italian notices."""
import re
from time import monotonic


_HEADER = "BL2 Mod Server\n"
_LOAD_WARNING = ("Sovraccarico persistente dell’host per almeno 30 secondi. "
                 "Controlla gli scatti in Prestazioni.")
_LOAD_CLEAR = "Fluidità dell’host tornata stabile da almeno 30 secondi."
_LOAD_COOLDOWN = 300.
_RESTORED = "Mod ripristinate dopo il cambio mappa. "
_IN_GAME = re.compile(r"(Solo l’host|[2-6] giocatori) in partita\. (.+?)(?: Compagno più lontano a [0-9]+ unità\.)?")
_SOLO = "Mod attive. Raduno e viaggio con E in attesa di ospiti."
_GROUP = "Mod del gruppo attive."
_CHECK = "Controlla in F8 • "
_BACKUP = "Backup periodico non riuscito"
_MODS = ("Host permanente", "Quinto posto", "Nemici e bottino", "Missioni in dialogo", "Salta dialoghi",
         "Teleport per tutti", "Viaggio con E", "Raduno", "Nemici e bottino (parziale)", "Nemici e bottino (in attesa)",
         "Gruppi di nemici", "Bottino extra", "Rilascio standard", "Raccolta automatica", "Deathtrap")

# Only these exact startup prompts can generate an alert. In particular, keep the
# pairing prompt (which includes save details) and manual verification silent.
_MENU_WAIT = "Attendo il menu principale con Continua disponibile."
_NETWORK_NOTICE = "Profilo in attesa. Verifica «Solo amici online» nelle opzioni di rete di BL2 sul server."
_ONLINE_NOTICE = "Profilo in attesa. Verifica «Solo amici online» o «Pubblica online» nelle opzioni di rete di BL2 sul server."
_SAVE_NOTICE = "Profilo in attesa. Verifica il salvataggio del personaggio abbinato al server."
_F8_NOTICE = "Profilo in attesa. Chiudi il pannello F8 sul server per completare l’attivazione."
_STARTUP = {
    _MENU_WAIT: "BL2 attende il menu principale da due minuti. Se vedi «Premi qualsiasi tasto», premi Invio. Verifica che «Continua» sia disponibile.",
    "Schermata del titolo. Attendo «Premi qualsiasi tasto».":
        "BL2 è fermo al titolo. Controlla se ci sono avvisi e premi Invio solo su «Premi qualsiasi tasto».",
    "Partita avviata a mano. Per l’avvio automatico torna al menu principale con Salva ed esci.":
        "Avvio manuale rilevato. Il profilo automatico non è attivo. Controlla F8 sul server.",
    "Partita avviata a mano. Modalità Solo amici online non verificata. Controlla la rete in BL2.": _NETWORK_NOTICE,
    "Avvio sospeso. Scegli «Solo amici online» in Opzioni di rete → Modalità rete.": _NETWORK_NOTICE,
    "Partita avviata a mano. Modalità online non verificata. Controlla la rete in BL2.": _ONLINE_NOTICE,
    "Avvio sospeso. Scegli «Solo amici online» o «Pubblica online» in Opzioni di rete → Modalità rete.": _ONLINE_NOTICE,
    "Continua non rilevato. Riapri il menu principale di BL2 con un personaggio salvato.":
        "«Continua» non disponibile. Riapri il menu principale di BL2 con il personaggio abbinato.",
    "Seleziona un personaggio già salvato nel menu di BL2.": _SAVE_NOTICE,
    "Seleziona in BL2 il personaggio e la partita abbinati al server.": _SAVE_NOTICE,
    "Seleziona in BL2 il salvataggio del personaggio abbinato al server.": _SAVE_NOTICE,
    "Conferma la difficoltà nel gioco.": "Profilo in attesa. Controlla la richiesta di difficoltà in BL2 sul server.",
    "Chiudi i dialoghi e torna al menu principale di BL2.":
        "Avvio in attesa. Controlla le finestre aperte nel menu principale di BL2 sul server.",
    "Chiudi F8 per proseguire.": _F8_NOTICE,
    "Chiudi F8 per completare il profilo.": _F8_NOTICE,
    "Chiudi i menu e attendi la fine del caricamento per completare il profilo.":
        "Profilo in attesa. Verifica il caricamento e chiudi i menu di BL2 sul server.",
    "Attendo che l’host sia in mappa e a piedi.":
        "Profilo in attesa. Verifica che il personaggio dell’host sia in mappa e a piedi.",
}

_LINK = {
    "BL2 non risponde al monitor. Verifica il gioco.",
    "Dati del monitor non validi. Verifica la cartella Server.",
    "Verifica le cartelle di Steam e BL2 Mod e i permessi di accesso.",
}
# Exact monitor states only. A partial mod warning before a suspension does
# not identify which module, if any, failed to restore its original values.
_ROLLBACK = "Ripristino non confermato. Controlla il registro di F8 prima di riprovare."
_ROLLBACK_ACTION = ("Sul server controlla «Resoconto delle mod» in F8 → 5 → 2 → 2. "
                    "Prima di riattivare le mod, salva, chiudi BL2 e usa «Avvia host» nel monitor.")
_ROLLBACK_MODULES = ("Gruppi di nemici", "Bottino extra", "Rilascio standard", "Raccolta automatica",
                     "Raduno", "Quinto posto", "Viaggio con E", "Deathtrap")
_SUSPENDED = {
    "Sessione cambiata. Profilo sospeso fino al prossimo avvio.":
        "Il monitor non riconosce più la sessione dell’host. Al prossimo avvio usa «Avvia host».",
    "Menu di BL2 non disponibile. Profilo sospeso.":
        "Menu di BL2 non disponibile. Verifica nel monitor che BL2 Mod sia installato e aggiornato.",
    "Caricamento non confermato. Profilo sospeso. Verifica BL2.":
        "Caricamento non confermato. Controlla se BL2 attende una scelta sul server.",
    "Attivazione non confermata. Controlla il registro di F8.":
        "Attivazione non confermata. Sul server controlla «Ultime operazioni» in F8 → 5 → 2 → 3.",
    _ROLLBACK: "Ripristino non confermato. " + _ROLLBACK_ACTION,
    **{_ROLLBACK + " Modulo coinvolto • " + label:
       f"Ripristino non confermato per «{label}». " + _ROLLBACK_ACTION for label in _ROLLBACK_MODULES},
    "Host permanente non attivo. Controlla il backup e il registro in F8.":
        "Host permanente non attivo. Controlla il backup del salvataggio e «Ultime operazioni» in F8 → 5 → 2 → 3.",
    "Menu di BL2 non riconosciuto. Avvio automatico sospeso.":
        "Menu di BL2 non riconosciuto. Controlla le finestre aperte sul server e la voce «Continua».",
    "Continua non confermato. Verifica il menu sul server.":
        "BL2 non ha confermato «Continua». Verifica il menu principale sul server.",
    "Personaggio o partita diversi da quelli scelti per il server.":
        "Il salvataggio selezionato è cambiato. Verifica il personaggio e la modalità di gioco sul server.",
}
_LOADING = {
    "Continua richiesto. Attendo il caricamento della mappa.",
    "Attendo la partita. Verifica eventuali richieste di BL2 sul server.",
    "Caricamento della mappa in corso.",
    "Livello della mappa non riconosciuto. Mod automatiche in attesa.",
    "Attendo la conferma del personaggio caricato. Verifica il salvataggio in BL2.",
    "Partita in transizione. Attendo la fine del salvataggio o del viaggio.",
    "Verifico la nuova mappa prima di ripristinare il profilo.",
    "Attendo i dati della partita. Verifica la mappa in BL2.",
    "Attendo BL2.",
}
_PROBLEMS = {
    "mods": (20, "Alcune mod sono spente o incomplete. Controlla F8 sul server."),
    "backup": (20, _BACKUP+". Nuovo tentativo automatico. Controlla lo spazio libero sul server."),
    "suspended": (20, "Profilo automatico sospeso."),
    "link": (45, "Il monitor non riceve dati validi da BL2. Verifica il gioco sul server."),
    "loading": (120, "La partita è ancora in caricamento dopo due minuti. Controlla la finestra di BL2."),
}
_REQUEST = "Avvio di Borderlands 2 richiesto a Steam."
_RETRY = re.compile(r"Arresto anomalo di BL2 \(0x[0-9A-F]{8}\)\. Riavvio ([123])/3 tra (15|45|120) s\.")
_FROZEN = re.compile(r"Blocco confermato di BL2 \(5 minuti\)\. Riavvio ([123])/3 tra (15|45|120) s\.")
_UNKNOWN = re.compile(r"Uscita di BL2 non riconosciuta \(0x[0-9A-F]{8}\)\. Nessun riavvio\.")
_LIMIT = "Raggiunto il limite di riavvii. Controlla BL2."
_STOP = {
    "BL2 chiuso normalmente. Monitoraggio terminato.",
    "Monitoraggio interrotto. Nessun comando di chiusura inviato a BL2.",
}
_FAILED = {
    "Apri Steam con il profilo del server in questa sessione di Windows.",
    "Steam ha rifiutato l’avvio di BL2.",
    "BL2 non rilevato entro due minuti. Controlla la finestra di Steam.",
    "Controllo della sessione non riuscito. Nessun riavvio automatico.",
    "Impossibile verificare i file o i processi di Windows. Monitoraggio sospeso.",
    "Più copie di BL2 rilevate. Monitoraggio sospeso.",
    "Percorso o sessione Windows del processo inattesi. Monitoraggio sospeso.",
    "Processo terminato durante il controllo.",
    "BL2 risulta già aperto. Nessun avvio o collegamento alla partita esistente.",
    "Controlla il percorso locale del gioco e di Steam.",
    "Questa versione di BL2 non è supportata. Serve la build Steam 9218157.",
    "Installazione di Steam non trovata nel registro di Windows.",
}


def _state(message):
    """Return only closed categories and known labels. Never forward a raw message."""
    if message in _STARTUP:
        return ("menu" if message == _MENU_WAIT else "startup"), ()
    if message in _LINK:
        return "link", ()
    if message in _SUSPENDED:
        return "suspended", ()
    if message in _LOADING:
        return "loading", ()
    match = _IN_GAME.fullmatch(message.removeprefix(_RESTORED))
    if match:
        roster, status = match.groups()
        if status == (_SOLO if roster == "Solo l’host" else _GROUP):
            return "ready", ()
        if status.startswith(_CHECK):
            names = status[len(_CHECK):].split(", ")
            phase = "mods"
            if names[0] == _BACKUP:
                phase = "backup"
                names = names[1:]
            allowed = tuple(name for name in _MODS if name in names)
            if len(allowed) == len(names):
                return phase, allowed
    return "", ()


class Alerts:
    """One instance per monitor. Call status on every poll, even if the text is unchanged."""
    def __init__(self, clock=monotonic):
        self._clock = clock
        self.stop()

    def _reset_game(self, pid):
        self._pid = pid
        self._announced = self._map_notice = False
        self._phase, self._since = "", 0.
        self._warned = set()
        self._game_start = self._clock() if pid else 0.
        self._sample_end = self._sample_zone = None
        self._streak = 0
        self._overloaded = False
        self._next_alarm = 0.

    def stop(self) -> tuple[str, ...]:
        self._reset_game(None)
        self._ended = self._retry = self._requested = False
        return ()

    def session(self, pid) -> tuple[str, ...]:
        if pid is not None and (type(pid) is not int or not 0 < pid < 2**32):
            return ()
        if pid != self._pid:
            # on_ended precedes the exit code. Losing the PID alone is never a crash.
            self._ended = pid is None
            self._requested = False
            self._reset_game(pid)
        return ()

    def status(self, message) -> tuple[str, ...]:
        if self._pid is None:
            return ()
        if type(message) is not str or len(message) > 360 or not message.isprintable():
            message = ""
        phase, missing = _state(message)
        now = self._clock()
        if phase not in ("ready","mods","backup"):
            self._streak = 0
        if self._phase != phase:
            self._phase, self._since = phase, now
        elapsed = now - self._since
        notice = ""
        if phase in ("ready", "mods", "backup") and not self._announced:
            self._announced = True
            notice = "Partita ripresa dopo il riavvio automatico." if self._retry else "Partita avviata."
            self._retry = False
            if phase == "ready":
                self._warned.clear()
                notice += " Le mod previste sono attive."
        if phase == "ready":
            # A normal transition followed by a healthy roster is not proof
            # that the worker actually needed to restore any mod.
            marked = message.startswith(_RESTORED)
            if marked and not self._map_notice and not notice:
                notice = "Mod riattivate automaticamente dopo il cambio mappa."
                self._warned.clear()
            self._map_notice = marked
            if self._warned and elapsed >= 5:
                notice = "Partita operativa. Il monitor riceve i dati e le mod previste sono attive."
                if "backup" in self._warned:
                    notice += " Backup periodico verificato."
                self._warned.clear()
        elif phase == "mods" and "backup" in self._warned:
            # A verified retry need not coincide with repairs to unrelated mods.
            self._warned.remove("backup")
            notice = "Backup periodico verificato. Controlla le mod in F8 sul server."
        elif phase in ("menu", "startup") and not self._announced:
            # Give the title screen its own grace period. A chain of changing
            # prompts gets one alert until BL2 confirms a game or the PID changes.
            if "startup" not in self._warned and elapsed >= (120 if phase == "menu" else 20):
                self._warned.add("startup")
                notice = _STARTUP[message]
        elif phase in _PROBLEMS and phase not in self._warned:
            delay, text = _PROBLEMS[phase]
            if elapsed >= delay:
                self._warned.add(phase)
                if phase == "suspended":
                    text += " " + _SUSPENDED[message]
                notice = text + (" Verifica " + ", ".join(missing) + "." if missing else "")
        return (_HEADER + notice,) if notice else ()

    def performance(self, report) -> tuple[str, ...]:
        """Count fresh ten-second windows, never UI polls or worker delays."""
        if (not self._pid or self._phase not in ("ready","mods","backup")
                or type(report) is not dict):
            self._streak = 0
            return ()
        now = self._clock()
        end = report.get("end")
        if type(end) in (int,float) and end==self._sample_end:
            return ()  # The previous heartbeat can be visible until the next write.
        if (type(end) not in (int,float) or not self._game_start<=end<=now
                or now-end>12):
            self._streak = 0
            return ()
        if self._sample_end is not None and end<=self._sample_end:
            return ()
        zone,pressure,fps = report.get("zone"),report.get("pressure"),report.get("fps")
        slow,hitches = report.get("over33"),report.get("over50")
        pause = report.get("pause_ms")
        # A gap, a new level or a suspended observation breaks both series.
        # Only a real run of healthy frames can clear a previously sent warning.
        previous,self._sample_end = self._sample_end,end
        if (type(zone) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",zone)
                or type(pressure) is not int or not 0<=pressure<=2
                or type(fps) not in (float,int) or not 0<fps<=10000
                or type(slow) is not int or type(hitches) is not int or not 0<=hitches<=slow<=364
                or type(pause) not in (int,float) or pause!=0):
            self._streak = 0
            return ()
        if zone!=self._sample_zone or previous is None or not 9.999<=end-previous<=12:
            self._streak = 0
        self._sample_zone = zone
        if pressure==2 and (fps<50 or hitches>=3):
            self._streak = min(3,max(self._streak,0)+1)
            if self._streak==3 and not self._overloaded and now>=self._next_alarm:
                self._overloaded = True
                self._next_alarm = now+_LOAD_COOLDOWN
                return (_HEADER+_LOAD_WARNING,)
        elif pressure==0 and fps>=58 and slow<3:
            self._streak = max(-3,min(self._streak,0)-1)
            if self._streak==-3 and self._overloaded:
                self._overloaded = False
                return (_HEADER+_LOAD_CLEAR,)
        else:
            self._streak = 0
        return ()

    def log(self, message) -> tuple[str, ...]:
        if type(message) is not str or len(message) > 360:
            return ()
        if message in _STOP:
            return self.stop()
        if message == _REQUEST:
            self._requested = True
            return ()
        if self._ended:
            frozen = _FROZEN.fullmatch(message)
            match = frozen or _RETRY.fullmatch(message)
            if match:
                attempt, delay = map(int, match.groups())
                if delay == (15, 45, 120)[attempt - 1]:
                    self._retry, self._ended = True, False
                    cause = "BL2 non risponde da 5 minuti. " if frozen else "BL2 si è arrestato in modo anomalo. "
                    return (_HEADER + cause +
                            f"Tentativo di riavvio {attempt}/3 tra {delay} secondi.",)
            if message == _LIMIT:
                self.stop()
                return (_HEADER + "Nuovo arresto anomalo. Esauriti i tre riavvii. Controlla BL2 sul server.",)
            if _UNKNOWN.fullmatch(message):
                self.stop()
                return (_HEADER + "BL2 si è chiuso con esito sconosciuto. Nessun riavvio automatico.",)
        if message in _FAILED and (self._retry or self._requested or self._ended or self._pid):
            self.stop()
            return (_HEADER + "Il monitor si è fermato. Controlla BL2 e Steam sul server.",)
        return ()
