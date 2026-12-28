# Prova locale della 0.10.0 su Windows

**Aggiornamento 0.10.2.** Queste misure descrivono il risparmio a lobby vuota. Una prova successiva con un ospite in movimento ha mostrato che la scena sospesa può bloccare l'aggiornamento di `CachedMuzzleLocationFrameNumber` e `CachedMuzzleLocation`. I razzi partivano da posizioni precedenti pur consumando munizioni. Dalla 0.10.2 l'ingresso di un giocatore riattiva la scena in background. Per valutare una VPS senza GPU occorre misurare anche il costo del rendering software durante il combattimento.

Lo scopo della prova è verificare se l'host può mantenere la lobby online e la simulazione attiva sospendendo la scena 3D. Questa versione usa il personaggio host di BL2 e il driver ibrido.

## Risultato del primo collaudo

Su Windows con GPU, nella mappa `PandoraPark_P`, ho alternato la spunta **Sospendi scena 3D in background** sullo stesso processo, con il solo host fermo. Per ogni modalità ho registrato 12 campioni in circa 15 secondi. La finestra è rimasta nascosta in entrambe le prove.

| 0.10.0 | Motore 3D di BL2, media | Tempo CPU di BL2 per secondo | PostRender |
| --- | ---: | ---: | ---: |
| Scena attiva | 20,4% | 0,978 s | 60/s |
| Scena sospesa | 1,0% | 0,764 s | 60/s |

La lettura di `bDisableWorldRendering` sul viewport locale ha confermato entrambi gli stati. Per la GPU ho usato il massimo dei contatori Windows `engtype_3D` del processo a ogni campione. Per la CPU ho diviso la differenza dei tempi del processo per i secondi trascorsi. L'attività del motore 3D può variare con la frequenza della GPU. Questi dati non misurano il consumo elettrico.

Un ospite ha potuto entrare nella partita pubblica con la scena sospesa. Il Monitor ha registrato due giocatori, squadre corrette, 60 richiami al secondo e nessun errore delle mod nel campione. La prova è breve. Restano da verificare gli scontri, il cambio mappa, la lobby piena e la tenuta prolungata. L'avvio su CPU senza GPU richiede ancora una [prova separata su Ubuntu](PROBE.md).

## Come ripetere la verifica

1. Conserva una copia della 0.9.11 e verifica il salvataggio prima di aggiornare con l'host da solo.
2. Attendi che il Monitor indichi la rete online, le mod attive e **Scena 3D sospesa**.
3. Con l'host fermo e senza ospiti, togli la spunta. Attendi **Rendering ordinario** e misura il processo di BL2. Ripeti con la spunta attiva senza cambiare mappa.
4. Verifica la frequenza in **Prestazioni**, il numero di giocatori, gli errori e la continuità dei campioni. Se il grafico passa a tick/s, registra separatamente quella serie.
5. In caso di anomalie togli la spunta per riattivare il rendering. Per tornare alla 0.9.11 attendi che l'host sia solo, salva ed esci, chiudi il Monitor e ripristina il pacchetto verificato della versione precedente insieme ai relativi file della mod. Conserva i salvataggi più recenti.
