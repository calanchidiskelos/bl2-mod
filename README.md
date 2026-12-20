# BL2 Mod 0.4.2

Pannello esterno per **Borderlands 2 su Steam, Windows, build 9218157**. Usa Python a 64 bit con Tk e la libreria standard. Non richiede PythonSDK e non scarica o installa componenti nel gioco.

## Avvio

1. Estrai tutta la cartella e apri **Avvia BL2 Mod.cmd**. Il programma cerca Python 3.12, 3.13 o 3.14 nelle cartelle standard. Per avviarlo con un altro percorso usa `python -I -B -X utf8 app` dalla cartella del programma.
2. Avvia il gioco da Steam, carica la partita e apri **Libreria mod**. Se il gioco non viene rilevato, in **Impostazioni** scegli la cartella che contiene `Binaries`, poi premi **F5**.
3. Controlla i valori, premi **Applica** e conferma. Nessuna opzione della nuova mod si attiva all’avvio. Il pannello legge la partita e controlla periodicamente le modifiche attive. Tienilo aperto durante la prova.

## Teletrasporto

Apri **Strumenti → Teletrasporto** in singolo. Finché questa pagina è aperta, il pannello rilegge periodicamente la zona caricata e la missione selezionata. **Aggiorna** o **F5** avviano un nuovo controllo. Durante una lettura puoi selezionare un punto. Per confermare attendi la fine del controllo e fermati a piedi su terreno stabile.

| Scheda | Destinazioni |
| --- | --- |
| Obiettivi | Rombi della missione attiva e zone di ricerca con un centro identificabile. |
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

1. Entra in una partita in singolo a piedi, apri **Strumenti → Missioni** e attiva **Accetta secondarie**. Alla conferma il pannello verifica una copia locale dell’ultimo salvataggio su disco. L’opzione parte spenta a ogni avvio.
2. Torna al gioco, parla con un personaggio o apri una bacheca. Lascia BL2 in primo piano e attendi senza usare i comandi della finestra delle offerte. Anche una proposta già aperta può essere accettata.
3. Il pannello confronta la selezione con il diario. Se ci sono più secondarie, usa le frecce e **Invio** nella finestra di BL2. Dopo ogni invio attende la conferma nel diario. Se il gioco chiude la finestra, riaprila manualmente per le altre proposte. L’automazione rimane disponibile per il dialogo successivo.
4. In **Missioni** puoi leggere l’ultimo esito o spegnere l’interruttore. L’opzione resta attiva passando ad altre schede. Si ferma quando cambia la sessione, si entra in cooperativa o la conferma non riesce.

Le missioni principali, le consegne e la scelta delle ricompense restano manuali. Se sono presenti ricompense da ritirare, risolvile prima di proseguire con le nuove offerte. Il comando usa la selezione del gioco e può interferire con input manuali simultanei. Una missione accettata può cambiare l’obiettivo seguito, avviare eventi o far partire un timer. Spegnere l’opzione non annulla le missioni già accettate.

## Libreria mod

| Mod | Uso |
| --- | --- |
| [Nemici e bottino](mods/nemici-bottino/README.md) | Singolo. Nemici comuni e quantità di equipaggiamento fino a ×3, varianti locali, filtro dal blu in su e raccolta di risorse al contatto. |
| [Deathtrap](mods/deathtrap/README.md) | Salute, danni base e velocità di volo regolabili separatamente per il robot di Gaige. |
| [Basta Uno](mods/basta-uno/README.md) | Un interruttore per i controlli di presenza riconosciuti, quando ospiti la cooperativa. |

**Strumenti → [Sblocco](mods/sblocco/README.md)** propone due tentativi temporanei se rimani incastrato. **Strumenti → Sessione** permette di scegliere Offline nel gioco dalla pausa in singolo. Steam resta nelle sue impostazioni correnti. Se «Creazione sessione online» impedisce di aprire il menu, il comando esterno non è disponibile.

## Salvataggi e ripristino

Prima di applicare **Nemici e bottino**, attivare **Accetta secondarie** o partire verso un rombo il programma verifica una copia locale dell’ultimo file `.sav` scritto su disco e del relativo `.bak`, se presente. I file ZIP sono in `%LOCALAPPDATA%\BL2 Mod\Backup\Salvataggi`. Copie identiche vengono riutilizzate. Se la copia fallisce, l’operazione viene interrotta. Il ritorno alla partenza resta indipendente dal backup.

Il salvataggio più recente potrebbe appartenere a un altro personaggio. Le copie escludono il deposito condiviso e i progressi ancora in memoria. Il programma non riscrive i salvataggi. Il gioco può salvare le conseguenze di ciò che fai. Conserva una copia separata prima delle prove e controlla l’inventario dopo un’uscita normale e un nuovo caricamento.

Disattiva **Nemici e bottino** e ripristina le regolazioni di Deathtrap prima della cooperativa. Controlla lo stato dopo ogni cambio di mappa. Quando spegni le mod o chiudi normalmente il pannello, **Nemici e bottino** e **Basta Uno** tentano il ripristino. Se il ripristino non viene confermato, riavvia BL2 prima di continuare. Per Deathtrap segui la sua guida, specialmente se hai scelto di modificare il file a gioco chiuso.

## Verifiche locali

Dalla cartella del programma puoi eseguire `python -I -B -X utf8 app --check` per la diagnosi in lettura e `python -I -B -X utf8 -m unittest discover -s tests` per i test automatici. I test usano dati simulati o copie temporanee per le scritture. L’effetto di un’opzione in una partita reale richiede una prova dopo la conferma.

Le impostazioni di **Nemici e bottino** sono salvate in `%LOCALAPPDATA%\BL2 Mod\farm.local.json`. Le vecchie preferenze separate restano sul PC e non attivano la nuova mod. Il pannello non rimuove automaticamente componenti di precedenti installazioni del gioco.
