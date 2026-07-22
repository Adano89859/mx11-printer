# mx11-printer

[English](README.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português](README.pt.md) · **Italiano**

Una libreria Python calibrata e verificata su hardware per pilotare una
stampante termica Bluetooth Low Energy **ALE-HOP MX11** direttamente dal
codice — `print_text`, `print_image` e `print_qr` — senza l'app ufficiale
«Fun Print».

La MX11 appartiene alla famiglia delle **«cat printer»** (cloni GB01/GB02/GT01/
YT01/MX01/MX05–MX13) che condividono un protocollo BLE documentato e ottenuto
tramite reverse engineering. Questa libreria include una **calibrazione misurata
della MX11** e corregge tre bug silenziosi del protocollo; vedi
[`docs/PROTOCOL.md`](docs/PROTOCOL.md) per i dettagli del protocollo.

## Requisiti

- Python **3.10+**
- Un adattatore Bluetooth Low Energy sul computer
- Una ALE-HOP MX11 (o un clone cat-printer compatibile)

## Installazione

Non ancora su PyPI. Installa dal codice sorgente:

```bash
pip install -e .
```

Questo installa le dipendenze di runtime (`bleak`, `Pillow`, `qrcode`) ed espone
sia la libreria `mx11` sia lo strumento da riga di comando `mx11`.

## Avvio rapido

```python
from mx11 import MX11Printer

# Si connette all'ingresso e si disconnette sempre all'uscita, anche se una stampa fallisce.
with MX11Printer() as printer:
    printer.print_text("Hola")
    printer.print_image("captura.png")
    printer.print_qr("https://example.com")
```

Per impostazione predefinita, la stampante viene trovata cercando un dispositivo
che si annuncia come `MX11`. Passa un indirizzo esplicito per saltare la
scansione:

```python
with MX11Printer(address="AA:BB:CC:DD:EE:FF") as printer:
    printer.print_text("Hola")
```

### Mantenere attivo il collegamento

Per una sessione di lunga durata (per esempio, un gioco che stampa su richiesta),
connettiti una sola volta e lascia che il battito in background mantenga aperto
il collegamento BLE durante l'inattività, in modo che la stampante non si
addormenti tra un lavoro e l'altro:

```python
with MX11Printer(heartbeat_interval=30) as printer:  # battito ogni 30 s
    ...
```

Vedi [`examples/game_integration.py`](examples/game_integration.py) per lo
schema completo, inclusa una demo senza hardware eseguibile senza stampante.

### Regolazioni per singola chiamata

Ogni stampa accetta regolazioni per singola chiamata, così un lavoro specifico
può essere modificato senza ricostruire la stampante:

```python
printer.print_image("captura.png", rotate=90, dither=False, threshold=128)
printer.print_text("Grande", font_size=44)
printer.print_image("captura.png", feed_lines=60, energy=20000)  # più scuro, più avanzamento
```

## Riga di comando

```bash
mx11 captura.png                 # stampare un'immagine
mx11 --text "Hola"               # stampare testo
mx11 --qr "https://example.com"  # stampare un codice QR

# opzioni per singola chiamata
mx11 captura.png --rotate 90 --no-dither --threshold 128
mx11 --text "Grande" --font-size 44
mx11 captura.png --feed 60 --energy 20000
```

Esegui `mx11 --help` per l'elenco completo delle opzioni.

## Interfaccia di anteprima e regolazione (opzionale)

Preferisci regolare una stampa a occhio? Avvia la finestra desktop opzionale:

```bash
mx11-preview
```

Scegli un'immagine, del testo o un QR; regola soglia, retino, rotazione,
dimensione del carattere, avanzamento ed energia con anteprima in tempo reale;
osserva il risultato esatto a 1 bit con la sua striscia di avanzamento bianca e
le statistiche (righe, lunghezza approssimativa della carta, avviso di stampa
molto lunga); esporta il PNG stampabile; e stampa direttamente sul dispositivo.
L'interfaccia è disponibile in **inglese, spagnolo, francese, tedesco,
portoghese e italiano**.

Richiede `tkinter` (libreria standard di Python; su alcune distribuzioni Linux
installa il pacchetto di sistema `python3-tk`). `pip install
mx11-printer[gui]` attiva un tema moderno chiaro/scuro; l'interfaccia
funziona pienamente anche senza.

## Sviluppo

```bash
pip install -e ".[dev]"
pytest
```

La suite di test viene eseguita interamente senza hardware, contro un trasporto
fittizio in memoria, senza bisogno di stampante né adattatore Bluetooth.
L'integrazione continua la esegue su Python 3.10–3.12.

## Licenza

[MIT](LICENSE).

## Avvertenza

Non affiliato né approvato da ALE-HOP. «ALE-HOP» e «MX11» sono usati solo per
identificare l'hardware a cui questa libreria è destinata.
