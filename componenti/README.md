# Componenti locali

BL2 Mod crea dai sorgenti inclusi i file di Offline, Bottino, Nemici e Basta Uno. Per usarli in partita serve PythonSDK. Il pannello non effettua download.

## Con un archivio locale

1. Se hai già lo ZIP ufficiale di [Willow2 Mod Manager 3.8](https://github.com/bl-sdk/willow2-mod-manager/releases/tag/v3.8), lascia il file originale `willow2-sdk.zip` in questa cartella senza estrarlo.
2. A gioco chiuso attiva **Impostazioni → Automazione dei file** e premi F5. Se l'automazione è già attiva basta F5 oppure l'avvio del pannello. Attendi la fine della copia prima di aprire BL2.
3. Controlla l'esito nel **Registro**. Avvia il gioco e verifica lo stato nella scheda della mod o in **Sessione → Senza menu**. Se il modulo rimane disattivato, verifica la relativa voce **BL2 Mod** in MODS.

Il pannello accetta solo lo ZIP della versione 3.8 da 12.812.753 byte con impronta SHA-256 `e1862ddb282cf845369c9ca1ca70ac180d6104cce25d8a133557fc74e157b4c7`. Controlla percorsi e file esistenti. Copia i file mancanti nelle cartelle previste da [Willow2](https://github.com/bl-sdk/willow2-mod-manager/blob/v3.8/prepare_release.py), dentro `Binaries/Win32` e `sdk_mods`. Dopo una copia interrotta premi F5 a gioco chiuso.

## Senza archivio

L'automazione prepara in `sdk_mods` i file `bl2_mod_offline.sdkmod`, `bl2_mod_loot.sdkmod`, `bl2_mod_mobs.sdkmod` e `bl2_mod_gate.sdkmod` se mancano. I moduli restano in attesa finché il gioco non li carica. Le preferenze di attivazione sono separate. Per altre informazioni consulta le [istruzioni di PythonSDK](https://bl-sdk.github.io/willow2-mod-db/).
