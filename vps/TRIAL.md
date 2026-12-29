# Scena 3D e prestazioni dell’host su Windows

**Monitor 0.10.15.** La scena 3D può essere sospesa con il solo host. L’ingresso di un ospite riattiva il rendering in background. Una prova con un ospite in movimento ha mostrato che la scena sospesa può bloccare l’aggiornamento di `CachedMuzzleLocationFrameNumber` e `CachedMuzzleLocation`. I razzi partivano da posizioni precedenti pur consumando munizioni. Per valutare una VPS senza GPU occorre misurare anche il costo del rendering software durante il combattimento.

Lo scopo della prova è verificare se l'host può mantenere la lobby online e la simulazione attiva sospendendo la scena 3D. Questa versione usa il personaggio host di BL2 e il driver ibrido.

## Risultato storico del primo collaudo con la 0.10.0

Su Windows con GPU, nella mappa `PandoraPark_P`, ho alternato la spunta **Sospendi scena 3D in background** sullo stesso processo, con il solo host fermo. Per ogni modalità ho registrato 12 campioni in circa 15 secondi. La finestra è rimasta nascosta in entrambe le prove.

| 0.10.0 | Motore 3D di BL2, media | Tempo CPU di BL2 per secondo | PostRender |
| --- | ---: | ---: | ---: |
| Scena attiva | 20,4% | 0,978 s | 60/s |
| Scena sospesa | 1,0% | 0,764 s | 60/s |

La lettura di `bDisableWorldRendering` sul viewport locale ha confermato entrambi gli stati. Per la GPU ho usato il massimo dei contatori Windows `engtype_3D` del processo a ogni campione. Per la CPU ho diviso la differenza dei tempi del processo per i secondi trascorsi. L'attività del motore 3D può variare con la frequenza della GPU. Questi dati non misurano il consumo elettrico.

Un ospite ha potuto entrare nella partita pubblica con la scena sospesa. Il Monitor ha registrato due giocatori, squadre corrette, 60 richiami al secondo e nessun errore delle mod nel campione. La prova è breve. Restano da verificare gli scontri, il cambio mappa, la lobby piena e la tenuta prolungata. L'avvio su CPU senza GPU richiede ancora una [prova separata su Ubuntu](PROBE.md).

## Come ripetere la verifica

1. Conserva una copia locale della configurazione funzionante e verifica il salvataggio. Esegui il confronto iniziale con il solo host.
2. Attiva **Sospendi scena 3D solo senza ospiti** e lascia BL2 in background. Attendi che il Monitor indichi la rete online, le mod attive e **Scena 3D sospesa · simulazione attiva**.
3. Con l'host fermo e senza ospiti, togli la spunta. Attendi **Scena 3D attiva** e misura il processo di BL2. Ripeti con la spunta attiva senza cambiare mappa.
4. Verifica la frequenza in **Prestazioni**, il numero di giocatori, gli errori e la continuità dei campioni. Se il grafico passa a tick/s, registra separatamente quella serie.
5. In caso di anomalie togli la spunta per riattivare il rendering. Se serve il ripristino, attendi che l’host sia solo, salva ed esci, chiudi il Monitor e usa la copia locale verificata del Monitor e dei relativi file della mod. Conserva i salvataggi più recenti.

## Dettagli minimi sull’host Windows

1. Confrontare le prestazioni a 60 FPS sulla stessa mappa con scena attiva, carico e ospiti comparabili. Separare la misura con scena sospesa a lobby vuota. La percentuale GPU è quella del motore 3D più occupato del processo BL2. Un trattino indica dati mancanti.
2. Il profilo privato parte da `ScreenPercentage=50` se l'INI lo consente. A partita verificata, con sospensione abilitata, Monitor attivo, host da solo e finestra nascosta, la mod legge `SCALE DUMP`. Solo una risposta univoca a 50 consente di provare 25, 20 e 10 a intervalli di almeno sei secondi. Ogni modifica richiede conferma. La lettura del parametro non misura la risoluzione interna effettiva di Direct3D.
3. Per i comandi `SHOW` la mod richiede lo stato esplicito delle quattro categorie e delle mesh scheletriche. Verifica ogni variazione singolarmente e lascia inalterate le categorie già spente. Con risposte assenti o ambigue evita gli interruttori. Un ospite interrompe la calibrazione.
4. Provare il lanciarazzi da due posizioni distanti. Il controllo richiede due spari osservati con la stessa arma, almeno 160 unità di spostamento e una successiva conferma che sia il fotogramma sia le coordinate della bocca dell'arma sono rimasti fermi. Non scrive su armi o proiettili.
5. Al primo blocco confermato o errore di applicazione la mod sospende gli esperimenti, mantiene attiva la scena e tenta di annullare i cambiamenti verificabili. Il Monitor seleziona per il prossimo avvio il profilo grafico di ripristino integrato, indicato nel registro come **0.10.2**. La partita resta aperta e la versione installata rimane invariata. Il file `%LOCALAPPDATA%\BL2ModHost\graphics-recovery-0103.json` conserva la scelta. Per una nuova prova, a BL2 e Monitor chiusi, rinominare il solo file di ripristino. Un arresto nei primi 90 secondi mantiene il riavvio di emergenza senza override.

Questa prova richiede ancora Steam, Direct3D e l'adattatore di gioco su Windows. Una VPS senza GPU richiede misure dedicate con rendering software.
