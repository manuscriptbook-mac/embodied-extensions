"""ハブの状態（部屋、最新値、受信の状態）をまとめる。API はここから読む。"""

import time
from collections.abc import Callable

from .rooms import Room
from .switchbot.scanner import ScanState, ScanStatus
from .switchbot.tracker import Tracker
from .view import iso, room_view

_NOTICES = {
    ScanState.STARTING: "BLE の受信を準備している",
    ScanState.WAITING_FOR_PERMISSION: (
        "BLE の受信を始められていない（Mac の画面で Bluetooth の許可が必要かもしれない）"
    ),
    ScanState.UNAVAILABLE: "BLE の受信ができない",
    ScanState.STOPPED: "BLE の受信が止まっている",
}


class Hub:
    def __init__(
        self,
        rooms: list[Room],
        tracker: Tracker,
        scan_status: Callable[[], ScanStatus],
        *,
        stale_after: float,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.rooms = {r.id: r for r in rooms}
        self.tracker = tracker
        self._scan_status = scan_status
        self.stale_after = stale_after
        self._clock = clock

    def notice(self) -> str | None:
        status = self._scan_status()
        if status.state is ScanState.SCANNING:
            return None
        text = _NOTICES[status.state]
        return f"{text}: {status.detail}" if status.detail else text

    def room(self, room_id: str) -> dict | None:
        room = self.rooms.get(room_id)
        if room is None:
            return None
        return room_view(room, self.tracker.all_latest(), self._clock(), self.stale_after)

    def all_rooms(self) -> dict:
        now = self._clock()
        latest = self.tracker.all_latest()
        return {
            "rooms": [room_view(r, latest, now, self.stale_after) for r in self.rooms.values()],
            "notice": self.notice(),
        }

    def status(self) -> dict:
        now = self._clock()
        scan = self._scan_status()
        sensors = []
        for room in self.rooms.values():
            for mac in room.sensors:
                r = self.tracker.latest(mac)
                sensors.append({
                    "room": room.id,
                    "mac": mac,
                    "model": r.model.value if r else None,
                    "received_at": iso(r.received_at) if r else None,
                    "age_seconds": round(max(0.0, now - r.received_at)) if r else None,
                    "stale": r is None or now - r.received_at > self.stale_after,
                    "rssi": r.rssi if r else None,
                    "battery": r.values.battery if r else None,
                })
        return {
            "scan": {
                "state": scan.state.value,
                "since": iso(scan.since),
                "detail": scan.detail,
                "last_advert_at": iso(scan.last_advert_at) if scan.last_advert_at else None,
            },
            "stale_after_seconds": self.stale_after,
            "sensors": sensors,
            "notice": self.notice(),
        }
