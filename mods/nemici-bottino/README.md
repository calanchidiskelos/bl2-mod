# Nemici e bottino

Il Monitor 0.10.14 attiva la mod con il profilo dell’host. Per gestirla a mano, entra in partita in singolo o da host con uno qualsiasi dei sei personaggi e usa **F8 → Nemici e bottino ×2**. Lo stesso interruttore disattiva la mod. Gli ospiti possono giocare senza installarla.

## Come funziona il moltiplicatore

I limiti degli incontri e le estrazioni compatibili restano entrambi a **×2** con il solo host e fino a quattro ospiti. BL2 può già modificare i valori di partenza in base ai partecipanti. La mod distribuisce i rinforzi nel tempo in base al carico e agli ospiti attivi. Se un giocatore esce, i nemici già comparsi restano in gioco.

La [console indipendente](../../native/README.md) permette anche di attivare separatamente `enemies`, `loot` e `collect` su un host di prova senza Monitor e senza UnrealSDK. I bonus legati alla morte dei nemici, la condivisione in gioco e il controllo dei distributori descritti qui richiedono il collegamento del server a BL2.

**Bottino di missione**. Le ricompense normali e alternative, le tabelle dedicate riconosciute e i gruppi di oggetti a cui rimandano sono esclusi dal moltiplicatore e dal filtro di rarità. Se una ricompensa usa una tabella comune riconosciuta come condivisa, la mod esclude la tabella anche dal bottino ordinario. La verifica si ripete durante la partita. I normali oggetti casuali generati mentre è attiva una missione continuano a seguire la mod. Uno script che genera oggetti tramite una tabella comune senza un collegamento riconoscibile alla missione potrebbe sfuggire all’esclusione.

## Cosa cambia

**Nemici comuni.** La mod raddoppia il limite totale dei gruppi riconosciuti, compresi i gruppi misti di banditi verificati con Badass. Esclude boss, unici, gruppi di missione riconoscibili e gruppi dubbi. Se anche un solo membro possibile è un nemico unico viene escluso l’intero gruppo. BL2 decide le ondate e quanti nemici possono comparire contemporaneamente. Le ondate già esaurite restano chiuse.

**Pacchi bonus.** BL2 conserva i propri rilasci. Per le risorse aggiuntive la mod può dare priorità a cure, razzi e munizioni che mancano alla squadra. Quando sono disponibili i dati sulle scorte, il primo pacco bonus ha il 5% di probabilità di richiedere eridio, oppure il 15% con munizioni piene. La disponibilità delle tabelle e le regole del gioco determinano il risultato.

**Bonus in base alla resistenza.** La mod confronta la salute massima del nemico con la mediana degli ultimi 15 comuni verificati allo stesso livello di bottino. Servono almeno tre campioni. In loro assenza può usare come riferimento la salute massima dei giocatori. Al valore del nemico si aggiunge lo scudo massimo verificato, fino a un importo pari alla salute massima. Un livello superiore a quello del gruppo può aumentare il risultato fino al 15%.

| Resistenza rispetto al riferimento | Tentativi di equipaggiamento extra | Probabilità base di un ulteriore tiro leggendario |
| --- | --- | ---: |
| Sotto 1,5× | Nessuno | 0% |
| Da 1,5× a meno di 2× | Un blu nel 30% dei casi | 0% |
| Da 2× a meno di 3× | Un blu | 0% |
| Da 3× a meno di 5× | Un viola | 0% |
| Da 5× a meno di 10× | Due viola | 0% |
| Da 10× a meno di 20× | Due viola | 15% |
| Da 20× in su | Tre viola | 30% |
| Boss raid riconosciuto | Tre viola | 50% |

Dopo 15 nemici resistenti senza una leggendaria extra confermata, il recupero aumenta la probabilità per i tiri idonei fino a 15 punti percentuali aggiuntivi. Un tentativo richiede una tabella compatibile e può produrre un oggetto di rarità inferiore o nessun oggetto. Il bonus si applica anche ai boss riconosciuti, senza duplicare gli oggetti di missione.

**Lanciarazzi come armi.** Nel profilo Server con ×2 fisso, il peso dei lanciarazzi passa da 20 a 40 nelle tabelle miste di armi bianche, verdi, blu e viola verificate e libere. Con le sei famiglie disponibili, la quota teorica è 40/435 (9,2%) prima del recupero per le serie senza lanciarazzi. Il profilo a moltiplicatore variabile conserva il peso 80. Le regole per le munizioni dei lanciarazzi restano separate.

**Distributori.** Con Host permanente e Nemici e bottino attivi, la mod riconosce i distributori standard in denaro di armi, munizioni e cure. Durante il rinnovo di BL2 richiede equipaggiamento dal blu in su e un oggetto del giorno leggendario della categoria del negozio. Per ogni assortimento la mod riserva almeno il 40% degli equipaggiamenti ordinari al viola e arrotonda per eccesso. Da Marcus riserva anche un posto alle armi E-Tech delle sei famiglie compatibili se le tabelle sono disponibili. Verifica il colore dagli oggetti generati e conta separatamente viola e magenta. Il distributore di cure può offrire scudi o mod di classe, quello di munizioni mod granata. La mod conserva quantità e formule dei prezzi del gioco. Lascia intatti munizioni, cure, potenziamenti, riacquisti, vendite già concluse e negozi a valuta speciale.

La mod cambia temporaneamente le tabelle del singolo distributore durante la generazione. Al cambio mappa la mod riutilizza l’indice del bottino per ritrovare anche i distributori del livello principale che BL2 ha già inizializzato. Verifica un distributore alla volta e ricontrolla alla prima apertura. Se le tabelle sono incomplete può riprovare fino a quattro volte sullo stesso assortimento intatto. Se trova equipaggiamento sotto il blu o un’offerta fuori dal catalogo leggendario, può chiedere un solo rinnovo correttivo a BL2 per quell’assortimento. Dopo il primo accesso lo stesso assortimento resta invariato fino al rinnovo del gioco. Se mancano tabelle verificate, la merce è incompleta o un giocatore sta già usando il negozio, BL2 può mantenere la merce originaria. Il registro `unrealsdk.log` riporta il numero di articoli dal blu in su e il controllo dell’offerta, separatamente per categoria.

## Risorse e raccolta automatica

- **Risorse.** Il moltiplicatore delle risorse dei nemici resta attivo sulle liste verificate anche se la mod non modifica alcuna tabella di equipaggiamento.
- **Bottino casuale.** Il filtro dal blu in su riguarda scudi, mod granata, mod di classe e reliquie nelle tabelle compatibili. Il gioco determina il livello e le varianti disponibili. La mod lascia intatte le armi impugnate dai nemici, le ricompense dedicate e gli oggetti già generati o raccolti.
- **Raccolta automatica** · Chiudi F8 e avvicinati a piedi alle risorse a terra o esposte nei contenitori aperti. Il raggio arriva a 512 unità per le risorse condivise compatibili. Puoi restare fermo mentre le risorse cadono. La mod le ricontrolla durante l’atterraggio e continua a esaminare a turno quelle già a terra.

Il server cerca le risorse a 360° attorno a ogni giocatore idoneo. Se un tentativo non rimuove il pacco, ai passaggi successivi prova anche gli altri giocatori nelle vicinanze. Restano manuali armi, scudi, altro equipaggiamento, acquisti e oggetti di missione.

- **Risorse condivise con la squadra.** Con la raccolta attiva, avvicinati alle risorse come di consueto. Per ogni raccolta compatibile l’host estende temporaneamente il raggio di condivisione per i giocatori idonei sulla stessa mappa. Sono inclusi munizioni, granate, cure, denaro, eridio, cristalli e gettoni condivisibili. Se BL2 rifiuta il pacco per chi è vicino, la mod può provare con un compagno che ha spazio. Il gioco gestisce la distribuzione e i limiti di ciascuno. La mod evita di assegnare a mano una seconda copia. Restano esclusi gli oggetti da zaino, gli acquisti e gli oggetti di missione.
- **Verifica della condivisione.** Quando BL2 espone l’elenco dei destinatari, nel registro UnrealSDK dell’host la voce `Condivisione` indica quanti compagni sono inclusi nella richiesta, escluso chi raccoglie. Viene registrato un esempio per categoria e conteggio. Per confermare l’accredito effettivo confronta le scorte prima e dopo con due giocatori che hanno spazio, anche distanti. Le raccolte manuali e a distanza richiedono una prova in partita.
- **Riserva temporanea di munizioni.** Con la raccolta attiva, la mod ricorda fino a 64 pacchi accessibili per 2 minuti nella stessa mappa, anche se BL2 ignora la richiesta senza segnalare un errore. A scorte piene i pacchi possono restare visibili a terra. Quando si libera spazio, la mod riprova anche se ti sei allontanato. BL2 può ancora rifiutare la raccolta. Se un altro giocatore prende il pacco o il gioco lo rimuove, il tentativo decade. Un menu o un salvataggio sospende i tentativi. La lista si azzera al cambio di mappa o personaggio e quando disattivi la mod. Le scorte mantengono il limite del gioco. In **F8 → 5 → 2 → Resoconto delle mod** trovi il numero di pacchi in attesa di verifica.

## Rarità delle armi nelle casse e nei rilasci ordinari

Puoi trovare armi bianche e verdi anche nelle casse e nei tiri generali dei nemici. I pesi indicati valgono quando BL2 ha già scelto di estrarre un’arma da una tabella mista completa e verificata. La probabilità di ottenere equipaggiamento da un nemico resta separata.

| Gruppo | Peso previsto | Ripartizione nel gruppo |
| --- | --- | --- |
| Armi bianche | 2/9 ≈ 22,2% | Comuni |
| Armi verdi | 3/9 ≈ 33,3% | Non comuni |
| Armi dal blu in su | 4/9 ≈ 44,4% | 50% blu, 35% viola incluse le varianti aliene, 15% leggendarie o superiori |

Con tutte le fasce disponibili, il rapporto 2:3:4 assegna alle armi blu circa il 22,2% del totale, alle viola il 15,6% e alle leggendarie o superiori il 6,7%. Il modificatore di BL2 `RareMod` può cambiare le frequenze effettive.

La mod ridistribuisce i pesi in proporzione tra i gruppi disponibili, senza aggiungere rarità assenti o riattivare righe disabilitate. Se la tabella esclude solo le armi bianche, il peso delle verdi sale a circa il 42,9% e quello delle armi dal blu in su al 57,1%. Se manca soltanto la fascia leggendaria, il gruppo dal blu in su conserva 4/9 del peso e li divide tra blu e viola in rapporto 50 a 35.

## Prima prova sul server

Apri **F8 → Missioni e gestione mod → Stato delle mod e registro → Resoconto delle mod**. Prova con un gruppo nuovo, una cassa ancora chiusa e un armadietto appena caricato.

Anche se leggi **0 tabelle equipaggiamento**, controlla le voci **Denaro** e **Munizioni**. Il moltiplicatore delle risorse può essere attivo. Se invece leggi **Risorse extra non disponibili · 0/3 liste**, la mod non ha trovato liste standard utilizzabili per il bonus.

**Altri oggetti Blu+** conta le tabelle filtrate e **Mix** quelle ribilanciate. **Casse e armadietti ✓** conferma che la mod ha verificato le tabelle delle armi e i collegamenti degli armadietti.

**Armi 7/7** indica che la mod ha verificato la tabella generale e sei famiglie di armi. Il contatore misura la copertura delle tabelle. Puoi comunque trovare armi bianche e verdi.

**Extra 3/3** riguarda tre tabelle di rilascio aggiuntive, una bianca e due verdi. Anche alcuni Loader Badass possono usare direttamente una di queste tabelle. La mod conserva la selezione originale delle armi e usa quella blu per le altre categorie riconosciute. Non aggiunge un altro moltiplicatore.

Un contatore incompleto indica una copertura parziale. Prova con un gruppo di robot Hyperion generato dopo l’attivazione. Controlla il colore del nome nella scheda dell’arma. Per segnalare un problema annota mappa, tipo di robot, arma e contatori del pannello.

Quando il pannello riconosce lo stesso giocatore alla guida, sospende gli interventi nuovi e mantiene le regolazioni già attive. Quando torni a piedi riprende i controlli. Al cambio di mappa la mod verifica di nuovo i rilasci della zona e le esclusioni di missione.

Se **Nemici e bottino** resta **PARZIALE**, il server può fare un solo tentativo di recupero per episodio. Serve una partita monitorata in modalità **Solo amici online** o **Pubblica online**. Il server attende che la partita sia stabile e verifica che l’host e la sessione siano gli stessi. Riattiva la mod solo se ha confermato il ripristino dei valori precedenti. Se scegli **OFF** da F8, il server rispetta la tua scelta. Se il problema persiste, controlla il resoconto prima di intervenire.

Prima dell’attivazione viene verificata una copia dell’ultimo salvataggio su disco. Controlla che l’oggetto raccolto sia nello zaino. Disattiva la mod, salva ed esci normalmente dal gioco, quindi ricarica il personaggio per verificarne la presenza. Se l’oggetto manca, conserva il backup e annota tipo, nome, livello e origine.

Le modifiche sono sperimentali. Ricontrolla lo stato dopo ogni caricamento. In cooperativa i nuovi incontri e il bottino generato nella partita dell’host possono cambiare per tutto il gruppo. La raccolta al contatto da parte dei compagni è da verificare. Disattiva la mod prima di entrare come ospite.
