# mx11-printer

[English](README.md) · [Español](README.es.md) · [Français](README.fr.md) · **Deutsch** · [Português](README.pt.md) · [Italiano](README.it.md)

Eine kalibrierte, an echter Hardware verifizierte Python-Bibliothek, um einen
**ALE-HOP MX11** Mini-Thermodrucker über Bluetooth Low Energy direkt aus dem
Code anzusteuern — `print_text`, `print_image` und `print_qr` — ohne die
offizielle App „Fun Print".

Der MX11 gehört zur **„cat printer"**-Familie (Klone GB01/GB02/GT01/YT01/MX01/
MX05–MX13), die ein dokumentiertes, per Reverse Engineering ermitteltes
BLE-Protokoll teilt. Diese Bibliothek liefert eine **gemessene
MX11-Kalibrierung** und behebt drei stille Protokollfehler; die
Protokolldetails stehen in [`docs/PROTOCOL.md`](docs/PROTOCOL.md).

## Voraussetzungen

- Python **3.10+**
- Ein Bluetooth-Low-Energy-Adapter am Rechner
- Ein ALE-HOP MX11 (oder ein kompatibler cat-printer-Klon)

## Installation

Noch nicht auf PyPI. Aus dem Quellcode installieren:

```bash
pip install -e .
```

Damit werden die Laufzeitabhängigkeiten (`bleak`, `Pillow`, `qrcode`)
installiert und sowohl die Bibliothek `mx11` als auch das
Kommandozeilenwerkzeug `mx11` bereitgestellt.

## Schnellstart

```python
from mx11 import MX11Printer

# Verbindet beim Eintritt und trennt immer beim Austritt, selbst wenn ein Druck fehlschlägt.
with MX11Printer() as printer:
    printer.print_text("Hola")
    printer.print_image("captura.png")
    printer.print_qr("https://example.com")
```

Standardmäßig wird der Drucker gefunden, indem nach einem Gerät gesucht wird,
das sich als `MX11` ankündigt. Übergeben Sie eine explizite Adresse, um den
Suchlauf zu überspringen:

```python
with MX11Printer(address="AA:BB:CC:DD:EE:FF") as printer:
    printer.print_text("Hola")
```

### Die Verbindung wach halten

Für eine langlebige Sitzung (zum Beispiel ein Spiel, das auf Anfrage druckt)
verbinden Sie sich einmal und lassen den Hintergrund-Herzschlag die
BLE-Verbindung während der Leerlaufzeit offen halten, damit der Drucker
zwischen Aufträgen nicht einschläft:

```python
with MX11Printer(heartbeat_interval=30) as printer:  # Herzschlag alle 30 s
    ...
```

Siehe [`examples/game_integration.py`](examples/game_integration.py) für das
vollständige Muster, einschließlich einer hardwarefreien Demo, die ohne Drucker
läuft.

### Anpassung pro Aufruf

Jeder Druck akzeptiert Überschreibungen pro Aufruf, sodass ein einzelner
Auftrag angepasst werden kann, ohne den Drucker neu zu erstellen:

```python
printer.print_image("captura.png", rotate=90, dither=False, threshold=128)
printer.print_text("Grande", font_size=44)
printer.print_image("captura.png", feed_lines=60, energy=20000)  # dunkler, mehr Vorschub
```

## Kommandozeile

```bash
mx11 captura.png                 # ein Bild drucken
mx11 --text "Hola"               # Text drucken
mx11 --qr "https://example.com"  # einen QR-Code drucken

# Optionen pro Aufruf
mx11 captura.png --rotate 90 --no-dither --threshold 128
mx11 --text "Grande" --font-size 44
mx11 captura.png --feed 60 --energy 20000
```

Führen Sie `mx11 --help` für die vollständige Optionsliste aus.

## Vorschau- und Abstimmungsoberfläche (optional)

Möchten Sie einen Druck nach Augenmaß abstimmen? Starten Sie das optionale
Desktop-Fenster:

```bash
mx11-preview
```

Wählen Sie ein Bild, Text oder QR; passen Sie Schwelle, Dithering, Drehung,
Schriftgröße, Vorschub und Energie mit Live-Vorschau an; sehen Sie das exakte
1-Bit-Ergebnis mit seinem leeren Vorschubstreifen und Statistiken (Zeilen,
ungefähre Papierlänge, Warnung bei sehr langem Druck); exportieren Sie das
druckbare PNG; und drucken Sie direkt auf dem Gerät. Die Oberfläche ist auf
**Englisch, Spanisch, Französisch, Deutsch, Portugiesisch und Italienisch**
verfügbar.

Benötigt `tkinter` (Python-Standardbibliothek; auf einigen Linux-Distributionen
installieren Sie das Systempaket `python3-tk`). `pip install
mx11-printer[gui]` aktiviert ein modernes helles/dunkles Theme; die
Oberfläche funktioniert auch ohne dieses vollständig.

## Entwicklung

```bash
pip install -e ".[dev]"
pytest
```

Die Testsuite läuft vollständig ohne Hardware gegen einen In-Memory-Fake-Transport
— kein Drucker und kein Bluetooth-Adapter erforderlich. Die Continuous
Integration führt sie unter Python 3.10–3.12 aus.

## Lizenz

[MIT](LICENSE).

## Haftungsausschluss

Nicht mit ALE-HOP verbunden oder von ALE-HOP unterstützt. „ALE-HOP" und „MX11"
werden nur verwendet, um die von dieser Bibliothek adressierte Hardware zu
identifizieren.
