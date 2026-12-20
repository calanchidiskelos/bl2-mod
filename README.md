# BL2 Mod

Pannello esterno per Borderlands 2 su Windows e Steam. La versione 0.1.1 rileva il gioco, cerca di identificare la mappa caricata e permette di simulare modifiche in locale. **Gli interruttori non hanno ancora effetto sulla partita.**

![Pannello di BL2 Mod con due opzioni di Basta Uno selezionate in simulazione](docs/pannello.png)

## Avvio rapido

1. Estrai tutta la cartella del progetto, se hai ricevuto uno ZIP.
2. Fai doppio clic su **Avvia BL2 Mod.cmd**. Puoi usarlo anche mentre Steam scarica il gioco.
3. In **Libreria mod** apri [Basta Uno](mods/basta-uno/README.md). Dal pannello **Controlli** scegli una riga e prova la stessa situazione con l’interruttore spento e acceso.

Serve Python con Tkinter. Le prove sono state eseguite su Windows con Python 3.12 e 3.14. Il programma usa la libreria standard, senza installare pacchetti o scaricare componenti. Non richiede Wand, PythonSDK, OpenBLCMM né privilegi di amministratore.

Se Python si trova in una cartella diversa da quelle individuate dall’avviatore, dalla radice del progetto esegui `python -I -B app` con l’interprete già installato.

## Cosa funziona

- **Libreria mod** trova le configurazioni locali in `mods/*/mod.json`. Le selezioni di ogni mod restano separate per la durata della sessione.
- **Controlli** consente di selezionare le prove e di generare uno ZIP con file di testo sperimentali e valori di ripristino. Nessun comando viene eseguito automaticamente.
- **In zona** filtra gli incontri della mappa rilevata, inclusi quelli ancora da verificare. Puoi provare il filtro anche in singolo. Per esempio, a Southern Shelf compare la scheda di Capitan Flynt.
- **Prova gruppo** confronta il comportamento previsto quando devono essere presenti tutti i giocatori e quando ne basta uno.
- **Registro** mostra le osservazioni locali e permette di salvare una diagnosi JSON. Puoi importare un log del gioco anche senza avviare una partita.
- **Impostazioni** consente di scegliere manualmente la cartella di installazione, tornare al rilevamento Steam e tenere la finestra in primo piano.

Con il pannello attivo, usa Tab e Invio per i controlli, la rotellina o i tasti pagina per gli elenchi, Esc per tornare indietro e F5 per aggiornare. L'app non registra scorciatoie globali.

## Dati e limiti

BL2 Mod legge il manifest Steam dell’app 49520 ogni sette secondi. Il valore registrato da Steam può restare indietro rispetto al client. Il pannello rileva il processo Borderlands2.exe, senza leggere o scrivere la memoria del gioco.

Mentre il gioco è aperto il pannello chiede a Windows quali file di mappa `*_P.upk` sono in uso da Borderlands2.exe. Legge soltanto i metadati, senza aprire il contenuto dei pacchetti. Se la risposta è univoca, mostra la mappa. Il rilevamento non indica la posizione esatta del personaggio, la presenza dei compagni o lo stato del boss.

Il gioco può tenere aperti più livelli. **Ultima zona stimata** indica che il pannello ha rilevato accessi ravvicinati al pacchetto della mappa e ad almeno due file associati ancora in uso. Windows può ritardare l’aggiornamento degli orari di accesso, specialmente quando si torna su una mappa già visitata. Questa stima serve solo a filtrare l’elenco. Se i dati restano ambigui, il pannello attende.

Il controllo facoltativo usa [FileProcessIdsUsingFileInformation](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/wdm/ne-wdm-_file_information_class), una funzione di sistema che può non essere disponibile. In quel caso il pannello cerca l’ultima mappa indicata nei log di WillowGame. I log possono aggiornarsi in ritardo. Un log importato o un dato storico non attivano il filtro **In zona**.

Le preferenze della finestra e l’eventuale cartella manuale sono in `preferenze.local.json`. Il registro della sessione resta in memoria fino alla chiusura. La diagnosi salvata su richiesta omette i percorsi locali, il PID, gli identificativi degli account e il contenuto originale dei log.

## Sviluppo

Il codice comune è in `app/`. Ogni mod ha una cartella in `mods/` e un proprio manifesto JSON. La versione attuale supporta il tipo `party_gate`. I manifesti sono dati e non possono caricare script. Una futura meccanica diversa richiederà un gestore dedicato.

Per verificare l’avvio senza aprire la finestra ed eseguire i test locali usa questi comandi da PowerShell nella cartella del progetto.

```powershell
& '.\Avvia BL2 Mod.cmd' --check
python -I -B -m unittest discover -s tests
```

Per una nuova prova, verifica prima in gioco la mappa, il punto di interazione e il messaggio visualizzato. I profili senza un controllo di gruppo identificato rimangono in **Da verificare**. Non inserire nella repository log reali, salvataggi, file di Steam o dati estratti dal gioco.

Il progetto è indipendente e non ufficiale.
