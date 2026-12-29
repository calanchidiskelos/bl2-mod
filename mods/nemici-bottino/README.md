# Nemici e bottino

Sul server 0.8.23 il monitor attiva la mod con il profilo dell’host. Per gestirla a mano, entra in partita in singolo o da host con uno qualsiasi dei sei personaggi e usa **F8 → Nemici e bottino ×3**. Lo stesso interruttore disattiva la mod. Il profilo interno parte da ×3 e dà priorità alle risorse.

## Come cambia il moltiplicatore

La mod ricontrolla il gruppo quando l’host è a piedi e adatta i due moltiplicatori ai giocatori presenti.

| Base | 1 giocatore | 2 giocatori | 3 giocatori | 4 giocatori |
| --- | --- | --- | --- | --- |
| ×3 | ×3 | ×4 | ×5 | ×6 |

Le quote dei gruppi partono sempre dai valori originali. Se un giocatore lascia la partita, i nemici già generati restano in gioco. Il numero di estrazioni vale per ogni chiamata a una tabella compatibile. Le estrazioni sono condivise. Aumentare contemporaneamente incontri e rilascio può generare molte più risorse e rallentare il gioco.

**Bottino di missione**. Le ricompense normali e alternative, le tabelle dedicate riconosciute e i gruppi di oggetti a cui rimandano sono esclusi dal moltiplicatore e dal filtro di rarità. Se una ricompensa usa una tabella comune riconosciuta come condivisa, la mod esclude la tabella anche dal bottino ordinario. La verifica si ripete durante la partita. I normali oggetti casuali generati mentre è attiva una missione continuano a seguire la mod. Uno script che genera oggetti tramite una tabella comune senza un collegamento riconoscibile alla missione potrebbe sfuggire all’esclusione.

## Cosa cambia

- **Nemici comuni** aumenta fino a ×6 i limiti dei gruppi riconosciuti. Con **Varianti casuali** sono inclusi i gruppi misti di banditi verificati, anche con Badass. Sono esclusi boss, unici, gruppi di missione riconoscibili e gruppi dubbi. Se anche un solo membro possibile è un nemico unico viene escluso l’intero gruppo. Il totale indicato è la somma dei limiti dei gruppi modificati. I nemici effettivi possono essere meno numerosi per i limiti generali del gioco, le ondate e gli incontri già avviati.
- **Equipaggiamento** ha una probabilità del 15% sul rilascio standard. Il moltiplicatore regola le estrazioni quando la tabella viene chiamata. Alcuni nemici, oggetti e contenitori hanno regole proprie o spazi limitati.
**Pacchi bonus.** A ogni slot extra la mod assegna il 20% alla tabella dedicata dei razzi, il 20% alle cure istantanee e il resto alle munizioni generiche. Solo nel primo slot di ogni nemico, 5 punti percentuali sono riservati a un bastoncino di eridio. Se la tabella scelta manca, è protetta o non produce un oggetto valido, prova le munizioni generiche e infine il denaro. Si tratta di probabilità di tentativo. BL2 decide se generare l’oggetto e se un compagno può raccoglierlo. Anche la tabella generica può dare razzi.

**Denaro.** La mod conserva le mazzette originali. Per ogni mazzetta ha il 50% di probabilità di sostituire metà delle sole copie extra, arrotondata per difetto, con altrettanti pacchi bonus. Il numero totale previsto resta invariato.

**Bonus in base alla salute.** Il gioco conserva i propri tiri. Per ogni nemico idoneo la mod confronta i punti vita massimi con la mediana degli ultimi 15 comuni verificati allo stesso livello di bottino. Servono almeno tre comuni precedenti nella stessa mappa con lo stesso gruppo. I nemici deboli contribuiscono al calcolo, le élite e i Badass restano fuori dal campione. Scudi e salute residua al colpo finale non influiscono sul confronto.

| Salute massima rispetto alla mediana | Probabilità di un tiro extra | Tabella cercata |
| --- | ---: | --- |
| Sotto la mediana | 0% | Solo tiri del gioco, senza pacchi aggiunti alla morte |
| Da 1× a meno di 1,5× | 10% | Generale, se già presente |
| Da 1,5× a meno di 2× | 15% | Blu |
| Da 2× a meno di 3× | 30% | Blu |
| Da 3× in su | 45% | Viola |

Il tiro extra richiede una tabella compatibile. Se quella di rarità è assente o protetta, la mod cerca la tabella generale consentita. Le impostazioni globali che regolano i pesi e le quantità valgono ancora per i tiri ordinari. Con una lista vuota la mod può aggiungere solo risorse. Il registro dell’host segnala una volta ciascuna fascia osservata.

**Lanciarazzi come armi.** Nel profilo Server con ×2 fisso, il peso dei lanciarazzi passa da 20 a 40 nelle tabelle miste di armi bianche, verdi, blu e viola verificate e libere. Con le sei famiglie disponibili, la quota teorica è 40/435 (9,2%) prima del recupero per le serie senza lanciarazzi. Il profilo a moltiplicatore variabile conserva il peso 80. Le regole per le munizioni dei lanciarazzi restano separate.

**Distributori.** Con Host permanente e Nemici e bottino attivi, la mod riconosce i distributori standard in denaro di armi, munizioni e cure. Durante il rinnovo di BL2 richiede equipaggiamento dal blu in su e un oggetto del giorno leggendario della categoria del negozio. Il selettore ordinario preferisce il ramo blu nel 65% delle scelte e il viola nel 35%, se disponibili. Il colore effettivo dipende dalla generazione del gioco. Il distributore di cure può offrire scudi o mod di classe, quello di munizioni mod granata. La mod conserva quantità e formule dei prezzi del gioco. Lascia intatti munizioni, cure, potenziamenti, riacquisti, vendite già concluse e negozi a valuta speciale.

La mod cambia temporaneamente le tabelle del singolo distributore durante la generazione. Quando BL2 prepara la merce prima del profilo Server, la mod controlla un distributore alla volta dopo il caricamento e verifica anche la prima apertura. Se trova equipaggiamento sotto il blu o un’offerta fuori dal catalogo leggendario, può chiedere un solo rinnovo correttivo a BL2 per quell’assortimento. Dopo il primo accesso lo stesso assortimento resta invariato fino al rinnovo del gioco. Se mancano tabelle verificate, la merce è incompleta o un giocatore sta già usando il negozio, BL2 può mantenere la merce originaria. Il registro `unrealsdk.log` riporta il numero di articoli dal blu in su e il controllo dell’offerta, separatamente per categoria.

**Quando mancano i dati di salute.** Fino al terzo campione o se la misura non è valida, la mod usa la categoria riconosciuta. I comuni con equipaggiamento hanno un tiro extra al 15% diviso per il moltiplicatore del gruppo. Élite e Badass hanno il 15%, i Super il 30% e gli Ultimate il 45%. Per il Marauder Elite privo del tiro generale, la mod combina due opportunità del 15% in un unico 27,75%.

Quando si applica il bonus risorse, i minimi in singolo sono 4 pacchi per i comuni, 8 per le élite e i Badass, 12 per i Super e 16 per gli Ultimate. BL2 decide se generare ciascun oggetto.

- **Risorse** mantiene al 100% la probabilità di denaro nelle tre liste standard compatibili, usa la mazzetta grande quando disponibile e aumenta le estrazioni di munizioni secondo le scorte. Sul server 0.8.23 il moltiplicatore delle risorse dei nemici resta attivo sulle liste verificate anche se la mod non modifica alcuna tabella di equipaggiamento.
- **Bottino casuale** mantiene il filtro dal blu in su per scudi, mod granata, mod di classe e reliquie nelle tabelle compatibili. Nella versione standard 0.8.11 il filtro comprende anche le armi. Il gioco determina il livello e le varianti disponibili. La mod lascia intatti le armi impugnate dai nemici, le ricompense dedicate e gli oggetti già generati o raccolti.
- **Raccolta automatica** · Chiudi F8 e avvicinati a piedi alle risorse a terra o esposte nei contenitori aperti. Il raggio arriva a 512 unità per le risorse condivise compatibili.

Il server cerca le risorse a 360° attorno a ogni giocatore idoneo. Se un tentativo non rimuove il pacco, ai passaggi successivi prova anche gli altri giocatori nelle vicinanze. Restano manuali armi, scudi, altro equipaggiamento, acquisti e oggetti di missione.

- **Risorse condivise con la squadra.** Con la raccolta attiva, avvicinati alle risorse come di consueto. Per ogni raccolta compatibile l’host estende temporaneamente il raggio di condivisione per i giocatori idonei sulla stessa mappa. Sono inclusi munizioni, granate, cure, denaro, eridio, cristalli e gettoni condivisibili. Se BL2 rifiuta il pacco per chi è vicino, la mod può provare con un compagno che ha spazio. Il gioco gestisce la distribuzione e i limiti di ciascuno. La mod evita di assegnare a mano una seconda copia. Restano esclusi gli oggetti da zaino, gli acquisti e gli oggetti di missione.
- **Verifica della condivisione.** Quando BL2 espone l’elenco dei destinatari, nel registro UnrealSDK dell’host la voce `Condivisione` indica quanti compagni sono inclusi nella richiesta, escluso chi raccoglie. Viene registrato un esempio per categoria e conteggio. Per confermare l’accredito effettivo confronta le scorte prima e dopo con due giocatori che hanno spazio, anche distanti. Le raccolte manuali e a distanza richiedono una prova in partita.
- **Riserva temporanea di munizioni.** Con la raccolta attiva, la mod ricorda fino a 64 pacchi accessibili per 2 minuti nella stessa mappa, anche se BL2 ignora la richiesta senza segnalare un errore. A scorte piene i pacchi possono restare visibili a terra. Quando si libera spazio, la mod riprova anche se ti sei allontanato. BL2 può ancora rifiutare la raccolta. Se un altro giocatore prende il pacco o il gioco lo rimuove, il tentativo decade. Un menu o un salvataggio sospende i tentativi. La lista si azzera al cambio di mappa o personaggio e quando disattivi la mod. Le scorte mantengono il limite del gioco. In **F8 → 5 → 2 → Resoconto delle mod** trovi il numero di pacchi in attesa di verifica.

## Rarità delle armi sul server 0.8.23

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

Se **Nemici e bottino** resta **PARZIALE**, il server 0.8.23 può fare un solo tentativo di recupero per episodio. Serve una partita monitorata in modalità **Solo amici online** o **Pubblica online**. Il server attende che la partita sia stabile e verifica che l’host e la sessione siano gli stessi. Riattiva la mod solo se ha confermato il ripristino dei valori precedenti. Se scegli **OFF** da F8, il server rispetta la tua scelta. Se il problema persiste, controlla il resoconto prima di intervenire.

Prima dell’attivazione viene verificata una copia dell’ultimo salvataggio su disco. Controlla che l’oggetto raccolto sia nello zaino. Disattiva la mod, salva ed esci normalmente dal gioco, quindi ricarica il personaggio per verificarne la presenza. Se l’oggetto manca, conserva il backup e annota tipo, nome, livello e origine.

Le modifiche sono sperimentali. Ricontrolla lo stato dopo ogni caricamento. In cooperativa i nuovi incontri e il bottino generato nella partita dell’host possono cambiare per tutto il gruppo. La raccolta al contatto da parte dei compagni è da verificare. Disattiva la mod prima di entrare come ospite.
