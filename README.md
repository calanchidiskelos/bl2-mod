# BL2 Mod Server 0.10.15

Il Monitor avvia una partita pubblica o riservata agli amici su **Borderlands 2 per Steam, Windows x64, build 9218157**. L’host occupa un posto separato e può accogliere fino a quattro ospiti. Gli ospiti entrano con il gioco normale e possono usare i comandi `!tp` in chat.

## Download per il PC host

| File della [release 0.10.15](https://github.com/calanchidiskelos/bl2-mod/releases/tag/server-v0.10.15) | A cosa serve |
| --- | --- |
| [BL2-Mod-Server-0.10.15.exe](https://github.com/calanchidiskelos/bl2-mod/releases/download/server-v0.10.15/BL2-Mod-Server-0.10.15.exe) | Installa la mod, avvia BL2 tramite Steam e monitora la partita. |
| [Updater-Server.exe](https://github.com/calanchidiskelos/bl2-mod/releases/download/server-v0.10.15/Updater-Server.exe) | Verifica gli aggiornamenti e scarica il Monitor nella stessa cartella. |
| [BL2-Indipendente-0.3.0.zip](https://github.com/calanchidiskelos/bl2-mod/releases/download/server-v0.10.15/BL2-Indipendente-0.3.0.zip) | Componente facoltativo con il driver nativo compatibile e la console di verifica. |

Tieni i due EXE nella stessa cartella con i nomi originali. Se hai già un personaggio abbinato, segui la [procedura di aggiornamento](#aggiornare-il-monitor-da-github). Per una nuova installazione crea prima un salvataggio in BL2 e poi segui il [primo avvio](#primo-avvio-e-abbinamento).

**Distributori** — il profilo controlla anche il primo assortimento dei tre negozi standard. Riserva almeno il 40% degli equipaggiamenti ordinari al viola, con E-Tech a parte da Marcus e un’offerta leggendaria in ogni negozio. Se il negozio è già in uso o le tabelle non sono verificabili, conserva la merce del gioco. Le cure e le munizioni restano disponibili.

## Novità della 0.10.15

- `!tp side` conserva le missioni secondarie verificate anche quando un personaggio si muove leggermente o cambia l’ordine delle offerte. La ricerca dei punti esclamativi è separata da quella degli oggetti a terra di `!tp hidden`.
- Con `!tp N` il server ricontrolla il personaggio, la missione e l’arrivo. Per lo stesso personaggio accetta piccoli spostamenti entro 96 unità, con un dislivello massimo di 48. Per le bacheche la posizione deve restare identica.
- Se un’offerta scompare o diventa ambigua, le altre disponibili restano selezionabili. Rimangono attivi i controlli sul terreno, sullo spazio libero e sui passaggi di missione.
- Con `!tp go` e i rombi contrassegnati da **~** la ricerca prosegue su più fotogrammi, fino a 64 posizioni. Prima del salto il server verifica di nuovo l’obiettivo e l’arrivo se la ricerca ha richiesto più passaggi.
- Per i punti occupati il server prova anche altre direzioni vicine. I motivi tecnici restano nel registro dell’host. La chat suggerisce come proseguire quando nessun arrivo supera i controlli.
- Il Grado Duro ricontrolla il bonus di ricarica dopo 100 ms dal cambio arma. Il registro distingue la richiesta, la chiamata sull’arma e l’eventuale verifica differita. Quando i contatori indicano un caricatore pieno subito dopo il cambio, segnala anche la scorta separatamente. La mod lascia a BL2 la gestione dei colpi e dell’animazione.

## Novità della 0.10.14

- In **Prestazioni → Danni** il Monitor distingue le IA non ostili all’ospite, le protezioni segnalate da BL2 e gli eventi che arrivano con danno iniziale zero.
- Se vita e scudo restano invariati su un nemico, il Monitor ricontrolla al ciclo successivo. Registra a parte un eventuale calo tardivo. Se più eventi si sovrappongono e il calo è ambiguo, il risultato resta incerto.
- Per la serie più lunga senza calo il Monitor indica la famiglia dell’arma osservata e il tipo di danno, quando riconoscibili. Il controllo dell’origine degli spari continua anche dopo il ripristino delle impostazioni grafiche.
- Il controllo è in sola lettura. Non genera colpi, non modifica salute, scudo o resistenze e non richiede mod sui PC degli ospiti.

## Novità della 0.10.13

- I distributori standard di armi, munizioni e cure riservano almeno il **40% degli equipaggiamenti ordinari al viola**, arrotondato per eccesso in ogni negozio. Servono tre viola su sette oggetti oppure due su cinque.
- Marcus riserva un posto separato alle **E-Tech** quando sono disponibili le tabelle compatibili. Il sorteggio comprende pistole, mitra, fucili d’assalto, fucili a pompa, fucili di precisione e lanciarazzi. Le E-Tech magenta non contano come viola.
- L’**oggetto del giorno** resta una leggendaria della categoria del negozio. Il conteggio esclude l’offerta, le cure, le munizioni e i potenziamenti.
- Il registro mostra quanti viola ed E-Tech ha effettivamente generato BL2. Se le tabelle necessarie mancano o il negozio ha già registrato un acquisto, la mod conserva la merce esistente.

## Novità della 0.10.12

Il profilo automatico di **Deathtrap** ora usa **salute ×5, danni base ×10 e volo ×1,3**. I valori sono riferiti a quelli originali di BL2. Si applicano dalla prossima evocazione a tutte le Gaige in partita. La durata resta invariata. Il danno finale degli artigli dipende anche dagli altri bonus e dalle resistenze del nemico.

Il Monitor e il menu F8 mostrano gli stessi valori. Puoi disattivare il profilo con **F8 → 3**. La mod rispetta le regolazioni personalizzate e lascia intatti i salvataggi.

## Novità della 0.10.11

- Con `!tp go` raggiungi il rombo attivo. Se rileva un evento lungo il percorso, il server cerca una tappa prima del punto di attivazione. Quando leggi «Quest stop», prosegui a piedi verso il rombo per avviare il dialogo o la scena. Con più obiettivi scegli il numero dalla lista. Se il server non trova un arrivo sicuro, resti dove sei.
- Usa `!tp side` per i punti esclamativi disponibili nella mappa e `!tp hidden` per cercare gli oggetti a terra che avviano una missione. «Enemy» indica un nemico fermo collegato direttamente a uno di questi oggetti. Il ritrovamento non è garantito. Se il gioco rivela la missione solo dopo l’uccisione, ripeti il comando dopo lo scontro.
- La ricerca considera solo elementi caricati e verificabili nella mappa attuale. Un’offerta già accettata, un oggetto raccolto o un nemico che si è spostato richiedono una nuova lista. Il salto lascia al giocatore il combattimento, la raccolta e l’accettazione della missione.

## Novità della 0.10.10

- **Distributori.** Al cambio mappa il Monitor recupera i negozi standard già individuati durante il caricamento del bottino. Se le tabelle tardano ad arrivare, riprova prima che qualcuno apra il negozio. Conserva gli acquisti, i riacquisti, le cure e le munizioni.
- **Teleport.** Puoi raggiungere un compagno in movimento, in un menu o in Lotta per la vita. Il server verifica la posizione attuale al momento del salto. Cerca anche arrivi laterali sicuri quando una destinazione di mappa è occupata.
- **Grado Duro.** Il server controlla il bonus di ricarica al cambio dell’arma principale e all’avvio della ricarica. Il controllo mantiene i bonus personali e non modifica le munizioni.

## Novità della 0.10.9

Il Monitor attiva **Deathtrap** insieme alle altre mod quando Gaige è in partita. La 0.10.9 ha introdotto il profilo automatico con valori aggiornati nella [0.10.12](#novità-della-01012). Il bonus riguarda gli attacchi che usano il moltiplicatore di Deathtrap. Il danno effettivo dipende anche dal bersaglio e dalle abilità. Durata dell’evocazione e velocità dei personaggi restano quelle di BL2.

Il profilo attende Gaige senza fermare le altre mod e ricontrolla i valori al cambio mappa. Con **F8 → 3** puoi disattivare Deathtrap per la sessione. Il Monitor rispetta le regolazioni manuali e riprova il profilo automatico al prossimo avvio. La modifica automatica avviene in memoria e lascia intatti i salvataggi e il pacchetto di gioco.

## Correzioni della 0.10.8

Quando l’host è separato dalla squadra, il Monitor controlla 18 abilità temporanee degli ospiti. Se BL2 mantiene attive più copie dopo le uccisioni, la mod verifica il personaggio e la singola abilità in due controlli successivi. Rimuove una copia vecchia per volta e conserva l’attivazione più recente. Nella scheda delle prestazioni puoi verificare le rimozioni confermate e le anomalie rimaste aperte.

| Personaggio | Abilità controllate |
| --- | --- |
| Axton | Onslaught, Metal Storm, Quick Charge |
| Gaige | Unstoppable Force, Evil Enchantress |
| Krieg | Blood Twitch, Nervous Blood, Fuel the Fire |
| Maya | Kinetic Reflection, Inertia, Life Tap, Blight Phoenix |
| Salvador | Lay Waste, 5 Shots or 6, I’m the Juggernaut |
| Zer0 | Killer, F0ll0wthr0ugh, Grim |

Gli accumuli previsti da Anarchia, Upshot Robot, Bloodlust e dalle altre abilità fuori elenco restano invariati. La mod lascia al gioco la gestione delle durate, della velocità di base, degli scudi e dei danni. Durante i caricamenti il controllo si ferma. Se un ospite è in un menu o in attesa di rianimazione, gli altri possono continuare a ricevere le correzioni.

Con la **raccolta automatica** attiva puoi restare fermo. La mod ricontrolla le risorse appena cadute mentre si posano a terra e continua a scorrere le altre risorse della mappa. Restano gli stessi limiti di distanza e capacità. Armi, equipaggiamento e oggetti di missione restano a terra.

Con **Viaggio con E** attivo, la stazione riconosce anche schermate sovrapposte e compagni in veicolo. Se BL2 chiude il menu e perde il riferimento a chi ha avviato il viaggio, la mod verifica due volte la destinazione, la squadra e il timer già in corso prima di ridurlo all’ultimo scatto. Il registro riporta il motivo dei controlli falliti sui menu.

## Gestione dell’host

Lascia aperti Steam, la sessione Windows, il Monitor e BL2 sul server. Puoi scollegare il desktop remoto e spegnere il PC da cui giochi. Il personaggio dell’host resta vulnerabile. Lascialo al sicuro.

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

### Avvio all’accesso a Windows

Con il personaggio abbinato e **Pubblica online all’avvio** selezionato, attiva **Avvia host all’accesso a Windows**. La scelta vale per l’utente Windows corrente. Togli la spunta per tornare all’avvio manuale dal prossimo accesso. Una partita già aperta prosegue.

Windows avvia il Monitor registrato con `--on-logon`. Il programma attende la connessione di Steam per un massimo di dieci minuti. Se Steam è assente dopo 45 secondi, ne richiede l’avvio in background. In caso di richiesta di Steam Guard intervieni direttamente sul server. Il programma cerca il Monitor più recente nella stessa cartella e controlla che la mod installata sia della stessa versione prima di avviare la partita. Dopo un aggiornamento usa la casella nella nuova versione prima di rimuovere il vecchio eseguibile. Conserva gli eseguibili in una cartella locale fidata.

In `%LOCALAPPDATA%\BL2 Mod\Server`, `avvio.log` registra la connessione a Steam. Per la partita verifica `auto-host.json` e il processo attuale. Lo stato `public` richiede rete pubblica, squadra confermata e mod pronte. La conferma proviene dall’host. La visibilità tramite matchmaking dipende anche dai filtri dell’ospite.

La casella non cambia la modalità di accesso a Windows, non memorizza password e non modifica le preferenze di Steam. [Microsoft Autologon](https://learn.microsoft.com/it-it/sysinternals/downloads/autologon) si configura e disattiva separatamente. Chi ha privilegi amministrativi sul PC può recuperare la password usata da Autologon.

### Avvio in background

**Avvia host** chiede a Steam di avviare BL2 in finestra. Il Monitor nasconde la finestra appena la riconosce. Quando riconosce l’avvio del gioco, il Monitor riduce a icona la finestra principale di Steam se è aperta e non ci sono finestre di dialogo attive. Puoi riaprirla dalla barra delle applicazioni. Il controllo avviene una sola volta per ogni pressione di **Avvia host**. A ogni riavvio dal Monitor, anche dopo un arresto anomalo, BL2 torna in background.

Il Monitor non cattura immagini né mostra un’anteprima. Puoi seguire la partita da **Attività** e **Prestazioni**. Con BL2 nascosto il mouse resta libero e i clic sul Monitor non arrivano al gioco.

Per configurare l’host o usare **F8**, premi **Mostra BL2** nel pannello principale e seleziona la finestra del gioco. Quando hai finito, chiudi i menu di BL2, torna al Monitor con **Alt+Tab** e premi **Nascondi BL2**. La partita prosegue.

Se premi **Ferma monitor** o chiudi il Monitor mentre BL2 è in esecuzione, la partita resta aperta. Il Monitor rende di nuovo visibile la finestra di BL2 senza attivarla, così puoi accedere al gioco quando vuoi.

### Grafica del server

Il Monitor richiede una finestra 960×540 a 60 FPS, senza modificare il file personale di BL2. Il profilo privato riduce illuminazione dinamica, effetti, decalcomanie e vegetazione. Quando trova il post-processo standard del gioco usa `RyanScenePostProcess`. PhysX rimane al livello minimo. Nessuna modifica a fisica di gioco, tick di armi e personaggi o DLC in Steam.

La scala richiesta nel profilo è 50% quando sono presenti entrambe le opzioni di scala. Con l'host da solo e nascosto, la prova prosegue per gradi solo con riscontro del motore. Una lettura assente lascia la scala non verificata. Vedi [criteri di verifica e ripristino](vps/TRIAL.md).

Il Monitor lascia BL2 in background. Con **Sospendi scena 3D solo senza ospiti** può sospendere il rendering a lobby vuota. Al primo segnale di ingresso lo ripristina anche se il nuovo giocatore deve ancora comparire nell'elenco. La scena rimane attiva con ospiti, durante il viaggio e quando mancano conferme. Dopo l'ultima presenza rilevata attende almeno dieci secondi e verifica i posti e le connessioni prima di sospendere di nuovo la scena.

BL2 mantiene la scena attiva con ospiti anche per aggiornare il punto di partenza dei proiettili. Una sessione grafica e Direct3D 9 restano necessari. Per le prove sulla VPS consulta il [protocollo di collaudo](vps/TRIAL.md).

### Mod automatiche sul server

Il Monitor, l'updater e la mod in gioco escludono le funzioni del vecchio editor che scrivevano sul pacchetto di Gaige. Il server installa i propri componenti separatamente e lascia intatti l'eseguibile e i pacchetti originali di BL2. Alcune funzioni, tra cui i posti extra, il viaggio rapido e i filtri del bottino, modificano parametri della sessione in memoria. BL2 continua a salvare normalmente equipaggiamento e progressi di missione.

- **Host permanente**, **cinque posti totali** e **Nemici e bottino** si attivano insieme all’accettazione delle secondarie nei dialoghi dell’host. Con il primo ospite si aggiungono **Raduno con un giocatore** e **Viaggio con E**. Il Monitor attiva **Deathtrap** se Gaige è presente. Anche **Teleport per tutti** parte in automatico, già con il solo host. F7, T e sblocco restano azioni locali.
- **Salta dialoghi** parte disattivato a ogni avvio e il monitor lo lascia spento anche durante il recupero delle mod. Solo **F8 → 5 → 5** lo attiva per la sessione corrente. Se attivo, chiede a BL2 di terminare le battute riconosciute, comprese quelle ECHO. I filmati restano attivi. **F8 → 5 → 2 → Resoconto delle mod** mostra le richieste inviate. Le missioni in dialogo sono una funzione separata.
- Se le voci mancano con **Salta dialoghi OFF**, controlla sul PC di gioco il volume dei dialoghi e i sottotitoli. Su Steam verifica anche **Borderlands 2 → Proprietà → Generali → Opzioni di avvio**. Il parametro `-nosound` disattiva l’audio sul PC dove viene usato. Per verificare il suo effetto sulla cooperativa, riavvia l’host senza quel parametro e confronta una nuova battuta di missione sul PC ospite.
- **[Nemici e bottino](mods/nemici-bottino/README.md)** mantiene il moltiplicatore delle risorse sulle liste compatibili anche quando la mod non modifica alcuna tabella di equipaggiamento. Il filtro dal blu in su resta attivo per scudi, mod granata, mod di classe e reliquie nelle tabelle compatibili. Restano protetti i rilasci di missione riconosciuti.

Quando BL2 estrae un’arma da una tabella mista completa e verificata, i pesi seguono il rapporto **2:3:4**, circa **22,2% bianche, 33,3% verdi e 44,4% dal blu in su**. Nel gruppo dal blu in su la ripartizione è 50% blu, 35% viola incluse le varianti aliene e 15% leggendarie o superiori. La mod ripartisce i pesi in proporzione tra i gruppi disponibili e fa lo stesso tra le rarità dal blu in su. Lascia escluse le righe assenti o disattivate. Il modificatore di BL2 `RareMod` può influire sulle frequenze effettive.

Dopo un cambio mappa il monitor attende due secondi di stabilità e verifica la partita e il personaggio. Se il caricamento ha spento delle mod, prova una volta a riattivare quelle del profilo che erano accese.

Se **Nemici e bottino** resta **PARZIALE** in una partita monitorata in modalità **Solo amici online** o **Pubblica online**, il server attende che la partita sia stabile e verifica di nuovo l’host e la sessione. Prova a riattivare la mod una sola volta per episodio, solo dopo aver confermato il ripristino dei valori precedenti. Se la spegni tu da F8, resta spenta. Il quinto posto, la ripresa automatica e il salto dei dialoghi richiedono una prova in gioco.

Se il monitor sospende il profilo dopo un ripristino incerto, controlla **F8 → 5 → 2 → 2** prima di salvare, chiudere BL2 e riaprire la partita con **Avvia host**. Telegram indica il modulo coinvolto quando il gioco lo riconosce. Se il problema persiste, l’avviso Telegram indica quali funzioni risultano inattive quando il gioco le identifica. Il server riduce le scansioni ripetute del Raduno e distribuisce la raccolta dai contenitori su più passaggi quando il controllo richiede troppo tempo.

### Aggiornare il monitor da GitHub

1. Scarica [Updater-Server.exe](https://github.com/calanchidiskelos/bl2-mod/releases/download/server-v0.10.15/Updater-Server.exe) una volta sul PC host. Tienilo nella stessa cartella di **BL2-Mod-Server-0.10.15.exe** e conserva i nomi originali. Se manca il monitor, puoi scaricarlo anche da una cartella vuota con il solo updater.
2. Apri **Updater-Server.exe**. Il controllo usa il profilo GitHub CLI del PC host con accesso al repository privato. Per accedere, apri un nuovo terminale sul server e usa [gh auth login](https://cli.github.com/manual/gh_auth_login) con `gh auth login --hostname github.com --web`. In alternativa seleziona **Usa token temporaneo** e inserisci sul server un token GitHub fine-grained limitato a `calanchidiskelos/bl2-mod`, con **Contents** in sola lettura. Premi **Verifica**. L’updater tiene il token in memoria per questa operazione. Evita di condividere il token o di salvarlo nella cartella del programma.
3. Confronta la versione locale con quella disponibile. **Aggiorna** scarica il nuovo monitor accanto al precedente, verifica dimensioni e SHA-256 e conserva gli altri file. Questo passaggio si può fare anche durante una partita. Il controllo parte solo quando apri l’updater o premi **Verifica**.
4. Premi **Apri monitor** quando l’host è solo. Se stai passando da una versione precedente, prima usa **Salva ed esci** in BL2, chiudi il gioco e il vecchio Monitor. Se necessario, conferma **Aggiorna BL2 Mod** per aggiornare anche i file della mod in Steam. Il personaggio rimane abbinato. Quando compare **BL2 Mod verificato**, premi **Avvia host**.

**Salva ed esci prima degli aggiornamenti.** L’Updater può chiedere al Monitor di salvare e chiudere BL2 quando l’host è solo. Se ci sono ospiti, la mappa sta cambiando o i dati di BL2 sono incerti, l’aggiornamento si ferma. Premi **Verifica** per riprovare quando l’host è pronto.

Il gioco controlla di nuovo la squadra subito prima di eseguire il salvataggio nativo. Il Monitor aspetta il ritorno al menu principale, verifica che BL2 abbia riscritto lo slot giusto, controlla l’integrità e verifica la copia ZIP. Chiede la chiusura normale solo con una nuova conferma del menu. In caso di errore, controlla **Attività** e **Mostra BL2**. L’Updater aspetta l’uscita regolare prima di aprire il nuovo Monitor. Il backup periodico continua a copiare i file già scritti da BL2.

Il canale server usa tag `server-vX.Y.Z`. L’Updater considera le release pubblicate con un Monitor verificabile e sceglie la versione stabile più alta. La vecchia applicazione desktop `Updater.exe` usa un canale dismesso. Sul PC host usa `Updater-Server.exe`.

### Driver nativo facoltativo

Il [driver nativo](native/SDK.md) gestisce le registrazioni delle mod e la consegna ai gestori. UnrealSDK fornisce ancora le chiamate sincrone del motore, la console interna e gli oggetti di gioco. Per abilitare il driver sul server, estrai la [console 0.3.0](native/README.md) in `%LOCALAPPDATA%\Programs\BL2 Mod\Indipendente\0.3.0` prima di avviare il gioco. Il server controlla l’hash della DLL a 32 bit. Se manca o non è valida, conserva il collegamento precedente. Cerca **Driver nativo 1 attivo** nel registro di gioco per verificare il caricamento.

## Prestazioni e diagnostica

Apri **Prestazioni** per confrontare gli ultimi campioni. Il grafico mostra FPS, massimi e P99. Il P99 è la durata entro cui si è concluso il 99% dei fotogrammi, arrotondata al mezzo millisecondo superiore. **Rete e mod** mostra il ping per posto anonimo e la differenza assoluta rispetto al campione precedente. Il trattino indica una misura assente. La variazione tra due letture non misura la perdita di pacchetti. I nomi degli ospiti e gli indirizzi restano fuori dal registro.

Il server valuta il carico ogni secondo. Sotto 58 FPS o con almeno tre fotogrammi oltre 33 ms in un secondo riduce il lavoro differibile. Sotto 50 FPS o con almeno tre fotogrammi oltre 50 ms applica il livello più prudente. Attende due rilevazioni consecutive prima di salire e cinque per scendere di un livello. Le verifiche di accesso, le rianimazioni e i viaggi continuano. Il Monitor registra anche le pause da 1,5 secondi nella stessa mappa durante il campionamento, separandole dalle misure dei normali fotogrammi.

Durante le uccisioni simultanee il server distribuisce i tiri generici di risorse extra su più fotogrammi. In base al carico usa 3, 2 o 1 tiri per fotogramma. La coda delle risorse ha 36 posti. A coda piena il profilo Server scarta solo i tiri generici che superano il limite. I bonus ancora in coda scadono dopo 3 secondi o se cambia il gruppo, la mappa o la regola. I rilasci originali e le copie dirette delle risorse restano immediati. Per i tiri extra di equipaggiamento il server usa una coda separata di 48 posti, con scadenza a 4 secondi. Nessun oggetto a terra viene eliminato dalla pulizia.

Con il bot già collegato, Telegram avvisa dopo tre finestre consecutive da dieci secondi con sovraccarico confermato. Invia il rientro dopo altre tre finestre sane. Tra due nuovi allarmi passano almeno cinque minuti. Le prove locali del bot usano un destinatario simulato.

**Second Wind** verifica che BL2 attribuisca al giocatore a terra sia la morte di un nemico ostile sia l’uccisione, anche da danno elementale. Se manca la notifica al personaggio dopo 120 ms, la mod prova a richiamare una sola volta il gestore del gioco, entro mezzo secondo e solo se personaggio, mappa e bersaglio sono ancora validi. I PE condivisi da soli non autorizzano il recupero. Non riscrive salute, scudo o conto alla rovescia. Se il gioco ha già notificato l’uccisione o manca il credito personale, non ripete gli effetti.

La raccolta esamina una volta l’elenco dei compagni per selezionare i candidati. Prima di assegnare una risorsa verifica nuovamente che il destinatario sia ancora presente. I controlli periodici di distanza e rete avvengono in momenti diversi dopo il primo controllo. Durante la ricerca degli oggetti il processo in background può leggere insieme campi vicini, conservando le verifiche individuali prima dell’uso.

Nel registro di **Prestazioni**, «monitor» misura il controllo di sessione sul thread di gioco. Il tempo «background» è la durata di un ciclo separato e non misura la durata di un fotogramma. Il ping riportato è quello più alto tra gli ospiti. Un valore alto può riguardare un solo collegamento.

In **Prestazioni** il Monitor affianca alla CPU l'utilizzo del motore GPU 3D più attivo di BL2, se disponibile. Il registro riporta il picco per intervallo. La scheda **Danni** conta i cambi osservati del tempo di sparo dell'arma principale degli ospiti e i blocchi confermati del punto di sparo. Il campionamento può raggruppare più colpi e non conta i proiettili o i danni effettivi.

Per controllare gli scatti apri **Prestazioni** nel monitor. Con **Host permanente** attivo, lascia F8 chiuso per almeno 10 secondi nella stessa mappa. Lo storico mostra ora locale, mappa, giocatori, personaggi IA caricati (anche alleati), FPS medi, numero di fotogrammi oltre 100 ms e ora del fotogramma più lento. **F8 → 5 → 2 → Resoconto delle mod** mantiene il riepilogo in gioco. Il campione riparte se apri F8, cambi mappa o ruolo oppure l’intervallo tra fotogrammi raggiunge 1,5 secondi.

- La CPU totale e quella del gioco e la memoria disponibile vengono campionate ogni secondo. Per BL2 il 100% equivale a un processore logico occupato. Nello storico trovi i massimi della CPU e il minimo della RAM disponibile per intervallo.
- Le segnalazioni evidenziano fotogrammi oltre 100 ms, media sotto 30 FPS, CPU totale dal 90%, RAM disponibile sotto 1 GiB, picchi dei controlli periodici o del bottino da 8 ms, cicli in background da 250 ms e ping stimato degli ospiti da 150 ms. Il trattino indica una misura assente. Il ping usa il dato replicato da [UE3](https://wiki.beyondunreal.com/UE3%3APlayerReplicationInfo_%28UDK%29).
- Se BL2 espone l’evento di inizializzazione delle IA, lo storico riporta quante IA hanno iniziato l’attività durante il campione, il massimo per fotogramma e il numero nel fotogramma più lento. Il conteggio include anche alleati e personaggi caricati con la zona. Un picco suggerisce un intervallo da controllare, senza dimostrare la causa di uno scatto.
- Alla fine di ogni riga trovi i millisecondi dedicati ai controlli e al bottino durante il fotogramma più lento. Se un controllo ha richiesto almeno 1 ms, compare anche il nome di quello più lungo su quel fotogramma. I massimi dei dieci secondi possono riferirsi ad altri momenti. Durante i caricamenti le misure di rete e i giocatori non confermati restano vuoti.
- Se scatta solo l’IA, confronta l’orario con FPS dell’host, carico CPU, IA e ping. I picchi nello stesso intervallo sono indizi. Il monitor non misura i tempi interni dell’IA, la perdita di pacchetti o gli FPS del PC ospite.
- Il monitor mostra gli ultimi 100 intervalli. Conserva solo sul server due registri da massimo 1 MiB ciascuno, `%LOCALAPPDATA%\BL2 Mod\Server\prestazioni.log` e `prestazioni-precedenti.log`, senza nomi o identificativi di giocatori.

### Danni e connessioni

**Prestazioni → Danni** riassume circa dieci secondi per ciascuno dei quattro posti ospite. Per ogni evento positivo ricevuto da BL2 il Monitor confronta vita e scudo dell’IA prima e dopo l’impatto. Gli eventi a danno iniziale zero sono contati a parte. Le cure identificate dal gioco vengono escluse. Il registro locale `prestazioni.log` include mappa, ora e ping del posto.

**Quando compare «Da verificare»?** Servono almeno tre eventi consecutivi sullo stesso bersaglio ostile, nello stesso intervallo, senza perdita misurata nemmeno al controllo successivo e senza una protezione nota. Il Monitor verifica l’ostilità rispetto all’ospite che attacca. Se il bersaglio sparisce, cambia mappa o non può essere controllato con sicurezza, il risultato resta incerto. La coda è limitata a 16 bersagli per ciclo.

**Come leggere la segnalazione.** Un calo tardivo indica una perdita osservata al controllo successivo. La perdita non si aggiunge ai totali del danno immediato. L’arma osservata può essere quella in mano all’ospite al momento dell’impatto. Un razzo in volo o un effetto elementale possono provenire da un’arma precedente. I singoli pallini e i danni nel tempo possono generare più eventi per sparo. Il Monitor vede solo gli eventi ricevuti dall’host. Resistenze e abilità possono spiegare un mancato calo, e il solo ping non dimostra una perdita di pacchetti.

**Prestazioni → Sessione.** Il Monitor gestisce i quattro posti degli ospiti e il recupero dell’host. BL2 continua a sincronizzare la partita. Gli ospiti possono usare il gioco originale. Il servizio usa il collegamento locale già attivo, senza aprire porte o inviare dati a nuovi servizi.

Per ogni posto occupato la scheda mostra durata osservata, ultimo ping, mediana, P95, variazione assoluta e numero di campioni. Il P95 è il valore entro cui ricade almeno il 95% delle letture. La finestra comprende al massimo 60 misure negli ultimi 3 minuti. Le letture arrivano normalmente ogni 3 secondi. La scheda **Rete e mod** mantiene il proprio intervallo di 10 secondi. Un valore mancante resta distinto da un posto libero. La variazione del ping non misura la perdita di pacchetti.

- Con meno di tre misure valide la qualità è ancora in osservazione. Tre ping di almeno 150 ms fra gli ultimi cinque indicano **Ping alto**. Due variazioni di almeno 40 ms fra le ultime cinque letture indicano **Variabile**.
- Il Monitor conferma un posto libero su due letture separate da almeno due secondi. Il cambio di occupante azzera le misure del posto. Il cambio mappa, una pausa nei dati oltre 10 secondi o un riavvio azzerano il confronto tra ospiti. Le durate ripartono dalla nuova osservazione.
- Dopo un’uscita il server attende almeno 5 secondi di stabilità e può chiedere a BL2 di aggiornare i posti disponibili. Controlla la modalità online, l’identità della sessione, i limiti, le squadre e la fine di salvataggi e viaggi. Al massimo una richiesta ogni 30 secondi. La visibilità effettiva nella ricerca dipende anche dal servizio di gioco e dai filtri degli ospiti.
- Il registro locale `%LOCALAPPDATA%\BL2 Mod\Server\sessioni.log` conserva gli eventi anonimi in due file da circa 256 KiB. La sola scomparsa di un ospite non permette di distinguere un abbandono volontario da una disconnessione. Un arresto riconosciuto dell’host viene annotato separatamente con il codice di uscita.

La mod rimanda l'aggiornamento dei posti e le chiamate di silenziamento quando BL2 segnala ingressi, viaggi o conteggi discordanti. Per la voce attende anche che l'ospite abbia caricato il personaggio. Se manca l'identificativo SHiFT, verifica che l'identità provvisoria resti uguale per due controlli consecutivi. Il filtro vocale può quindi entrare in funzione con un breve ritardo. I controlli riducono le chiamate durante le transizioni. La validità interna della connessione in Bifrost resta da verificare in partita.

I rapporti locali in `Server\Arresti` distinguono l'ultima lettura della lobby dal campione di prestazioni precedente. Riportano solo dati disponibili e verificati, come versione, stato della scena, numero di ospiti e stati sintetici dei filtri. Il Monitor non legge né salva immagini della memoria. Per il collaudo, controlla che un ospite possa entrare, caricare il personaggio, uscire e rientrare con lo stesso processo BL2. Verifica che nel registro il filtro vocale sia confermato dopo il caricamento e che i posti tornino disponibili dopo l'uscita.

Se Windows blocca temporaneamente la lettura della sessione o la scrittura dello stato, la mod riprova nei successivi quattro controlli. Verifica di nuovo la sessione e invia dati aggiornati senza ripetere il comando di avvio.

Il Monitor può riavviare il gioco dopo un arresto riconosciuto o un blocco confermato per almeno cinque minuti. Per un blocco verifica che la finestra di BL2 non risponda e che la stessa sessione abbia smesso di produrre dati. Un calo di FPS o un avviso di Telegram da solo non provoca la chiusura. Il recupero forzato può scollegare gli ospiti e perdere progressi successivi all’ultimo salvataggio. Sono previsti fino a tre tentativi con attese di 15, 45 e 120 secondi. Durante gli aggiornamenti e dopo una chiusura volontaria il recupero resta sospeso. **Ferma monitor** lascia aperto BL2. Per disattivare le mod usa **F8 → 5 → 3**.

Il monitor conserva l’impronta del personaggio abbinato in `%LOCALAPPDATA%\BL2 Mod\Server`. Il collegamento locale con BL2 non richiede password, porte aggiuntive o un servizio di rete. Host permanente controlla tutti i salvataggi dei personaggi locali, anche se ci sono più profili, all’attivazione e ogni 15 minuti per tutta la sessione. Se la copia periodica fallisce, il Monitor e F8 mostrano l’avviso fino a una verifica riuscita. Il server riprova dopo un minuto e il bot già configurato segnala il problema se persiste per 20 secondi. Conserva una copia separata dei salvataggi importanti.

### Pulizia automatica della memoria

La mod suddivide i controlli delle cache in tre passaggi sotto carico. Se tre picchi oltre 33 ms si ripetono a un minuto di distanza nella stessa mappa, evita di eseguire questa pulizia nei 750 ms prima e dopo il successivo picco previsto. La ricorrenza non identifica automaticamente la causa. Il timer di pulizia di BL2 e i file originali del gioco restano invariati.

Durante la partita la mod libera gradualmente i dati scaduti dei comandi di teleport, i riferimenti deboli ai nemici scomparsi e i promemoria scaduti della raccolta. Conserva gli arrivi in corso, le prenotazioni valide, le protezioni contro i premi doppi e i dati necessari ai ripristini. La pulizia riguarda la memoria privata delle mod. Non rimuove oggetti dalla mappa, non anticipa la scadenza delle risorse di BL2 e non forza una raccolta globale della memoria.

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

## Menu F8 sul PC host

Premi il numero accanto a una voce per attivarla, disattivarla o aprirla. Puoi anche usare le frecce e **Invio** oppure fare clic sulla voce. Per le azioni con conferma, il numero seleziona la risposta e **Invio** la conferma. **Esc** torna indietro e **F8** chiude il pannello. In cooperativa solo l’host può attivare le modifiche. Prima di attivarle avvisa la squadra.

F8 usa la freccia di Windows quando è visibile. Quando BL2 la nasconde, muovendo il mouse compare una freccia bianca con bordo scuro nel pannello. Il pannello usa il carattere dei sottotitoli da 33 pixel ridotto alla dimensione della voce. Se manca, prova il font dell’HUD e limita l’ingrandimento dei caratteri di riserva. Le dimensioni dei sottotitoli e dell’interfaccia del gioco restano invariate.

- **Nemici e bottino ×2** aumenta i nemici nei gruppi compatibili, aggiunge estrazioni di equipaggiamento e raccoglie le risorse idonee. Il bottino normale dei nemici può includere armi bianche e verdi. Il filtro dei distributori si applica alla merce in vendita.
- **Raduno con un giocatore** si attiva con **F8 → 2** dall’host in gruppi con almeno un ospite. Con ON basta un giocatore. Con OFF servono tutti. Se l’host o un compagno è già dentro, la mod chiede una volta a BL2 di ricontrollare l’ingresso nei punti compatibili. Se un compagno è fuori e il gioco prevede la disattivazione all’uscita, OFF fa ricontrollare anche il pulsante già abilitato. Le fasi già avviate restano attive. In pausa, riprendi entro 30 secondi. Durante la guida la ricerca dei nuovi punti si sospende. Al cambio di mappa la mod attende fino a un minuto e verifica di nuovo l’host e la zona. Se perde l’host o la sessione, si disattiva e indica il motivo nel pannello.
- **Deathtrap** applica danni base ×10, salute ×5 e velocità di volo ×1,3 dalla prossima evocazione. Serve Gaige nella squadra e il file originale di Deathtrap.

In **Strage di banditi**, se attivi il raduno dopo un ingresso rifiutato, BL2 Mod prova una sola volta a far ricontrollare la presenza di un giocatore già dentro l’arena. Guarda l’obiettivo **Adunata nell’arena**. L’avviso «Necessari tutti i giocatori» scompare da solo dopo 20 secondi. Se l’obiettivo rimane in sospeso, torna nel corridoio d’ingresso e rientra con la mod attiva. Quando l’adunata è completata, usa il pulsante dell’arena per iniziare il round. Chi resta fuori può trovare la porta chiusa.

### Nemici, risorse e ricompense

Il profilo Server conta anche l’host. I moltiplicatori di nemici e bottino compatibili restano entrambi a ×2, indipendentemente dal numero di ospiti. Il gioco può già variare i valori di partenza. Se raddoppiano sia i nemici sia le risorse per ciascuno, si possono ottenere quattro volte le risorse complessive. Il totale comprende il rilascio normale. Il bonus di rarità per salute resta separato. Gli oggetti di missione sono esclusi.

La mod applica il moltiplicatore agli incontri comuni riconosciuti, anche misti con Badass. Esclude boss, unici e incontri di missione riconosciuti. Il gioco può limitare i nemici simultanei, gli spazi delle casse e le rarità disponibili al livello corrente. Aumentare sia i nemici sia le estrazioni può generare molto bottino e ridurre le prestazioni.

**Rinforzi graduali sul server.** Il moltiplicatore aumenta il limite totale di ciascun gruppo compatibile. La quota di nemici simultanei parte da quella di BL2. A gruppo attivo e con i posti occupati, la mod apre al massimo un posto aggiuntivo per controllo, a distanza di almeno un secondo. Un controllo in ritardo non accumula posti arretrati. BL2 conserva le proprie ondate, i passaggi fra calma e allerta e la scelta dei punti di comparsa. Le ondate del gioco possono ancora iniziare insieme. La mod distribuisce i posti extra fra i gruppi in attesa, al massimo uno ogni 1, 1,5 o 2,5 secondi in base al carico. Con l’host nella squadra separata, la mod moltiplica l’intervallo per 2, 1,6, 1,35, 1,15 o 1 con rispettivamente zero, uno, due, tre o quattro ospiti attivi. Se manca un campione recente usa il solo carico. Il totale ×2 resta invariato. La ricerca dei nuovi gruppi in gioco procede a blocchi e può richiedere più cicli.

Durante un cambio mappa, **IN ATTESA** indica che BL2 Mod aspetta la nuova zona per un massimo di un minuto. Il pannello mostra **PARZIALE** quando una funzione è inattiva e indica quale. In quel caso controlla il resoconto prima di spegnere e riaccendere la mod. Se il ripristino risulta incompleto, riavvia BL2.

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

**Lanciarazzi come armi.** Nel profilo Server con ×2 fisso, il peso dei lanciarazzi è 40 nelle tabelle miste di armi bianche, verdi, blu e viola verificate e libere. Con le sei famiglie disponibili, la quota teorica è 40/435 (9,2%) prima del recupero per le serie senza lanciarazzi. Il profilo a moltiplicatore variabile conserva il peso 80. Le regole per le munizioni dei lanciarazzi restano separate.

**Distributori.** Con Host permanente e Nemici e bottino attivi, la mod riconosce i distributori standard in denaro di armi, munizioni e cure. Durante il rinnovo di BL2 richiede equipaggiamento dal blu in su e un oggetto del giorno leggendario della categoria del negozio. Per ogni assortimento la mod riserva almeno il 40% degli equipaggiamenti ordinari al viola e arrotonda per eccesso. Da Marcus riserva anche un posto alle armi E-Tech delle sei famiglie compatibili se le tabelle sono disponibili. Verifica il colore dagli oggetti generati e conta separatamente viola e magenta. Il distributore di cure può offrire scudi o mod di classe, quello di munizioni mod granata. La mod conserva quantità e formule dei prezzi del gioco. Lascia intatti munizioni, cure, potenziamenti, riacquisti, vendite già concluse e negozi a valuta speciale.

La mod cambia temporaneamente le tabelle del singolo distributore durante la generazione. Al cambio mappa la mod riutilizza l’indice del bottino per ritrovare anche i distributori del livello principale che BL2 ha già inizializzato. Verifica un distributore alla volta e ricontrolla alla prima apertura. Se le tabelle sono incomplete può riprovare fino a quattro volte sullo stesso assortimento intatto. Se trova equipaggiamento sotto il blu o un’offerta fuori dal catalogo leggendario, può chiedere un solo rinnovo correttivo a BL2 per quell’assortimento. Dopo il primo accesso lo stesso assortimento resta invariato fino al rinnovo del gioco. Se mancano tabelle verificate, la merce è incompleta o un giocatore sta già usando il negozio, BL2 può mantenere la merce originaria. Il registro `unrealsdk.log` riporta il numero di articoli dal blu in su e il controllo dell’offerta, separatamente per categoria.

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

## Cooperativa

### Grado Duro aggiuntivo

Il Monitor abilita **Bonus Grado Duro +100%** per l’host e gli ospiti. Un avvio manuale del gioco senza Monitor mantiene il comportamento originale finché l’host non attiva il bonus. La scelta con **F8 → 5 → 2 → 5** vale anche durante i cambi mappa della stessa sessione.

Il bonus temporaneo si somma ai coefficienti che BL2 ha calcolato per le 14 categorie e i 19 effetti, compresi quelli della seconda arma. La mod applica il segno previsto per tempi, rinculo e dispersione. Abilità, scudi e armi continuano a contribuire al calcolo di BL2. Il +100% si aggiunge ai bonus personali. Il danno finale dipende anche dall’arma, dalle abilità e dal bersaglio. Anche capacità e velocità di ricarica dello scudo possono aumentare nella stessa proporzione e lasciare invariato il tempo da vuoto a pieno.

Con i bonus personali disabilitati, la mod prova ad applicare solo il bonus temporaneo senza cambiare la preferenza del giocatore. La spesa di gettoni richiede un nuovo calcolo di BL2 per il personaggio interessato. La mod attende il completamento del caricamento o del salvataggio e usa i nuovi valori personali senza accumulare più volte il +100%. Quando si disattiva, BL2 ricalcola gli effetti dal profilo corrente.

Cerca **Grado Duro** in `Binaries/Win32/Plugins/unrealsdk.log` sull’host. Il primo conteggio indica quanti giocatori hanno tutti gli effetti confermati. I conteggi di danno e ricarica indicano quante armi principali hanno il rispettivo modificatore del giocatore collegato una sola volta, sul totale delle armi verificabili per quella voce. Sono separati i casi senza arma in mano e i dati temporaneamente illeggibili. Un cambiamento persistente di questi soli conteggi compare dopo almeno due secondi. Al cambio arma e alla ricarica il server controlla il collegamento della ricarica e può chiedere a BL2 di aggiornare l’effetto. Il controllo lato host non misura la durata dell’animazione sul PC ospite. Il registro non misura i danni sul bersaglio. La mod non scrive nei profili, non cambia la schermata Grado Duro degli ospiti e non invia loro percentuali in chat.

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
| `!tp go` | Se il rombo verificato è uno solo, salta subito o raggiungi una tappa sicura prima dell’evento. Con più rombi scegli dalla lista della missione. |
| `!tp` o `!tp help` | Riepiloga i comandi e i filtri in tre messaggi privati. |
| `!tp list` | Mostra due mete della mappa per pagina. La prima riga indica la pagina corrente e il comando successivo. |
| `!tp quest` | Mostra gli obiettivi della missione attiva. «Step» indica una tappa da cui proseguire a piedi. |
| `!tp side` | Mostra le missioni disponibili con punto esclamativo nella mappa corrente. Usa `!tp N` entro 35 secondi con il numero visualizzato. |
| `!tp hidden` | Cerca gli oggetti che avviano missioni e i nemici con un collegamento verificabile a questi oggetti. |
| `!tp echo` | Mostra solo le registrazioni ECHO riconosciute e raggiungibili. |
| `!tp exit` | Mostra solo le uscite a piedi. |
| `!tp fast` | Mostra solo le stazioni di viaggio rapido. |
| `!tp ride` | Mostra solo i terminali dei veicoli. |
| `!tp team` | Mostra gli altri compagni in una sola risposta. I compagni raggiungibili hanno un numero. Per gli altri compare il motivo dell’indisponibilità. L’host separato è escluso. |
| `!tp 92` | Cerca terreno libero accanto al compagno indicato nell’ultimo elenco. Usa il numero che leggi accanto al nome. |
| `!tp next` o `!tp prev` | Scorre le pagine mantenendo il filtro corrente. |
| `!tp list 2` | Mostra la seconda pagina. Puoi indicare la pagina anche dopo un filtro, per esempio `!tp echo 2` o `!tp team 2`. |
| `!tp 2` | Seleziona il numero 2 nell’ultima pagina ricevuta. La scelta è personale, vale 35 secondi e si usa una volta. Se l’host è occupato, riprova con lo stesso numero entro la scadenza originale. |

Le pagine di mappa occupano al massimo tre dei sei messaggi visibili in chat e mantengono i numeri della lista generale. `!tp side` e `!tp hidden` hanno ciascuno una numerazione separata. `!tp team` mostra fino a quattro nomi e un’intestazione. Con un numero di pagina esplicito mostra due nomi per pagina. Puoi selezionare solo le mete numerate nell’ultima risposta. Se la disponibilità cambia, richiedi un nuovo elenco. Il numero 91 è riservato all’host quando gioca nella squadra. I numeri degli ospiti iniziano da 92.

In **!tp quest** il simbolo **~** indica un rombo senza un punto di arrivo già verificato. Selezionalo con un’arma equipaggiata. Con `!tp go` o la selezione numerica la mod verifica fino a 64 punti vicino al rombo, al massimo otto per passaggio. Distribuisce le prove su più fotogrammi e controlla il terreno, lo spazio per il personaggio e l’intersezione del percorso con i passaggi obbligatori di missione. Cerca anche sulle piattaforme laterali entro 1.600 unità dal rombo e 300 di dislivello, rispettando eventuali limiti inferiori di missione. Rimani fermo durante la ricerca. Se il terreno cambia o il punto viene occupato, la mod può provare un’altra posizione. Se manca un arrivo adatto, rimani dove sei. I dettagli tecnici sono nel registro dell’host.

Resta fermo durante il controllo. Dopo un cambio di mappa la mod distingue gli indicatori rimasti attivi da un filmato ancora in corso. La risposta indica se BL2 segnala un menu, un duello, un caricamento o un blocco dei comandi.

Puoi chiedere `!tp team` anche mentre cammini. Per saltare, fermati a piedi e scrivi `!tp 92` se il compagno ha il numero 92. Il compagno può muoversi, fare acquisti, scambiare oggetti o essere a terra. Deve trovarsi sulla stessa mappa, a piedi e con spazio libero vicino. Il salto sposta solo te. Per una meta di mappa rifiutata da BL2, la mod può provare una sola alternativa vicina dopo aver verificato terreno e ingombro. Tieni un’arma equipaggiata per raggiungere gli alleati o cercare un arrivo alternativo. La mod usa la funzione di prova della traiettoria per controllare il terreno senza sparare.

Il server usa il comando di teletrasporto del controller dell’ospite e verifica la posizione del personaggio sull’host. Nei due secondi successivi confronta anche gli aggiornamenti di movimento ricevuti dal PC ospite. Dopo almeno mezzo secondo, se due campioni recenti indicano ancora la partenza e il server vede il personaggio a più di 640 unità, può reinviare una sola volta la posizione attuale del server. Il controllo richiede lo stesso personaggio a piedi e libero vicino all’arrivo. Non ripete il salto. Senza campioni validi non può confermare cosa vede l’ospite. Il registro `Binaries/Win32/Plugins/unrealsdk.log` riporta l’esito sotto `Teleport ospiti`, senza coordinate o nomi dei giocatori.

L’host calcola gli arrivi nella mappa corrente e ricontrolla personaggio, livello, posizione e obiettivo. Non accetta nomi di altri giocatori, coordinate o destinazioni che richiedono una conferma di missione. Un salto può comunque saltare un evento. In caso di combattimento, collisioni o caricamento rimanda il salto. Funzione sperimentale. L’inoltro della chat e la sincronizzazione del movimento vanno verificati con un ospite reale.

### Lotta per la vita

La verifica della seconda opportunità segue anche i danni prolungati, le granate e le evocazioni riconosciute. Per ripetere una notifica manca ancora il recupero e BL2 deve avere attribuito l’uccisione al personaggio a terra. I PE condivisi da soli non bastano. La mod aspetta la conferma del recupero e controlla la rimozione del proprio bonus alla velocità.

Con **Host permanente** attivo, la velocità di Lotta per la vita rimane quella definita da BL2. Quando il giocatore a terra può muoversi, la mod chiede al gioco di aggiungere un modificatore personale a `FootSpeed`. Se la base è 150, il bonus aggiunge 290 prima delle percentuali. Se la base è ancora 440 ma il gioco ha ridotto la velocità corrente a 150, un modificatore neutro chiede di ricalcolare i bonus attivi. In questo modo una base di 440 con un bonus attivo del 25% produce 550, in assenza di altri effetti. Con una base sconosciuta la mod si astiene.

La mod toglie solo il proprio modificatore quando il giocatore si rialza, muore o lascia la partita e quando si disattiva Host permanente. Scudi, penalità e abilità seguono le regole di BL2, anche se un effetto termina mentre il giocatore è a terra. Il gioco può sospendere alcune abilità. La mod non le riattiva. Per il giocatore a terra nella modalità standard il server prova ad aggiungere un permesso temporaneo per le granate solo in assenza di bonus o penalità sullo stesso attributo. Alla fine rimuove il proprio permesso. La mod non simula comandi e non assegna abilità. Il gioco dell’ospite può impedire localmente salto, corsa e lancio di granate prima di inviare i comandi al server.

Restano temporanee in memoria tre impostazioni della definizione standard condivisa. La mod richiede lo scatto sull’host, disattiva l'accovacciamento forzato e riduce la rianimazione da 5 a 2,5 secondi. Se il giocatore resta accovacciato senza un suo comando, la mod prova una volta a rialzarlo. BL2 verifica lo spazio disponibile. Disattivando Host permanente la mod ripristina solo i parametri ancora di sua competenza.

Apri **F8 → 5 → 4** sull’host dopo aver caricato la mappa. L’host decide quali mod attivare e conserva l’uso esclusivo del teletrasporto con F7, F8 o T.

### 1 · Host permanente

Lascia BL2 aperto, fuori dai menu e con il personaggio al sicuro. L’host partecipa alla partita e occupa un posto. Continua a subire danni. La partita termina se l’host esce.

- Attiva il raduno con un giocatore quando arriva un compagno. Se tutti escono, attende il rientro di un compagno nella stessa sessione. In una nuova sessione riattiva l’opzione. Le altre mod rimangono a scelta dell’host.
- Spegnendo Host permanente, il raduno torna alla condizione precedente. Spegnendo il raduno manualmente si disattiva anche Host permanente. Le fasi già avviate restano attive.
- BL2 gestisce i progressi e i salvataggi. La mod verifica un archivio ZIP per ogni salvataggio locale e include il relativo .bak se presente. Riutilizza le copie identiche e pubblica i nuovi ZIP solo dopo la verifica. Se rileva un vecchio ZIP troncato compatibile, lo conserva e crea una copia con suffisso `-recupero`. Non scrive in SaveData e non copia i salvataggi remoti degli ospiti.
- I compagni possono usare le uscite e le stazioni consentite da BL2. Con **Viaggio con E** attivo, la mod prova ad accelerare il conto alla rovescia di un viaggio già iniziato da un compagno riconosciuto. Il monitor attiva la funzione all’arrivo del primo compagno anche se l’host ha un avviso aperto. Quando un ospite chiede di partire, il server può ignorare i menu aperti dagli altri giocatori, compreso l’host. Il controllo vale anche con cinque giocatori. Il server ripristina gli indicatori dei menu al termine della chiamata, senza chiudere direttamente le schermate. Restano i controlli su scambi, salvataggi, duelli, rianimazioni e validità del gruppo. Se BL2 blocca la richiesta sul PC ospite prima di inviarla, il server non può intervenire. Alle uscite tra mappe supporta anche conducenti e passeggeri riconosciuti, dopo aver ricontrollato il posto occupato. Alle uscite e alle stazioni di viaggio rapido, se BL2 non indica chi ha avviato il viaggio, la mod verifica due volte gruppo, destinazione e conto alla rovescia. Se i controlli falliscono, resta il tempo normale. Anche per gli ospiti a piedi, il server verifica che il gruppo sia completo e il conto alla rovescia sia ancora attivo. Solo l’host decide se attivare la mod. Il teletrasporto con F7 resta riservato all’host.
- Alcune missioni possono richiedere un’azione specifica dell’host. La mod ricontrolla i raduni compatibili e lascia l’avanzamento della storia al gioco.

### 2 · Posti extra

Il Monitor riserva un posto all’host e fino a quattro agli ospiti. Il profilo automatico prova a spostare il personaggio dell’host nella squadra separata fin dall’avvio. Finché la separazione è in attesa, mantiene il limite di quattro posti. A separazione avvenuta, chiede al gioco di aprire il quinto. Usa **Cooperativa** in **F8 → 5 → 4** per verificare lo stato.

La separazione serve a mantenere i quattro ospiti nella stessa squadra sullo schermo e sulla mappa. BL2 controlla la visualizzazione su ciascun PC. L’host può ancora comparire nel menu Esc e nelle informazioni della partita. La condivisione delle abilità con l’host può cambiare.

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

Per preparare il Monitor e l’Updater su Windows servono CPython 3.14 x64 con Tk 9, il compilatore C# di .NET Framework e l’archivio originale del runtime. Le informazioni sulle licenze e le revisioni si trovano in `installer/notices`.

```powershell
python -B -I -X utf8 -m unittest discover -s tests
python -B -I -X utf8 build_setup.py --server percorso/willow2-sdk.zip cartella-output
python -B -I -X utf8 build_setup.py --server-updater cartella-output
```

Verifica le [componenti native](native/README.md) e prova in partita l’ingresso di un ospite, i distributori e un cambio di mappa. Un test simulato da solo non conferma il comportamento del gioco.
