"""部屋ごとの現在値を、読むときに組み立てる。鮮度（何分前か、受信停止）はここで計算する。"""

from dataclasses import dataclass
from datetime import datetime

from .rooms import Room
from .switchbot.decode import Model
from .switchbot.tracker import Reading

METRICS = ("temperature", "humidity", "light_level", "co2")
LOW_BATTERY = 20  # % 以下で電池の残りを添える

# Hub 2 の照度レベルの区分（SwitchBot アプリの表現）。Hub 3 などは別の基準なので使わない
_HUB2_LIGHT = ((2, "暗い"), (6, "薄暗い"), (11, "薄明るい"), (17, "明るい"))


def hub2_light_label(level: int) -> str:
    for upper, label in _HUB2_LIGHT:
        if level <= upper:
            return label
    return "眩しいほど明るい"


def age_phrase(seconds: float) -> str:
    if seconds < 60:
        return "今"
    if seconds < 3600:
        return f"{int(seconds // 60)}分前"
    if seconds < 86400:
        return f"{int(seconds // 3600)}時間前"
    return f"{int(seconds // 86400)}日前"


def elapsed_phrase(seconds: float) -> str:
    """「受信が〜止まっている」に入れる経過時間。"""
    if seconds < 60:
        return f"{int(seconds)}秒"
    return age_phrase(seconds).removesuffix("前")


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")


@dataclass(frozen=True, slots=True)
class _Picked:
    reading: Reading
    stale: bool


def _pick(room: Room, latest: dict[str, Reading], metric: str, now: float, stale_after: float):
    """値の種類ごとに、先頭から順に受信が止まっていないセンサーを選ぶ。

    どれも止まっていれば、いちばん新しい値を「受信停止」として選ぶ。
    """
    candidates = [
        latest[mac] for mac in room.sensors
        if mac in latest and getattr(latest[mac].values, metric) is not None
    ]
    for r in candidates:
        if now - r.received_at <= stale_after:
            return _Picked(r, stale=False)
    if candidates:
        return _Picked(max(candidates, key=lambda r: r.received_at), stale=True)
    return None


def room_view(room: Room, latest: dict[str, Reading], now: float, stale_after: float) -> dict:
    picked = {m: p for m in METRICS if (p := _pick(room, latest, m, now, stale_after))}
    if not picked:
        return {
            "id": room.id, "name": room.name, "values": {}, "received_at": None,
            "age_seconds": None, "stale": True, "line": f"{room.name} 受信なし",
        }

    values = {m: getattr(p.reading.values, m) for m, p in picked.items()}
    used = {id(p.reading): p for p in picked.values()}.values()
    oldest = min(p.reading.received_at for p in used)
    age = max(0.0, now - oldest)
    stale = any(p.stale for p in used)
    low_battery = [
        p.reading.values.battery for p in used
        if p.reading.values.battery is not None and p.reading.values.battery <= LOW_BATTERY
    ]

    parts = [room.name]
    if "temperature" in values:
        parts.append(f"{values['temperature']:.1f}℃")
    if "humidity" in values:
        parts.append(f"{values['humidity']}%")
    if "co2" in values:
        parts.append(f"CO2 {values['co2']}ppm")
    if "light_level" in values and picked["light_level"].reading.model is Model.HUB2:
        parts.append(hub2_light_label(values["light_level"]))
    if low_battery:
        parts.append(f"電池{min(low_battery)}%")
    line = " ".join(parts)
    line += f"（受信が{elapsed_phrase(age)}止まっている）" if stale else f" {age_phrase(age)}"

    return {
        "id": room.id,
        "name": room.name,
        "values": values,
        "received_at": iso(oldest),
        "age_seconds": round(age),
        "stale": stale,
        "line": line,
    }
