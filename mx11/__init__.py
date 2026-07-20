"""MX11 thermal BLE printer library.

Ports and adapters layout:
- ``protocol``  — pure wire-format encoding, zero I/O.
- ``imaging``   — image/text -> printable rows, Pillow only.
- ``transport`` — BLE transport port + Bleak and Fake adapters.
- ``printer``   — orchestration (async core + sync facade).
- ``errors``    — exception hierarchy.
"""
