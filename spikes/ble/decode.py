"""BLE spike: scan_raw.py が集めた広告を、機種ごとにデコードして要約する。

usage: python3 decode.py adverts.jsonl

- 温湿度計（Meter / Meter Plus / Meter Pro / Meter Pro CO2 / 屋外用）は公式仕様
  https://github.com/OpenWonderLabs/SwitchBotAPI-BLE/blob/latest/devicetypes/meter.md に従う
- Hub 2 は公式仕様がない。オフセットは非公式（pySwitchbot 相当）。照度レベルが
  SwitchBot アプリの表示と一致することを確認した（2026-12-07）
"""

import collections
import itertools
import json
import sys

# service data の Byte 0（Bit 7 を落とす）→ 機種（公式 README の表）
DEVICE_TYPES = {
    0x54: "Meter", 0x74: "Meter",
    0x69: "MeterPlus", 0x49: "MeterPlus",
    0x34: "MeterPro", 0x14: "MeterPro",
    0x35: "MeterProCO2", 0x15: "MeterProCO2",
    0x77: "Outdoor", 0x57: "Outdoor",
    0x76: "Hub2", 0x56: "Hub2",
}


def _temp(decimal_byte: int, int_byte: int) -> float:
    value = (int_byte & 0x7F) + (decimal_byte & 0x0F) / 10
    return round(value if int_byte & 0x80 else -value, 1)


def decode_meter(mfr: bytes, svc: bytes) -> dict:
    """meter.md: manufacturer data（会社 ID の後ろ）の Byte 0-5 MAC, 8-10 温湿度, 13-14 CO2。"""
    out = {
        "mac": mfr[0:6].hex(":"),
        "temp": _temp(mfr[8], mfr[9]),
        "hum": mfr[10] & 0x7F,
    }
    if len(mfr) >= 15:
        out["co2"] = int.from_bytes(mfr[13:15], "big")
    if len(svc) >= 3:
        out["batt"] = svc[2] & 0x7F
    return out


def decode_hub2(mfr: bytes, svc: bytes) -> dict:
    """非公式: Byte 12 下位 5 bit 照度レベル（lux ではない）, 13-15 温湿度。"""
    return {
        "mac": mfr[0:6].hex(":"),
        "temp": _temp(mfr[13], mfr[14]),
        "hum": mfr[15] & 0x7F,
        "light": mfr[12] & 0x1F,
    }


def main(path: str) -> None:
    with open(path) as f:
        records = [json.loads(line) for line in f]
    svc_by_id = {r["id"]: bytes.fromhex(r["svc_fd3d"]) for r in records if r["svc_fd3d"]}
    series: dict[tuple[str, str], list[tuple[float, dict]]] = collections.defaultdict(list)

    for r in records:
        svc = svc_by_id.get(r["id"])
        if not svc or not r["mfr_0969"]:
            continue
        kind = DEVICE_TYPES.get(svc[0] & 0x7F)
        if kind is None:
            continue  # センサー以外（Plug、Lock など）や未知の機種
        mfr = bytes.fromhex(r["mfr_0969"])
        decoder = decode_hub2 if kind == "Hub2" else decode_meter
        series[(kind, r["id"])].append((r["t"], decoder(mfr, svc)))

    for (kind, _), values in series.items():
        times = [t for t, _ in values]
        max_gap = max((b - a for a, b in itertools.pairwise(times)), default=0)
        keys = [k for k in values[0][1] if k != "mac"]
        ranges = {k: sorted({v[k] for _, v in values}) for k in keys}
        print(
            f"{kind:12s} mac={values[0][1]['mac']} n={len(values)} "
            f"max_gap={max_gap:.1f}s {ranges}"
        )


if __name__ == "__main__":
    main(sys.argv[1])
