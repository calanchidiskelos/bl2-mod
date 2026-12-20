# BL2 Mod

Pannello esterno per Borderlands 2 su Windows e Steam. La versione 0.3.2 include cinque mod, i comandi della sessione e l'installazione automatica di PythonSDK. Le modifiche in partita sono sperimentali.

| Mod | Funzione | Uso |
|---|---|---|
| [Bottino](mods/bottino/README.md) | Livello fisso, equipaggiamento casuale dal blu in su e raccolta automatica delle risorse | In singolo, con PythonSDK |
| [Nemici](mods/nemici/README.md) | Fino a ×3 nemici comuni, con rinforzi casuali facoltativi | In singolo, con PythonSDK |
| [Basta Uno](mods/basta-uno/README.md) | Un interruttore per tutti i punti di raduno riconosciuti | Host in cooperativa, con PythonSDK |
| [Deathtrap](mods/deathtrap/README.md) | Salute, danni base e velocità di volo della prossima evocazione o modifica persistente a gioco chiuso | In singolo, dal pannello |
| [Sblocco](mods/sblocco/README.md) | Passaggio stretto o tentativo di volo temporaneo per liberarsi dagli ostacoli | In singolo, dal pannello |

## Avvio rapido

1. Estrai la cartella completa e apri **Avvia BL2 Mod.cmd**. Il pannello richiede Python con Tkinter. Per installare PythonSDK nel gioco attiva **Impostazioni → Automazione dei file**.
2. Apri **Libreria mod**, scegli una mod e leggi la sua guida. In Bottino e Nemici seleziona **Abilita mod**, scegli le opzioni e premi **Salva impostazioni**. In Basta Uno basta confermare l'interruttore **Tutte le zone**.
3. Per le mod che richiedono PythonSDK controlla lo stato del componente nella scheda della mod. **Componente attivo** significa che il modulo risponde dal gioco. La preferenza salvata resta separata dallo stato del componente.

Bottino, Nemici e Basta Uno partono disattivate alla prima installazione. Il pannello può salvare le impostazioni anche se il gioco è chiuso o se manca PythonSDK. Dopo il primo caricamento del modulo, puoi cambiare i valori e disattivare la mod a gioco aperto. Chiudere il pannello lascia valide le preferenze salvate.

Se l'avviatore non trova Python, esegui `python -I -B app` dalla cartella del progetto. Usa Tab e Invio per i controlli, Esc per tornare indietro e F5 per aggiornare.

## Installazione automatica di PythonSDK

L'automazione è disattivata nelle copie nuove. **Se era già attiva, dopo l'aggiornamento resta attiva e comprende anche il download di PythonSDK.** Il pannello controlla la cartella Steam all'avvio, ai cambi di stato del gioco e con F5.

Se manca il caricatore, BL2 Mod cerca `componenti/willow2-sdk.zip`. Se manca anche lo ZIP, lo scarica dalla [release ufficiale di Willow2 Mod Manager 3.8](https://github.com/bl-sdk/willow2-mod-manager/releases/tag/v3.8) e lo conserva in `componenti`. Verifica dimensione e impronta SHA-256 prima di installare PythonSDK **solo a gioco chiuso**. Se stai giocando, lascia aperto il pannello e chiudi BL2 quando preferisci. Prima di riavviare il gioco controlla l'esito nel **Registro**. Premi F5 per riprovare.

L'automazione crea anche i moduli mancanti di Offline, Basta Uno, Bottino e Nemici dai sorgenti inclusi. Puoi usare **Crea componente** nella scheda della singola mod. Disattivare l'automazione lascia i file sul disco.

## Aggiornare Bottino alla versione 0.3.2 di BL2 Mod

Chiudi Borderlands 2, apri il pannello aggiornato e premi **F5** con l'automazione attiva. Il pannello aggiorna `bl2_mod_loot.sdkmod` solo se corrisponde all'originale delle versioni 0.3.0 o 0.3.1. Conserva le copie personalizzate e le preferenze. Controlla il **Registro** prima di riaprire il gioco. Per i dettagli leggi la [guida ai componenti](componenti/README.md).

La nuova versione di [Bottino](mods/bottino/README.md) include le armi fissate agli sportelli dei contenitori e aggiorna la raccolta automatica dell'eridio. Entrambe le modifiche attendono conferma in partita.

## Sessione

- **Senza menu** invia una richiesta di passaggio a Offline al componente PythonSDK dopo conferma. Serve una sessione locale verificabile con il gioco ancora in grado di elaborare comandi. L'effetto sul blocco «Creazione sessione online» richiede una prova reale.
- **Con menu** richiede la pausa accessibile in una partita in singolo. Premi Esc, eventualmente N, quindi torna al pannello. Conferma e torna a BL2 entro 20 secondi. Il pannello controlla la spunta nel menu 16:9 e usa i comandi di navigazione della finestra di BL2.
- La cronologia mostra gli ultimi eventi leggibili nel registro locale di Steam. Una riconnessione di Steam può precedere quella della sessione di gioco.

Nessuna procedura riavvia BL2 o cambia lo stato di Steam o della rete. La richiesta diretta resta valida per due secondi.

## Dati e verifiche

Le preferenze della finestra e la cartella manuale sono in `preferenze.local.json`. L'automazione vale per la singola copia del pannello. Bottino, Nemici e Basta Uno condividono le rispettive preferenze tra le copie dello stesso utente in `%LOCALAPPDATA%\BL2 Mod`. Il programma legge il manifest Steam e può stimare la mappa dai metadati dei file aperti o dal registro di WillowGame. Il rilevamento della mappa non indica la posizione dei compagni o lo stato del boss. **Registro** permette di salvare una diagnosi senza percorsi personali, PID, identificativi degli account o contenuto dei log.

I comandi esterni di Deathtrap e Sblocco richiedono la build Steam riconosciuta e una partita in singolo. Ripristina la modifica persistente di Deathtrap prima di giocare con altre persone. Le prove automatiche verificano le regole e i pacchetti su oggetti simulati. Serve ancora un collaudo di Bottino e Nemici in partita e di Basta Uno in cooperativa.

## Sviluppo

Il codice è in `app/`. Ogni mod ha un manifesto dati in `mods/`. Esegui i controlli dalla cartella principale con PowerShell.

```powershell
& '.\Avvia BL2 Mod.cmd' --check
python -I -B -m unittest discover -s tests
```

Non inserire nella repository log reali, salvataggi, pacchetti di gioco o file dell'installazione di Steam. Il progetto è indipendente e non ufficiale.
