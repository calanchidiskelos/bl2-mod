# Basta Uno

Apri **Basta Uno** sul PC che ospita la cooperativa e conferma l'interruttore **Tutte le zone**. Basta un giocatore al punto di attivazione per i controlli di gruppo compatibili. La preferenza vale anche dopo un cambio di mappa. Per ripristinare il comportamento originale spegni lo stesso interruttore.

Il [componente locale](../../componenti/README.md) richiede PythonSDK e almeno un altro giocatore attivo. Controlla le sezioni della mappa caricate e riconosce le verifiche di presenza collegate a un punto di raduno. Esclude i controlli ambigui e quelli di ripristino dell'arena. Quando la mod si disattiva o termina la cooperativa, tenta di ripristinare solo le proprietà che ha cambiato. Non caricare contemporaneamente il vecchio prototipo `basta_uno.sdkmod`.

## Copertura sperimentale

L'analisi dei dati di mappa ha individuato 45 controlli in 24 pacchetti. Questo conteggio riguarda i controlli individuati, indipendentemente da quanti incontri vengano sbloccati in gioco. Per collaudare un punto, lascia un compagno lontano, attiva la mod e raggiungi il punto con l'altro giocatore. Un compagno rimasto fuori può trovare il passaggio chiuso dopo l'avvio dello scontro.

Vanno verificati separatamente il corno di Terramorphous e l'accesso a Hyperius. Per Capitan Flynt resta necessaria la sequenza di Claptrap. Sono sempre richiesti gli eventuali pagamenti, le interazioni e gli obiettivi di missione.

I riferimenti alle mappe provengono dall'analisi dei [grafi di Borderlands 2](https://apocalyptech.com/games/bl-bpd/) e dei [dati di OpenBLCMM](https://github.com/BLCM/OpenBLCMM-Data/releases/tag/2023-04-21-01).
