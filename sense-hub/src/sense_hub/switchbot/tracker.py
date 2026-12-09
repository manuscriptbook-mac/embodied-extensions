"""受信した広告を、センサーごとの最新値にまとめる（BLE には依存しない）。"""

import dataclasses
from dataclasses import dataclass

from .decode import Model, Values, classify, decode


@dataclass(frozen=True, slots=True)
class Reading:
    """あるセンサーの最新値。時刻は絶対時刻（UNIX 秒）だけを持つ。"""

    model: Model
    values: Values
    received_at: float
    rssi: int | None = None


class Tracker:
    """広告を受け取り、MAC ごとの最新値を持つ。

    macOS では相手を CoreBluetooth の ID でしか区別できず、機種が分かる service data
    （スキャン応答）が manufacturer data より後に届くことがある。そのため ID ごとに機種を
    覚えておき、機種が分かるまでは値を確定しない。
    """

    def __init__(self, allowed_macs: set[str] | None = None) -> None:
        self._allowed = {m.upper() for m in allowed_macs} if allowed_macs is not None else None
        self._models: dict[str, Model] = {}
        self._latest: dict[str, Reading] = {}
        self._dirty: set[str] = set()

    def ingest(
        self,
        peer_id: str,
        manufacturer_data: bytes | None,
        service_data: bytes | None,
        received_at: float,
        rssi: int | None = None,
    ) -> Reading | None:
        if service_data:
            model = classify(service_data)
            if model is not None:
                self._models[peer_id] = model
        model = self._models.get(peer_id)
        if model is None or not manufacturer_data:
            return None
        values = decode(model, manufacturer_data, service_data)
        if values is None:
            return None
        if self._allowed is not None and values.mac not in self._allowed:
            return None
        previous = self._latest.get(values.mac)
        if values.battery is None and previous is not None:
            # 電池は service data にしか入らないので、無い広告では前の値を引き継ぐ
            values = dataclasses.replace(values, battery=previous.values.battery)
        reading = Reading(model=model, values=values, received_at=received_at, rssi=rssi)
        self._latest[values.mac] = reading
        self._dirty.add(values.mac)
        return reading

    def restore(self, reading: Reading) -> None:
        """保存してあった値を読み戻す（起動時）。より新しい値があれば上書きしない。"""
        current = self._latest.get(reading.values.mac)
        if current is None or current.received_at < reading.received_at:
            self._latest[reading.values.mac] = reading

    def latest(self, mac: str) -> Reading | None:
        return self._latest.get(mac.upper())

    def all_latest(self) -> dict[str, Reading]:
        return dict(self._latest)

    def mark_dirty(self, macs: list[str]) -> None:
        """保存に失敗したセンサーに、もう一度印を付ける（次の保存で最新値を書く）。"""
        self._dirty.update(m for m in macs if m in self._latest)

    def take_dirty(self) -> list[Reading]:
        """前回呼ばれてから更新されたセンサーの最新値を返し、印を消す（保存用）。"""
        readings = [self._latest[mac] for mac in sorted(self._dirty)]
        self._dirty.clear()
        return readings
