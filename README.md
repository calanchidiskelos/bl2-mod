# BL2 Mod

Pannello esterno per Borderlands 2 su Windows e Steam. La versione 0.2.2 include tre mod e la gestione della sessione. I controlli in partita sono sperimentali e riservati alla build Steam 9218157 riconosciuta e a sessioni con un solo giocatore. I comandi di gioco richiedono conferma.

| Mod | Funzione |
|---|---|
| [Deathtrap](mods/deathtrap/README.md) | Regola salute, danni base e velocità di volo. Scegli fra la prossima evocazione in singolo e una modifica persistente a gioco chiuso. |
| [Sblocco](mods/sblocco/README.md) | Riduce temporaneamente la larghezza del personaggio o tenta il volo senza blocco del mondo. Prova prima Passaggio stretto. |
| [Basta Uno](mods/basta-uno/README.md) | Simula i controlli cooperativi ed esporta prove testuali. Non modifica la partita. |

![Pannello di BL2 Mod con due opzioni di Basta Uno selezionate in simulazione](docs/pannello.png)

## Avvio rapido

1. Estrai tutta la cartella del progetto, se hai ricevuto uno ZIP.
2. Fai doppio clic su **Avvia BL2 Mod.cmd**. Puoi usarlo anche mentre Steam scarica il gioco.
3. In **Libreria mod** scegli una mod e premi **Apri**. Le azioni in partita richiedono una conferma. La finestra del gioco e il pannello restano separati.

Serve Python con Tkinter. Le prove sono state eseguite su Windows con Python 3.12 e 3.14. Il pannello usa la libreria standard e non scarica componenti. Solo la funzione **Sessione → Senza menu** richiede PythonSDK nel gioco.

Se Python si trova in una cartella diversa da quelle individuate dall’avviatore, dalla radice del progetto esegui `python -I -B app` con l’interprete già installato.

## Sessione e automazione locale

**Impostazioni → Automazione dei file Offline** verifica la cartella Steam all'avvio, quando cambia lo stato del gioco e con F5. La preferenza vale per la singola copia del pannello. Disattivarla interrompe i controlli automatici e lascia i file già presenti. L'opzione è inizialmente disattivata nelle copie nuove.

Il pannello crea `sdk_mods/bl2_mod_offline.sdkmod` dai propri sorgenti, solo se manca. La voce **Crea componente** esegue lo stesso controllo una volta. Per predisporre anche il caricatore da una copia locale vedi [Componenti](componenti/README.md). Il pannello preserva i file esistenti e segnala eventuali conflitti. Per caricare nuovi componenti serve un avvio successivo del gioco.

- **Senza menu** controlla che il modulo stia rispondendo. Dopo conferma passa un'unica richiesta di modalità Offline al controller locale del gioco. Non richiede di aprire la pausa. Funziona solo se il gioco sta ancora elaborando comandi ed è disponibile una sessione locale verificabile. Una richiesta ricevuta non garantisce il cambio di modalità. L'effetto sul blocco «Creazione sessione online» richiede una prova reale.
- **Con menu** è un'opzione separata. In una partita in singolo premi Esc, eventualmente N, quindi torna al pannello. Conferma e torna a BL2 entro 20 secondi. Il pannello controlla la spunta nel menu 16:9 e usa solo i comandi di navigazione della finestra di BL2. Questa procedura richiede che la pausa sia accessibile. Non viene eseguita come ripiego automatico.
- La cronologia mostra gli orari degli ultimi eventi leggibili dal registro locale di Steam. Una riconnessione di Steam non conferma il ripristino della sessione in BL2.

Nessuna delle due modalità riavvia BL2, cambia lo stato di Steam o disabilita la rete del PC. Il componente comunica col pannello tramite un piccolo spazio di memoria locale temporaneo. Le richieste scadono dopo due secondi e non possono contenere codice o comandi arbitrari.

## Cosa funziona

- **Libreria mod** trova le configurazioni locali in `mods/*/mod.json`. Le selezioni di ogni mod restano separate per la durata della sessione.
- **Controlli** mostra le opzioni della mod aperta. Per Deathtrap e Sblocco leggi prima la guida nella stessa finestra. Per Basta Uno puoi generare uno ZIP con prove testuali.
- **In zona** filtra gli incontri della mappa rilevata, inclusi quelli ancora da verificare. Puoi provare il filtro anche in singolo. Per esempio, a Southern Shelf compare la scheda di Capitan Flynt.
- **Prova gruppo** confronta il comportamento previsto quando devono essere presenti tutti i giocatori e quando ne basta uno.
- **Registro** mostra le osservazioni locali e permette di salvare una diagnosi JSON. Puoi importare un log del gioco anche senza avviare una partita.
- **Impostazioni** consente di scegliere manualmente la cartella di installazione, tornare al rilevamento Steam e tenere la finestra in primo piano.

Con il pannello attivo, usa Tab e Invio per i controlli, la rotellina o i tasti pagina per gli elenchi, Esc per tornare indietro e F5 per aggiornare. L'app non registra scorciatoie globali.

## Dati e limiti

BL2 Mod legge il manifest Steam dell’app 49520 ogni sette secondi. Il valore registrato da Steam può restare indietro rispetto al client. Con Deathtrap o Sblocco aperti, la modalità in partita consulta le proprietà di gioco pertinenti di Borderlands2.exe. I comandi di modifica usano solo i parametri previsti, dopo conferma. Non sono richiesti servizi, driver o DLL aggiuntive.

La modalità **A gioco chiuso** di Deathtrap aggiorna un solo pacchetto della Mechromante dopo averne salvato una copia locale. Ripristina la configurazione originale prima di passare a una sessione con altri giocatori. Gli effetti in gioco delle nuove regolazioni sono ancora da verificare.

Mentre il gioco è aperto il pannello chiede a Windows quali file di mappa `*_P.upk` sono in uso da Borderlands2.exe. Legge soltanto i metadati, senza aprire il contenuto dei pacchetti. Se la risposta è univoca, mostra la mappa. Il rilevamento non indica la posizione esatta del personaggio, la presenza dei compagni o lo stato del boss.

Il gioco può tenere aperti più livelli. **Ultima zona stimata** indica che il pannello ha rilevato accessi ravvicinati al pacchetto della mappa e ad almeno due file associati ancora in uso. Windows può ritardare l’aggiornamento degli orari di accesso, specialmente quando si torna su una mappa già visitata. Questa stima serve solo a filtrare l’elenco. Se i dati restano ambigui, il pannello attende.

Il controllo facoltativo usa [FileProcessIdsUsingFileInformation](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/wdm/ne-wdm-_file_information_class), una funzione di sistema che può non essere disponibile. In quel caso il pannello cerca l’ultima mappa indicata nei log di WillowGame. I log possono aggiornarsi in ritardo. Un log importato o un dato storico non attivano il filtro **In zona**.

Le preferenze della finestra e l’eventuale cartella manuale sono in `preferenze.local.json`. Il registro della sessione resta in memoria fino alla chiusura. La diagnosi salvata su richiesta omette i percorsi locali, il PID, gli identificativi degli account e il contenuto originale dei log.

## Sviluppo

Il codice comune è in `app/`. Ogni mod ha una cartella in `mods/` e un proprio manifesto JSON. Sono disponibili `party_gate`, `deathtrap` e `unstuck`. I manifesti sono dati e non possono caricare script.

Per verificare l’avvio senza aprire la finestra ed eseguire i test locali usa questi comandi da PowerShell nella cartella del progetto.

```powershell
& '.\Avvia BL2 Mod.cmd' --check
python -I -B -m unittest discover -s tests
```

Per una nuova prova, verifica prima in gioco la mappa, il punto di interazione e il messaggio visualizzato. I profili senza un controllo di gruppo identificato rimangono in **Da verificare**. Non inserire nella repository log reali, salvataggi, file di Steam o dati estratti dal gioco.

Il progetto è indipendente e non ufficiale.
