# Componenti locali

BL2 Mod crea la propria mod Offline dai sorgenti inclusi. Per eseguirla dentro il gioco serve il caricatore PythonSDK. Se hai già una copia dello ZIP ufficiale [Willow2 Mod Manager 3.8](https://github.com/bl-sdk/willow2-mod-manager/releases/tag/v3.8), puoi usare l'installazione locale.

1. Lascia in questa cartella il file originale `willow2-sdk.zip` senza estrarlo.
2. A gioco chiuso, attiva **Impostazioni → Automazione dei file Offline** e premi F5. Se l'automazione è già attiva, basta F5 oppure l'avvio del pannello.
3. Verifica l'esito in **Impostazioni** e nel **Registro**. Avvia il gioco e controlla **Sessione → Senza menu**. Se il modulo risulta disattivato, verifica **BL2 Mod - Offline** nel menu MODS.

BL2 Mod accetta soltanto l'archivio della versione 3.8 da 12.812.753 byte con impronta SHA-256 `e1862ddb282cf845369c9ca1ca70ac180d6104cce25d8a133557fc74e157b4c7`. Non usa Internet. Controlla prima i percorsi e i file esistenti. Copia solo i file mancanti nelle cartelle previste da [Willow2](https://github.com/bl-sdk/willow2-mod-manager/blob/v3.8/prepare_release.py), dentro `Binaries/Win32` e `sdk_mods`. Non avviare il gioco durante la copia. Se l'operazione viene interrotta, premi F5 a gioco chiuso per completarla.

In assenza dell'archivio, il pannello crea solo `sdk_mods/bl2_mod_offline.sdkmod`. Se manca il caricatore, il comando diretto rimane disabilitato. La semplice presenza dei file non prova che il gioco abbia caricato la mod. Per ulteriori dettagli consulta le [istruzioni del progetto PythonSDK](https://bl-sdk.github.io/willow2-mod-db/).
