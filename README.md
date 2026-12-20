# BL2 Mod

Pannello esterno per Borderlands 2 su Windows e Steam. La versione 0.3.0 include cinque mod e i comandi della sessione. Le modifiche in partita sono sperimentali.

| Mod | Funzione | Uso |
|---|---|---|
| [Bottino](mods/bottino/README.md) | Livello fisso, equipaggiamento casuale dal blu in su e raccolta automatica delle risorse | In singolo, con PythonSDK |
| [Nemici](mods/nemici/README.md) | Fino a ×3 nemici comuni, con rinforzi casuali facoltativi | In singolo, con PythonSDK |
| [Basta Uno](mods/basta-uno/README.md) | Un interruttore per tutti i punti di raduno riconosciuti | Host in cooperativa, con PythonSDK |
| [Deathtrap](mods/deathtrap/README.md) | Salute, danni base e velocità di volo della prossima evocazione o modifica persistente a gioco chiuso | In singolo, dal pannello |
| [Sblocco](mods/sblocco/README.md) | Passaggio stretto o tentativo di volo temporaneo per liberarsi dagli ostacoli | In singolo, dal pannello |

## Avvio rapido

1. Estrai la cartella completa e apri **Avvia BL2 Mod.cmd**. Servono Python e Tkinter. Il pannello usa la libreria standard e non scarica file.
2. Apri **Libreria mod**, scegli una mod e leggi la sua guida. In Bottino e Nemici seleziona **Abilita mod**, scegli le opzioni e premi **Salva impostazioni**. In Basta Uno basta confermare l'interruttore **Tutte le zone**.
3. Per le mod che richiedono PythonSDK controlla lo stato del componente nella scheda della mod. **Componente attivo** significa che il modulo risponde dal gioco. La preferenza salvata resta separata dallo stato del componente.

Le tre nuove mod partono disattivate. Il pannello può salvare le impostazioni anche se il gioco è chiuso o se manca PythonSDK. Dopo il primo caricamento del modulo, puoi cambiare i valori e disattivare la mod a gioco aperto. Chiudere il pannello lascia valide le preferenze salvate.

Se l'avviatore non trova Python, esegui `python -I -B app` dalla cartella del progetto. Usa Tab e Invio per i controlli, Esc per tornare indietro e F5 per aggiornare.

## Componenti locali

**Impostazioni → Automazione dei file** controlla la cartella Steam all'avvio, ai cambi di stato del gioco e con F5. L'opzione è inizialmente disattivata nelle copie nuove. Prepara i moduli mancanti di Offline, Basta Uno, Bottino e Nemici dai sorgenti inclusi. Puoi anche usare **Crea componente** in una singola scheda. I file esistenti vengono conservati e le differenze segnalate.

Per usare il caricatore da un archivio locale leggi [Componenti](componenti/README.md). Il gioco carica i nuovi moduli all'avvio. Disattivare l'automazione interrompe i controlli automatici e lascia i file già presenti.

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
