# mx11-printer

[English](README.md) · [Español](README.es.md) · **Français** · [Deutsch](README.de.md) · [Português](README.pt.md) · [Italiano](README.it.md)

Une bibliothèque Python calibrée et vérifiée sur matériel pour piloter une
imprimante thermique Bluetooth Low Energy **ALE-HOP MX11** directement depuis
le code — `print_text`, `print_image` et `print_qr` — sans l'application
officielle « Fun Print ».

La MX11 appartient à la famille des **« cat printer »** (clones GB01/GB02/GT01/
YT01/MX01/MX05–MX13) qui partagent un protocole BLE documenté et rétro-conçu.
Cette bibliothèque fournit une **calibration mesurée de la MX11** et corrige
trois bogues silencieux du protocole ; voir
[`docs/PROTOCOL.md`](docs/PROTOCOL.md) pour les détails du protocole.

## Prérequis

- Python **3.10+**
- Un adaptateur Bluetooth Low Energy sur la machine
- Une ALE-HOP MX11 (ou un clone cat-printer compatible)

## Installation

Pas encore sur PyPI. Installez depuis les sources :

```bash
pip install -e .
```

Cela installe les dépendances d'exécution (`bleak`, `Pillow`, `qrcode`) et
expose à la fois la bibliothèque `mx11` et l'outil en ligne de commande `mx11`.

## Démarrage rapide

```python
from mx11 import MX11Printer

# Se connecte à l'entrée et se déconnecte toujours à la sortie, même si une impression échoue.
with MX11Printer() as printer:
    printer.print_text("Hola")
    printer.print_image("captura.png")
    printer.print_qr("https://example.com")
```

Par défaut, l'imprimante est trouvée en recherchant un appareil annoncé sous le
nom `MX11`. Passez une adresse explicite pour éviter le balayage :

```python
with MX11Printer(address="AA:BB:CC:DD:EE:FF") as printer:
    printer.print_text("Hola")
```

### Garder la liaison active

Pour une session de longue durée (par exemple, un jeu qui imprime à la demande),
connectez-vous une seule fois et laissez le battement en arrière-plan maintenir
la liaison BLE ouverte pendant l'inactivité, afin que l'imprimante ne s'endorme
pas entre les travaux :

```python
with MX11Printer(heartbeat_interval=30) as printer:  # battement toutes les 30 s
    ...
```

Voir [`examples/game_integration.py`](examples/game_integration.py) pour le
schéma complet, y compris une démo sans matériel exécutable sans imprimante.

### Réglages par appel

Chaque impression accepte des réglages par appel, de sorte qu'un travail précis
peut être ajusté sans reconstruire l'imprimante :

```python
printer.print_image("captura.png", rotate=90, dither=False, threshold=128)
printer.print_text("Grande", font_size=44)
printer.print_image("captura.png", feed_lines=60, energy=20000)  # plus foncé, plus d'avance
```

## Ligne de commande

```bash
mx11 captura.png                 # imprimer une image
mx11 --text "Hola"               # imprimer du texte
mx11 --qr "https://example.com"  # imprimer un code QR

# options par appel
mx11 captura.png --rotate 90 --no-dither --threshold 128
mx11 --text "Grande" --font-size 44
mx11 captura.png --feed 60 --energy 20000
```

Exécutez `mx11 --help` pour la liste complète des options.

## Interface d'aperçu et de réglage (optionnelle)

Vous préférez régler une impression à l'œil ? Lancez la fenêtre de bureau
optionnelle :

```bash
mx11-preview
```

Choisissez une image, du texte ou un QR ; ajustez le seuil, le tramage, la
rotation, la taille de police, l'avance et l'énergie avec un aperçu en direct ;
observez le résultat exact en 1 bit avec sa bande d'avance blanche et des
statistiques (lignes, longueur de papier approximative, avertissement
d'impression très longue) ; exportez le PNG imprimable ; et imprimez directement
sur l'appareil. L'interface est disponible en **anglais, espagnol, français,
allemand, portugais et italien**.

Nécessite `tkinter` (bibliothèque standard de Python ; sur certaines distributions
Linux, installez le paquet système `python3-tk`). `pip install
mx11-printer[gui]` active un thème moderne clair/sombre ; l'interface
fonctionne aussi pleinement sans lui.

## Développement

```bash
pip install -e ".[dev]"
pytest
```

La suite de tests s'exécute entièrement sans matériel, contre un transport
factice en mémoire, sans imprimante ni adaptateur Bluetooth. L'intégration
continue l'exécute sur Python 3.10–3.12.

## Licence

[MIT](LICENSE).

## Avertissement

Non affilié à ALE-HOP ni approuvé par elle. « ALE-HOP » et « MX11 » ne sont
utilisés que pour identifier le matériel visé par cette bibliothèque.
