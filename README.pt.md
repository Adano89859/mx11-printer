# mx11-printer

[English](README.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · **Português** · [Italiano](README.it.md)

Uma biblioteca Python calibrada e verificada em hardware para controlar uma
impressora térmica Bluetooth Low Energy **ALE-HOP MX11** diretamente a partir
do código — `print_text`, `print_image` e `print_qr` — sem a aplicação oficial
"Fun Print".

A MX11 pertence à família **"cat printer"** (clones GB01/GB02/GT01/YT01/MX01/
MX05–MX13) que partilha um protocolo BLE documentado e obtido por engenharia
inversa. Esta biblioteca inclui uma **calibração medida da MX11** e corrige três
erros silenciosos do protocolo; consulte [`docs/PROTOCOL.md`](docs/PROTOCOL.md)
para os detalhes do protocolo.

## Requisitos

- Python **3.10+**
- Um adaptador Bluetooth Low Energy no computador
- Uma ALE-HOP MX11 (ou um clone cat-printer compatível)

## Instalação

Ainda não está no PyPI. Instale a partir do código-fonte:

```bash
pip install -e .
```

Isto instala as dependências de execução (`bleak`, `Pillow`, `qrcode`) e expõe
tanto a biblioteca `mx11` como a ferramenta de linha de comandos `mx11`.

## Início rápido

```python
from mx11 import MX11Printer

# Liga ao entrar e desliga sempre ao sair, mesmo que uma impressão falhe.
with MX11Printer() as printer:
    printer.print_text("Hola")
    printer.print_image("captura.png")
    printer.print_qr("https://example.com")
```

Por predefinição, a impressora é encontrada procurando um dispositivo anunciado
como `MX11`. Passe um endereço explícito para saltar a procura:

```python
with MX11Printer(address="AA:BB:CC:DD:EE:FF") as printer:
    printer.print_text("Hola")
```

### Manter a ligação ativa

Para uma sessão de longa duração (por exemplo, um jogo que imprime a pedido),
ligue uma vez e deixe o batimento em segundo plano manter a ligação BLE aberta
durante a inatividade, para que a impressora não adormeça entre trabalhos:

```python
with MX11Printer(heartbeat_interval=30) as printer:  # batimento a cada 30 s
    ...
```

Consulte [`examples/game_integration.py`](examples/game_integration.py) para o
padrão completo, incluindo uma demonstração sem hardware que pode executar sem
impressora.

### Ajustes por chamada

Cada impressão aceita ajustes por chamada, para que um trabalho específico possa
ser modificado sem reconstruir a impressora:

```python
printer.print_image("captura.png", rotate=90, dither=False, threshold=128)
printer.print_text("Grande", font_size=44)
printer.print_image("captura.png", feed_lines=60, energy=20000)  # mais escuro, mais avanço
```

## Linha de comandos

```bash
mx11 captura.png                 # imprimir uma imagem
mx11 --text "Hola"               # imprimir texto
mx11 --qr "https://example.com"  # imprimir um código QR

# opções por chamada
mx11 captura.png --rotate 90 --no-dither --threshold 128
mx11 --text "Grande" --font-size 44
mx11 captura.png --feed 60 --energy 20000
```

Execute `mx11 --help` para a lista completa de opções.

## Interface de pré-visualização e ajuste (opcional)

Prefere ajustar uma impressão a olho? Abra a janela de ambiente de trabalho
opcional:

```bash
mx11-preview
```

Escolha uma imagem, texto ou QR; ajuste limiar, pontilhado, rotação, tamanho da
fonte, avanço e energia com pré-visualização em tempo real; veja o resultado
exato em 1 bit com a sua faixa de avanço em branco e estatísticas (linhas,
comprimento aproximado de papel, aviso de impressão muito longa); exporte o PNG
imprimível; e imprima diretamente no dispositivo. A interface está disponível em
**inglês, espanhol, francês, alemão, português e italiano**.

Necessita de `tkinter` (biblioteca padrão do Python; em algumas distribuições
Linux instale o pacote do sistema `python3-tk`). `pip install
mx11-printer[gui]` ativa um tema moderno claro/escuro; a interface funciona
também na totalidade sem ele.

## Desenvolvimento

```bash
pip install -e ".[dev]"
pytest
```

A bateria de testes é executada totalmente sem hardware, contra um transporte
falso em memória, sem necessidade de impressora nem adaptador Bluetooth. A
integração contínua executa-a em Python 3.10–3.12.

## Licença

[MIT](LICENSE).

## Aviso legal

Não afiliado nem apoiado pela ALE-HOP. "ALE-HOP" e "MX11" são usados apenas para
identificar o hardware a que esta biblioteca se destina.
