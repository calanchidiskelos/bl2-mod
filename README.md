# BL2 Mod 0.7.0

Menu interno sperimentale per **Borderlands 2 su Steam, Windows, build 9218157**. Il desktop serve per installare, verificare, aggiornare e rimuovere i file. Durante la partita basta avviare il gioco da Steam.

## Installazione

1. Chiudi BL2 e le eventuali finestre delle versioni precedenti. Estrai la cartella e apri **Avvia BL2 Mod.cmd**. L’installatore usa Python 3.12–3.14 a 64 bit con Tk. In alternativa esegui `python -I -B -X utf8 app`.
2. Al primo avvio, se richiesto, seleziona l’archivio originale di Willow2 3.8 presente sul PC. Il programma ne verifica l’impronta ed estrae solo i componenti del runtime indicati in `loader_files.py`. L’archivio di terzi va conservato per eventuali reinstallazioni. Non è distribuito con BL2 Mod.
3. Premi **Installa** o **Aggiorna**. Una volta verificata l’installazione chiudi l’installatore. Avvia il gioco da Steam e premi **F8**. Usa i pulsanti del gioco e premi Esc per tornare indietro. F8 chiude il menu.
4. Per aggiornare o rimuovere BL2 Mod, chiudi BL2 e riapri l’installatore. Il comando `"Avvia BL2 Mod.cmd" --check` esegue soltanto la verifica. In caso di conflitto il programma conserva i file non riconosciuti.

Il caricatore locale, UnrealSDK e Python vengono caricati nel processo del gioco. BL2 Mod fornisce il codice di avvio e il menu. Il gestore Willow2 e le altre mod dell’archivio rimangono esclusi. L’installazione usa i percorsi `Binaries\Win32`, `Binaries\Win32\Plugins` e `sdk_mods`. L’eseguibile e i pacchetti originali di BL2 restano invariati. Durante la partita le mod attive possono cambiare dati in memoria e influire sui progressi salvati dal gioco.

## Interruttori F8

Le mod partono **OFF**. La scritta ON/OFF indica lo stato corrente. Seleziona una voce per cambiarlo. In cooperativa solo l’host può attivare le modifiche. Prima di attivarle avvisa la squadra.

- **Nemici e bottino ×3** unisce aumento dei nemici comuni, varianti, estrazioni di equipaggiamento, filtro casuale dal blu in su e raccolta automatica delle risorse compatibili al contatto. Il profilo è fisso. Le vecchie preferenze del programma desktop vengono ignorate.
- **Basta Uno** consente a un giocatore di soddisfare i controlli di raduno riconosciuti. Richiede un host e almeno un compagno. Alcune porte ed eventi dipendono anche da altri requisiti di missione.
- **Deathtrap** porta a ×100 salute e danni dalla prossima evocazione. La velocità rimane normale. Serve Gaige nella squadra e il file originale di Deathtrap.

| Giocatori | Nemici nei gruppi compatibili | Estrazioni per tabella compatibile |
| --- | --- | --- |
| 1 | ×3 | 3 |
| 2 | ×4 | 4 |
| 3 | ×5 | 5 |
| 4 | ×6 | 6 |

La mod applica il moltiplicatore agli incontri comuni riconosciuti, anche misti con Badass. Esclude boss, unici e incontri di missione riconosciuti. Il gioco può limitare i nemici simultanei, gli spazi delle casse e le rarità disponibili al livello corrente. Aumentare sia i nemici sia le estrazioni può generare molto bottino e ridurre le prestazioni.

Le tabelle condivise modificate dall’host si applicano anche se il colpo finale è di un compagno. Il filtro copre i nuovi rilasci dalle tabelle riconosciute di nemici, casse, armadietti, cassonetti e mucchi di rifiuti. Protegge ricompense e rilasci di missione individuati. Gli oggetti lasciati dai giocatori, le armi già equipaggiate dai nemici e le tabelle sconosciute possono conservare la rarità originale. Non viene eliminato l’equipaggiamento già a terra o nello zaino. Per verificare la copertura apri **Altri comandi → Stato e registro → Dettagli e bottino**.

## Spostamenti

- Nella mappa del gioco evidenzia un rombo, un obiettivo di zona, una stazione, un’uscita o un Catch-A-Ride. Con il nome visibile premi **T** e conferma entro 15 secondi mantenendo la selezione. Deve esserci una sola corrispondenza con un punto di arrivo verificato.
- Da **F8 → Spostamenti → Teletrasporto** puoi anche scegliere dall’elenco, cercare le registrazioni ECHO o tornare alla partenza se disponibile. In cooperativa si sposta solo l’host. Il teletrasporto può saltare eventi o portarti vicino a ostacoli.
- **Sblocco** offre Noclip fino alla disattivazione o al cambio di personaggio e un passaggio stretto temporaneo. Premi F8 su terreno libero per fermare Noclip.
- **Sessione e cambio mappa** gestisce le uscite e l’opzione **Viaggio con E**. Il cambio di mappa sposta tutto il gruppo e può interrompere un menu aperto da un compagno. La precedente automazione desktop per passare offline resta fuori dal menu interno.

## Altri comandi

**Missioni secondarie** riunisce l’elenco, le voci ignote con il diario aperto e l’accettazione in dialogo. Per accettare serve una proposta aperta. **Disattiva tutto** interrompe le mod senza annullare missioni già accettate o oggetti raccolti. Prima di alcune operazioni viene creata una copia locale dell’ultimo salvataggio su disco in `%LOCALAPPDATA%\BL2 Mod\Backup\Salvataggi`.

Se usavi la configurazione F6 originale di BL2 Mod, l’installatore salva una copia di `WillowInput.ini` in `%LOCALAPPDATA%\BL2 Mod\Backup\Console` e aggiorna i suggerimenti per usare **Invio** nella console al posto di F7. Le configurazioni sconosciute restano invariate. F8 funziona indipendentemente da F6. Usa `bl2 aiuto` per l’elenco dei comandi e `bl2 loot` per il rapporto sul filtro. Evita la chat per questi comandi.

## Sviluppo

Esegui `python -B -I -X utf8 -m unittest discover -s tests` per i test e `python -B -I -X utf8 build_installer.py` per creare lo ZIP dell’installatore. I test simulano gli eventi di gioco, il cambio di ruolo e le operazioni sui file. Restano necessarie prove reali nel menu principale, in singolo e in cooperativa. I componenti dell’interfaccia desktop precedente sono conservati nei sorgenti per i test di regressione e restano fuori dal pacchetto.
