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

**Nemici comuni resistenti.** Sulla stessa mappa, con lo stesso gruppo, la mod confronta i punti vita massimi di ogni nemico comune riconosciuto con la mediana degli ultimi 15 comuni verificati allo stesso livello di bottino. Servono almeno tre osservazioni precedenti. Con il 50% di vita in più rispetto alla mediana, il tiro bonus passa al 15%. Il numero di pacchi di risorse resta quello di un comune. La soglia si adatta ai nemici incontrati e non considera gli scudi.

**Qualità del bonus.** Per i comuni resistenti, le élite e i Badass la mod cerca la tabella blu del gioco. Per gli Ultimate Badass cerca quella viola. Se la tabella non è disponibile o è protetta, usa quella generale compatibile. Rimane un solo tentativo bonus, distinto dai tiri ordinari e dalle ricompense dedicate. Un nemico normale fortunato può comunque dare un oggetto migliore.

- **Élite e Badass** ricevono più risorse e un tentativo aggiuntivo di equipaggiamento al 15%, che sale al 30% per i Super Badass e al 45% per gli Ultimate Badass. Queste probabilità sostituiscono quella del tentativo bonus comune. Per il Marauder Elite senza tiro generale la mod riunisce i due tiri del 15% in un tentativo al 27,75%. In singolo, se il gioco accetta tutti i rilasci, i minimi sono rispettivamente 8, 12 e 16 risorse contro le 4 dei comuni. Il bonus dipende dalla categoria e dalla tabella riconosciuta. Il registro distingue le fasce e riporta quante aggiunte BL2 ha confermato prima della raccolta.
- **Risorse** mantiene al 100% la probabilità di denaro nelle tre liste standard compatibili, usa la mazzetta grande quando disponibile e aumenta le estrazioni di munizioni secondo le scorte. Sul server 0.8.23 il moltiplicatore delle risorse dei nemici resta attivo sulle liste verificate anche se la mod non modifica alcuna tabella di equipaggiamento.
- **Bottino casuale** mantiene il filtro dal blu in su per scudi, mod granata, mod di classe e reliquie nelle tabelle compatibili. Nella versione standard 0.8.11 il filtro comprende anche le armi. Il gioco determina il livello e le varianti disponibili. La mod lascia intatti le armi impugnate dai nemici, le ricompense dedicate e gli oggetti già generati o raccolti.
- **Raccolta automatica** · Chiudi F8 e avvicinati a piedi alle risorse a terra o esposte nei contenitori aperti. Il raggio arriva a 512 unità per le risorse condivise compatibili.

Il server cerca le risorse a 360° attorno a ogni giocatore idoneo. Se un tentativo non rimuove il pacco, ai passaggi successivi prova anche gli altri giocatori nelle vicinanze. Restano manuali armi, scudi, altro equipaggiamento, acquisti e oggetti di missione.

- **Cure e munizioni condivise.** Per la singola raccolta compatibile l’host chiede a BL2 di estendere al gruppo il raggio di condivisione e di includere le cure. Se il personaggio accanto al pacco è pieno, la mod può provare a rifornire un compagno che ne ha bisogno. La distribuzione e la capienza restano gestite dal gioco. Restano da confermare in partita il rifornimento a distanza e l’effetto delle raccolte manuali.
- **Riserva temporanea di munizioni.** Con la raccolta attiva, se BL2 rifiuta un pacco di munizioni accessibile, la mod può ricordare fino a 64 pacchi reali per 2 minuti nella stessa mappa. Riprova a raccoglierli quando si libera spazio, anche dopo che ti sei allontanato. Il gioco può rifiutare la richiesta. I pacchi restano disponibili in mappa. Se vengono presi o scompaiono, il tentativo decade. La lista si azzera al cambio di mappa o personaggio e quando disattivi la mod. Nessun aumento permanente delle scorte. In **F8 → 5 → 2 → Resoconto delle mod** trovi il numero di pacchi in attesa di verifica.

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
