# BL2 Mod Server 0.10.6 · ramo sperimentale

Menu interno sperimentale per **Borderlands 2 su Steam, Windows, build 9218157**. Il profilo del Monitor riguarda il PC host. In cooperativa gli ospiti possono entrare senza installare il Monitor.

## 0.10.6 · Primo assortimento dei distributori

Il controllo del primo assortimento riguarda i tre distributori standard in denaro. Marcus vende armi, il distributore di munizioni vende anche mod granata e quello di cure vende anche scudi e mod di classe. Il filtro dell’equipaggiamento funziona anche nelle mappe senza tabelle di denaro utilizzabili dai nemici. Restano le protezioni per missioni, cambi di mappa e acquisti in corso.

## 0.10.5 · Rinforzi, bottino e viaggio in cooperativa

- **Nemici ×2.** Il server ricontrolla a rotazione i gruppi disabilitati. Se una missione prende il controllo di un gruppo e il ripristino è verificabile, il server lo esclude e continua a gestire gli altri. Le ondate già esaurite restano chiuse. Il limite totale dei gruppi idonei resta ×2. Il gioco decide quando far comparire i nemici.
- **Equipaggiamento extra dei nemici.** Per recuperare un’arma o un lanciarazzi, la mod cerca prima i rami ordinari viola e blu compatibili. Se la sola alternativa viola è un’altra mod granata, può scegliere un oggetto blu diverso. Restano il normale tiro E-Tech, le probabilità dei tiri leggendari, le riserve delle missioni e una sola generazione per tiro.
- **Leggendarie.** Su alcune mappe BL2 collega le sei famiglie leggendarie a tabelle miste con perlacee. Nei tiri ordinari la mod cerca la corrispondente famiglia di sole leggendarie già caricata, con i pesi delle famiglie e i controlli sulle singole voci. Il catalogo riconosce anche il lanciarazzi Bunny. Le tabelle miste richiedono il tiro previsto nella terza modalità, dal livello 50 e dal 61 per le perlacee che lo richiedono. Restano i limiti di zona per le serafiche. Le effervescenti non fanno parte dei tiri extra. Nessuna modifica alle ricompense di missione o agli oggetti a terra.
- **Distributori.** Il profilo Server richiede merce dal blu in su e un’offerta leggendaria al rinnovo dei distributori standard. Il filtro riguarda armi, scudi, mod di classe e mod granata. I lanciarazzi nelle tabelle miste ordinarie del bottino passano da peso 80 a 40 e conservano il recupero dopo una lunga serie senza lanciarazzi.
- **Onslaught di Axton.** Con l’host separato, il server verifica le sovrapposizioni dello stesso grado e con gli stessi effetti su corsa e danno. Dopo due rilevamenti può chiedere a BL2 di disattivare una vecchia copia di almeno otto secondi. Conserva quella più recente e controlla l’esito prima di proseguire. Il controllo riguarda le istanze attive, senza cambiare velocità base, scudi, punti o profilo. Una sovrapposizione da sola non dimostra l’uso di altre mod.
- **Viaggio con E.** Prima del conto alla rovescia il server riconosce anche il menu dell’ospite che sta usando una stazione di viaggio rapido. I compagni possono avere il distributore aperto. Una richiesta di viaggio verificata può annullare tramite BL2 un’offerta di scambio ancora aperta fra altri due ospiti. Aprire l’elenco delle destinazioni non annulla uno scambio. Durante il trasferimento di oggetti, i salvataggi, i duelli o una rianimazione restano le protezioni. Se la richiesta non raggiunge l’host o BL2 non conferma la chiusura, il viaggio può richiedere un nuovo tentativo.
- **Teleport.** `!tp team` mostra anche i compagni temporaneamente occupati e omette l’host separato. Il salto richiede sempre una destinazione verificata.
- **Monitor → Prestazioni.** In **Gruppi ×2** trovi gruppi isolati, recuperati dal controllo rapido e già esauriti al primo controllo nella mappa. In **Sessione** trovi le verifiche dei menu, quante hanno riconosciuto la stazione dell’iniziatore e i casi lasciati ai controlli del gioco. I contatori di Onslaught indicano il massimo delle copie sovrapposte, le rimozioni verificate e i casi non confermati. Anche `prestazioni.log` registra i dati aggregati. I controlli dei menu non indicano quanti viaggi sono riusciti.

## 0.10.4 · Collegamento al Monitor e backup

- Se Windows sta sostituendo un file durante la lettura o impedisce temporaneamente la scrittura, BL2 scarta il campione e riprova con dati nuovi. Dopo più conflitti distanzia i tentativi. Il registro `unrealsdk.log` indica la sospensione e la ripresa. Un cambio di processo o di sessione interrompe il collegamento.
- Al ritorno dei dati il profilo conserva le scelte di F8. Prima del ripristino dopo un viaggio ricontrolla host, mappa e personaggio. Un elenco vecchio o incompleto non autorizza «Salva ed esci».
- Con Host permanente e Nemici e bottino attivi in cooperativa, la verifica dei giocatori vicini ai rinforzi continua anche se il Monitor perde il collegamento. Restano i limiti sulle ondate e il moltiplicatore ×2.
- I backup periodici proseguono anche dopo l’ottava copia distinta. I salvataggi invariati riutilizzano l’archivio verificato. Le copie precedenti restano su disco.
- Quando nella lobby pubblica restano l’host separato e tre ospiti per almeno cinque secondi, la mod chiede una volta a BL2 di aggiornare l’annuncio. Il controllo funziona anche senza telemetria del Monitor e lascia al gioco il conteggio dei posti liberi. Il quinto posto locale non garantisce che il riquadro amici mostri 4/5 o che la partita compaia nella ricerca.

## Esperimento 0.10.3 · Rendering minimo

Il Monitor richiede una finestra 960×540 a 60 FPS, senza modificare il file personale di BL2. Il profilo privato riduce illuminazione dinamica, effetti, decalcomanie e vegetazione. Quando trova il post-processo standard del gioco usa `RyanScenePostProcess`. PhysX rimane al livello minimo. Nessuna modifica a fisica di gioco, tick di armi e personaggi o DLC in Steam.

La scala richiesta nel profilo è 50% quando sono presenti entrambe le opzioni di scala. Con l'host da solo e nascosto, la prova prosegue per gradi solo con riscontro del motore. Una lettura assente lascia la scala non verificata. Vedi [criteri di verifica e ripristino](vps/TRIAL.md).

In **Prestazioni** il Monitor affianca alla CPU l'utilizzo del motore GPU 3D più attivo di BL2, se disponibile. Il registro riporta il picco per intervallo. La scheda **Danni** conta i cambi osservati del tempo di sparo dell'arma principale degli ospiti e i blocchi confermati del punto di sparo. Il campionamento può raggruppare più colpi e non conta i proiettili o i danni effettivi.

## Esperimento 0.10.2 · Scena sospesa solo con l'host da solo

Il Monitor lascia BL2 in background. Con **Sospendi scena 3D solo senza ospiti** può sospendere il rendering a lobby vuota. Al primo segnale di ingresso lo ripristina anche se il nuovo giocatore deve ancora comparire nell'elenco. La scena rimane attiva con ospiti, durante il viaggio e quando mancano conferme. Dopo l'ultima presenza rilevata attende almeno dieci secondi e verifica i posti e le connessioni prima di sospendere di nuovo la scena.

Durante il collaudo della 0.10.1, con la scena sospesa l'host riutilizzava il punto di sparo del lanciarazzi anche quando il giocatore si spostava. Riattivando la scena, il punto di partenza dei razzi ha ripreso a seguire il personaggio. L'ottimizzazione della GPU si applica quindi solo all'attesa degli ospiti.

## Esperimento 0.10.1 · Ingressi e uscite dalla lobby

Due arresti in partita hanno segnalato `sockets.cpp(665)` e `connectionExists(id)` in `bifrost.dll`. La libreria si aspettava una connessione che non trovava più. Altri arresti con lo stesso codice Windows `0xC0000409` sono avvenuti durante la chiusura dopo un errore differente. Il solo codice non distingue i due casi.

La 0.10.1 rimanda l'aggiornamento dei posti e le chiamate di silenziamento quando BL2 segnala ingressi, viaggi o conteggi discordanti. Per la voce attende anche che l'ospite abbia caricato il personaggio. Se manca l'identificativo SHiFT, verifica che l'identità provvisoria resti uguale per due controlli consecutivi. Il filtro vocale può quindi entrare in funzione con un breve ritardo. I controlli riducono le chiamate durante le transizioni. La validità interna della connessione in Bifrost resta da verificare in partita.

I rapporti locali in `Server\Arresti` distinguono l'ultima lettura della lobby dal campione di prestazioni precedente. Riportano solo dati disponibili e verificati, come versione, stato della scena, numero di ospiti e stati sintetici dei filtri. Il Monitor non legge né salva immagini della memoria. Per il collaudo, controlla che un ospite possa entrare, caricare il personaggio, uscire e rientrare con lo stesso processo BL2. Verifica che nel registro il filtro vocale sia confermato dopo il caricamento e che i posti tornino disponibili dopo l'uscita.

## Esperimento 0.10.0 · Host con scena 3D sospesa

Questo ramo prova a ridurre il lavoro grafico sul PC che ospita la partita. La base di ripristino è il tag `server-v0.9.11`. L'host resta un personaggio di BL2, con la stessa lobby di cinque posti. Per avviare il gioco, il menu e l'interfaccia servono ancora Steam, una sessione grafica e Direct3D 9.

Il risparmio grafico è selezionato all'avvio. L'opzione agisce sulla vista locale del personaggio abbinato solo a partita online avviata, con la finestra nascosta. Dalla 0.10.2 richiede anche l'assenza di ospiti. La dicitura **Scena 3D sospesa** indica che BL2 ha confermato la modifica. Togli la spunta o premi **Mostra BL2** per riprendere il rendering. Il Monitor rinnova la richiesta ogni cinque secondi. Se i rinnovi cessano, la richiesta scade entro dodici secondi e il gioco ripristina la vista al successivo controllo. La mod rispetta una sospensione già gestita dal gioco.

Se per 250 ms manca `PostRender`, l'host collegato può proseguire tramite `PlayerTick` del giocatore locale. In **Prestazioni**, i tick/s indicano la frequenza dei cicli di gioco e gli FPS la frequenza dei richiami di rendering, che possono continuare anche a scena sospesa. Per i test con un avvio privo di `PostRender` è disponibile la variabile di processo `BL2_MOD_VPS=1`. Il Monitor Windows usa l'avvio ordinario.

Il [collaudo su Windows](vps/TRIAL.md) descrive le misure con e senza scena. La [prova grafica per Ubuntu](vps/PROBE.md) verifica separatamente il rendering software a 32 bit. Resta da collaudare una partita completa su una VPS senza GPU.

## SDK BL2 Mod · anteprima 0.9.11

Il Monitor 0.9.11 richiede **cinque posti totali**, con quattro ospiti nella squadra principale e l’host in una squadra separata. La versione stabile servita dall’Updater resta la 0.8.46. Le indicazioni sul profilo a cinque posti e sul driver si riferiscono all’anteprima.

Il [driver nativo](native/SDK.md) gestisce le registrazioni delle mod e la consegna ai gestori. UnrealSDK fornisce ancora le chiamate sincrone del motore, la console interna e gli oggetti di gioco. Per abilitare il driver sul server, estrai la [console 0.3.0](native/README.md) in `%LOCALAPPDATA%\Programs\BL2 Mod\Indipendente\0.3.0` prima di avviare il gioco. Il server controlla l’hash della DLL a 32 bit. Se manca o non è valida, conserva il collegamento precedente. Cerca **Driver nativo 1 attivo** nel registro di gioco per verificare il caricamento.

**Verifica.cmd** controlla le registrazioni fuori dalla partita. **Collegamento.cmd** confronta il profilo attivo con quello a cinque posti e controlla i nomi delle funzioni dichiarate dal gioco in sola lettura. La presenza di una funzione non certifica la consegna dell’evento. I moduli attivi della console senza UnrealSDK richiedono una sessione separata con al massimo quattro partecipanti.

### Novità della 0.9.11

**Salva ed esci prima degli aggiornamenti.** Con Monitor e Updater dalla 0.9.11, **Apri monitor** può chiedere al vecchio Monitor di salvare e chiudere BL2 prima di aprire una versione più recente. La richiesta vale una sola volta per la partita abbinata. Con ospiti, cambio mappa o dati incerti, l’aggiornamento si ferma. Quando l’host è solo, premi **Verifica** e riprova. Il download, la chiusura del Monitor e **Ferma monitor** lasciano aperta la partita.

Il gioco controlla di nuovo la squadra subito prima di eseguire il salvataggio nativo. Il Monitor aspetta il ritorno al menu principale, verifica che BL2 abbia riscritto lo slot giusto, controlla l’integrità e verifica la copia ZIP. Chiede la chiusura normale solo con una nuova conferma del menu. In caso di errore, controlla **Attività** e **Mostra BL2**. L’Updater aspetta l’uscita regolare prima di aprire il nuovo Monitor. Il backup periodico continua a copiare i file già scritti da BL2.

### Novità della 0.9.10

**Prestazioni → Danni** mostra gli ultimi dieci secondi per ciascuno dei quattro posti ospite. Confronta il danno in ingresso sull’IA prima delle riduzioni con la perdita di scudo e salute misurata sull’host. Mostra il ping del posto e distingue cali, protezioni note, eventi senza calo e misure incerte. Il Monitor salva le stesse informazioni in `prestazioni.log` con orario e mappa.

**Come leggere il segnale.** Tre eventi consecutivi senza calo sullo stesso bersaglio nello stesso intervallo fanno comparire «Da verificare». Un evento può derivare da un singolo pallino o da danno nel tempo. Le resistenze, le abilità e la salute residua possono spiegare differenze fra i totali. L’host vede solo gli eventi che riceve e non può stabilire da solo se un colpo visto dal giocatore sia andato perso in rete. Un evento con dati incompleti resta incerto, anche quando il bersaglio scompare.

**Teleport delle missioni.** Se il rombo porta a un’uscita occupata da un giocatore, anche dall’host separato, il comando cerca un punto libero vicino alla stazione. Controlla terreno, ostacoli, dislivello e vincoli di missione. Quando non può verificare l’arrivo, ferma il salto e ne indica il motivo.

### Novità della 0.9.9

**Grado Duro** mantiene i 50 punti percentuali aggiuntivi per tutte e 14 le categorie. Il registro dell’host verifica separatamente danno e velocità di ricarica sull’arma principale. Distingue chi ha riposto l’arma da chi ha dati illeggibili. Attende due secondi prima di segnalare una variazione limitata alle armi. Questa attesa riguarda solo il messaggio.

**Bottino dei nemici** prova una tabella ordinaria viola o blu verificata se un tiro leggendario extra non trova nessuna tabella speciale utilizzabile. La scelta avviene prima della generazione. Ogni tiro chiede al gioco al massimo un oggetto. Restano protetti i premi di missione e il bottino originale.

**Prestazioni → Nemici e bottino** indica quante estrazioni riuscite hanno usato una tabella alternativa e quanti tiri blu sono saltati perché tutte le categorie erano protette. Le estrazioni recuperate sono già comprese nelle riuscite. La rarità registrata è quella dell’oggetto effettivo.

### Novità della 0.9.8

**Grado Duro +50%** si attiva all’avvio dell’host dal Monitor. Aggiunge 50 punti percentuali ai bonus personali abilitati. Chi ha già il 12% sul danno dell’arma ottiene il 62% durante la partita. Le percentuali nel profilo e i gettoni restano personali. Con **F8 → 5 → 2 → 5** l’host può sospendere il bonus fino al prossimo avvio. Il comando degli ospiti `!mods` non comunica lo stato del bonus.

**Bottino extra durante i viaggi.** Il server sospende i controlli durante il conto alla rovescia, verifica per due volte la nuova mappa e il personaggio e distingue le tabelle scaricate da quelle ancora attive. Se BL2 ha già ripristinato i valori, la mod verifica i dati prima di procedere. Il cambio di mappa non autorizza a sovrascrivere modifiche di origine incerta.

Se il ripristino non è verificabile, l’host sospende il profilo automatico e mantiene l’avviso. **F8 → 5 → 2 → 2** mostra il resoconto locale. Il Monitor scarta le misure scadute e può tornare a leggere presenze e prestazioni appena conferma la sessione originale. Prima di riattivare le mod usa **Salva ed esci** a lobby vuota e riavvia BL2 dal Monitor.

### Novità della 0.9.7

**Nemici ×2.** Sul profilo Server la ricerca considera anche i livelli delle altre mappe e dei DLC. Il controllo riguarda la struttura di ciascun gruppo, i punti di comparsa, le fazioni, le varianti e le tabelle di bottino. Sono ammessi più gruppi ordinari di Loader, Hyperion, Thresher e Stalker quando tutte le opzioni superano i controlli. Boss, missioni, incontri con script, alleati, gruppi speciali e varianti non verificate restano esclusi. Una singola variante incompatibile può escludere l’intero gruppo.

Il ×2 aumenta il limite totale di nemici di ciascun gruppo idoneo. BL2 conserva il controllo delle ondate. Le presenze simultanee aggiuntive aumentano gradualmente con gli ospiti vicini in combattimento. Il numero di nemici visibili in un dato istante può quindi essere inferiore al doppio.

In **Prestazioni → Gruppi ×2** si vedono i gruppi gestiti e le esclusioni per sei motivi. La scheda distingue gruppi disabilitati, aree escluse, script o missioni, gruppi speciali, varianti non riconosciute e dati non verificati. Durante la scansione parziale i conteggi possono cambiare. Un trattino indica che manca una misura recente. Zero indica un conteggio effettuato.

**Equipaggiamento bonus.** La mod riconosce i pesi dinamici standard delle tabelle blu e viola. Quando le missioni riservano alcune famiglie, il selettore cerca fra quelle libere e convalidate. Dal livello di generazione 12, dopo due equipaggiamenti bonus consecutivi senza armi il tiro successivo dà priorità a un’arma. Resta la preferenza crescente dopo cinque armi senza lanciarazzi. Dopo dieci equipaggiamenti bonus senza lanciarazzi la mod cerca un ramo compatibile dedicato, anche se nel frattempo sono usciti solo altri tipi di oggetti.

Per un tiro viola sono possibili alternative E-tech già caricate. Il selettore sceglie la tabella prima di chiedere al gioco di generare l’oggetto. Ogni tiro usa al massimo una generazione. Se tutte le alternative ammesse sono riservate o indisponibili, il tiro viene registrato fra le tabelle mancanti. La mod mantiene i vincoli di livello e le probabilità dei tiri leggendari. Il bottino originale e le ricompense delle missioni restano invariati.

**Rarità.** La scheda **Nemici e bottino** usa la definizione dell’oggetto effettivamente generato anche per granate, reliquie, scudi e mod di classe riconosciuti. Una reliquia blu ottenuta da una tabella viola viene contata come blu. Le definizioni ambigue restano nella categoria non identificata.

### Novità della 0.9.6

**Prestazioni → Sessione.** Il Monitor gestisce i quattro posti degli ospiti e il recupero dell’host. BL2 continua a sincronizzare la partita. Gli ospiti possono usare il gioco originale. Il servizio usa il collegamento locale già attivo, senza aprire porte o inviare dati a nuovi servizi.

Per ogni posto occupato la scheda mostra durata osservata, ultimo ping, mediana, P95, variazione assoluta e numero di campioni. Il P95 è il valore entro cui ricade almeno il 95% delle letture. La finestra comprende al massimo 60 misure negli ultimi 3 minuti. Le letture arrivano normalmente ogni 3 secondi. La scheda **Rete e mod** mantiene il proprio intervallo di 10 secondi. Un valore mancante resta distinto da un posto libero. La variazione del ping non misura la perdita di pacchetti.

- Con meno di tre misure valide la qualità è ancora in osservazione. Tre ping di almeno 150 ms fra gli ultimi cinque indicano **Ping alto**. Due variazioni di almeno 40 ms fra le ultime cinque letture indicano **Variabile**.
- Il Monitor conferma un posto libero su due letture separate da almeno due secondi. Il cambio di occupante azzera le misure del posto. Il cambio mappa, una pausa nei dati oltre 10 secondi o un riavvio azzerano il confronto tra ospiti. Le durate ripartono dalla nuova osservazione.
- Dopo un’uscita il server attende almeno 5 secondi di stabilità e può chiedere a BL2 di aggiornare i posti disponibili. Controlla la modalità online, l’identità della sessione, i limiti, le squadre e la fine di salvataggi e viaggi. Al massimo una richiesta ogni 30 secondi. La visibilità effettiva nella ricerca dipende anche dal servizio di gioco e dai filtri degli ospiti.
- Il registro locale `%LOCALAPPDATA%\BL2 Mod\Server\sessioni.log` conserva gli eventi anonimi in due file da circa 256 KiB. La sola scomparsa di un ospite non permette di distinguere un abbandono volontario da una disconnessione. Un arresto riconosciuto dell’host viene annotato separatamente con il codice di uscita.

**Recupero.** Dopo un arresto riconosciuto, il Monitor riavvia BL2 tramite Steam e verifica nuovamente la sessione. Dopo un’ora di esecuzione continua si rinnova il limite di tre tentativi. La partita riprende dal salvataggio abbinato. Gli ospiti devono rientrare. Una chiusura normale, un problema di ping o dati scaduti non fanno terminare o riavviare una partita.

**Fluidità.** La ricerca di nuovi gruppi di nemici passa gradualmente da 75 a 50 e 25 ms per ciclo quando i controlli in background rallentano. Sono obiettivi di tempo, il blocco in corso può richiedere più tempo. Dopo più picchi misurati nella generazione o raccolta del bottino la mod distribuisce temporaneamente il lavoro su più fotogrammi. Restano i moltiplicatori ×2, i controlli dei gruppi esistenti, i comandi e le protezioni delle missioni.

**Grafica dell’host.** All’avvio dal Monitor viene richiesta una copia leggera di WillowEngine.ini in `%LOCALAPPDATA%\BL2ModHost\MonitorEngine.ini`. Restano la finestra 1024×576 in background, il limite di 60 FPS, audio e interfaccia. La mod riduce fra l’altro ombre ed effetti ottici. Il gioco continua a richiedere una GPU compatibile. Il Monitor lascia intatto il file personale. Se la copia non è sicura o dopo un arresto riconosciuto entro i primi 90 secondi, usa la configurazione abituale per il successivo avvio. La richiesta del profilo non certifica da sola l’applicazione di ciascun effetto da parte del gioco.

### Novità della 0.9.5

Queste regole hanno la precedenza sulle descrizioni delle versioni precedenti per il profilo Server del Monitor. Restano cinque posti, nemici ×2 e risorse compatibili ×2. Il bottino originale di BL2 resta a terra, compresi gli oggetti di missione. La mod non moltiplica questi ultimi.

**Rinforzi.** I gruppi compatibili ricevono posti extra in modo graduale quando gli ospiti vicini combattono. Con carico alto o dati scaduti le nuove aperture si fermano. L’host separato non attiva i rinforzi. La variante Badass o Super Badass richiede una composizione compatibile già disponibile nel gruppo. Il gioco conserva le proprie ondate e i nemici già presenti.

**Ricompense dei nemici.** La resistenza usa la salute massima e lo scudo massimo, con un contributo dello scudo limitato alla salute. Per ogni livello sopra il livello mediano degli ospiti il valore aumenta del 5%, fino al 15%. I tiri aggiuntivi dipendono dal rapporto con la salute di riferimento al livello del nemico.

| Resistenza | Tiri per equipaggiamento bonus | Possibilità base di un tiro leggendario extra |
| --- | --- | --- |
| Sotto 1,5× | Solo risorse | — |
| Da 1,5× a meno di 2× | 30% per un blu | — |
| Da 2× a meno di 3× | Un blu | 0% |
| Da 3× a meno di 5× | Un viola | 0% |
| Da 5× a meno di 10× | Due viola | 0% |
| Da 10× a meno di 20× | Due viola | 15% |
| Da 20× | Tre viola | 30% |
| Boss raid riconosciuto | Tre viola | 50% |

Dopo 15 uccisioni resistenti senza un leggendario bonus confermato la probabilità aumenta di un punto per uccisione idonea, fino a 15 punti in più. Dopo cinque armi bonus senza lanciarazzi aumenta la preferenza per questa famiglia. A dieci ha priorità se la tabella delle armi lo consente. La mod cerca anche di variare categoria, produttore ed elemento. BL2 sceglie le parti effettive.

I tiri dipendono dalle tabelle già caricate e convalidate. Sono possibili alternative di rarità inferiore e tiri senza esito. E-tech, perlacee e serafiche dipendono dai contenuti disponibili. Per le perlacee e le serafiche servono la terza modalità e almeno il livello 50, con livello 61 per alcune perlacee. Le serafiche richiedono anche il DLC e la zona corrispondenti. Nessun caricamento forzato di pacchetti.

**Risorse della squadra.** Il primo bonus può dare priorità a salute sotto il 30%, razzi esauriti e altre munizioni sotto il 25%, in quest’ordine. Con munizioni piene per tutti gli ospiti verificati la probabilità di tentare l’eridio nel primo bonus sale dal 5% al 15%. Con salute piena diminuiscono le cure. La lettura degli ospiti avviene a rotazione e si sospende sotto carico elevato.

**Fluidità e diagnosi.** I tiri di equipaggiamento extra vengono distribuiti su più fotogrammi. La coda contiene al massimo 48 tiri, scade dopo quattro secondi e scarta gli extra non più validi al cambio di gruppo o mappa. In **Prestazioni → Nemici e bottino** si vedono combattimenti, uccisioni, rarità, famiglie, tempi e tiri mancati. Un oggetto di rarità incerta resta nella categoria sconosciuta.

In caso di arresto anomalo riconosciuto il Monitor conserva fino a 12 rapporti locali in `%LOCALAPPDATA%\BL2 Mod\Server\Arresti`. I rapporti includono codici e contatori recenti, senza nomi, chat o immagini della memoria. Il codice di uscita da solo non identifica il modulo responsabile. Per verificare un evento che cita `bifrost.dll` confrontare data e ora con il registro Applicazione di Windows.

### Novità della 0.9.4

In **Prestazioni → Partita** trovi i totali dall’avvio delle mod e i picchi dei singoli controlli nell’ultimo intervallo. I contatori riguardano gli eventi osservabili dal server. Un boss entra nel conteggio se è idoneo al bonus. Blu e viola indicano la tabella di provenienza. Un lanciarazzi conta anche fra le armi. Le raccolte confermate richiedono che BL2 attribuisca ancora il pacco al giocatore al momento del controllo. Gli aumenti degli alleati sono misurati a campione per categoria, al massimo ogni cinque secondi.

Lo stato **OK** indica che il controllo periodico ha risposto senza eccezioni. Controlla l’attivazione delle mod separatamente con `!mods` o nel Monitor. In caso di errore il server isola il servizio interessato. Riprende i controlli dopo 2 e poi 8 secondi. Al terzo errore ravvicinato o se il ripristino fallisce, li sospende fino al riavvio. Le richieste di salto e l’accettazione di missioni restano operazioni singole. Per i raduni compatibili caricati a partita in corso, il server può chiedere a BL2 di ricontrollare una presenza già rilevata nell’area. I requisiti della missione restano in vigore.

**Bottino bonus.** Per i nemici con molta salute il riferimento privilegia gli avversari comuni di pari livello. Quando l’host è separato, la stima di riserva considera gli ospiti idonei. Dal livello 12 le tabelle compatibili possono variare la categoria dopo due bonus uguali e favorire un lanciarazzi dopo sette bonus senza. La prima risorsa extra dà priorità alle cure con salute fino al 40% o ai razzi con munizioni fino al 25%, verificando a turno le necessità dei giocatori. Restano esclusi gli oggetti di missione.

## Server su un secondo PC

**BL2-Mod-Server-0.8.46.exe** installa le mod e controlla la partita. Lascia aperti Steam, la sessione Windows, il Monitor e BL2 sul server. Puoi scollegare il desktop remoto e spegnere il PC da cui giochi. Il personaggio dell’host occupa un posto e resta vulnerabile. Lascialo al sicuro.

### Prestazioni in cooperativa

Nell’anteprima 0.9.11 apri **Prestazioni** per confrontare gli ultimi campioni. Il grafico mostra FPS, massimi e P99. Il P99 è la durata entro cui si è concluso il 99% dei fotogrammi, arrotondata al mezzo millisecondo superiore. **Rete e mod** mostra il ping per posto anonimo e la differenza assoluta rispetto al campione precedente. Il trattino indica una misura assente. La variazione tra due letture non misura la perdita di pacchetti. I nomi degli ospiti e gli indirizzi restano fuori dal registro.

Il server valuta il carico ogni secondo. Sotto 58 FPS o con almeno tre fotogrammi oltre 33 ms in un secondo riduce il lavoro differibile. Sotto 50 FPS o con almeno tre fotogrammi oltre 50 ms applica il livello più prudente. Attende due rilevazioni consecutive prima di salire e cinque per scendere di un livello. Le verifiche di accesso, le rianimazioni e i viaggi continuano. Il Monitor registra anche le pause da 1,5 secondi nella stessa mappa durante il campionamento, separandole dalle misure dei normali fotogrammi.

Durante le uccisioni simultanee il server distribuisce i tiri generici di risorse extra su più fotogrammi. In base al carico usa 3, 2 o 1 tiri per fotogramma. La coda delle risorse ha 36 posti. A coda piena il profilo Server 0.9.5 scarta solo i tiri generici che superano il limite. I bonus ancora in coda scadono dopo 3 secondi o se cambia il gruppo, la mappa o la regola. I rilasci originali e le copie dirette delle risorse restano immediati. Per i tiri extra di equipaggiamento la 0.9.5 usa una coda separata di 48 posti, con scadenza a 4 secondi. Nessun oggetto a terra viene eliminato dalla pulizia.

Con il bot già collegato, Telegram avvisa dopo tre finestre consecutive da dieci secondi con sovraccarico confermato. Invia il rientro dopo altre tre finestre sane. Tra due nuovi allarmi passano almeno cinque minuti. Le prove locali del bot usano un destinatario simulato.

**Second Wind** verifica che BL2 attribuisca al giocatore a terra sia la morte di un nemico ostile sia l’uccisione, anche da danno elementale. Se manca la notifica al personaggio dopo 120 ms, la mod prova a richiamare una sola volta il gestore del gioco, entro mezzo secondo e solo se personaggio, mappa e bersaglio sono ancora validi. I PE condivisi da soli non autorizzano il recupero. Non riscrive salute, scudo o conto alla rovescia. Se il gioco ha già notificato l’uccisione o manca il credito personale, non ripete gli effetti.

La raccolta esamina una volta l’elenco dei compagni per selezionare i candidati. Prima di assegnare una risorsa verifica nuovamente che il destinatario sia ancora presente. I controlli periodici di distanza e rete avvengono in momenti diversi dopo il primo controllo. Durante la ricerca degli oggetti il processo in background può leggere insieme campi vicini, conservando le verifiche individuali prima dell’uso.

Nel registro di **Prestazioni**, «monitor» misura il controllo di sessione sul thread di gioco. Il tempo «background» è la durata di un ciclo separato e non misura la durata di un fotogramma. Il ping riportato è quello più alto tra gli ospiti. Un valore alto può riguardare un solo collegamento.

### Pulizia automatica della memoria

La 0.9.4 suddivide i controlli delle cache in tre passaggi sotto carico. Se tre picchi oltre 33 ms si ripetono a un minuto di distanza nella stessa mappa, evita di eseguire questa pulizia nei 750 ms prima e dopo il successivo picco previsto. La ricorrenza non identifica automaticamente la causa. Il timer di pulizia di BL2 e i file originali del gioco restano invariati.

Durante la partita la mod libera gradualmente i dati scaduti dei comandi di teleport, i riferimenti deboli ai nemici scomparsi e i promemoria scaduti della raccolta. Conserva gli arrivi in corso, le prenotazioni valide, le protezioni contro i premi doppi e i dati necessari ai ripristini. La pulizia riguarda la memoria privata delle mod. Non rimuove oggetti dalla mappa, non anticipa la scadenza delle risorse di BL2 e non forza una raccolta globale della memoria.

### Avvio in background

**Avvia host** chiede a Steam di avviare BL2 in finestra. Il Monitor nasconde la finestra appena la riconosce. Quando riconosce l’avvio del gioco, il Monitor riduce a icona la finestra principale di Steam se è aperta e non ci sono finestre di dialogo attive. Puoi riaprirla dalla barra delle applicazioni. Il controllo avviene una sola volta per ogni pressione di **Avvia host**. A ogni riavvio dal Monitor, anche dopo un arresto anomalo, BL2 torna in background.

Il Monitor non cattura immagini né mostra un’anteprima. Puoi seguire la partita da **Attività** e **Prestazioni**. Con BL2 nascosto il mouse resta libero e i clic sul Monitor non arrivano al gioco.

Per configurare l’host o usare **F8**, premi **Mostra BL2** nel pannello principale e seleziona la finestra del gioco. Quando hai finito, chiudi i menu di BL2, torna al Monitor con **Alt+Tab** e premi **Nascondi BL2**. La partita prosegue.

Se premi **Ferma monitor** o chiudi il Monitor mentre BL2 è in esecuzione, la partita resta aperta. Il Monitor rende di nuovo visibile la finestra di BL2 senza attivarla, così puoi accedere al gioco quando vuoi.

### Primo avvio e abbinamento

1. Con BL2 chiuso, apri Steam con il profilo del server. Avvia il monitor, verifica il percorso e conferma **Installa BL2 Mod** o **Aggiorna BL2 Mod**. Il monitor lascia intatti i comandi della console. In caso di conflitti o vecchi file si ferma.
2. Premi **Avvia host** e poi **Mostra BL2**. Nel menu principale scegli un personaggio già salvato e la difficoltà. In **Opzioni di rete → Modalità rete** seleziona **Solo amici online** o **Pubblica online** e torna al menu principale senza premere **Continua**.
3. Torna al Monitor e premi **Abbina personaggio**. Verifica il numero di salvataggio e conferma. Dopo alcuni secondi la mod chiede a BL2 di continuare. Se il gioco chiede conferma della difficoltà, rispondi sul server.
4. Verifica lo stato nel Monitor e, se vuoi, apri **F8** nella finestra di BL2. Se il desktop remoto intercetta i tasti funzione, usa **Ins** mentre il Monitor è collegato. Chiudi il menu e premi **Nascondi BL2** nel Monitor.

Se entri in partita prima di abbinare il personaggio, usa **Salva ed esci** per tornare al menu principale. In cooperativa questo scollega gli ospiti.

### Scegliere l’accesso pubblico

Sul PC host, a gioco chiuso e con il personaggio abbinato, puoi selezionare **Pubblica online all’avvio** e confermare. Il Monitor ricorda la scelta per questo abbinamento. Quando BL2 è in **Solo amici online**, la mod chiede al gioco di passare a **Pubblica online** e attende la conferma prima di continuare. Se BL2 non conferma, l’avvio automatico si ferma. Durante la partita puoi verificare la rete rilevata nel Monitor.

Chiunque può entrare nei posti disponibili e usare il teleport se attivo. Togliere la spunta lascia invariata la rete impostata in BL2. Per tornare a una partita riservata agli amici togli la spunta e seleziona **Solo amici online** nelle opzioni di rete del gioco.

### Riprendere la partita

L’abbinamento resta valido a tutte e tre le difficoltà. Puoi usare la stessa Gaige con lo **stesso salvataggio**, anche dopo un cambio di difficoltà. BL2 gestisce la scelta della difficoltà e i livelli OP. Un’altra Gaige su un salvataggio diverso richiede un nuovo abbinamento. Per cambiare personaggio chiudi BL2 e usa **Rimuovi abbinamento**.

Premi **Avvia host** nel Monitor. Con il personaggio già abbinato, la mod riconosce **Premi qualsiasi tasto** e chiede una sola volta a BL2 di proseguire prima che parta il filmato dimostrativo. Il caricamento e le verifiche di accesso e dei contenuti proseguono in background. La mod lascia intatti i filmati della campagna e le opzioni di avvio salvate in Steam.

Se il Monitor segnala che l’avvio è fermo al titolo, premi **Mostra BL2**. Se il filmato dimostrativo è già partito, usa **Esc** per tornare al titolo. Premi **Invio** sulla schermata **Premi qualsiasi tasto** e poi **Nascondi BL2** nel Monitor.

Se premi **Continua** a mano, il monitor può riconoscere la partita solo nella copia di BL2 che ha avviato. Prima di attivare il profilo verifica il personaggio, il salvataggio e la modalità **Solo amici online** o **Pubblica online**. Se la verifica resta in attesa, chiudi F8 e gli altri menu, torna a piedi e controlla il messaggio nel monitor. Il monitor lascia a te la scelta della rete.

### Mod automatiche sul server

Il Monitor, l'updater e la mod in gioco escludono le funzioni del vecchio editor che scrivevano sul pacchetto di Gaige. Il server installa i propri componenti separatamente e lascia intatti l'eseguibile e i pacchetti originali di BL2. Alcune funzioni, tra cui i posti extra, il viaggio rapido e i filtri del bottino, modificano parametri della sessione in memoria. BL2 continua a salvare normalmente equipaggiamento e progressi di missione.

- **Host permanente**, **cinque posti totali** e **Nemici e bottino** si attivano insieme all’accettazione delle secondarie nei dialoghi dell’host. Con il primo ospite si aggiungono **Raduno con un giocatore** e **Viaggio con E**. Deathtrap resta spento. Anche **Teleport per tutti** parte in automatico, già con il solo host. F7, T e sblocco restano azioni locali.
- **Salta dialoghi** parte disattivato a ogni avvio e il monitor lo lascia spento anche durante il recupero delle mod. Solo **F8 → 5 → 5** lo attiva per la sessione corrente. Se attivo, chiede a BL2 di terminare le battute riconosciute, comprese quelle ECHO. I filmati restano attivi. **F8 → 5 → 2 → Resoconto delle mod** mostra le richieste inviate. Le missioni in dialogo sono una funzione separata.
- Se le voci mancano con **Salta dialoghi OFF**, controlla sul PC di gioco il volume dei dialoghi e i sottotitoli. Su Steam verifica anche **Borderlands 2 → Proprietà → Generali → Opzioni di avvio**. Il parametro `-nosound` disattiva l’audio sul PC dove viene usato. Per verificare il suo effetto sulla cooperativa, riavvia l’host senza quel parametro e confronta una nuova battuta di missione sul PC ospite.
- **[Nemici e bottino](mods/nemici-bottino/README.md)** mantiene il moltiplicatore delle risorse sulle liste compatibili anche quando la mod non modifica alcuna tabella di equipaggiamento. Il filtro dal blu in su resta attivo per scudi, mod granata, mod di classe e reliquie nelle tabelle compatibili. Restano protetti i rilasci di missione riconosciuti.

Quando BL2 estrae un’arma da una tabella mista completa e verificata, i pesi seguono il rapporto **2:3:4**, circa **22,2% bianche, 33,3% verdi e 44,4% dal blu in su**. Nel gruppo dal blu in su la ripartizione è 50% blu, 35% viola incluse le varianti aliene e 15% leggendarie o superiori. La mod ripartisce i pesi in proporzione tra i gruppi disponibili e fa lo stesso tra le rarità dal blu in su. Lascia escluse le righe assenti o disattivate. Il modificatore di BL2 `RareMod` può influire sulle frequenze effettive.

Dopo un cambio mappa il monitor attende due secondi di stabilità e verifica la partita e il personaggio. Se il caricamento ha spento delle mod, prova una volta a riattivare quelle del profilo che erano accese.

Se **Nemici e bottino** resta **PARZIALE** in una partita monitorata in modalità **Solo amici online** o **Pubblica online**, il server attende che la partita sia stabile e verifica di nuovo l’host e la sessione. Prova a riattivare la mod una sola volta per episodio, solo dopo aver confermato il ripristino dei valori precedenti. Se la spegni tu da F8, resta spenta. Il quinto posto, la ripresa automatica e il salto dei dialoghi richiedono una prova in gioco.

Se il monitor sospende il profilo dopo un ripristino incerto, controlla **F8 → 5 → 2 → 2** prima di salvare, chiudere BL2 e riaprire la partita con **Avvia host**. Telegram indica il modulo coinvolto quando il gioco lo riconosce. Se il problema persiste, l’avviso Telegram indica quali funzioni risultano inattive quando il gioco le identifica. Il server riduce le scansioni ripetute del Raduno e distribuisce la raccolta dai contenitori su più passaggi quando il controllo richiede troppo tempo.

Per controllare gli scatti apri **Prestazioni** nel monitor. Con **Host permanente** attivo, lascia F8 chiuso per almeno 10 secondi nella stessa mappa. Lo storico mostra ora locale, mappa, giocatori, personaggi IA caricati (anche alleati), FPS medi, numero di fotogrammi oltre 100 ms e ora del fotogramma più lento. **F8 → 5 → 2 → Resoconto delle mod** mantiene il riepilogo in gioco. Il campione riparte se apri F8, cambi mappa o ruolo oppure l’intervallo tra fotogrammi raggiunge 1,5 secondi.

- La CPU totale e quella del gioco e la memoria disponibile vengono campionate ogni secondo. Per BL2 il 100% equivale a un processore logico occupato. Nello storico trovi i massimi della CPU e il minimo della RAM disponibile per intervallo.
- Le segnalazioni evidenziano fotogrammi oltre 100 ms, media sotto 30 FPS, CPU totale dal 90%, RAM disponibile sotto 1 GiB, picchi dei controlli periodici o del bottino da 8 ms, cicli in background da 250 ms e ping stimato degli ospiti da 150 ms. Il trattino indica una misura assente. Il ping usa il dato replicato da [UE3](https://wiki.beyondunreal.com/UE3%3APlayerReplicationInfo_%28UDK%29).
- Se BL2 espone l’evento di inizializzazione delle IA, lo storico riporta quante IA hanno iniziato l’attività durante il campione, il massimo per fotogramma e il numero nel fotogramma più lento. Il conteggio include anche alleati e personaggi caricati con la zona. Un picco suggerisce un intervallo da controllare, senza dimostrare la causa di uno scatto.
- Alla fine di ogni riga trovi i millisecondi dedicati ai controlli e al bottino durante il fotogramma più lento. Se un controllo ha richiesto almeno 1 ms, compare anche il nome di quello più lungo su quel fotogramma. I massimi dei dieci secondi possono riferirsi ad altri momenti. Durante i caricamenti le misure di rete e i giocatori non confermati restano vuoti.
- Se scatta solo l’IA, confronta l’orario con FPS dell’host, carico CPU, IA e ping. I picchi nello stesso intervallo sono indizi. Il monitor non misura i tempi interni dell’IA, la perdita di pacchetti o gli FPS del PC ospite.
- Il monitor mostra gli ultimi 100 intervalli. Conserva solo sul server due registri da massimo 1 MiB ciascuno, `%LOCALAPPDATA%\BL2 Mod\Server\prestazioni.log` e `prestazioni-precedenti.log`, senza nomi o identificativi di giocatori.

Se Windows blocca temporaneamente la lettura della sessione o la scrittura dello stato, la mod riprova nei successivi quattro controlli. Verifica di nuovo la sessione e invia dati aggiornati senza ripetere il comando di avvio.

Il monitor riconosce alcuni arresti anomali e chiede a Steam fino a tre riavvii, dopo 15, 45 e 120 secondi. Una chiusura volontaria, un blocco senza uscita, il ritorno al menu o una disconnessione richiedono un intervento. **Ferma monitor** lascia aperto BL2 con le mod correnti. Per spegnerle usa **F8 → 5 → 3**. Se Windows viene riavviato, accedi e riapri il monitor. Avviando il gioco direttamente da Steam le mod partono spente.

Il monitor conserva l’impronta del personaggio abbinato in `%LOCALAPPDATA%\BL2 Mod\Server`. Il collegamento locale con BL2 non richiede password, porte aggiuntive o un servizio di rete. Host permanente controlla tutti i salvataggi dei personaggi locali, anche se ci sono più profili, all’attivazione e ogni 15 minuti per tutta la sessione. Se la copia periodica fallisce, il Monitor e F8 mostrano l’avviso fino a una verifica riuscita. Il server riprova dopo un minuto e il bot già configurato segnala il problema se persiste per 20 secondi. Conserva una copia separata dei salvataggi importanti.

### Notifiche Telegram facoltative

1. Sul server apri **Telegram · OFF** nel monitor. Incolla il token del tuo bot dedicato nel campo mascherato. Tieni il token fuori dai messaggi, dalle schermate e dai file condivisi.
2. Invia nella chat privata del bot il comando `/start` seguito dal codice mostrato. Il pulsante **Copia** copia il comando completo. Entro dieci minuti premi **Collega e attiva** nel monitor. La verifica richiede un solo mittente privato corrispondente. Se il bot usa già un webhook o ci sono troppi messaggi in attesa, il monitor interrompe l’abbinamento e lascia intatte le altre configurazioni.
3. Premi **Invia prova**. Il monitor conserva il collegamento in Gestione credenziali di Windows per il profilo corrente su quel PC. **Scollega** spegne gli avvisi e rimuove la credenziale locale. Per revocare il token del bot usa [@BotFather](https://t.me/BotFather).

Il monitor avvisa quando la partita è effettivamente iniziata, dopo un arresto anomalo riconosciuto, durante i tentativi di riavvio e alla ripresa. Per evitare avvisi durante i passaggi normali aspetta che il problema persista.

| Attesa | Quando arriva l’avviso |
| --- | --- |
| 20 secondi | L’avvio richiede un intervento sulla rete, sul personaggio, sulla difficoltà o sui menu. Vale anche per il profilo sospeso e le mod spente o parziali. |
| 45 secondi | BL2 non invia dati validi al monitor. |
| 2 minuti | Il monitor attende ancora il menu principale con **Continua** disponibile o il caricamento della mappa. |

Il monitor raggruppa gli avvisi ripetuti e usa testi predefiniti. La chat non comanda il gioco. Il monitor deve restare aperto e connesso a Internet. Segnala nella finestra eventuali problemi di consegna. Se l’intero PC si spegne, il bot sullo stesso PC non può avvisare.

### Aggiornare il monitor da GitHub

1. Scarica [Updater-Server.exe](https://github.com/calanchidiskelos/bl2-mod/releases/download/server-v0.8.46/Updater-Server.exe) una volta sul PC host. Tienilo nella stessa cartella di **BL2-Mod-Server-0.8.46.exe** e conserva i nomi originali. Se manca il monitor, puoi scaricarlo anche da una cartella vuota con il solo updater.
2. Apri **Updater-Server.exe**. Il controllo usa il profilo GitHub CLI del PC host con accesso al repository privato. Per accedere, apri un nuovo terminale sul server e usa [gh auth login](https://cli.github.com/manual/gh_auth_login) con `gh auth login --hostname github.com --web`. In alternativa seleziona **Usa token temporaneo** e inserisci sul server un token GitHub fine-grained limitato a `calanchidiskelos/bl2-mod`, con **Contents** in sola lettura. Premi **Verifica**. L’updater tiene il token in memoria per questa operazione. Evita di condividere il token o di salvarlo nella cartella del programma.
3. Confronta la versione locale con quella disponibile. **Aggiorna** scarica il nuovo monitor accanto al precedente, verifica dimensioni e SHA-256 e conserva gli altri file. Questo passaggio si può fare anche durante una partita. Il controllo parte solo quando apri l’updater o premi **Verifica**.
4. Con Monitor e Updater dalla 0.9.11, premi **Apri monitor** quando l’host è solo. Se stai passando da una versione precedente, prima usa **Salva ed esci** in BL2, chiudi il gioco e il vecchio Monitor. Se necessario, conferma **Aggiorna BL2 Mod** per aggiornare anche i file della mod in Steam. Il personaggio rimane abbinato. Quando compare **BL2 Mod verificato**, premi **Avvia host**.

Lo stesso repository privato ospita due tipi di release. Per pubblicare un aggiornamento del monitor compila con `python build_setup.py --server percorso-archivio-willow2 cartella-output` e `python build_setup.py --server-updater cartella-output`. Dopo i test crea una release stabile **senza contrassegnarla come ultima** (`--latest=false`) con tag `server-vX.Y.Z`, file `BL2-Mod-Server-X.Y.Z.exe` e `Updater-Server.exe`. L’updater sceglie la versione server stabile più alta. La release più recente per **Updater.exe** sul PC di gioco mantiene il tag `vX.Y.Z` e i suoi pacchetti separati. I singoli commit e le bozze non attivano aggiornamenti.

## Installazione standard della 0.8.11

La 0.8.11 introduce due prove indipendenti in **F8 → 5 → 4 → Cooperativa**. L’host può rimanere fermo durante i raduni compatibili e può abilitare un quinto posto. Entrambe le opzioni partono spente. La verifica online in cinque è ancora da fare.

Per passare le mod a un amico basta il file **BL2-Mod-Setup-0.8.11.exe**. È pensato per Windows 10 o 11 a 64 bit con .NET Framework 4.8. Include Python e Tk per la finestra di installazione, Python a 32 bit per BL2 e i componenti necessari del runtime Willow2 3.8. Non occorre installare Python nel sistema né cercare uno ZIP. Il pulsante **Licenze** mostra le condizioni e i collegamenti ai sorgenti.

1. Chiudi Borderlands 2 e i vecchi pannelli. Apri **BL2-Mod-Setup-0.8.11.exe**. Controlla il percorso Steam e apri **Dettagli** per vedere quali file cambieranno.
2. Se richiesto, premi **Prepara Visual C++**. Il programma cerca prima il pacchetto x86 verificato nella cartella condivisa di Steam. Se serve Internet chiede conferma prima di scaricarlo da [Microsoft](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist). La firma viene verificata prima dell’avvio. Segui le istruzioni nella finestra di Microsoft.
3. Premi **Installa** e conferma. Al termine chiudi l’installatore, avvia BL2 da Steam e premi **F8**. Il gioco continua mentre il pannello è aperto. Fermati in un punto sicuro.

### Manutenzione

Se hai solo l’installatore, riapri l’EXE a gioco chiuso. **Verifica** legge di nuovo i file locali. **Aggiorna** confronta la versione installata con quella inclusa nell’EXE. Per passare a una versione successiva apri il nuovo EXE. **Ripara** ripristina i file mancanti di un’installazione riconosciuta. **Rimuovi** disinstalla il menu e il runtime di BL2 Mod.

### Updater nella cartella BL2 MOD

Se la cartella contiene **Updater.exe** e **BL2-Mod.files.json**, apri **Updater.exe** per confrontare la copia locale con l’ultima release stabile del repository privato. Serve GitHub CLI in Program Files, con un account che ha accesso al progetto. Il controllo parte solo quando apri l’updater o premi **Verifica**. Per controllare da terminale, usa `Updater.exe --check`.

- **Aggiorna** sostituisce i file riconosciuti della cartella e l’installatore. L’updater si ferma se trova un file gestito modificato. Conserva gli altri file e le cartelle personali.
- **Aggiorna anche il menu F8 in Steam** è facoltativo. A gioco chiuso spunta la casella e premi **Aggiorna**. L’opzione richiede un’installazione integra di una versione precedente. Se aggiorni solo il desktop mentre giochi puoi riaprire l’updater dopo aver chiuso BL2 e aggiornare il solo menu. Per installare da zero o riparare i file usa l’EXE di installazione.
- Ogni release stabile deve avere un tag come `v0.8.11`, lo ZIP `BL2-Mod-0.8.11.zip` e l’installatore `BL2-Mod-Setup-0.8.11.exe` della stessa build. I singoli commit non attivano aggiornamenti. L’updater verifica dimensioni e SHA-256 degli allegati e controlla che i file dell’installatore corrispondano allo ZIP.

I file riconosciuti dei vecchi pannelli 0.5.0–0.6.1 e dei vecchi pacchetti di BL2 Mod vengono elencati prima della conferma. L’installatore ne verifica una copia ZIP in `%LOCALAPPDATA%\BL2 Mod\Backup\Installazione` prima di rimuoverli. Se occorre solo la pulizia compare **Pulisci**. I file modificati e gli altri programmi vengono conservati. Un conflitto con un file necessario può bloccare l’installazione. I salvataggi non fanno parte della pulizia.

Per una verifica senza modifiche usa `BL2-Mod-Setup-0.8.11.exe --check`. Il formato ZIP per lo sviluppo resta disponibile separatamente. Per quel formato servono Python 3.12–3.14 a 64 bit con Tk, **Avvia BL2 Mod.cmd** e, alla prima installazione, l’archivio originale di Willow2 3.8.

Il caricatore locale, UnrealSDK e Python vengono caricati nel processo del gioco. BL2 Mod fornisce il codice di avvio e il menu. Il gestore Willow2 e le altre mod dell’archivio rimangono esclusi. L’installazione usa i percorsi `Binaries\Win32`, `Binaries\Win32\Plugins` e `sdk_mods`. L’eseguibile e i pacchetti originali di BL2 restano invariati. Durante la partita le mod attive possono cambiare dati in memoria e influire sui progressi salvati dal gioco.

## Interruttori F8 della versione standard 0.8.11

Le mod partono **OFF**. Premi il numero accanto a una voce per attivarla, disattivarla o aprirla. Puoi anche usare le frecce e **Invio** oppure fare clic sulla voce. Per le azioni con conferma, il numero seleziona la risposta e **Invio** la conferma. **Esc** torna indietro e **F8** chiude il pannello. In cooperativa solo l’host può attivare le modifiche. Prima di attivarle avvisa la squadra.

F8 usa la freccia di Windows quando è visibile. Quando BL2 la nasconde, muovendo il mouse compare una freccia bianca con bordo scuro nel pannello. Il pannello usa il carattere dei sottotitoli da 33 pixel ridotto alla dimensione della voce. Se manca, prova il font dell’HUD e limita l’ingrandimento dei caratteri di riserva. Le dimensioni dei sottotitoli e dell’interfaccia del gioco restano invariate.

- **Nemici e bottino ×2** aumenta i nemici comuni e le varianti, aggiunge estrazioni di equipaggiamento e raccoglie le risorse compatibili. Nella 0.8.11 il filtro dal blu in su comprende le armi. Sul server 0.8.46 le armi possono essere anche bianche o verdi. Il profilo è fisso. Le vecchie preferenze del programma desktop vengono ignorate.
- **Raduno con un giocatore** si attiva con **F8 → 2** dall’host in gruppi da 2 a 4, oppure da 5 o 6 con i posti extra attivi. Con ON basta un giocatore. Con OFF servono tutti. Se l’host o un compagno è già dentro, la mod chiede una volta a BL2 di ricontrollare l’ingresso nei punti compatibili. Se un compagno è fuori e il gioco prevede la disattivazione all’uscita, OFF fa ricontrollare anche il pulsante già abilitato. Le fasi già avviate restano attive. In pausa, riprendi entro 30 secondi. Durante la guida la ricerca dei nuovi punti si sospende. Al cambio di mappa la mod attende fino a un minuto e verifica di nuovo l’host e la zona. Se perde l’host o la sessione, si disattiva e indica il motivo nel pannello.
- **Deathtrap** porta a ×100 salute e danni dalla prossima evocazione. La velocità rimane normale. Serve Gaige nella squadra e il file originale di Deathtrap.

In **Strage di banditi**, se attivi il raduno dopo un ingresso rifiutato, BL2 Mod prova una sola volta a far ricontrollare la presenza di un giocatore già dentro l’arena. Guarda l’obiettivo **Adunata nell’arena**. L’avviso «Necessari tutti i giocatori» scompare da solo dopo 20 secondi. Se l’obiettivo rimane in sospeso, torna nel corridoio d’ingresso e rientra con la mod attiva. Quando l’adunata è completata, usa il pulsante dell’arena per iniziare il round. Chi resta fuori può trovare la porta chiusa.

| Giocatori | Nemici nei gruppi compatibili | Estrazioni per tabella compatibile |
| --- | --- | --- |
| 1 | ×2 | 2 |
| 2 | ×2 | 2 |
| 3 | ×2 | 2 |
| 4 | ×2 | 2 |
| 5 | ×2 | 2 |

Il profilo Server 0.9.11 conta anche l’host. I moltiplicatori di nemici e bottino compatibili restano entrambi a ×2, indipendentemente dal numero di ospiti. Il gioco può già variare i valori di partenza. Se raddoppiano sia i nemici sia le risorse per ciascuno, si possono ottenere quattro volte le risorse complessive. Il totale comprende il rilascio normale. Il bonus di rarità per salute resta separato. Gli oggetti di missione sono esclusi.

La mod applica il moltiplicatore agli incontri comuni riconosciuti, anche misti con Badass. Esclude boss, unici e incontri di missione riconosciuti. Il gioco può limitare i nemici simultanei, gli spazi delle casse e le rarità disponibili al livello corrente. Aumentare sia i nemici sia le estrazioni può generare molto bottino e ridurre le prestazioni.

**Rinforzi graduali sul server.** Il moltiplicatore aumenta il limite totale di ciascun gruppo compatibile. La quota di nemici simultanei parte da quella di BL2. A gruppo attivo e con i posti occupati, la mod apre al massimo un posto aggiuntivo per controllo, a distanza di almeno un secondo. Un controllo in ritardo non accumula posti arretrati. BL2 conserva le proprie ondate, i passaggi fra calma e allerta e la scelta dei punti di comparsa. Le ondate del gioco possono ancora iniziare insieme. Nella 0.9.4 la mod distribuisce i posti extra fra i gruppi in attesa, al massimo uno ogni 1, 1,5 o 2,5 secondi in base al carico. Con l’host nella squadra separata, la 0.9.4 moltiplica l’intervallo per 2, 1,6, 1,35, 1,15 o 1 con rispettivamente zero, uno, due, tre o quattro ospiti attivi. Se manca un campione recente usa il solo carico. Il totale ×2 resta invariato. La ricerca dei nuovi gruppi in gioco procede a blocchi e può richiedere più cicli.

Durante un cambio mappa, **IN ATTESA** indica che BL2 Mod aspetta la nuova zona per un massimo di un minuto. Il pannello mostra **PARZIALE** quando una funzione è inattiva e indica quale. In quel caso controlla il resoconto prima di spegnere e riaccendere la mod. Se il ripristino risulta incompleto, riavvia BL2.

**Risorse dei nemici.** BL2 esegue i propri tiri di bottino. La mod può regolare alcuni pesi di base e aggiungere un singolo tiro di equipaggiamento compatibile. Conta le mazzette, le munizioni, le cure e l’eridio appena rilasciati. Il profilo automatico del Monitor mantiene il fattore ×2 anche con quattro ospiti. Se non escono risorse normali, chiede lo stesso numero di pacchi e un bonus. Non copia equipaggiamenti, personalizzazioni, oggetti già a terra o ricompense di missione riconosciute.

**Pacchi bonus nelle versioni precedenti alla 0.9.5.** In assenza di una priorità per cure o razzi, a ogni slot extra la mod assegna il 20% alla tabella dedicata dei razzi, il 20% alle cure istantanee e il resto alle munizioni generiche. Solo nel primo slot di ogni nemico, 5 punti percentuali sono riservati a un bastoncino di eridio. Se la tabella scelta manca, è protetta o non produce un oggetto valido, prova le munizioni generiche e infine il denaro. Si tratta di probabilità di tentativo. BL2 decide se generare l’oggetto e se un compagno può raccoglierlo. Anche la tabella generica può dare razzi.

**Denaro.** La mod conserva le mazzette originali. Per ogni mazzetta ha il 50% di probabilità di sostituire metà delle sole copie extra, arrotondata per difetto, con altrettanti pacchi bonus. Il numero totale previsto resta invariato.

La moltiplicazione delle risorse richiede l’evento di rilascio del gioco e una tabella riconosciuta. Con una lista vuota può aggiungere risorse ai nemici comuni, alle élite e ai Badass identificati come ostili e senza incarichi di missione. Il minimo dipende dalla disponibilità delle risorse nella mappa e dal consenso del motore alla creazione. Durante il caricamento, per fonti sconosciute o come ospite, la mod non genera oggetti. Il registro indica il numero di risorse normali e quante aggiunte sono state confermate da BL2.

**Bonus in base alla salute nelle versioni precedenti alla 0.9.5.** Il gioco conserva i propri tiri. Per ogni avversario controllato dall’IA con ostilità, salute e livello di bottino verificati, la mod confronta i punti vita massimi con la mediana degli ultimi 15 comuni verificati allo stesso livello di bottino. Servono almeno tre comuni precedenti nella stessa mappa con lo stesso gruppo. I nemici deboli contribuiscono al calcolo, le élite e i Badass restano fuori dal campione. Scudi e salute residua al colpo finale non influiscono sul confronto.

| Salute massima rispetto al riferimento | Probabilità di un tiro extra | Tabella cercata |
| --- | ---: | --- |
| Sotto la mediana | 0% | Solo tiri del gioco, senza pacchi aggiunti alla morte |
| Da 1× a meno di 1,5× | 10% | Generale, se già presente |
| Da 1,5× a meno di 2× | 15% | Blu |
| Da 2× a meno di 3× | 100% | Blu |
| Da 3× in su | 100% | Viola |

Da 2× in su la mod richiede un solo tiro indipendente per nemico, anche per le varianti elementali, i nemici di missione e quelli con una lista vuota. Il numero di giocatori non moltiplica il tiro. Fino a quando mancano tre campioni usa la salute massima dell’host per queste due soglie. I boss seguono la regola separata qui sotto.

Il 100% indica un tentativo. Se la tabella della rarità richiesta manca, è protetta o BL2 rifiuta l’oggetto, il rilascio può fallire. Nel registro cerca **Resistente**, la salute massima, il riferimento e **equipaggiamenti extra confermati 1/1** o **0/1**. I tiri ordinari, le ricompense uniche e gli oggetti di missione restano al gioco. Sotto 2× le probabilità della tabella richiedono la mediana e una fonte compatibile.

**Lanciarazzi come armi.** Nel profilo Server con ×2 fisso, il peso dei lanciarazzi passa da 20 a 40 nelle tabelle miste di armi bianche, verdi, blu e viola verificate e libere. Con le sei famiglie disponibili, la quota teorica è 40/435 (9,2%) prima del recupero per le serie senza lanciarazzi. Il profilo a moltiplicatore variabile conserva il peso 80. Le regole per le munizioni dei lanciarazzi restano separate.

**Distributori.** Con Host permanente e Nemici e bottino attivi, la mod riconosce i distributori standard in denaro di armi, munizioni e cure. Durante il rinnovo di BL2 richiede equipaggiamento dal blu in su e un oggetto del giorno leggendario della categoria del negozio. Il selettore ordinario preferisce il ramo blu nel 65% delle scelte e il viola nel 35%, se disponibili. Il colore effettivo dipende dalla generazione del gioco. Il distributore di cure può offrire scudi o mod di classe, quello di munizioni mod granata. La mod conserva quantità e formule dei prezzi del gioco. Lascia intatti munizioni, cure, potenziamenti, riacquisti, vendite già concluse e negozi a valuta speciale.

La mod cambia temporaneamente le tabelle del singolo distributore durante la generazione. Quando BL2 prepara la merce prima del profilo Server, la mod controlla un distributore alla volta dopo il caricamento e verifica anche la prima apertura. Se trova equipaggiamento sotto il blu o un’offerta fuori dal catalogo leggendario, può chiedere un solo rinnovo correttivo a BL2 per quell’assortimento. Dopo il primo accesso lo stesso assortimento resta invariato fino al rinnovo del gioco. Se mancano tabelle verificate, la merce è incompleta o un giocatore sta già usando il negozio, BL2 può mantenere la merce originaria. Il registro `unrealsdk.log` riporta il numero di articoli dal blu in su e il controllo dell’offerta, separatamente per categoria.

**Quando mancano i dati di salute.** Se manca la mediana e il nemico non ha ottenuto un tiro indipendente, la mod usa la categoria riconosciuta anche quando la salute è illeggibile. I comuni con equipaggiamento hanno un tiro extra al 15% diviso per il moltiplicatore del gruppo. Élite e Badass hanno il 15%, i Super il 30% e gli Ultimate il 45%. Per il Marauder Elite privo del tiro generale, la mod combina due opportunità del 15% in un unico 27,75%.

**Equipaggiamento casuale dei boss nelle versioni precedenti alla 0.9.5.** Con **Nemici e bottino** attivo, dopo il rilascio normale di BL2 la mod effettua fino a tre estrazioni indipendenti per ogni boss ostile riconosciuto dal gioco, anche durante una missione. Non copia né modifica la lista del boss, gli oggetti di missione o il bottino a terra. Il numero di giocatori non moltiplica queste estrazioni.

| Salute massima del boss rispetto al riferimento | Estrazioni richieste per il gruppo |
| --- | --- |
| Sotto 5× | 1 blu |
| Da 5× a meno di 10× | 1 blu e 1 viola |
| Da 10× in su | 1 blu e 2 viola |

Il riferimento è la stessa mediana dei nemici comuni. Se manca il campione, la mod usa la salute massima del personaggio host. Senza entrambi i riferimenti richiede solo il tiro blu. Cerca prima le tabelle consentite della rarità indicata, incluse le armi E-tech tra i possibili sostituti viola. Quando manca una tabella viola consentita può ripiegare sul blu. BL2 deve segnalare la morte e accettare gli oggetti. I tiri indicano tentativi, senza garanzia del numero di oggetti a terra. Il registro dell’host riporta salute e aggiunte confermate per ciascun boss riconosciuto.

**Risorse per categoria.** Raggiunta la mediana o quando manca il confronto, i minimi richiesti includono il pacco bonus. Il totale può salire se il gioco rilascia più risorse normali. I Costruttori standard, Marauder Elite, WAR Loader, Bruiser, Goliath e Psycho corazzati rientrano nel gruppo Élite o Badass se la loro tabella è riconosciuta.

| Nemico riconosciuto | Singolo | In 2 | In 3 | In 4 | In 5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Comune | 4 | 5 | 6 | 7 | 8 |
| Élite o Badass | 8 | 10 | 12 | 14 | 16 |
| Super Badass | 12 | 15 | 18 | 21 | 24 |
| Ultimate Badass | 16 | 20 | 24 | 28 | 32 |

Il bottino casuale segue le tabelle disponibili per ciascuna fonte. Un oggetto di un DLC può comparire se il gioco lo prevede in una tabella condivisa. La mod non importa rarità assenti o ricompense esclusive da altre mappe. Due tabelle generali compatibili danno più peso alle mod di classe e alle reliquie. Per queste ultime usano il gruppo di reliquie blu già previsto dal gioco. Restano validi i requisiti di progressione. Il peso di un’estrazione non garantisce il rilascio.

**Raccolta a 360°.** Con il pannello F8 chiuso, avvicinati a piedi alle risorse ferme a terra o esposte nei contenitori aperti. La raccolta funziona anche di lato e alle spalle, senza mirare o premere E. Un muro può impedire la raccolta.

- In singolo e per le risorse personali vale la distanza d’interazione di BL2, 350 unità nella partita verificata e al massimo 512.
- Dopo un contatto valido, la mod considera anche gli alleati fuori dal raggio diretto che si trovano entro 512 unità. Se non riesce a ripristinare il raggio di condivisione, sospende la raccolta assistita e avvisa nel registro.
- In cooperativa il raggio arriva a **512 unità da ciascun giocatore idoneo** per le risorse che BL2 identifica come condivise. L’estensione rispetta anche il limite di condivisione del gioco. Per esempio, un pacco condiviso a 425 unità in una cassa aperta può essere raccolto anche se la distanza normale è 350.

Il server cerca le risorse a 360° attorno a ogni giocatore idoneo. Se un tentativo non rimuove il pacco, ai passaggi successivi prova anche gli altri giocatori nelle vicinanze. Restano manuali armi, scudi, altro equipaggiamento, acquisti e oggetti di missione.

- **Risorse condivise con la squadra.** Con la raccolta attiva, avvicinati alle risorse come di consueto. Per ogni raccolta compatibile l’host estende temporaneamente il raggio di condivisione per i giocatori idonei sulla stessa mappa. Sono inclusi munizioni, granate, cure, denaro, eridio, cristalli e gettoni condivisibili. Se BL2 rifiuta il pacco per chi è vicino, la mod può provare con un compagno che ha spazio. Il gioco gestisce la distribuzione e i limiti di ciascuno. La mod evita di assegnare a mano una seconda copia. Restano esclusi gli oggetti da zaino, gli acquisti e gli oggetti di missione.
- **Verifica della condivisione.** Nel registro UnrealSDK la voce `Condivisione` distingue i compagni visibili nella richiesta di BL2 da quelli per cui si osserva un aumento immediato di munizioni, salute, denaro o eridio. La mod confronta i valori prima e dopo la distribuzione del gioco, al massimo una volta ogni 5 secondi per categoria. Esclude chi raccoglie e i contatori illeggibili. Registra un esempio per ciascun risultato, senza nomi o quantità personali. Uno zero può dipendere da scorte piene o da un effetto ritardato, come la rigenerazione. La verifica non assegna copie aggiuntive.
- **Scorte piene.** La mod controlla la disponibilità per ciascun tipo di munizione prima di chiedere la raccolta, inclusi razzi e granate. Se le scorte risultano piene salta il tentativo per quel giocatore. Quando un compagno ha spazio può usare lui il pacco. Se i valori di BL2 sono illeggibili restano i controlli nativi.
- **Riserva temporanea di munizioni.** Con la raccolta attiva, la mod ricorda fino a 64 pacchi accessibili per 2 minuti nella stessa mappa, anche se BL2 ignora la richiesta senza segnalare un errore. A scorte piene i pacchi possono restare visibili a terra. Quando si libera spazio, la mod riprova anche se ti sei allontanato. Se il pacco resta a terra, i tentativi successivi ruotano fra i compagni vicini e lontani. Per chi è a portata viene ricontrollato anche il percorso. BL2 può ancora rifiutare la raccolta. Se un altro giocatore prende il pacco o il gioco lo rimuove, il tentativo decade. Un menu o un salvataggio sospende i tentativi. La lista si azzera al cambio di mappa o personaggio e quando disattivi la mod. Le scorte mantengono il limite del gioco. In **F8 → 5 → 2 → Resoconto delle mod** trovi il numero di pacchi in attesa di verifica.

Le tabelle condivise modificate dall’host si applicano anche se il colpo finale è di un compagno. Il filtro copre i nuovi rilasci dalle tabelle riconosciute di nemici, casse, armadietti, cassonetti e mucchi di rifiuti. Protegge ricompense e rilasci di missione individuati. Gli oggetti lasciati dai giocatori, le armi già equipaggiate dai nemici e le tabelle sconosciute possono conservare la rarità originale. Non viene eliminato l’equipaggiamento già a terra o nello zaino. Per verificare la copertura apri **Missioni e gestione mod → Stato delle mod e registro → Resoconto delle mod**.

## Cooperativa sperimentale

### Grado Duro aggiuntivo

Il Monitor abilita **Bonus Grado Duro +50%** per l’host e gli ospiti. Un avvio manuale del gioco senza Monitor mantiene il comportamento originale finché l’host non attiva il bonus. La scelta con **F8 → 5 → 2 → 5** vale anche durante i cambi mappa della stessa sessione.

Il bonus temporaneo si somma ai coefficienti che BL2 ha calcolato per le 14 categorie e i 19 effetti, compresi quelli della seconda arma. La mod applica il segno previsto per tempi, rinculo e dispersione. Abilità, scudi e armi continuano a contribuire al calcolo di BL2. Il bonus sul danno dell’arma non garantisce un aumento del 50% sul colpo finale. Anche capacità e velocità di ricarica dello scudo possono aumentare nella stessa proporzione e lasciare invariato il tempo da vuoto a pieno.

Con i bonus personali disabilitati, la mod prova ad applicare solo il bonus temporaneo senza cambiare la preferenza del giocatore. La spesa di gettoni richiede un nuovo calcolo di BL2 per il personaggio interessato. La mod attende il completamento del caricamento o del salvataggio e usa i nuovi valori personali senza accumulare più volte il +50%. Quando si disattiva, BL2 ricalcola gli effetti dal profilo corrente.

Cerca **Grado Duro** in `Binaries/Win32/Plugins/unrealsdk.log` sull’host. Il primo conteggio indica quanti giocatori hanno tutti gli effetti confermati. I conteggi di danno e ricarica indicano quante armi principali hanno il rispettivo modificatore del giocatore collegato una sola volta, sul totale delle armi verificabili per quella voce. Sono separati i casi senza arma in mano e i dati temporaneamente illeggibili. Un cambiamento persistente di questi soli conteggi compare dopo almeno due secondi. La diagnosi non forza il ricalcolo dei bonus quando cambi arma. Il registro non misura i danni sul bersaglio. La mod non scrive nei profili, non cambia la schermata Grado Duro degli ospiti e non invia loro percentuali in chat.

### Chat della partita

Il profilo del server abilita **Solo comandi** e **Silenzia voce** all’avvio. Le opzioni sono indipendenti dal teleport e si gestiscono dal menu **F8 → 5 → 4**.

- **3 · Silenzia voce** chiede a BL2 di filtrare la voce fra i partecipanti alla partita. Il filtro distingue gli ospiti con lo stesso identificativo numerico tramite il loro ID SHiFT. La mod controlla gli ingressi ogni due secondi e rispetta i silenziamenti personali. Il registro dell’host indica quando il filtro è confermato nelle liste del gioco. La verifica della voce fra due ospiti richiede una prova in cooperativa. Microfono di Windows, chat esterne, dialoghi e altri suoni restano invariati.
- **4 · Teleport per tutti** permette agli ospiti di usare i comandi qui sotto.
- **5 · Chat solo comandi** blocca l’inoltro dei messaggi di chat generale e di squadra. Chi invia testo libero o un comando errato riceve in privato «Commands only. Type !tp for help.» al massimo una volta ogni 15 secondi. L’ospite potrebbe vedere il proprio testo sullo schermo. Le risposte ai comandi sono private anche quando mostrano il nome dell’host. Gli avvisi del gioco restano attivi. La mod non registra il contenuto dei messaggi. Se il teleport è spento, il filtro continua a bloccare il testo libero.

### Teleport per tutti, senza installazione sugli ospiti

**Dopo il rientro** il server ricontrolla il personaggio al comando e prima del salto. Un vecchio indicatore della visuale di rientro può restare attivo anche quando il giocatore è vivo, fermo e a piedi. Da solo non blocca più gli elenchi e il teleport. Restano i controlli su rianimazione, rientro effettivo, menu, comandi e scene. Se il personaggio o la visuale cambiano durante la verifica, aspetta che il gioco ti restituisca il controllo e richiedi un nuovo elenco.

Sul server **Avvia host** attiva **Teleport per tutti** dopo la verifica del personaggio e di **Host permanente**, sia in **Solo amici online** sia in **Pubblica online**. Gli ospiti possono usare la chat senza installare mod. **F8 → 5 → 4 → 4** permette di spegnerlo. Il cambio mappa rispetta questa scelta. La scelta resta valida fino al prossimo avvio del profilo. Anche **Disattiva tutto** lo spegne. Se avvii il gioco senza profilo server, l’opzione parte disattivata. F7 e T restano comandi locali dell’host. Durante un caricamento, **Host permanente** può conservare la scelta fino a 60 secondi. I comandi riprendono dopo la verifica della stessa sessione. Richiedi un nuovo elenco dopo il cambio di mappa.

Fermati a piedi e scrivi nella chat normale di BL2. Ogni comando riguarda solo chi lo invia. La mod indirizza la risposta a quel giocatore. Se manca, cerca `Teleport ospiti` nel registro di UnrealSDK dell’host. La diagnostica della mod riporta il canale rilevato o il motivo di un rifiuto, senza copiare il testo della chat.

| Comando dell’ospite | Effetto |
| --- | --- |
| `!back` | Torna una volta vicino al punto di partenza dell’ultimo salto confermato, nella stessa mappa ed entro 120 secondi. |
| `!stuck` | Cerca un punto libero nelle immediate vicinanze senza sostituire il punto di ritorno. |
| `!ammo` | Mostra le scorte personali e i pacchi in attesa. Devono essere ancora presenti nella stessa mappa. |
| `!ping` | Mostra il tuo ultimo ping replicato da BL2. |
| `!stats` | Mostra solo le tue uccisioni, raccolte, rianimazioni ricevute e i tuoi salti. Un nuovo personaggio o una nuova connessione possono azzerare i contatori personali. |
| `!mods` | Riepiloga le principali opzioni del server. |
| `!tp go` | Se il rombo verificato è uno solo, salta subito. Altrimenti mostra le destinazioni disponibili. |
| `!tp` o `!tp help` | Riepiloga i comandi e i filtri in tre messaggi privati. |
| `!tp list` | Mostra due mete della mappa per pagina. La prima riga indica la pagina corrente e il comando successivo. |
| `!tp quest` | Mostra solo gli obiettivi di missione. |
| `!tp echo` | Mostra solo le registrazioni ECHO riconosciute e raggiungibili. |
| `!tp exit` | Mostra solo le uscite a piedi. |
| `!tp fast` | Mostra solo le stazioni di viaggio rapido. |
| `!tp ride` | Mostra solo i terminali dei veicoli. |
| `!tp team` | Mostra gli altri compagni in una sola risposta. Chi è occupato appare con `(busy now)` senza numero. L’host separato è escluso. |
| `!tp 92` | Cerca terreno libero accanto al compagno indicato nell’ultimo elenco. Usa il numero che leggi accanto al nome. |
| `!tp next` o `!tp prev` | Scorre le pagine mantenendo il filtro corrente. |
| `!tp list 2` | Mostra la seconda pagina. Puoi indicare la pagina anche dopo un filtro, per esempio `!tp echo 2` o `!tp team 2`. |
| `!tp 2` | Seleziona il numero 2 nell’ultima pagina ricevuta. La scelta è personale, vale 35 secondi e si usa una volta. Se l’host è occupato, riprova con lo stesso numero entro la scadenza originale. |

Le pagine di mappa occupano al massimo tre dei sei messaggi visibili in chat e mantengono i numeri della lista generale. `!tp team` mostra fino a quattro nomi e un’intestazione. Con un numero di pagina esplicito mostra due nomi per pagina. Puoi selezionare solo le mete numerate nell’ultima risposta. Se la disponibilità cambia, richiedi un nuovo elenco. Il numero 91 è riservato all’host quando gioca nella squadra. I numeri degli ospiti iniziano da 92.

In **!tp quest** il simbolo **~** indica un rombo senza un punto di arrivo già verificato. Selezionalo con un’arma equipaggiata. Su tutte le mappe la mod cerca fino a 32 posizioni vicino all’altezza del rombo, entro un breve limite di tempo. Controlla il terreno e lo spazio per il personaggio ed evita di saltare oltre gli eventi di missione rilevati. La 0.9.4 distribuisce le prove anche su piattaforme laterali entro 1.600 unità dal rombo e 300 di dislivello, rispettando eventuali limiti inferiori di missione. La ricerca si ferma dopo circa 5 ms. Se manca un arrivo adatto, resti dove sei. Il messaggio distingue terreno assente, passaggio stretto, altro giocatore, evento di missione e tempo scaduto. In caso di tempo scaduto riprova. Se la zona è lontana avvicinati a piedi, poi riprova con `!tp go`. La ricerca riguarda gli obiettivi ordinari compatibili e non garantisce l’accesso a ogni rombo.

Resta fermo durante il controllo. Dopo un cambio di mappa la mod distingue gli indicatori rimasti attivi da un filmato ancora in corso. La risposta indica se BL2 segnala un menu, un duello, un caricamento o un blocco dei comandi.

Per raggiungere un alleato attendi che sia fermo fuori dai menu sulla stessa mappa. Se si muove richiedi di nuovo l’elenco. Per una meta di mappa rifiutata da BL2, la mod può provare una sola alternativa vicina dopo aver verificato terreno e ingombro. Tieni un’arma equipaggiata per raggiungere gli alleati o cercare un arrivo alternativo. La mod usa la funzione di prova della traiettoria per controllare il terreno senza sparare.

Il server usa il comando di teletrasporto del controller dell’ospite e verifica la posizione del personaggio sull’host. Nei due secondi successivi confronta anche gli aggiornamenti di movimento ricevuti dal PC ospite. Dopo almeno mezzo secondo, se due campioni recenti indicano ancora la partenza e il server vede il personaggio a più di 640 unità, può reinviare una sola volta la posizione attuale del server. Il controllo richiede lo stesso personaggio a piedi e libero vicino all’arrivo. Non ripete il salto. Senza campioni validi non può confermare cosa vede l’ospite. Il registro `Binaries/Win32/Plugins/unrealsdk.log` riporta l’esito sotto `Teleport ospiti`, senza coordinate o nomi dei giocatori.

L’host calcola gli arrivi nella mappa corrente e ricontrolla personaggio, livello, posizione e obiettivo. Non accetta nomi di altri giocatori, coordinate o destinazioni che richiedono una conferma di missione. Un salto può comunque saltare un evento. In caso di combattimento, collisioni o caricamento rimanda il salto. Funzione sperimentale. L’inoltro della chat e la sincronizzazione del movimento vanno verificati con un ospite reale.

### Lotta per la vita

Nella 0.9.4 la verifica della seconda opportunità segue anche i danni prolungati, le granate e le evocazioni riconosciute. Per ripetere una notifica manca ancora il recupero e BL2 deve avere attribuito l’uccisione al personaggio a terra. I PE condivisi da soli non bastano. La mod aspetta la conferma del recupero e controlla la rimozione del proprio bonus alla velocità.

Con **Host permanente** attivo, la velocità di Lotta per la vita rimane quella definita da BL2. Quando il giocatore a terra può muoversi, la mod chiede al gioco di aggiungere un modificatore personale a `FootSpeed`. Se la base è 150, il bonus aggiunge 290 prima delle percentuali. Se la base è ancora 440 ma il gioco ha ridotto la velocità corrente a 150, un modificatore neutro chiede di ricalcolare i bonus attivi. In questo modo una base di 440 con un bonus attivo del 25% produce 550, in assenza di altri effetti. Con una base sconosciuta la mod si astiene.

La mod toglie solo il proprio modificatore quando il giocatore si rialza, muore o lascia la partita e quando si disattiva Host permanente. Scudi, penalità e abilità seguono le regole di BL2, anche se un effetto termina mentre il giocatore è a terra. Il gioco può sospendere alcune abilità. La mod non le riattiva. Per il giocatore a terra nella modalità standard il server prova ad aggiungere un permesso temporaneo per le granate solo in assenza di bonus o penalità sullo stesso attributo. Alla fine rimuove il proprio permesso. La mod non simula comandi e non assegna abilità. Il gioco dell’ospite può impedire localmente salto, corsa e lancio di granate prima di inviare i comandi al server.

Restano temporanee in memoria tre impostazioni della definizione standard condivisa. La mod richiede lo scatto sull’host, disattiva l'accovacciamento forzato e riduce la rianimazione da 5 a 2,5 secondi. Se il giocatore resta accovacciato senza un suo comando, la mod prova una volta a rialzarlo. BL2 verifica lo spazio disponibile. Disattivando Host permanente la mod ripristina solo i parametri ancora di sua competenza.

Apri **F8 → 5 → 4** dopo aver caricato la mappa. Per una prova manuale con la versione standard puoi usare **Solo invito** e invitare gli amici dopo aver scelto le opzioni. Sul server, **Pubblica online** permette anche a chi non è tra gli amici di unirsi alla partita. Con **Solo amici online** l’accesso è limitato agli amici. L’host attiva le mod e conserva l’uso esclusivo del teletrasporto con F7, F8 o T. La scelta **Pubblica online all’avvio** nel Monitor è facoltativa e disattivata in origine.

### 1 · Host permanente

Lascia BL2 aperto, fuori dai menu e con il personaggio al sicuro. L’host partecipa alla partita e occupa un posto. Continua a subire danni. La partita termina se l’host esce.

- Attiva il raduno con un giocatore quando arriva un compagno. Se tutti escono, attende il rientro di un compagno nella stessa sessione. In una nuova sessione riattiva l’opzione. Le altre mod rimangono a scelta dell’host.
- Spegnendo Host permanente, il raduno torna alla condizione precedente. Spegnendo il raduno manualmente si disattiva anche Host permanente. Le fasi già avviate restano attive.
- BL2 gestisce i progressi e i salvataggi. La mod verifica un archivio ZIP per ogni salvataggio locale e include il relativo .bak se presente. Riutilizza le copie identiche e pubblica i nuovi ZIP solo dopo la verifica. Se rileva un vecchio ZIP troncato compatibile, lo conserva e crea una copia con suffisso `-recupero`. Non scrive in SaveData e non copia i salvataggi remoti degli ospiti.
- I compagni possono usare le uscite e le stazioni consentite da BL2. Con **Viaggio con E** attivo, la mod prova ad accelerare il conto alla rovescia di un viaggio già iniziato da un compagno riconosciuto. Il monitor attiva la funzione all’arrivo del primo compagno anche se l’host ha un avviso aperto. Quando un ospite chiede di partire, il server può ignorare i menu aperti dagli altri giocatori, compreso l’host. Il controllo vale anche in cinque o sei. Il server ripristina gli indicatori dei menu al termine della chiamata, senza chiudere direttamente le schermate. Restano i controlli su scambi, salvataggi, duelli, rianimazioni e validità del gruppo. Se BL2 blocca la richiesta sul PC ospite prima di inviarla, il server non può intervenire. Alle uscite tra mappe supporta anche conducenti e passeggeri riconosciuti, dopo aver ricontrollato il posto occupato. Per queste uscite, se BL2 non indica chi ha avviato il viaggio, la mod verifica due volte gruppo, destinazione e conto alla rovescia. Se i controlli falliscono, resta il tempo normale. Anche per gli ospiti a piedi, il server verifica che il gruppo sia completo e il conto alla rovescia sia ancora attivo. Solo l’host decide se attivare la mod. Il teletrasporto con F7 resta riservato all’host.
- Alcune missioni possono richiedere un’azione specifica dell’host. La mod ricontrolla i raduni compatibili e lascia l’avanzamento della storia al gioco.

### 2 · Posti extra

Il Monitor riserva un posto all’host e fino a quattro agli ospiti. Il profilo automatico prova a spostare il personaggio dell’host nella squadra separata fin dall’avvio. Finché la separazione è in attesa, mantiene il limite di quattro posti. A separazione avvenuta, chiede al gioco di aprire il quinto. Usa **Cooperativa** in **F8 → 5 → 4** per verificare lo stato.

La separazione serve a mantenere i quattro ospiti nella stessa squadra sullo schermo e sulla mappa. BL2 controlla la visualizzazione su ciascun PC. L’host può ancora comparire nel menu Esc e nelle informazioni della partita. La condivisione delle abilità con l’host può cambiare.

L’attivazione manuale dei posti extra fuori dal profilo del Monitor mantiene il comportamento precedente, con il quinto giocatore nella squadra aggiuntiva.

Con i **posti extra** aperti, l’host estende ai gruppi di cinque le regole di danno dei nemici previste da BL2 per quattro giocatori. La tabella di gioco distingue campagna e tipo di nemico ma restituisce zero se nessuna regola corrisponde. I gruppi da uno a quattro mantengono i valori originali. Il numero effettivo dei giocatori, la salute dei nemici e i moltiplicatori del bottino restano invariati. Cerca **Danni nemici** nel registro `Binaries/Win32/Plugins/unrealsdk.log` per verificare che la mod abbia riconosciuto la tabella. Per provare i danni usa nemici appena comparsi con cinque giocatori presenti.

Oltre i quattro giocatori possono verificarsi problemi con l’interfaccia, le abilità di squadra, gli inviti o la stabilità. Prova prima in una zona tranquilla, fuori dalle arene e senza duelli. Verifica una raccolta, un raduno e un cambio zona prima di proseguire una missione importante. Se si verifica un problema, torna a quattro e spegni i posti extra. Il ripristino attende che rimangano al massimo quattro persone. La mod non espelle nessuno.

## Spostamenti

- **F7** funziona anche con F8 chiuso. Fermati a piedi e premi una volta. Con un solo rombo valido, anche di zona, il salto di norma è immediato. Se ci sono più rombi validi, scegline uno con il numero o il mouse. **Esc** annulla. Se non ci sono rombi validi, si apre l’elenco completo. Una scansione che supera tre secondi richiede sempre una scelta. Il teletrasporto può farti saltare eventi o portarti vicino a ostacoli. Come host sposti solo il tuo personaggio.
- **Consegna**. Quando il diario mostra **CONSEGNA!**, il rombo può indicare il personaggio o la bacheca che riceve la missione. Il salto porta su un punto a piedi nelle vicinanze. Interagisci tu per consegnare la missione e scegliere la ricompensa.
- **Uscita a piedi** e **Viaggio rapido**. Se il rombo della missione seguita indica il passaggio a un’altra mappa, il salto porta all’arrivo pedonale della porta o della stazione nella zona attuale. Premi **E** per proseguire. Alla stazione scegli la destinazione. Il salto richiede una corrispondenza tra il rombo, la missione e il passaggio caricato dal gioco.
- **Passaggio di missione**. Prima del salto a un rombo, F7, F8 e T cercano eventi ancora da attivare sulla linea fra te e l’arrivo. Se riconoscono un passaggio legato all’obiettivo attivo e trovano terreno adatto, propongono una tappa da confermare. Prosegui a piedi verso il rombo e lascia terminare il dialogo. Con **Verifica il percorso** puoi annullare oppure confermare il salto diretto. Il controllo riguarda le zone già caricate. Può sfuggire un evento dietro una curva, su un altro piano o legato a un pulsante.
- **Trova le celle** nella Wildlife Exploitation Preserve. Prima della chiamata sui campioni di scoria, il rombo della porta verde può proporti **Passaggio di Tannis**. F7, F8 e T richiedono conferma per questa tappa. Segui il sentiero a piedi verso la porta e lascia finire il dialogo. Quando il diario mostra i campioni, puoi selezionare di nuovo il rombo. Se il passaggio non è verificabile, usa **Torna alla partenza** se disponibile e percorri a piedi la strada dal deposito. La mod lascia al gioco il dialogo, l’apertura della porta e l’avanzamento della missione.
- **F8 → Tutte le destinazioni → Registrazioni ECHO** mostra le registrazioni riconosciute e disponibili nelle zone caricate, comprese le ECHO perdute Hyperion. Se il contatore è a zero prova ad avvicinarti alla zona e scegli **Aggiorna**. Dopo il salto raccogli la registrazione con **E**.
- **F8 → Vai al rombo** equivale a F7. **F8 → Tutte le destinazioni** o **F8 → 4 → 1** apre l’elenco anche con la mappa chiusa. Scegli un **Rombo** o **Rombo zona** della missione seguita e conferma. Le righe con un trattino spiegano perché manca un arrivo verificato. Se cambi obiettivo usa **Aggiorna**. L’elenco include anche uscite, stazioni, Catch-A-Ride, registrazioni ECHO e ritorno alla partenza quando disponibili.
- Nella mappa di BL2 evidenzia un rombo, un obiettivo di zona, una stazione, un’uscita o un Catch-A-Ride. Con il nome visibile premi **T** e conferma entro 15 secondi mantenendo la selezione. Deve esserci una sola corrispondenza con un punto di arrivo verificato.
- **F8 → 4 → 2** offre Noclip fino alla disattivazione o al cambio di personaggio e un passaggio stretto per 8 secondi. Premi F8 su terreno libero per fermare Noclip.
- **F8 → 4 → 3 → 2** attiva o disattiva **Viaggio con E** per l’host in cooperativa. Lo spostamento riguarda l’intera squadra e può interrompere i menu dei compagni e annullare uno scambio aperto. Avvisa il gruppo prima di partire.
  - **Uscita diretta**. Chiudi i tuoi menu, mira a **[E] Spostamento**, premi e rilascia E una volta e mantieni la mira. In veicolo, mantieni lo stesso posto fino al cambio di mappa. Se cambi sedile o il gioco non permette di verificare gli occupanti, resta il conto normale.
  - **Stazione Fast Travel**. Premi E per aprire l’elenco, scegli la destinazione e confermala in BL2. Puoi scorrere o chiudere l’elenco liberamente. La mod interviene solo alla conferma di una destinazione diversa dalla stazione di partenza. Per evitare un annullamento aspetta che BL2 abbia chiuso il menu dell’host prima di accelerare. Non invia un secondo comando.
  - La mod prova a consentire il viaggio anche con un compagno nei menu. Quando BL2 avvia il conto verso la destinazione verificata, accelera il timer di 32 volte e prova a saltare all’ultimo numero. Può apparire brevemente una cifra. Se il campo è di sola lettura resta l’accelerazione. Se il timer è diverso resta la durata normale. BL2 gestisce il passaggio finale e il caricamento.

## Missioni e gestione mod

- **F8 → 5 → 1 → 1** elenca le offerte riconosciute nella zona attuale. Per accettarne una restando fermo lascia **Accetta in dialogo** su OFF, seleziona la voce **A distanza** e conferma. La mod verifica la bacheca o il personaggio, controlla i requisiti e chiede a BL2 di accettare la singola missione. Il diario deve confermare l’esito. Se manca la conferma, controlla il diario prima di riprovare. La funzione è sperimentale e può avviare eventi per il gruppo.
- **Ignote nel diario** legge gli indizi con il diario aperto. **Accetta in dialogo** permette di accettare in sequenza le secondarie che BL2 mostra durante un’interazione.
- **Disattiva tutto** interrompe le mod senza annullare le missioni già accettate o gli oggetti raccolti. Prima di alcune operazioni, inclusa l’accettazione a distanza, viene creata una copia dei salvataggi locali in `%LOCALAPPDATA%\BL2 Mod\Backup\Salvataggi`.

Se usavi la configurazione F6 originale di BL2 Mod, l’installatore salva una copia di `WillowInput.ini` in `%LOCALAPPDATA%\BL2 Mod\Backup\Console` e aggiorna i suggerimenti della console. Le configurazioni personalizzate restano invariate. F8 funziona indipendentemente da F6. In console usa `bl2 aiuto` per l’elenco dei comandi, `bl2 raduno on` o `bl2 raduno off` per il raduno e `bl2 loot` per il rapporto sul filtro. Premi **Invio**. Evita la chat per questi comandi.

## Sviluppo

Per creare l’EXE su Windows usa CPython 3.14 x64 con Tk 9, il compilatore C# di .NET Framework e l’archivio locale originale. Esegui `python -B -I -X utf8 build_setup.py percorso/willow2-sdk.zip cartella-di-uscita`. Il pacchetto include soltanto i file verificati elencati in `app/loader_files.py` per il runtime del gioco. La configurazione è ridotta alle sezioni necessarie. Le librerie esterne restano separate dal codice delle mod. Le informazioni sulle licenze e le revisioni sono in `installer/notices`.

Esegui `python -B -I -X utf8 -m unittest discover -s tests` per i test e `python -B -I -X utf8 build_installer.py` per creare lo ZIP dell’installatore. I test simulano gli eventi di gioco, il cambio di ruolo e le operazioni sui file. Restano necessarie prove reali nel menu principale, in singolo e in cooperativa. I componenti dell’interfaccia desktop precedente sono conservati nei sorgenti per i test di regressione e restano fuori dal pacchetto.
