# BL2 Mod 0.6.1

Gestore, console F6 e pannello F8 per **Borderlands 2 su Steam, Windows, build 9218157**. Richiedono Python a 64 bit con Tk. Il modulo locale `bl2_sdk` usa la libreria standard. La console usa WillowConsole, già inclusa in BL2. Il pannello esegue i comandi locali da un processo separato. Non servono PythonSDK, DLL aggiuntive o modifiche all’eseguibile.

## Avvio

1. Estrai la cartella e apri **Avvia BL2 Mod.cmd**. Il gestore cerca Python 3.12, 3.13 o 3.14 nelle cartelle standard. Per indicare un altro interprete esegui `python -I -B -X utf8 app` dalla cartella del gestore.
2. In **Gestore** premi **Installa** per copiare il pannello in `Borderlands 2\BL2 Mod`. Per gli aggiornamenti chiudi il pannello con la X, avvia il gestore della nuova versione e premi **Aggiorna**. Usa i file locali e conserva le copie personalizzate in caso di conflitto.
3. Avvia BL2 da Steam in finestra o senza bordi. Se lasci il gestore aperto con l’avvio automatico attivo, apre il pannello quando rileva il gioco. Puoi anche premere **Apri pannello**.
4. Con il gioco o il pannello in primo piano, premi **F8** per mostrare o nascondere i comandi. La X chiude il pannello. In **Libreria mod** controlla i valori, premi **Applica** e conferma. Nessuna mod si attiva all’avvio.

## Console di amministrazione

1. A gioco e pannello chiusi, apri **Gestore → Console di gioco → Configura**. Il gestore conserva una copia di `WillowInput.ini` in `%LOCALAPPDATA%\BL2 Mod\Backup\Console`, imposta F6 e aggiunge i suggerimenti per i comandi. Se rileva una configurazione personalizzata incompatibile, conserva il file originale. **Ripristina** rimuove le voci di BL2 Mod e ripristina il tasto, conservando le altre impostazioni.
2. Avvia il gioco in finestra o senza bordi. Tieni il pannello F8 in esecuzione, anche ridotto a icona. In BL2 premi **F6**, digita `bl2 stato` e premi **F7**. Evita **Invio**. Il gioco gestisce Invio autonomamente e potrebbe inviare il testo in chat. La risposta di BL2 Mod appare sopra la finestra e nel registro F8.
3. Per attivare o disattivare una mod, leggi il riepilogo, rilascia F7 e premilo ancora entro sei secondi con lo stesso comando. Se cambi finestra o la sessione cambia, ripeti la richiesta. Per annullare, lascia scadere la conferma o cancella il comando. Chiudi la console prima di usare i controlli di viaggio o delle missioni.

| Comando da digitare in F6 | Effetto di F7 |
| --- | --- |
| `bl2 stato`, `bl2 aiuto` | Stato della sessione e delle mod, oppure elenco dei comandi |
| `bl2 loot` | Ultimo rapporto del filtro bottino |
| `bl2 farm on`, `bl2 farm off` | Attiva Nemici e bottino con i valori del pannello o disattiva la mod |
| `bl2 basta on`, `bl2 basta off` | Attiva o disattiva Basta Uno per il gruppo dell’host |
| `bl2 farm`, `bl2 deathtrap` | Apre le impostazioni della mod in F8 |
| `bl2 teleport`, `bl2 missioni`, `bl2 sblocco`, `bl2 sessione`, `bl2 registro` | Apre la pagina corrispondente in F8 |

BL2 Mod legge la riga della console aperta solo su richiesta con F7, a gioco in primo piano. Accetta solo i comandi elencati e non invia il testo al gioco. Per le modifiche verifica di nuovo il processo, il giocatore, il ruolo e la mappa. Le regole di cooperativa del pannello valgono anche per la console.

Su alcune installazioni BL2 carica i suggerimenti senza mostrarli. Usa `bl2 aiuto` con F7 per vedere l’elenco. Se manca la risposta, controlla il registro F8, riporta il gioco in primo piano e tieni F7 premuto per un istante.

## Personaggi e cooperativa

Puoi ospitare la partita con **Axton, Maya, Salvador, Zer0, Gaige o Krieg**. La barra laterale indica il personaggio locale e il ruolo. La classe non decide chi può usare i comandi. Il programma controlla nuovamente la sessione prima di applicare le modifiche.

| Funzione | Singolo | Host con 1–3 compagni | Ospite |
| --- | --- | --- | --- |
| Nemici e bottino | Sì | Modifica gruppi e tabelle del mondo condiviso | Sola lettura |
| Basta Uno | Richiede un gruppo | Solo nei punti di raduno riconosciuti | Sola lettura |
| Deathtrap in partita | Con Gaige | Con almeno una Gaige nella squadra | Sola lettura |
| Missioni secondarie | Una alla volta o in dialogo | Su proposta aperta, per il gruppo | Nessuna accettazione |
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

### Scegliere una sola missione da F8

1. In singolo o da host, lascia spenta l’opzione **In dialogo → Accetta secondarie**. Parla con un personaggio o apri una bacheca. Lascia visibile la schermata con **[Invio] Accetta** in basso.
2. Premi **F8 → Missioni → Dalla mappa → Aggiorna**. Le offerte del dialogo aperto sono in cima. Scegli la riga con **Proposta aperta**, premi **Accetta** e conferma il titolo.
3. Il pannello prova a tornare a BL2. Se rimane visibile, premi **F8**. Lascia il gioco in primo piano e rilascia tasti e pulsanti del mouse.
4. Controlla **Ultimo esito**. Il pannello indica **Accettata** solo quando trova la missione nel diario. Se il gioco non conferma entro otto secondi, controlla il diario prima di riprovare.

Il pannello usa le frecce se deve selezionare una riga e preme **Invio** una sola volta per la missione scelta. Se perde la proposta per un istante attende di riconoscerla di nuovo. Puoi usare **Interrompi** per fermare l’operazione. Le missioni già accettate restano nel diario.

La sezione Missioni lascia invariati posizione, visuale e punto di ritorno del teletrasporto. Non preme **E** e non scrive nel diario. I punti esclamativi lontani restano consultabili. BL2 deve mostrare la proposta per consentire la conferma.

### Altre schede

- **Ignote** mostra i titoli delle secondarie non scoperte quando lasci aperto il diario di BL2 e premi **F8 → Missioni → Ignote → Aggiorna**. La scritta **! Disponibile** indica una corrispondenza con un’offerta nella zona. La scheda è di sola lettura.
- **In dialogo → Accetta secondarie** accetta in sequenza le secondarie disponibili finché il gioco le mostra. Si applica anche ai dialoghi successivi fino alla disattivazione o all’interruzione della sessione. Lascia il gioco in primo piano e rilascia i comandi.

Le missioni principali, le consegne e la scelta delle ricompense restano manuali. Una missione accettata può cambiare l’obiettivo seguito, avviare eventi o far partire un timer per il gruppo.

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
