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
NATIVE = tuple(("bl2 "+key, "BL2 Mod | Invio | "+_UPDATED.get(key,hint)) for key,hint in _COMMANDS)
