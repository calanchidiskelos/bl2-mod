# BL2 Mod SDK · API 1

L’archivio `bl2_mod.zip` contiene il codice di gioco del server e della console. Le mod integrate ricevono eventi e servizi per gli oggetti. Il pacchetto portatile non include il caricatore di BL2. Non esegue script trovati in altre cartelle o ricevuti dagli ospiti.

## Osservare l’host da un programma esterno

Con la console estratta su Windows x64, apri PowerShell nella cartella della console. Il seguente esempio effettua una sola lettura della partita. Non servono file aggiuntivi sul PC degli ospiti.

```powershell
@'
import independent
feed = independent.host_feed()
try:
    feed.on_change("esempio", lambda prima, ora: print(ora.players, ora.guest_teams))
    feed.poll()
finally:
    feed.close()
'@ | .\python\python.exe -I -B -S -X utf8 -
```

`feed.poll()` legge il gruppo solo su richiesta. Il primo evento contiene `None` e il gruppo osservato. Seguono le coppie di valori precedenti e nuovi quando cambiano numero di giocatori, distribuzione delle squadre, capienza o esito dei controlli. I dati sono immutabili. Non includono nomi, indirizzi, ping o messaggi. Una variazione molto breve fra due letture può sfuggire. Un errore di lettura interrompe la serie. Con `Gruppo.cmd` la cadenza è di cinque secondi.

## Sviluppare e provare un gestore

`independent.sdk()` verifica l’archivio e restituisce l’API Python. Per una prova senza BL2 si possono costruire dati locali.

```python
import independent
api = independent.sdk()
events = api.Events()
try:
    def limite(oggetto, valore):
        if valore > 6:
            return api.BLOCK
    events.listen("esempio.posti", api.Phase.PRE, "limite", limite)
    assert events.replay("esempio.posti", api.Phase.PRE, None, 6) is None
    assert events.replay("esempio.posti", api.Phase.PRE, None, 7) is api.BLOCK
finally:
    events.close()
```

Ogni registrazione ha un nome, una fase e un identificativo. `PRE` precede la funzione, `POST` la segue quando viene eseguita e `POST_UNCONDITIONAL` serve alla pulizia anche se un altro gestore blocca l’operazione. Un gestore restituisce `None` per proseguire, `BLOCK` per annullare o `(BLOCK, risultato)` per sostituire il risultato. La simulazione è disabilitata sulle sessioni collegate al gioco.

## Collegamento in gioco

Il lanciatore del server verifica l’archivio prima di avviare `bl2_mod.start(driver)`. La sessione accetta solo il processo locale BL2 Steam supportato a 32 bit. Il driver fornisce le seguenti operazioni.

- `watch(nome, fase, id, funzione)` e `forget(nome, fase, id)` per registrare e ritirare un evento. La funzione riceve oggetto e parametri in modo sincrono.
- `claim(nome, funzione)` e `release(nome)` per i comandi della console. Una registrazione rifiutata non assegna la proprietà del comando.
- `objects` è un’istanza di `GameObjects` che espone `find_object`, `find_class`, `find_enum`, `construct_object`, `make_struct` e `weak`. Le mod non devono mantenere oggetti di gioco fra fotogrammi senza un riferimento debole.
- `log` supporta `info`, `warning` ed `error`. Evitare dati personali, testo della chat e credenziali.

Il caricatore prepara i moduli sul proprio thread. Il primo fotogramma crea la sessione sul thread di gioco, dove si svolgono registrazione, consegna, accesso agli oggetti e chiusura normale. Se l’interprete termina su un thread diverso vengono fermate solo le attività in background. La chiusura disattiva anche i riferimenti a callback rimasti nel driver e libera le registrazioni in ordine inverso. L’avvio del Monitor conserva il profilo configurato dal progetto.

L’adattatore di compatibilità si trova in `app/ingame/bootstrap.py` nel repository. Usa ancora UnrealSDK per i riferimenti agli attori e gli eventi sincroni di BL2. Il lettore esterno non può bloccare un messaggio prima della consegna o intervenire esattamente durante la morte di un nemico. L’esito positivo di `Verifica.cmd` conferma la prova simulata e le regole native. Non certifica una partita online.
