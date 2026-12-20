# Bottino

In una partita in singolo, apri **Bottino**, attiva **Abilita mod**, scegli le opzioni e premi **Salva impostazioni**. Per applicare le preferenze serve il [componente caricato da PythonSDK](../../componenti/README.md). Al primo avvio la mod è spenta.

## Livello e fonti

Scegli **Fisso** e regola il livello da 1 a 80. A livello 80 puoi aggiungere da 0 a 10 livelli OP. L'impostazione proposta è 80 con OP 0. Con **Come nel gioco** conservi il livello originale. Puoi selezionare **Nemici**, **Casse** o entrambe le fonti.

Il livello fisso è indipendente dal sorteggio della rarità. Le regole riguardano solo il nuovo equipaggiamento riconosciuto. Gli oggetti già a terra o nell'inventario restano invariati. La mod esclude gli oggetti di missione riconosciuti, i venditori e la cassa dorata. Il gioco mantiene i propri requisiti per usare l'equipaggiamento.

Con l'opzione **Casse** attiva, BL2 Mod 0.3.2 controlla anche le nuove armi che il gioco fissa ai contenitori, comprese quelle sugli sportelli dei bagni chimici e nelle borse frigo.

## Loot casuale

Il gioco decide quando rilasciare equipaggiamento. Per ogni oggetto compatibile, la mod cerca un sostituto dal blu in su della stessa categoria tra armi, scudi, granate, mod di classe e reliquie. Un nemico comune o una cassa può così dare anche un oggetto di un boss o di un DLC disponibile.

| Rarità | Peso iniziale |
|---|---:|
| Blu | 50% |
| Viola | 32% |
| Leggendaria | 12% |
| Serafica | 3% |
| Perlescente | 2% |
| Effervescente | 1% |

Sono pesi per il sorteggio di un oggetto. Le categorie mancanti ridistribuiscono il peso tra quelle disponibili. Le restrizioni del gioco e i tentativi scartati possono cambiare le frequenze osservate. Se manca un sostituto valido, un nuovo oggetto bianco o verde riconosciuto e ancora senza proprietario può essere rimosso. I rilasci di origine incerta rimangono invariati.

Il catalogo comprende 12 oggetti effervescenti. Le sette armi sono Hot Mama, Infection Cleaner, Nirvana, Peak Opener, Toothpick, Unicornsplosion e World Burn. Gli altri cinque oggetti sono Easy Mode, Retainer, Antifection, Hard Carry e Mouthwash.

## Raccolta automatica

Attiva **Raccolta automatica**, spegni **Nemici** e **Casse** e salva con la mod abilitata. Puoi anche abbinare la raccolta a entrambe le fonti.

Entro 300 unità di gioco la mod prova a raccogliere risorse visibili e accessibili, rispettando la capienza del personaggio. Sono inclusi soldi, eridio, munizioni, granate, razzi, gettoni Torgue, cristalli serafici e salute quando sei ferito. Armi, equipaggiamento e oggetti di missione restano a terra.

Quando rileva un pezzo di eridio raccoglibile, la mod chiede al gioco di raccoglierlo. Il gioco verifica la capienza e aggiorna il totale solo se la raccolta riesce. La mod non modifica direttamente il saldo.

## Prova in partita

Le correzioni della versione 0.3.2 per le armi fissate ai contenitori e l'eridio attendono conferma in gioco. Dopo aver [aggiornato il componente](../../componenti/README.md), entra in singolo e controlla che la scheda mostri **Componente attivo**.

1. Con **Casse** e **Loot casuale** attivi, apri un contenitore ancora chiuso. Se compare un'arma sullo sportello, controlla il colore del nome nella scheda dell'arma. La rarità prevista è blu o superiore.
2. Con **Raccolta automatica** attiva e spazio per altro eridio, avvicinati a un pezzo visibile senza premere il tasto di raccolta. Verifica che il pezzo sparisca e che il totale aumenti.
