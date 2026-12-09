"""部屋とセンサーの対応表（rooms.toml）。形式は rooms.example.toml を参照。"""

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

_ID = re.compile(r"^[a-z0-9_]+$")
_MAC = re.compile(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$")


class RoomsError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Room:
    id: str
    name: str
    sensors: tuple[str, ...]  # MAC（大文字）。先に書いたものを優先する


def parse_rooms(data: dict) -> list[Room]:
    rooms: list[Room] = []
    seen_ids: set[str] = set()
    raw_rooms = data.get("rooms", [])
    if not isinstance(raw_rooms, list):
        raise RoomsError("rooms は [[rooms]] の配列で書く")
    for i, raw in enumerate(raw_rooms):
        where = f"rooms[{i}]"
        if not isinstance(raw, dict):
            raise RoomsError(f"{where} は id / name / sensors を持つ表で書く")
        room_id = raw.get("id")
        name = raw.get("name")
        sensors = raw.get("sensors")
        if not isinstance(room_id, str) or not _ID.match(room_id):
            raise RoomsError(f"{where}.id は英小文字・数字・_ で書く: {room_id!r}")
        if room_id in seen_ids:
            raise RoomsError(f"{where}.id が重複している: {room_id}")
        if not isinstance(name, str) or not name:
            raise RoomsError(f"{where}.name がない")
        if not isinstance(sensors, list) or not sensors:
            raise RoomsError(f"{where}.sensors に MAC アドレスを 1 つ以上書く")
        macs = []
        for mac in sensors:
            if not isinstance(mac, str) or not _MAC.match(mac.upper()):
                raise RoomsError(f"{where}.sensors の MAC アドレスの形式が違う: {mac!r}")
            macs.append(mac.upper())
        seen_ids.add(room_id)
        rooms.append(Room(room_id, name, tuple(macs)))
    if not rooms:
        raise RoomsError("部屋が 1 つもない")
    return rooms


def load_rooms(path: Path) -> list[Room]:
    try:
        with path.open("rb") as f:
            data = tomllib.load(f)
    except FileNotFoundError:
        raise RoomsError(f"{path} がない（rooms.example.toml をコピーして作る）") from None
    except tomllib.TOMLDecodeError as exc:
        raise RoomsError(f"{path} の TOML の書き方が違う: {exc}") from None
    return parse_rooms(data)
