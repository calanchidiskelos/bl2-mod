"""Shared labels, startup order and standalone capabilities. No game dependencies."""


# Keep "rank50" as the command ID for existing profiles and scripts.
RANK_BONUS_POINTS = 100
RANK_LABEL = f"Bonus Grado Duro +{RANK_BONUS_POINTS}%"


# The command line accepts the module and action IDs verbatim. Checks only
# observe a session. Bridge features need the in-game runtime.
_CATALOG = {
    "loot": ("Bottino extra", "module",
             "Raddoppia i tiri di equipaggiamento ed esclude le tabelle di missione riconosciute."),
    "collect": ("Raccolta automatica", "module",
                "Raccoglie al contatto munizioni, cure e valute accettate dal gioco."),
    "enemies": ("Gruppi di nemici", "module",
                "Applica il moltiplicatore ×2 e le varianti Badass ai gruppi compatibili."),
    "gate": ("Raduno con un giocatore", "module",
             "Con almeno un ospite, basta una persona nei punti di raduno riconosciuti."),
    "missions": ("Missioni in dialogo", "module",
                 "Accetta le secondarie riconosciute mentre BL2 è in primo piano."),
    "deathtrap": ("Deathtrap", "module",
                  "Imposta salute, danno e volo dalla prossima evocazione di Gaige."),
    "teleport": ("Teletrasporto dell’host", "action",
                 "Sposta l’host verso una destinazione verificata e consente il ritorno."),
    "exit": ("Cambio mappa del gruppo", "action",
             "Con almeno un ospite, avvia il viaggio dall’uscita mirata dopo conferma."),
    "lobby": ("Quinto posto", "check",
              "Controlla i cinque posti locali, con quattro ospiti e l’host separato."),
    "damage": ("Danni dei nemici", "check",
               "Controlla se le quattro regole dei danni coprono anche il quinto giocatore."),
    "hosting": ("Host permanente", "bridge",
                "Il profilo automatico e i backup periodici richiedono il Monitor con BL2 Mod in gioco."),
    "chat": ("Chat solo comandi", "bridge",
             "Il filtro dei messaggi richiede la gestione della chat in gioco."),
    "voice": ("Silenzia voce", "bridge",
              "Il silenziamento della chat vocale del gruppo richiede BL2 Mod in gioco."),
    "farm": ("Nemici e bottino", "bridge",
             "Per combinare le funzioni disponibili da console scegli loot, collect ed enemies."),
    "drops": ("Bottino in base alla salute", "bridge",
              "I tiri bonus alla morte dei nemici richiedono BL2 Mod in gioco."),
    "sharing": ("Risorse condivise", "bridge",
                "Raccolta a distanza, riserva e condivisione richiedono BL2 Mod in gioco."),
    "party_tp": ("Teleport per tutti", "bridge",
                 "I comandi !tp degli ospiti richiedono la gestione della chat sull’host."),
    "travel": ("Viaggio con E", "bridge",
               "Il viaggio automatico con E richiede BL2 Mod in gioco. Da console usa exit."),
    "rank": (RANK_LABEL, "bridge",
             f"Il Monitor aggiunge {RANK_BONUS_POINTS} punti percentuali ai bonus personali. F8 lo disattiva per la sessione."),
    "revival": ("Lotta per la vita", "bridge",
                "Il bonus di movimento e la rianimazione rapida richiedono BL2 Mod in gioco."),
    "dialogs": ("Salta dialoghi", "bridge",
                "Il salto dei dialoghi è disattivato all’avvio e si abilita in gioco."),
    "escape": ("Noclip e sblocco", "bridge",
               "Lo sblocco del personaggio si gestisce dal menu in gioco."),
}

# Apply the additive bonus only after the host is verified. Keep dialogue skipping manual.
_STARTUP = (("hosting", "hosting"), ("commands_only", "chat"), ("voice_muted", "voice"),
            ("fifth", "lobby"), ("farm", "farm"), ("missions", "missions"),
            ("party_tp", "party_tp"), ("rank50", "rank"), ("robot", "deathtrap"),
            ("exit_key", "travel"))


def server_plan(farm):
    """Build the ordered Monitor preset using the menu's own farm settings."""
    return {action: (_CATALOG[key][0], farm if action == "farm" else True)
            for action, key in _STARTUP}


def features() -> list[dict]:
    """Return fresh JSON-safe entries so callers cannot alter the preset."""
    return [dict(id=key, label=label, standalone=kind, description=description)
            for key, (label, kind, description) in _CATALOG.items()]
