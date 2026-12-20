# BL2 Mod 0.5.5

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

L’host può provare ad attraversare un’uscita con la squadra anche se un compagno ha un menu aperto. Accordati prima con gli altri giocatori. Il viaggio può interrompere le loro operazioni. Chiudi i tuoi menu e disattiva l’accettazione delle missioni prima di usare questa funzione sperimentale.

### Con il tasto E

1. Da host apri **F8 → Sessione**, attiva **Spostamento con E** e conferma una volta. Puoi attivarlo anche lontano dall’uscita.
2. Nascondi il pannello con **F8**. A piedi, mira all’uscita finché compare **[E] Spostamento**. Premi e rilascia **E** una sola volta.
3. Mantieni la mira e lascia il gioco in primo piano. Potresti vedere per un attimo un avviso di annullamento prima che parta il conto alla rovescia.

Il tasto conserva la sua funzione nel gioco. Se un compagno ha un menu aperto e il viaggio normale non parte, il pannello verifica nuovamente gruppo e uscita e riprova una sola volta dopo il rilascio, senza chiedere altre conferme. Una pressione prolungata, la perdita del primo piano o un cambio di bersaglio possono impedire il tentativo. Serve il comando di interazione predefinito su **E**.

L’opzione è spenta all’avvio. Puoi spegnerla in **Sessione**. Si disattiva se il pannello si chiude, cambia il processo di BL2 o vieni rilevato come ospite o in singolo. Il pannello controlla lo stato di **E** solo col gioco in primo piano e la funzione abilitata. Non registra le pressioni.

### Con il pulsante Cambia mappa

1. Puoi usare il pulsante anche con **Spostamento con E** disattivato.
2. Mira a un’uscita finché compare **[E] Spostamento**. Premi **F8**, apri **Sessione** e premi **Aggiorna**. Verifica la destinazione e il numero di compagni nei menu.
3. Premi **Cambia mappa** e conferma. Torna al gioco con **Alt+Tab** entro 15 secondi e mantieni la mira sulla stessa uscita. Lascia che il programma prema **E** una volta. Tieni BL2 in primo piano fino al caricamento.

Durante il conto alla rovescia il pannello riconosce l’uscita scelta anche quando BL2 non indica chi ha avviato il viaggio. Segue entrambi i timer per un massimo di 10 secondi dopo il comando. In **Ultimo tentativo** distingue un avvio non rilevato, un conto interrotto e l’inizio del caricamento. Verifica l’arrivo direttamente nel gioco. Se BL2 segnala nuovamente un menu, il pannello interrompe il tentativo senza inviare altri comandi.

Se il pulsante resta grigio, leggi il messaggio sotto la destinazione. L’indicatore ECHO visibile durante il gioco è compatibile con lo spostamento. L’inventario dell’host, le finestre che catturano i comandi e i filmati in corso bloccano il tentativo. Dopo averli chiusi, mira di nuovo all’uscita e premi **Aggiorna** nel pannello.

Durante il tentativo il programma modifica per pochi secondi il segnale dei menu nella copia della sessione dell’host. Controlla l’identità dei compagni e interrompe il tentativo se rileva un salvataggio, uno scambio, un duello o un cambio di gruppo. Il gioco decide se il viaggio può partire. Il comando non sblocca DLC o destinazioni. Se il viaggio non parte, il pannello prova a ripristinare i segnali ancora associati agli stessi giocatori nella stessa mappa. Se il blocco persiste dopo un tentativo, fate riaprire e chiudere il menu al compagno. L’annullamento nel pannello non revoca un comando già inviato.

## Teletrasporto

I rombi con il cerchio si trovano nella scheda **Obiettivi**. Se una zona di ricerca ha un punto di arrivo disponibile mentre guardi un’altra scheda, il pannello te lo segnala sotto il titolo.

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

### Accettare una missione da F8

1. In singolo o da host, apri **F8 → Missioni → Dalla mappa**. Se avevi attivato **In dialogo → Accetta secondarie**, spegni prima quella modalità. Scegli un titolo, premi **Accetta** e controlla la richiesta di conferma.
2. Se la riga indica **Proposta aperta**, BL2 Mod prova a confermare solo quell’offerta, senza spostarti o girare la visuale. Se il dialogo cambia o sparisce, controlla il diario. Per vedere tutte le proposte di una stessa bacheca, aprila prima di premere F8.
3. Per un’offerta sulla mappa, la conferma autorizza anche un avvicinamento temporaneo, se necessario, e un singolo orientamento della visuale. Lo spostamento riguarda solo il personaggio locale, sostituisce il precedente punto di ritorno e può esporlo ai nemici o attivare eventi. La visuale può restare ruotata dopo il rientro.
4. Il pannello prova a ridare il controllo a BL2. Se resta visibile premi **F8**. Lascia BL2 in primo piano, chiudi il diario e resta fermo a piedi con Noclip disattivato. La mod controlla l’interazione prima di usare **E** e riconosce la missione nel dialogo prima di usare le frecce e **Invio**. Se dopo qualche secondo non compare la proposta, puoi mirare al personaggio o aprirla manualmente.
5. Controlla **Ultimo esito**. Se il gioco ha registrato la missione, chiudi l’eventuale dialogo rimasto aperto e resta fermo per il rientro. Se il rientro si interrompe, controlla **Teletrasporto → Torna alla partenza**.

### Altre schede

- **Ignote** mostra i titoli delle secondarie non scoperte nel diario aperto. Torna con **F8** e premi **Aggiorna**. Il pulsante **Accetta** compare solo se la mod riconosce una singola offerta corrispondente nella zona caricata. Dopo la conferma chiudi il diario in BL2.
- **In dialogo → Accetta secondarie** automatizza la sequenza di proposte quando parli con un personaggio o apri una bacheca. Lascia BL2 in primo piano. L’opzione rimane attiva per i dialoghi successivi fino alla disattivazione o all’interruzione della sessione.

Il pannello esterno usa l’interazione di BL2. Non scrive nel diario e non sblocca offerte assenti o missioni in altre mappe.

Il pannello indica separatamente avvicinamento, mira, apertura, verifica nel diario e rientro. Se BL2 ha già registrato la missione, anche tramite un compagno, il pannello smette di inviare comandi per accettarla. **Interrompi** durante il rientro lascia la missione nel diario. Se il tempo scade, leggi **Ultimo esito** prima di riprovare.

Le missioni principali, le consegne e la scelta delle ricompense restano manuali. Evita input simultanei. Una missione accettata può cambiare l’obiettivo seguito, avviare eventi o far partire un timer. Spegnere l’opzione non annulla le missioni già accettate.

## Libreria mod

| Mod | Uso |
| --- | --- |
| [Nemici e bottino](mods/nemici-bottino/README.md) | Nemici comuni e quantità di equipaggiamento fino a ×3 da soli e ×6 in quattro, varianti locali, filtro dal blu in su e raccolta di risorse al contatto. |
| [Deathtrap](mods/deathtrap/README.md) | Salute, danni base e velocità di volo regolabili separatamente per il robot di Gaige. |
| [Basta Uno](mods/basta-uno/README.md) | Un interruttore per i controlli di presenza riconosciuti, quando ospiti la cooperativa. |

**F8 → [Sblocco](mods/sblocco/README.md)** offre **Passaggio stretto** per 8 secondi e **Noclip** senza scadenza. Attiva e disattiva Noclip manualmente. Riattiva le collisioni sopra un terreno libero prima di cambiare mappa.

**Strumenti → Sessione** permette di scegliere Offline nel gioco dalla pausa in singolo. Steam resta nelle sue impostazioni correnti. Se «Creazione sessione online» impedisce di aprire il menu, il comando esterno non è disponibile.

## Salvataggi e ripristino

Prima di applicare **Nemici e bottino**, avviare l’accettazione di missioni o partire verso un rombo il programma verifica una copia locale dell’ultimo file `.sav` scritto su disco e del relativo `.bak`, se presente. I file ZIP sono in `%LOCALAPPDATA%\BL2 Mod\Backup\Salvataggi`. Copie identiche vengono riutilizzate. Se la copia fallisce, l’operazione viene interrotta. Il ritorno alla partenza resta indipendente dal backup.

Il salvataggio più recente potrebbe appartenere a un altro personaggio. Le copie escludono il deposito condiviso e i progressi ancora in memoria. Il programma non riscrive i salvataggi. Il gioco può salvare le conseguenze di ciò che fai. Conserva una copia separata prima delle prove e controlla l’inventario dopo un’uscita normale e un nuovo caricamento.

Prima di entrare come ospite, disattiva le mod condivise e ripristina le regolazioni di Deathtrap. Controlla lo stato dopo ogni cambio di mappa. Quando spegni le mod o chiudi normalmente il pannello, **Nemici e bottino** e **Basta Uno** tentano il ripristino. Se il ripristino non viene confermato, riavvia BL2 prima di continuare. Per Deathtrap segui la sua guida, specialmente se hai scelto di modificare il file a gioco chiuso.

## Verifiche locali

Dalla cartella del programma puoi eseguire `python -I -B -X utf8 app --check` per la diagnosi in lettura e `python -I -B -X utf8 -m unittest discover -s tests` per i test automatici. I test usano dati simulati o copie temporanee per le scritture. L’effetto di un’opzione in una partita reale richiede una prova dopo la conferma.

Le impostazioni di **Nemici e bottino** sono salvate in `%LOCALAPPDATA%\BL2 Mod\farm.local.json`. Le vecchie preferenze separate restano sul PC e non attivano la nuova mod. Il pannello non rimuove automaticamente componenti di precedenti installazioni del gioco.
