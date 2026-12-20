# BL2 Mod 0.5.3

Gestore e pannello F8 per **Borderlands 2 su Steam, Windows, build 9218157**. Richiedono Python a 64 bit con Tk. Il modulo locale `bl2_sdk` usa la libreria standard. L’installazione non scarica PythonSDK, non sostituisce file del gioco e non carica codice nel processo di Borderlands 2.

## Avvio

1. Estrai la cartella e apri **Avvia BL2 Mod.cmd**. Il gestore cerca Python 3.12, 3.13 o 3.14 nelle cartelle standard. Per indicare un altro interprete esegui `python -I -B -X utf8 app` dalla cartella del gestore.
2. In **Gestore** premi **Installa** per copiare il pannello in `Borderlands 2\BL2 Mod`. Per gli aggiornamenti chiudi il pannello con la X, avvia il gestore della nuova versione e premi **Aggiorna**. Usa i file locali e conserva le copie personalizzate in caso di conflitto.
3. Avvia BL2 da Steam in finestra o senza bordi. Se lasci il gestore aperto con l’avvio automatico attivo, apre il pannello quando rileva il gioco. Puoi anche premere **Apri pannello**.
4. Con il gioco o il pannello in primo piano, premi **F8** per mostrare o nascondere i comandi. La X chiude il pannello. In **Libreria mod** controlla i valori, premi **Applica** e conferma. Nessuna mod si attiva all’avvio.

## Personaggi e cooperativa

Puoi ospitare la partita con **Axton, Maya, Salvador, Zer0, Gaige o Krieg**. La barra laterale indica il personaggio locale e il ruolo. La classe non decide chi può usare i comandi. Il programma controlla nuovamente la sessione prima di applicare le modifiche.

| Funzione | Singolo | Host con 1–3 compagni | Ospite |
| --- | --- | --- | --- |
| Nemici e bottino | Sì | Modifica gruppi e tabelle del mondo condiviso | Sola lettura |
| Basta Uno | Richiede un gruppo | Solo nei punti di raduno riconosciuti | Sola lettura |
| Deathtrap in partita | Con Gaige | Con almeno una Gaige nella squadra | Sola lettura |
| Missioni secondarie | Una alla volta o in dialogo | Anche con avvicinamento del solo host | Nessuna accettazione |
| Teletrasporto e Sblocco | Sì | Solo sul personaggio dell’host | Disabilitati |
| Sessione | Passa offline | Cambia mappa da un’uscita | Sola lettura |

Il gioco gestisce la sincronizzazione dei nemici, degli oggetti e del diario. La raccolta automatica e i valori effettivi del robot sui PC degli ospiti richiedono ancora una prova in cooperativa. Il programma non invia comandi agli altri PC. Le modifiche fatte **a gioco chiuso** al pacchetto di Gaige restano locali e persistenti. Ripristinale prima di entrare come ospite.

## Cambio mappa in cooperativa

**Sessione → Cambia mappa** è un tentativo sperimentale dell’host di attraversare un’uscita con la squadra quando un compagno ha un menu aperto. Il comando è riservato all’host in BL2 Mod. I comandi nativi del gioco rimangono disponibili. Non è un’opzione permanente.

1. Accordati con i compagni. Il viaggio può interrompere le loro operazioni. Disattiva l’accettazione delle missioni e chiudi i tuoi menu.
2. Mira a un’uscita finché compare **[E] Spostamento**. Premi **F8**, apri **Sessione** e premi **Aggiorna**. Verifica la destinazione e il numero di compagni nei menu.
3. Premi **Cambia mappa** e conferma. Torna al gioco con **Alt+Tab** entro 15 secondi e mantieni la mira sulla stessa uscita. Lascia che il programma prema **E** una volta. Tieni BL2 in primo piano fino al caricamento.

Durante il conto alla rovescia il pannello riconosce l’uscita scelta anche quando BL2 non indica chi ha avviato il viaggio. Segue entrambi i timer per un massimo di 10 secondi dopo il comando. In **Ultimo tentativo** distingue un avvio non rilevato, un conto interrotto e l’inizio del caricamento. Verifica l’arrivo direttamente nel gioco. Se BL2 segnala nuovamente un menu, il pannello interrompe il tentativo senza inviare altri comandi.

Se il pulsante resta grigio, leggi il messaggio sotto la destinazione. L’indicatore ECHO visibile durante il gioco è compatibile con lo spostamento. L’inventario dell’host, le finestre che catturano i comandi e i filmati in corso bloccano il tentativo. Dopo averli chiusi, mira di nuovo all’uscita e premi **Aggiorna** nel pannello. Premere direttamente **E** nel gioco mantiene i normali controlli di Borderlands 2.

Durante il tentativo il programma modifica per pochi secondi il segnale dei menu nella copia della sessione dell’host. Controlla l’identità dei compagni e interrompe il tentativo se rileva un salvataggio, uno scambio, un duello o un cambio di gruppo. Il gioco decide se il viaggio può partire. Il comando non sblocca DLC o destinazioni. Se il viaggio non parte, il pannello prova a ripristinare i segnali ancora associati agli stessi giocatori nella stessa mappa. Se il blocco persiste dopo un tentativo, fate riaprire e chiudere il menu al compagno. L’annullamento nel pannello non revoca un comando già inviato.

## Teletrasporto

Apri **Strumenti → Teletrasporto** in singolo o da host. In cooperativa sia il salto sia il ritorno riguardano il solo personaggio dell’host. Un evento di missione attivato all’arrivo può comunque coinvolgere il gruppo. Il pannello mantiene ferma la vista mentre controlla se sono cambiati zona, obiettivi o registrazioni note. Usa **Aggiorna** o **F5** per ricalcolare le distanze e cercare nuovi punti dopo uno spostamento. Prima di confermare fermati a piedi su terreno stabile. La destinazione viene verificata di nuovo prima del salto.

| Scheda | Destinazioni |
| --- | --- |
| Obiettivi | Rombi della missione attiva e zone di ricerca. Un anello distingue le zone. Seleziona il rombo per verificare la distanza dal centro e il raggio. |
| Uscite | Punti pedonali presso i passaggi visibili. Attraversa tu il passaggio per cambiare zona. |
| Viaggio rapido | Stazioni visibili nella zona attuale. L'arrivo alla stazione non sblocca nuove destinazioni. |
| Catch-A-Ride | Terminali dei veicoli con ricerca di un arrivo a piedi nelle vicinanze. |
| ECHO | Registrazioni perdute e notiziari riconosciuti, visibili e raccoglibili nella zona caricata. |

Le stazioni si possono cercare anche senza una missione selezionata. Le frecce dell’elenco cambiano pagina. Lo schema mostra i punti della pagina corrente. Una destinazione grigia rimane bloccata quando manca un arrivo verificabile.

- Scegli un rombo numerato oppure la riga corrispondente. Se più punti hanno lo stesso nome, controlla il tipo e la distanza. Per esempio, «Trova Flynt» può mostrare sia un personaggio sia un punto fisso.
- Controlla la distanza prevista tra il punto di arrivo e il rombo. Premi **Teletrasporto** e conferma. Il programma verifica i punti pedonali e la superficie di navigazione dei settori caricati. Se il bersaglio si sposta troppo, la sessione cambia o manca un punto adatto, aggiorna e scegli di nuovo.
- **Torna alla partenza** permette un solo ritorno al punto precedente all’ultimo salto finché restano disponibili personaggio, partita e mappa. Il ritorno si perde chiudendo il pannello.

Lo schema mostra le posizioni relative sul piano. I simboli molto vicini vengono distanziati. Terreno, dislivelli e ostacoli non sono disegnati. Il teletrasporto è sperimentale e non verifica le collisioni. Il gioco può correggere la posizione o lasciarti incastrato. Saltare una tappa può impedire il proseguimento della missione. Tornare indietro ripristina solo la posizione.

Per una registrazione scegli **Teletrasporto → ECHO**, controlla la distanza di arrivo e conferma il salto. Raggiungi il registratore e premi **E** per raccoglierlo. Il programma rilegge gli oggetti presenti nella zona. Dopo la raccolta i numeri possono cambiare. I registratori nascosti di missioni non attive e le varianti non riconosciute sono esclusi.

## Missioni secondarie

- **Dalla mappa** mostra le offerte secondarie riconosciute nella zona caricata. Seleziona un titolo, premi **Accetta** e conferma. Se un personaggio ha altre proposte, apri il dialogo per visualizzarle. La selezione vale per una sola missione.
- **Ignote** legge le voci non scoperte quando il diario del gioco è aperto. Lascia visibili le righe nel diario, torna con **F8** e premi **Aggiorna**. Questa scheda è di sola consultazione. Il rilevamento delle voci ignote è stato provato su dati simulati.
- **In dialogo** offre l’opzione separata **Accetta secondarie**. Se la attivi, lascia BL2 in primo piano con la proposta aperta. Il pannello accetta in sequenza le secondarie finché il gioco le mostra. L’opzione resta attiva per i dialoghi successivi fino alla disattivazione o all’interruzione della sessione.

Dopo la conferma di una singola missione, torna al gioco con **F8**, chiudi il diario e mira al personaggio o alla bacheca. Il pannello usa **E**, le frecce e **Invio** quando riconosce l’offerta. Se sei lontano, la conferma autorizza anche un tentativo di spostamento temporaneo del solo personaggio che controlli, in singolo o da host. Questo sostituisce il precedente punto di ritorno e può esporre il personaggio ai nemici. Dopo l’accettazione chiudi la proposta e fermati per il rientro. Se il rientro si interrompe, controlla **Teletrasporto → Torna alla partenza**.

Le missioni principali, le consegne e la scelta delle ricompense restano manuali. Evita input simultanei. Una missione accettata può cambiare l’obiettivo seguito, avviare eventi o far partire un timer. Spegnere l’opzione non annulla le missioni già accettate.

## Libreria mod

| Mod | Uso |
| --- | --- |
| [Nemici e bottino](mods/nemici-bottino/README.md) | Nemici comuni e quantità di equipaggiamento fino a ×3 da soli e ×6 in quattro, varianti locali, filtro dal blu in su e raccolta di risorse al contatto. |
| [Deathtrap](mods/deathtrap/README.md) | Salute, danni base e velocità di volo regolabili separatamente per il robot di Gaige. |
| [Basta Uno](mods/basta-uno/README.md) | Un interruttore per i controlli di presenza riconosciuti, quando ospiti la cooperativa. |

**Strumenti → [Sblocco](mods/sblocco/README.md)** propone due tentativi temporanei se rimani incastrato. **Strumenti → Sessione** permette di scegliere Offline nel gioco dalla pausa in singolo. Steam resta nelle sue impostazioni correnti. Se «Creazione sessione online» impedisce di aprire il menu, il comando esterno non è disponibile.

## Salvataggi e ripristino

Prima di applicare **Nemici e bottino**, avviare l’accettazione di missioni o partire verso un rombo il programma verifica una copia locale dell’ultimo file `.sav` scritto su disco e del relativo `.bak`, se presente. I file ZIP sono in `%LOCALAPPDATA%\BL2 Mod\Backup\Salvataggi`. Copie identiche vengono riutilizzate. Se la copia fallisce, l’operazione viene interrotta. Il ritorno alla partenza resta indipendente dal backup.

Il salvataggio più recente potrebbe appartenere a un altro personaggio. Le copie escludono il deposito condiviso e i progressi ancora in memoria. Il programma non riscrive i salvataggi. Il gioco può salvare le conseguenze di ciò che fai. Conserva una copia separata prima delle prove e controlla l’inventario dopo un’uscita normale e un nuovo caricamento.

Prima di entrare come ospite, disattiva le mod condivise e ripristina le regolazioni di Deathtrap. Controlla lo stato dopo ogni cambio di mappa. Quando spegni le mod o chiudi normalmente il pannello, **Nemici e bottino** e **Basta Uno** tentano il ripristino. Se il ripristino non viene confermato, riavvia BL2 prima di continuare. Per Deathtrap segui la sua guida, specialmente se hai scelto di modificare il file a gioco chiuso.

## Verifiche locali

Dalla cartella del programma puoi eseguire `python -I -B -X utf8 app --check` per la diagnosi in lettura e `python -I -B -X utf8 -m unittest discover -s tests` per i test automatici. I test usano dati simulati o copie temporanee per le scritture. L’effetto di un’opzione in una partita reale richiede una prova dopo la conferma.

Le impostazioni di **Nemici e bottino** sono salvate in `%LOCALAPPDATA%\BL2 Mod\farm.local.json`. Le vecchie preferenze separate restano sul PC e non attivano la nuova mod. Il pannello non rimuove automaticamente componenti di precedenti installazioni del gioco.
