# BL2 Indipendente 0.3.0

La [release Server 0.10.14](https://github.com/calanchidiskelos/bl2-mod/releases/tag/server-v0.10.14) include **BL2-Indipendente-0.3.0.zip**. Questo componente ha una propria versione. La console sperimentale per Windows x64 e Borderlands 2 su Steam, build 9218157, gira fuori da BL2. Usa le nostre regole C++ e il nostro codice Python per Windows, senza Willow2, UnrealSDK o pyunrealsdk. Non installa file nel gioco.

## SDK e prove locali

**Verifica.cmd** controlla l’archivio delle mod, prova quattro eventi simulati e verifica le regole native per 15 combinazioni di gruppo e posizione dell’host. Puoi eseguirlo a gioco chiuso. **Funzioni.cmd** mostra i sei moduli, le due azioni, i due controlli e le dodici funzioni che richiedono il collegamento in gioco. La [guida per sviluppatori](SDK.md) descrive l’API 1. Nello ZIP apri direttamente `sdk/README.md` per consultarla anche senza rete.

## Collegamento ibrido del Monitor 0.10.14

Per usare il driver nativo sul server estrai il contenuto dello ZIP in `%LOCALAPPDATA%\Programs\BL2 Mod\Indipendente\0.3.0`. Il Monitor usa `native\x86\bl2_driver.dll` solo se l’impronta SHA-256 e la versione dell’interfaccia sono valide. L’adattatore UnrealSDK resta necessario per le chiamate del motore e l’accesso agli oggetti. Il percorso della console è facoltativo se la usi da sola.

**Collegamento.cmd** confronta il gruppo con il profilo di quattro ospiti e un host separato. Verifica in sola lettura le dichiarazioni delle funzioni previste e segnala quelle che non ha potuto confermare. Le classi non caricate, i metodi ereditati e le differenze fra versioni possono impedire la verifica. Per il risultato in JSON usa `--native-check --json`. Il codice di uscita riguarda lo stato del gruppo e l’esito della lettura. Non misura la consegna degli eventi di gioco.

Lo ZIP allegato conserva l’archivio di prova originale della console. Il Monitor carica dalla console il driver verificato e usa le mod della 0.10.14 fornite dal proprio eseguibile. Per aggiornare le mod usa **Updater-Server.exe**.

L’inventario offline aggiornato del server comprende 68 registrazioni su 58 eventi e il comando interno. Il server osserva `WeaponChanged`, `ServerPerformReload` e `TimeWeaponReload` per la ricarica e `PlayerBuyItem` per preservare le vendite. Per i distributori, oltre a `GenerateInventory` e `ResetInventory`, il server osserva `WillowInteractiveObject:UseObject` prima dell’uso e `WillowInteractiveObject:SetGameStage` prima e dopo l’assegnazione del livello. Il controllo finale di `SetGameStage` viene eseguito anche se la chiamata viene bloccata.

**Verifica.cmd** nello ZIP allegato esegue anche una prova del driver con 48 registrazioni, incluso il menu di avvio, e il comando `bl2`. I dati della prova sono simulati. Il registro del gioco conferma quali registrazioni siano accettate nella sessione reale.

## Controllo dell’host

Estrai tutto lo ZIP, apri una partita sull’host e avvia **Analizza.cmd**. Questa modalità di sola lettura può convivere con il Monitor. Legge una volta capienza locale, giocatori, squadre, ping e le 16 righe della tabella dei danni. **Gruppo.cmd** ripete la lettura ogni cinque secondi e mostra solo le variazioni del gruppo e delle regole. Puoi fermarlo con Ctrl+C. Non invia dati in rete. Durante un caricamento attendi che il personaggio sia di nuovo a piedi e riprova.

Il piano prevede nemici e bottino ×2 con qualsiasi numero di giocatori, host in squadra 2 e fino a quattro ospiti in squadra 0. Il quinto posto totale è riservato all’host, che viene spostato nella squadra separata. La verifica confronta squadre e regole dei danni. I moltiplicatori e le soglie di rarità mostrati sono previsioni. La console non misura gli oggetti caduti e non vede lo schermo degli ospiti.

Da PowerShell nella cartella estratta puoi simulare da una a cinque persone senza avviare BL2. Puoi anche leggere il risultato del controllo in JSON.

```powershell
.\python\python.exe -I -B -S -X utf8 -m independent --replay 5
.\python\python.exe -I -B -S -X utf8 -m independent --check --json
```

Il codice di uscita 0 indica esito positivo, 1 una differenza dal piano e 2 un errore. L’opzione `--game` accetta la cartella Steam del gioco.

## Partita senza UnrealSDK

Solo su un host di prova privo del loader e delle cartelle delle altre mod, con il Monitor fermo. Il programma rifiuta l’avvio concorrente e non rimuove l’installazione esistente. Serve una partita di rete caricata da host, da uno a quattro partecipanti. Avvia solo i moduli desiderati.

```powershell
.\python\python.exe -I -B -S -X utf8 -m independent --run enemies loot collect
```

- `enemies` raddoppia i gruppi ordinari compatibili.
- `loot` raddoppia le estrazioni compatibili e applica i filtri delle tabelle riconosciute. Non include i bonus del singolo evento di morte.
- `collect` usa la raccolta esterna delle risorse dell’host.
- `gate` abilita il raduno con un solo partecipante nei punti riconosciuti. Richiede almeno un ospite.
- `missions` accetta le missioni secondarie riconosciute quando apri la proposta con BL2 in primo piano. Le accettazioni restano nel diario.
- `deathtrap` richiede le opzioni `--robot SALUTE DANNO VOLO`. Salute e danno vanno da 1 a 100. Il volo è in decimi da 5 a 30. L’effetto parte dalla prossima evocazione.

Per una singola azione usa `--action teleport` per spostare l’host e, se disponibile, tornare con `back`. Con `--action exit` confermi il cambio mappa per il gruppo digitando `exit` e riportando BL2 in primo piano entro 15 secondi. Servono un ospite e un’uscita riconosciuta. Nessuna di queste due azioni viene avviata dal Monitor.

Il programma controlla il backup dei salvataggi prima dell’attivazione. Lascialo aperto e premi **Ctrl+C** per richiedere il ripristino. Se cambia sessione o perde la verifica dell’host, interrompe i moduli. Se segnala un ripristino incompleto, riavvia BL2. Le modifiche alle regole sono temporanee. I normali progressi ottenuti durante la partita possono essere salvati dal gioco.

La modalità attiva è sperimentale. Il Monitor richiede ancora il collegamento UnrealSDK per l’avvio automatico, i posti extra, i comandi chat, il teleport, le funzioni condivise e gli altri eventi in gioco. Non attivare i due sistemi nella stessa partita.

## Compilazione

Da una copia dei sorgenti, con Python 3.12 o successivo e Zig 0.15.2 per Windows, compila le due DLL per entrambe le architetture. La console carica le DLL x64. Il Monitor può usare il driver x86 in gioco. Per il pacchetto locale servono la cartella `python` con CPython 3.14.7 x64 e il file `app/licenses.txt` della build del Monitor 0.10.14. Nell’esempio si trovano in `../server`. Lo script ne controlla le impronte e genera l’archivio delle mod dai sorgenti correnti. Il pacchetto così ricostruito può differire dallo ZIP allegato. Nel pacchetto portatile manca il collegamento UnrealSDK.

```powershell
python native/build.py ../zig15/zig.exe ../native-build
python native/package.py --python ../server/python --licenses ../server/app/licenses.txt --native ../native-build --output ../BL2-Indipendente-0.3.0.zip
```

Il pacchetto e la console verificano l’hash SHA-256 delle DLL. Dopo una modifica alle librerie verifica gli hash delle nuove compilazioni. Il driver usa le impronte presenti in `app/ingame/driver.py`. Imposta `BL2_CORE_TEST_DIR` e `BL2_DRIVER_TEST_DIR` sulla cartella di compilazione per eseguire anche i test con la DLL reale.
