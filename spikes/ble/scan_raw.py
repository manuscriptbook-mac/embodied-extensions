"""BLE spike: SwitchBot BLE 広告を生のまま収集する（デコードはしない）。

usage: uv run --with bleak python scan_raw.py [seconds] [out.jsonl]
"""

import asyncio
import json
import sys
import time
from typing import TextIO

from bleak import BleakScanner

SWITCHBOT_COMPANY_ID = 0x0969
SWITCHBOT_SERVICE_UUID = "0000fd3d-0000-1000-8000-00805f9b34fb"


async def main(seconds: float, out: TextIO) -> None:
    seen: dict[str, dict] = {}
    total = 0

    def on_adv(device, adv):
        nonlocal total
        mfr = adv.manufacturer_data.get(SWITCHBOT_COMPANY_ID)
        svc = adv.service_data.get(SWITCHBOT_SERVICE_UUID)
        if mfr is None and svc is None:
            return
        total += 1
        rec = {
            "t": time.time(),
            "id": device.address,  # macOS では CoreBluetooth の UUID（MAC ではない）
            "name": adv.local_name,
            "rssi": adv.rssi,
            "mfr_0969": mfr.hex() if mfr else None,
            "svc_fd3d": svc.hex() if svc else None,
            "uuids": adv.service_uuids,
        }
        out.write(json.dumps(rec) + "\n")
        s = seen.setdefault(device.address, {"n": 0})
        s["n"] += 1
        s.update(rec)

    async with BleakScanner(detection_callback=on_adv):
        await asyncio.sleep(seconds)

    print(f"SwitchBot adverts: {total}, devices: {len(seen)}")
    for addr, s in sorted(seen.items(), key=lambda kv: -(kv[1]["rssi"] or -999)):
        print(
            f"{addr}  n={s['n']:3d}  rssi={s['rssi']}  name={s['name']}\n"
            f"    mfr={s['mfr_0969']}\n    svc={s['svc_fd3d']}"
        )


if __name__ == "__main__":
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 30
    path = sys.argv[2] if len(sys.argv) > 2 else "adverts.jsonl"
    with open(path, "w") as f:
        asyncio.run(main(secs, f))
