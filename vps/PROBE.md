# Prova grafica a 32 bit su Ubuntu

La prova controlla se il server può disegnare tramite CPU su uno schermo virtuale. È indipendente da Steam e dai salvataggi. Usa OpenGL come primo controllo per il percorso WineD3D.

## Preparazione

Su Ubuntu x86-64 con supporto per eseguibili i386, questi comandi preparano compilatore, librerie e schermo virtuale. Eseguili solo nell'ambiente di prova. Lo script non installa pacchetti.

```sh
sudo dpkg --add-architecture i386
sudo apt-get update
sudo apt-get install gcc-multilib libc6-dev-i386 libx11-dev:i386 libgl-dev:i386 \
    libglx-dev:i386 libglx-mesa0:i386 libgl1-mesa-dri:i386 libgl1-mesa-dri:amd64 xvfb xauth
```

## Esecuzione

Dalla radice del progetto, come utente normale, esegui `sh vps/probe.sh`. Lo script compila un eseguibile temporaneo a 32 bit, apre una sessione Xvfb separata a 640 × 360 e richiede [LLVMpipe tramite le variabili di Mesa](https://docs.mesa3d.org/envvars.html). Il programma controlla il nome del driver effettivamente in uso, disegna un triangolo verde e legge due pixel per verificare sia il centro sia lo sfondo nero. Poi misura il tempo di 60 scambi dei buffer. Alla fine chiude lo schermo temporaneo e rimuove l'eseguibile.

Con esito positivo il codice di uscita è 0. L'unica riga JSON su stdout contiene `ok=true`, `arch_bits=32`, `renderer="llvmpipe"`, `readback=true`, dimensioni, numero di fotogrammi e tempo totale in millisecondi (`elapsed_ms`). Il tempo riguarda solo questa scena sintetica. Le prestazioni di BL2 e la compatibilità di Proton, delle mod e della cooperativa vanno verificate separatamente.

In caso di errore il codice di uscita è diverso da 0 e i dettagli sono su stderr. Il campo JSON `error` aiuta a individuare il controllo fallito.

| Errore | Controllo consigliato |
| --- | --- |
| `missing-…` | Verifica la presenza dello strumento indicato nel percorso dei comandi. |
| `path`, `temp` | Verifica la cartella del progetto e i permessi di scrittura della cartella temporanea. |
| `build` | Verifica che siano presenti le intestazioni e le librerie di sviluppo **i386**. |
| `runtime` | Controlla il messaggio di Xvfb, GLX o del programma. Verifica che il sistema esegua binari i386 e consenta l'esecuzione nella cartella temporanea. Il programma ha 20 secondi di tempo. |
