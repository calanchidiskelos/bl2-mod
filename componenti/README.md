# PythonSDK e componenti di gioco

PythonSDK serve per usare Bottino, Nemici, Basta Uno e il comando Offline senza menu. Dalla versione 0.3.1 BL2 Mod può scaricarlo e installarlo automaticamente.

## Prima installazione

1. Attiva **Impostazioni → Automazione dei file**. Se l'opzione era già attiva, dopo l'aggiornamento comprende anche il download di PythonSDK. Per avviare subito il controllo premi F5.
2. Se manca il caricatore, BL2 Mod cerca `willow2-sdk.zip` in questa cartella. Se manca anche l'archivio, lo scarica da [Willow2 Mod Manager 3.8 su GitHub](https://github.com/bl-sdk/willow2-mod-manager/releases/tag/v3.8) e lo conserva qui. Puoi anche mettere qui lo ZIP originale senza estrarlo prima di avviare il pannello.
3. **PythonSDK si installa solo a gioco chiuso.** Se BL2 è aperto, lascia in esecuzione il pannello e chiudi il gioco quando hai finito. Controlla l'esito nel **Registro** e attendi la fine della copia prima di riaprire BL2.
4. All'avvio del gioco verifica lo stato nella scheda della mod o in **Sessione → Senza menu**. Se il componente rimane inattivo, controlla la relativa voce **BL2 Mod** in MODS.

## Verifiche e problemi

Il pannello accetta solo lo ZIP della versione 3.8 da 12.812.753 byte con impronta SHA-256 `e1862ddb282cf845369c9ca1ca70ac180d6104cce25d8a133557fc74e157b4c7`. Verifica i percorsi e copia solo i file mancanti in `Binaries/Win32` e `sdk_mods`. In caso di conflitto conserva i file esistenti.

Se il download o la copia si interrompono, premi F5 a gioco chiuso per riprovare. Se lo ZIP locale viene segnalato come non valido, spostalo fuori da questa cartella e premi F5 per scaricare una copia verificata.

## Moduli inclusi

L'automazione crea dai sorgenti inclusi i file mancanti in `sdk_mods`. I moduli sono `bl2_mod_offline.sdkmod`, `bl2_mod_loot.sdkmod`, `bl2_mod_mobs.sdkmod` e `bl2_mod_gate.sdkmod`. Il gioco li carica all'avvio. Le preferenze di attivazione restano separate. Per altre informazioni consulta le [istruzioni di PythonSDK](https://bl-sdk.github.io/willow2-mod-db/).
