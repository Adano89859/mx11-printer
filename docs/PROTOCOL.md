# Cat-printer family BLE protocol (reference notes for MX11)

Derived from three independent open-source implementations, cross-checked:

- `NaitLee/Cat-Printer` — `printer.py`, `printer_lib/commander.py`, `printer_lib/models.py`
- `rbaron/catprinter` — `catprinter/cmds.py`, `catprinter/ble.py`, `catprinter/img.py`
- `noiob/gb01print` — `gb01print.py`

## 1. GATT

| Role | UUID |
| --- | --- |
| Service (candidate A) | `0000ae30-0000-1000-8000-00805f9b34fb` |
| Service (candidate B) | `0000af30-0000-1000-8000-00805f9b34fb` |
| Write (TX) | `0000ae01-0000-1000-8000-00805f9b34fb` |
| Notify (RX) | `0000ae02-0000-1000-8000-00805f9b34fb` |

TX/RX UUIDs are identical in all three projects.

### Confirmed against the real hardware (2026-07-19)

Scan of the actual ALE-HOP MX11 on this machine:

- Advertised name: `MX11` (both `name` and `local_name`)
- Address: unit-specific (each printer differs; find yours with `scan.py`,
  e.g. `AA:BB:CC:DD:EE:FF`)
- Advertised service UUID: `0000af30-...` (**af30**)
- Actual GATT service exposed after connecting: `0000ae30-...` (**ae30**)

So the "two service UUIDs" are not a reporting quirk: this device
**advertises `af30` but serves `ae30`**. Match on the advertised name or on
either UUID, and always resolve characteristics from the connected GATT tree.

Characteristics found under `ae30`:

| UUID | Properties |
| --- | --- |
| `0000ae01-...` | `write-without-response` — TX |
| `0000ae02-...` | `notify` — RX |
| `0000ae03-...` | `write-without-response` |
| `0000ae04-...` | `notify` |
| `0000ae05-...` | `indicate` |
| `0000ae10-...` | `read`, `write` |

A second vendor service `0000ae3a-...` is also present
(`ae3b` write-without-response, `ae3c` notify); unused by the reference
implementations.

Resolved open question: `ae01` is **write-without-response only**, so writes
must use that mode — there is no acknowledged-write fallback on this device.

## 2. Frame layout

```
51 78 <cmd> 00 <len> 00 <payload...> <crc8(payload)> ff
```

- Magic: `0x51 0x78`
- Command ID: 1 byte
- Reserved: `0x00`
- Payload length: 1 byte (little-endian, low byte only; payload capped at 255)
- Reserved: `0x00`
- Payload
- CRC8 over the **payload bytes only** (header excluded)
- Trailer: `0xff`

CRC8 parameters (CRC-8/SMBUS), table verified identical across sources:
poly `0x07`, init `0x00`, no input/output reflection, xorout `0x00`.

Variant: `GB03` only prefixes an extra `0x12` byte for its "new" start-print
command. MX11 does **not** use this variant.

## 3. Command IDs

| Function | ID | Notes |
| --- | --- | --- |
| Retract paper | `0xa0` | |
| Feed paper | `0xa1` | |
| Draw bitmap line (raw) | `0xa2` | one packed row per command |
| Get device state | `0xa3` | |
| Start printing | `0xa3` | literal frame `51 78 a3 00 01 00 00 00 ff` |
| Set quality / DPI | `0xa4` | payload `0x32` (50) = "200 DPI" |
| Lattice start/end | `0xa6` | see magic byte strings below |
| Get device info | `0xa8` | |
| Update device | `0xa9` | Cat-Printer only |
| Set energy | `0xaf` | 2-byte little-endian payload |
| Speed / feed-steps | `0xbd` | **semantics disputed**, see below |
| Drawing mode / apply energy | `0xbe` | **semantics disputed**, see below |
| RLE-compressed row | `0xbf` | `rbaron` only |

Lattice payloads (identical in all three sources):

- start: `AA 55 17 38 44 5F 5F 5F 44 38 2C`
- end:   `AA 55 17 00 00 00 00 00 00 00 17`

Flow-control notifications received on RX (not commands):

- pause  (XOff): `51 78 ae 01 01 00 10 70 ff`
- resume (XOn):  `51 78 ae 01 01 00 00 00 ff`

### Disputed semantics — resolve empirically on the real device

- `0xbd`: Cat-Printer and gb01print treat it as a **speed** setting applied
  before printing (`0x19` before feeding blank paper). `rbaron` uses the same
  ID as a **feed-step count**.
- `0xbe`: gb01print and `rbaron` treat it as **drawing mode** (`0x01` text,
  `0x00` image). Cat-Printer calls it `apply_energy` with payload `0x01`.

## 4. Image encoding

- Width: **384 px** for every registered model, MX11 included. The "200" figure
  in MX marketing is DPI (a quality setting, `0xa4`), not pixel width.
- One printed row = 384 bits = 48 bytes, sent as the payload of `0xa2`.
- Bit order on the wire: **first pixel of each group of 8 is the LSB**, eighth
  pixel is the MSB. (Cat-Printer stores standard MSB-first PBM data and calls
  `reverse_bits()` before transmitting, arriving at the same wire format.)
- Dithering is done host-side. `rbaron` implements Floyd-Steinberg, Atkinson,
  halftone and mean-threshold; Cat-Printer shells out to ImageMagick;
  gb01print does a hard threshold only.
- Optional RLE mode (`0xbf`): each byte packs `bit7` = pixel value,
  `bits0-6` = run length (max 127, chained). Used per-row only when it is
  smaller than the raw 48 bytes. Cat-Printer never actually sends compressed
  data despite having the flag.

## 5. Chunking and pacing

| Project | Chunk size | Pacing | Flow control |
| --- | --- | --- | --- |
| Cat-Printer | fixed 200 B | 0.02 s per write | honors XOff/XOn (waits 0.2 s while paused) |
| rbaron | `client.mtu_size - 3` | 0.02 s per chunk | waits for final ready notification only |
| gb01print | fixed 60 B | 0.01 s per packet | logs overrun, does not pause |

Cat-Printer's approach (honoring XOff/XOn) is the safest baseline.

## 5b. Corrections found on the real MX11

Three things in this family's public documentation did not hold on this
device. All three were confirmed on paper, and all three fail SILENTLY —
`ae01` is write-without-response, so the printer never rejects anything. A
job that reports success can still be wrong in every one of these ways.

### Feed payload must be two bytes

`0xa1` with a **one-byte** payload is accepted and ignored. The paper then
advances only by the height of the drawn content, which is easy to misread
as "the feed value is too small". `rbaron/catprinter` sends one byte;
`NaitLee/Cat-Printer` sends two. For this hardware, **two bytes
little-endian is mandatory**.

Isolation test that proved it: connect, draw nothing at all, send only a
feed command. Any paper movement can then only come from the feed itself.

### Energy needs the 0xbe latch

`0xaf` sets the energy but does not apply it. Without a following `0xbe`
with payload `0x01`, the value is stored and never used, so even a 100%
black image prints grey. The command must be sent once per job, after
`0xaf` and before the lattice starts.

### Speed must be sent twice

`0xbd` is sent once before printing and again, slower, before feeding.
Omitting it entirely leaves the motor at whatever the firmware defaults to.

## 5c. Calibration for this unit

Values measured on the user's MX11, not inherited from another model.
Upstream's 128-256 line feed defaults are wildly wrong for this hardware.

| Constant | Value | Nature |
| --- | --- | --- |
| `HEAD_TO_TEAR_OFFSET_LINES` | 20 | Physical: gap between thermal head and exit slot |
| `DEFAULT_TEAR_MARGIN_LINES` | 40 | Preference: blank space left for tearing |
| Total feed | 60 | The sum, sent as the `0xa1` payload |
| `DEFAULT_ENERGY` | `0x8000` | Burn intensity |
| `DEFAULT_FONT_SIZE` | 28 | Text height in pixels |

The two feed constants are kept separate on purpose: one is a property of
the machine and must not drift, the other is taste and can be retuned
freely.

### How the offset was measured

Print a ruler image with the feed set to zero: full width, ticks every 20
lines, each labelled with its distance from the END of the strip, since the
last printed row is the one left under the head. Tear at the exit slot and
the number at the tear edge is the offset.

Read the result carefully — the first attempt misread it. The largest
number the user could READ was 60, but a number legible enough to read has
by definition already cleared the slot completely; the slot itself sat much
lower. The offset was corrected to 20 by working backwards from how much
blank paper the printer actually produced.

### Known limitation: solid areas print lighter than strokes

A full-width black bar never reaches the density of text at the same energy
setting. A wide bar fires hundreds of heating elements simultaneously and
the supply cannot hold them all at temperature, while a letter stroke fires
only a few. Raising energy narrows the gap but does not close it, and
overshooting spreads each thermal dot into its neighbours — which thickens
fine strokes and destroys detail in dithered photographs. Accepted as-is at
`0x8000`.

## 6. MX11 specifics

From `Cat-Printer/printer_lib/models.py`:

- **MX11 is explicitly registered** in the model table — it is not an unknown
  device. No "Test Unknown Device" path is needed.
- `paper_width = 384` (base default, no MX override).
- `is_new_kind = False` — use the plain `start_printing()` framing.
- `problem_feeding` is set for MX05/MX06/MX08/MX09/MX10 but **not MX11**, so
  the normal `feed_paper()` command should work rather than the
  "feed by drawing 128 blank lines" workaround.

Unknown-device fallback, for reference: an unrecognized name resolves to the
`_ZZ00` default model (384 px, no compression, no feeding workaround).
