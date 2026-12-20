# Basta Uno

Prima mod sperimentale di **BL2 Mod**. L’obiettivo è consentire a un giocatore di avviare uno scontro mentre i compagni sono altrove. Al momento il pannello verifica la logica in simulazione e genera comandi sperimentali. L’esecuzione su una partita Steam resta da verificare.

## Una prova di un minuto

Apri **Controlli → Draghi Antichi → Cristallo di evocazione**. Scegli tre giocatori con uno solo presente. A interruttore spento il simulatore attende gli altri due. Attiva **Basta un giocatore** e il simulatore consente il passaggio. Porta a zero i presenti e la prova torna in attesa.

![Simulazione con tre giocatori e un solo giocatore presente](../../docs/prova.png)

**Ripristina** annulla le selezioni della mod nel pannello. Chiudendo il programma si perdono le prove in corso.

## Profili disponibili

| Zona | Punti simulabili |
|---|---|
| Winged Storm | Cristallo dei Draghi Antichi e cancello, separatamente |
| Writhing Deep | Due zone di attivazione di Haderax |
| Marcus’s Mercenary Shop | Campane di Tinder Snowflake |
| Gluttony Gulch | Ascensore per Wattle Gobbler |
| Rotgut Distillery | Interazione nella zona del matrimonio |
| Wam Bam Island | Manovella di accesso |
| Hallowed Hollow | Ruota del campo |

Le nove prove riguardano undici controlli. I file sperimentali propongono il cambio da `True` a `False` di `bCheckForAllPlayers` o `bAllActorsInVolumes`. Sono esclusi i nodi identificati come reset dell’arena. Un controllo superato potrebbe comunque lasciare altri requisiti di missione o bloccare l’accesso di compagni rimasti fuori.

**Esporta ZIP** genera le coppie di file per le prove selezionate nella mod. I valori di ripristino provengono dai dati di riferimento. Il pannello non legge i valori della partita. L'archivio contiene solo testo. Resta da verificare se la console della build Steam accetterà i comandi.

## Casi da verificare in cooperativa

| Incontro | Cosa osservare |
|---|---|
| Terramorphous | Verificare se il corno appare utilizzabile, se si sente l’attivazione e se il boss compare quando un compagno resta lontano. Il reset dell’arena deve restare intatto. |
| Hyperius | Distinguere il momento in cui si paga o si usa la leva dalla chiusura del cancello. Nei dati analizzati il parametro di gruppo è già su `False`. |
| Capitan Flynt | Attendere l’arrivo di Claptrap prima di valutare l’apertura. La sequenza di Claptrap rimane invariata. |

Questi tre casi sono consultabili senza generare comandi. Per la prossima verifica è utile confrontare lo stesso punto con un compagno lontano e con il gruppo riunito. Annota l’eventuale messaggio esatto. **Registro → Salva diagnosi** raccoglie soltanto lo stato del pannello e le indicazioni disponibili nel log locale. Non legge lo stato interno del corno o della leva.

I riferimenti alle mappe provengono dall'analisi dei [grafi di Borderlands 2](https://apocalyptech.com/games/bl-bpd/) e dei [dati di OpenBLCMM](https://github.com/BLCM/OpenBLCMM-Data/releases/tag/2023-04-21-01). Il programma può essere avviato senza scaricarli.
