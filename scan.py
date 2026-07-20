"""
Escaneo BLE + volcado de servicios/caracteristicas GATT.

Uso:
    python scan.py                # escanea, autodetecta "MX11" o deja elegir
    python scan.py --timeout 10
    python scan.py --name-filter GT01

Requiere: pip install -r requirements.txt
"""

import argparse
import asyncio
import sys
from typing import Optional

from bleak import BleakClient, BleakScanner

# Nombres habituales en la familia "cat printer" (GB01/GB02/GT01/YT01/MX0x/...),
# por si el MX11 anuncia bajo otro alias como hacen algunos clones.
KNOWN_NAME_HINTS = ["MX11", "MX0", "MX1", "MXTP", "GB01", "GB02", "GB03", "GT01", "YT01", "YHK"]


async def scan_devices(timeout: float):
    print(f"Escaneando dispositivos BLE durante {timeout:.0f}s...\n")
    devices = await BleakScanner.discover(timeout=timeout, return_adv=True)
    # devices: dict[address, tuple[BLEDevice, AdvertisementData]]
    results = []
    for address, (device, adv) in devices.items():
        name = device.name or adv.local_name or "(sin nombre)"
        rssi = adv.rssi if adv.rssi is not None else "?"
        results.append((device, name, rssi))
    results.sort(key=lambda r: (r[1] == "(sin nombre)", r[1] or ""))
    return results


def print_device_list(results):
    print(f"{'#':>3}  {'Nombre':<30} {'Direccion':<20} RSSI")
    print("-" * 70)
    for i, (device, name, rssi) in enumerate(results):
        print(f"{i:>3}  {name:<30} {device.address:<20} {rssi}")
    print()


def pick_candidate(results, name_filter: Optional[str]):
    if name_filter:
        matches = [r for r in results if name_filter.lower() in (r[1] or "").lower()]
        if len(matches) == 1:
            return matches[0][0]
        if len(matches) > 1:
            print(f"Varios dispositivos coinciden con '{name_filter}':")
            print_device_list(matches)
            return manual_pick(matches)
        print(f"Ningun dispositivo coincide con '{name_filter}'.\n")

    auto_matches = [
        r for r in results
        if any(hint.lower() in (r[1] or "").lower() for hint in KNOWN_NAME_HINTS)
    ]
    if len(auto_matches) == 1:
        device, name, _ = auto_matches[0]
        print(f"Detectado automaticamente: {name} ({device.address})\n")
        return device
    if len(auto_matches) > 1:
        print("Varios candidatos posibles (nombres de la familia cat-printer):")
        print_device_list(auto_matches)
        return manual_pick(auto_matches)

    print("No se detecto automaticamente ningun nombre conocido de impresora.")
    return manual_pick(results)


def manual_pick(results):
    if not results:
        print("No hay dispositivos para elegir.")
        return None
    print_device_list(results)
    while True:
        raw = input("Elige el numero del dispositivo (o 'q' para salir): ").strip()
        if raw.lower() == "q":
            return None
        if raw.isdigit() and 0 <= int(raw) < len(results):
            return results[int(raw)][0]
        print("Entrada invalida, intenta de nuevo.")


async def dump_gatt(address: str):
    print(f"\nConectando a {address}...")
    async with BleakClient(address) as client:
        print(f"Conectado: {client.is_connected}\n")
        for service in client.services:
            print(f"[Servicio] {service.uuid}  ({service.description})")
            for char in service.characteristics:
                props = ",".join(char.properties)
                print(f"    [Caracteristica] {char.uuid}  handle={char.handle:#06x}  props=[{props}]")
                for desc in char.descriptors:
                    print(f"        [Descriptor] {desc.uuid} handle={desc.handle:#06x}")
        print("\nListo. Guarda estos UUIDs (sobre todo los write/write-without-response y notify).")


async def main():
    parser = argparse.ArgumentParser(description="Escaner BLE para impresora cat-printer (MX11)")
    parser.add_argument("--timeout", type=float, default=8.0, help="segundos de escaneo (default 8)")
    parser.add_argument("--name-filter", type=str, default=None, help="filtrar por nombre exacto/parcial")
    args = parser.parse_args()

    results = await scan_devices(args.timeout)
    if not results:
        print("No se encontro ningun dispositivo BLE. Verifica que el Bluetooth este activo")
        print("y que la impresora este encendida y cerca.")
        sys.exit(1)

    print_device_list(results)
    device = pick_candidate(results, args.name_filter)
    if device is None:
        print("Ningun dispositivo seleccionado. Saliendo.")
        sys.exit(0)

    await dump_gatt(device.address)


if __name__ == "__main__":
    asyncio.run(main())
