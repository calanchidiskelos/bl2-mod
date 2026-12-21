"""ASCII-only WillowInput.ini entries shared by the installer and legacy panel."""

# Preserve the complete legacy set for recognizing installations we can migrate.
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

_UPDATED = {
    "aiuto": "Mostra i comandi della console",
    "farm on": "Attiva Nemici e bottino x3",
    "farm": "Mostra lo stato di Nemici e bottino",
    "deathtrap": "Mostra lo stato di Deathtrap",
    "loot": "Mostra dettagli e bottino",
}
# These descriptions also identify the first in-game release. Keep them
# independent from the current wording to recognize an entire old set.
PREVIOUS_NATIVE = tuple(("bl2 "+key, "BL2 Mod | Invio | "+_UPDATED.get(key,hint)) for key,hint in _COMMANDS)

RENAMED = {"bl2 basta on":"bl2 raduno on", "bl2 basta off":"bl2 raduno off"}
NATIVE = tuple(("bl2 "+key, "BL2 Mod | Invio | "+hint) for key,hint in (
    ("stato", "Mostra il tuo ruolo e le mod attive"),
    ("aiuto", "Elenca i comandi di BL2 Mod"),
    ("farm on", "Attiva nemici e bottino x3, fino a x6 in quattro"),
    ("farm off", "Ripristina i nemici e il bottino del gioco"),
    ("raduno on", "Attiva Raduno con un giocatore"),
    ("raduno off", "Disattiva Raduno con un giocatore"),
    ("loot", "Mostra i dettagli delle mod e i filtri del bottino"),
    ("farm", "Mostra lo stato della mod Nemici e bottino"),
    ("deathtrap", "Mostra lo stato e i valori di Deathtrap"),
    ("teleport", "Elenca le destinazioni nella mappa attuale"),
    ("missioni", "Apri le missioni secondarie e le opzioni di accettazione"),
    ("sblocco", "Apri Noclip e Passaggio stretto"),
    ("sessione", "Gestisci il cambio mappa e il viaggio con E"),
    ("registro", "Mostra le ultime azioni di BL2 Mod"),
))
