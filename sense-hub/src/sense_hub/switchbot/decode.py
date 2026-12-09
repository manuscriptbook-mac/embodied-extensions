"""SwitchBot の BLE 広告のデコード（純粋関数）。

- 機種の判別: service data（UUID 0xFD3D）の Byte 0 の下位 7 bit
  https://github.com/OpenWonderLabs/SwitchBotAPI-BLE （README の表）
- 温湿度計: manufacturer data（会社 ID 0x0969 の後ろ）
  https://github.com/OpenWonderLabs/SwitchBotAPI-BLE/blob/latest/devicetypes/meter.md
- Hub 2: 公式仕様なし。非公式のオフセット（pySwitchbot 相当）。照度レベルは
  SwitchBot アプリの表示と一致することを確認した
"""

from dataclasses import dataclass
from enum import StrEnum

COMPANY_ID = 0x0969
SERVICE_UUID = "0000fd3d-0000-1000-8000-00805f9b34fb"


class Model(StrEnum):
    METER = "meter"
    METER_PLUS = "meter_plus"
    METER_PRO = "meter_pro"
    METER_PRO_CO2 = "meter_pro_co2"
    OUTDOOR_METER = "outdoor_meter"
    HUB2 = "hub2"


_DEVICE_TYPES: dict[int, Model] = {
    0x54: Model.METER, 0x74: Model.METER,
    0x69: Model.METER_PLUS, 0x49: Model.METER_PLUS,
    0x34: Model.METER_PRO, 0x14: Model.METER_PRO,
    0x35: Model.METER_PRO_CO2, 0x15: Model.METER_PRO_CO2,
    0x77: Model.OUTDOOR_METER, 0x57: Model.OUTDOOR_METER,
    0x76: Model.HUB2, 0x56: Model.HUB2,
}


@dataclass(frozen=True, slots=True)
class Values:
    """1 回の広告から読み取れた値。測っていない値は None。"""

    mac: str  # "AA:BB:CC:DD:EE:FF"（大文字）
    temperature: float | None = None  # ℃
    humidity: int | None = None  # %
    light_level: int | None = None  # Hub 2 の照度レベル（lux ではない）
    co2: int | None = None  # ppm
    battery: int | None = None  # %


def classify(service_data: bytes | None) -> Model | None:
    """service data から機種を判別する。センサーでない機器や未知の機種は None。"""
    if not service_data:
        return None
    return _DEVICE_TYPES.get(service_data[0] & 0x7F)


def mac_of(manufacturer_data: bytes) -> str | None:
    """manufacturer data の先頭 6 バイトの MAC アドレス。"""
    if len(manufacturer_data) < 6:
        return None
    return manufacturer_data[0:6].hex(":").upper()


def _temperature(decimal_byte: int, int_byte: int) -> float:
    value = (int_byte & 0x7F) + (decimal_byte & 0x0F) / 10
    # 符号ビット: 1 が 0℃ 以上、0 が氷点下（meter.md）。0.0 は符号を付けない（-0.0 にしない）
    if value == 0 or int_byte & 0x80:
        return round(value, 1)
    return round(-value, 1)


def decode(model: Model, manufacturer_data: bytes, service_data: bytes | None) -> Values | None:
    """広告をデコードする。長さが足りないなど読めないときは None。"""
    mac = mac_of(manufacturer_data)
    if mac is None:
        return None
    m = manufacturer_data
    if model is Model.HUB2:
        if len(m) < 16:
            return None
        return Values(
            mac=mac,
            temperature=_temperature(m[13], m[14]),
            humidity=m[15] & 0x7F,
            light_level=m[12] & 0x1F,
        )
    if len(m) < 11:
        return None
    co2 = None
    if model is Model.METER_PRO_CO2 and len(m) >= 15:
        co2 = int.from_bytes(m[13:15], "big")
    battery = service_data[2] & 0x7F if service_data and len(service_data) >= 3 else None
    return Values(
        mac=mac,
        temperature=_temperature(m[8], m[9]),
        humidity=m[10] & 0x7F,
        co2=co2,
        battery=battery,
    )
