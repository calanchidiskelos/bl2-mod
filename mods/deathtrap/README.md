# Deathtrap

Il Monitor 0.10.15 attiva Deathtrap quando in partita è presente Gaige, anche come ospite. Applica **salute ×5, danni base ×10 e volo ×1,3** in memoria, dalla prossima evocazione. Tutte le Gaige usano la stessa regolazione. Anche con quattro robot il moltiplicatore si applica una sola volta. Al cambio mappa il Monitor ricontrolla la configurazione. Se preferisci i valori originali, premi **F8 → 3** per disattivarlo per la sessione. Le impostazioni automatiche lasciano invariati il file di gioco e i salvataggi.

## Regolazione manuale

Apri **Libreria mod → Deathtrap**. Con i valori originali, il pannello propone salute ×5, danni base ×10 e volo ×1,3. Puoi regolare i cursori separatamente. La voce **Attuale** indica il valore letto. Le modifiche richiedono **Applica** e una conferma. Per tornare ai valori standard usa **Ripristina ×1** nella modalità che hai utilizzato. **Annulla regolazioni** scarta soltanto i valori non ancora confermati.

| Cursore | Intervallo | Valore a ×1 |
|---|---|---|
| Salute | ×1–×100 a passi di 1 | Coefficiente 10 |
| Danni base | ×1–×100 a passi di 1 | Coefficiente 4,5 |
| Velocità di volo | ×0,5–×3 a passi di 0,1 | Velocità 1200 |

L’aumento di salute non modifica la durata dell’evocazione. I danni base entrano nelle formule del corpo a corpo e degli attacchi che usano il moltiplicatore del robot. Bonus additivi, equipaggiamento, resistenze e abilità possono far variare il risultato finale. Il volo non accelera le animazioni di attacco. Per la prima prova di movimento è consigliabile ×1,3.

## In partita

In singolo scegli Gaige. In cooperativa l’host può usare uno qualsiasi dei sei personaggi, purché ci sia almeno una Gaige in squadra. Controlla che il pannello la riconosca, imposta i cursori e premi **Applica**. Conferma, torna al gioco ed evoca nuovamente Deathtrap. Le modifiche sono rivolte alla classe di Deathtrap per la successiva evocazione. Un robot già presente potrebbe conservare i vecchi valori.

La regolazione in memoria è sperimentale. Richiede il file originale e la versione Steam riconosciuta. Può usarla solo chi gioca in singolo o ospita la partita. Ripristina i valori prima di entrare come ospite. La chiusura del gioco elimina le modifiche in memoria. Chiudere soltanto il pannello lascia al gioco i valori già caricati.

## A gioco chiuso

Chiudi Borderlands 2 e attendi la fine di eventuali aggiornamenti Steam. Confermando **Applica** si modifica il pacchetto della Mechromante di questa installazione, per tutte le partite che lo usano. Il pannello accetta solo il pacchetto originale identificato dal suo SHA-256 o una modifica già verificabile mediante il proprio backup. Il backup rimane in `%LOCALAPPDATA%\BL2 Mod\Backup`. Non eliminarlo mentre usi la mod.

Per rimuovere questa modifica chiudi il gioco, apri la scheda **A gioco chiuso** e conferma **Ripristina ×1**. Se manca il backup o Steam ha cambiato il file, la scrittura viene rifiutata. In caso di problemi puoi usare la verifica dei file installati di Steam, che può anche ripristinare altri file del gioco modificati.

Il programma non modifica i salvataggi. Una modifica persistente può essere sovrascritta da Steam. Non distribuire pacchetti del gioco o backup.

## Verifiche

La versione è stata verificata in lettura sulla build Steam 9218157 e in scrittura su una copia temporanea locale del pacchetto. Il ripristino ha restituito la stessa impronta del file originale. Gli effetti in combattimento e l'applicazione in memoria richiedono ancora una prova dopo la conferma dell'utente.

I riferimenti alle proprietà sono stati confrontati con le definizioni delle classi di [BL2 SDK](https://github.com/RobChiocchio/BL2-SDK) e con la [Community Patch](https://github.com/BLCM/BLCMods/tree/master/Borderlands%202%20mods/Community%20Patch%20Team). Il piccolo decoder usa il [formato di flusso LZO1X](https://www.kernel.org/doc/html/latest/staging/lzo.html). Nessuno di questi progetti è necessario per avviare il pannello.
