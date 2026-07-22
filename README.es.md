# mx11-printer

[English](README.md) · **Español** · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português](README.pt.md) · [Italiano](README.it.md)

Una biblioteca de Python calibrada y verificada en hardware para controlar una
impresora térmica Bluetooth Low Energy **ALE-HOP MX11** directamente desde
código — `print_text`, `print_image` y `print_qr` — sin la app oficial
"Fun Print".

La MX11 pertenece a la familia **"cat printer"** (clones GB01/GB02/GT01/YT01/
MX01/MX05–MX13) que comparte un protocolo BLE documentado y de ingeniería
inversa. Esta biblioteca incluye una **calibración medida de la MX11** y
corrige tres errores silenciosos del protocolo; consulta
[`docs/PROTOCOL.md`](docs/PROTOCOL.md) para los detalles del protocolo.

## Requisitos

- Python **3.10+**
- Un adaptador Bluetooth Low Energy en el equipo
- Una ALE-HOP MX11 (o un clon compatible de cat-printer)

## Instalación

Todavía no está en PyPI. Instala desde el código fuente:

```bash
pip install -e .
```

Esto instala las dependencias de ejecución (`bleak`, `Pillow`, `qrcode`) y
expone tanto la biblioteca `mx11` como la herramienta de línea de comandos
`mx11`.

## Inicio rápido

```python
from mx11 import MX11Printer

# Conecta al entrar y siempre desconecta al salir, incluso si una impresión falla.
with MX11Printer() as printer:
    printer.print_text("Hola")
    printer.print_image("captura.png")
    printer.print_qr("https://example.com")
```

Por defecto, la impresora se localiza buscando un dispositivo que se anuncia
como `MX11`. Pasa una dirección explícita para omitir el escaneo:

```python
with MX11Printer(address="AA:BB:CC:DD:EE:FF") as printer:
    printer.print_text("Hola")
```

### Mantener el enlace activo

Para una sesión de larga duración (por ejemplo, un juego que imprime bajo
demanda), conecta una vez y deja que el latido en segundo plano mantenga
abierto el enlace BLE durante la inactividad, para que la impresora no se
duerma entre trabajos:

```python
with MX11Printer(heartbeat_interval=30) as printer:  # latido cada 30 s
    ...
```

Consulta [`examples/game_integration.py`](examples/game_integration.py) para el
patrón completo, incluida una demo sin hardware que puedes ejecutar sin
impresora.

### Ajustes por llamada

Cada impresión admite ajustes por llamada, de modo que un trabajo concreto se
puede modificar sin reconstruir la impresora:

```python
printer.print_image("captura.png", rotate=90, dither=False, threshold=128)
printer.print_text("Grande", font_size=44)
printer.print_image("captura.png", feed_lines=60, energy=20000)  # más oscuro, más avance
```

## Línea de comandos

```bash
mx11 captura.png                 # imprimir una imagen
mx11 --text "Hola"               # imprimir texto
mx11 --qr "https://example.com"  # imprimir un código QR

# opciones por llamada
mx11 captura.png --rotate 90 --no-dither --threshold 128
mx11 --text "Grande" --font-size 44
mx11 captura.png --feed 60 --energy 20000
```

Ejecuta `mx11 --help` para ver la lista completa de opciones.

## Interfaz de vista previa y ajuste (opcional)

¿Prefieres ajustar una impresión a ojo? Abre la ventana de escritorio opcional:

```bash
mx11-preview
```

Elige una imagen, texto o QR; ajusta umbral, tramado, rotación, tamaño de
fuente, avance y energía con vista previa en vivo; observa el resultado exacto
en 1 bit con su franja de avance en blanco y estadísticas (filas, longitud
aproximada de papel, aviso de tirada larga); exporta el PNG imprimible; e
imprime directamente en el dispositivo. La interfaz está disponible en
**inglés, español, francés, alemán, portugués e italiano**.

Necesita `tkinter` (biblioteca estándar de Python; en algunas distribuciones de
Linux instala el paquete del sistema `python3-tk`). `pip install
mx11-printer[gui]` activa un tema moderno claro/oscuro; la interfaz funciona
por completo también sin él.

## Desarrollo

```bash
pip install -e ".[dev]"
pytest
```

La batería de pruebas se ejecuta totalmente sin hardware, contra un transporte
falso en memoria, sin necesidad de impresora ni adaptador Bluetooth. La
integración continua la ejecuta en Python 3.10–3.12.

## Licencia

[MIT](LICENSE).

## Aviso legal

No afiliado a ALE-HOP ni respaldado por ella. "ALE-HOP" y "MX11" se usan
únicamente para identificar el hardware al que se dirige esta biblioteca.
