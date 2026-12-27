# BL2 Indipendente 0.1.0

Versione sperimentale per Windows x64 e Borderlands 2 su Steam, build 9218157. Il programma gira fuori da BL2. Usa le nostre regole C++ e il nostro codice Python per Windows, senza Willow2, UnrealSDK o pyunrealsdk. Non installa file nel gioco.

## Controllo dell’host

Estrai tutto lo ZIP, apri una partita sull’host e avvia **Analizza.cmd**. Questa modalità di sola lettura può convivere con il Monitor. Legge una volta giocatori, squadre, ping e le 16 righe della tabella dei danni. Non invia dati in rete. Durante un caricamento attendi che il personaggio sia di nuovo a piedi e riprova.

Il piano prevede nemici e bottino ×2 con qualsiasi numero di giocatori, host in squadra 2 e fino a quattro ospiti in squadra 0. A sei, un ospite è con l’host. La verifica confronta squadre e regole dei danni. I moltiplicatori e le soglie di rarità mostrati sono previsioni. La console non misura gli oggetti caduti e non vede lo schermo degli ospiti.

Da PowerShell nella cartella estratta puoi simulare da una a sei persone senza avviare BL2. Puoi anche leggere il risultato del controllo in JSON.

```powershell
.\python\python.exe -I -B -S -X utf8 -m independent --replay 6
.\python\python.exe -I -B -S -X utf8 -m independent --check --json
```

Il codice di uscita 0 indica esito positivo, 1 una differenza dal piano e 2 un errore. L’opzione `--game` accetta la cartella Steam del gioco.

## Partita senza SDK

Solo su un host di prova privo del loader e delle cartelle delle altre mod, con il Monitor fermo. Il programma rifiuta l’avvio concorrente e non rimuove l’installazione esistente. Serve una partita di rete caricata da host, da uno a quattro partecipanti. Avvia solo i moduli desiderati.

```powershell
.\python\python.exe -I -B -S -X utf8 -m independent --run enemies loot collect
```

- `enemies` raddoppia i gruppi ordinari compatibili.
- `loot` raddoppia le estrazioni compatibili e applica i filtri delle tabelle riconosciute. Non include i bonus del singolo evento di morte.
- `collect` usa la raccolta esterna delle risorse dell’host.
- `gate` abilita il raduno con un solo partecipante nei punti riconosciuti. Richiede almeno un ospite.

Il programma controlla il backup dei salvataggi prima dell’attivazione. Lascialo aperto e premi **Ctrl+C** per richiedere il ripristino. Se cambia sessione o perde la verifica dell’host, interrompe i moduli. Se segnala un ripristino incompleto, riavvia BL2. Le modifiche alle regole sono temporanee. I normali progressi ottenuti durante la partita possono essere salvati dal gioco.

La modalità attiva è sperimentale. Il Monitor continua a usare il runtime precedente per l’avvio automatico, i posti extra, i comandi chat, il teleport, le funzioni condivise e gli altri eventi in gioco. Non attivare i due sistemi nella stessa partita.

## Compilazione

Da una copia dei sorgenti, con Python 3.12 o successivo e Zig 0.15.2 per Windows, compila le due DLL e usa gli stessi file desktop verificati della release Server 0.8.42. Le DLL si caricano nel programma esterno. Il pacchetto non contiene il runtime del gioco.

```powershell
python native/build.py ../zig15/zig.exe ../native-build
python native/package.py --python ../build-042b/python --licenses ../final-042b/app/licenses.txt --native ../native-build --output ../BL2-Indipendente-0.1.0.zip
```

Il pacchetto e la console verificano l’hash SHA-256 delle DLL. Dopo una modifica a `core.cpp` verifica le nuove compilazioni e aggiorna entrambe le liste di hash. Imposta `BL2_CORE_TEST_DIR` sulla cartella di compilazione per eseguire anche i test con la DLL reale.
