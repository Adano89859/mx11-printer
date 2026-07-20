import asyncio

from bleak import BleakScanner


async def main():
    found = await BleakScanner.discover(timeout=20, return_adv=True)
    if not found:
        print("no BLE devices seen at all")
        return
    for address, (device, adv) in sorted(found.items(), key=lambda kv: -(kv[1][1].rssi or -999)):
        print(f"{address}  rssi={adv.rssi}")
        print(f"    name={device.name!r} local_name={adv.local_name!r}")
        print(f"    service_uuids={adv.service_uuids}")
        print(f"    manufacturer_data={ {k: v.hex() for k, v in adv.manufacturer_data.items()} }")
        print(f"    service_data={ {k: v.hex() for k, v in adv.service_data.items()} }")


asyncio.run(main())
