"""設定。環境変数から読む（秘密情報は持たない）。空文字は未設定として扱う。"""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

DEFAULT_ROOMS = "rooms.toml"
DEFAULT_DATA_DIR = "~/.local/share/embodied-extensions"
DEFAULT_PORT = 8790
DEFAULT_STALE_AFTER = 300.0  # 最終受信から 5 分で「受信停止」（実測: 最大の空きは 76 秒）
DEFAULT_FLUSH_INTERVAL = 60.0
MIN_FLUSH_INTERVAL = 1.0
DEFAULT_BOARD_URL = "http://127.0.0.1:8081"
DEFAULT_BOARD_POLL_INTERVAL = 60.0
MIN_BOARD_POLL_INTERVAL = 5.0
DEFAULT_WEATHER_OBSERVATION_INTERVAL = 600.0   # アメダスの更新は 10 分ごと
MIN_WEATHER_OBSERVATION_INTERVAL = 300.0
DEFAULT_WEATHER_FORECAST_INTERVAL = 1800.0
MIN_WEATHER_FORECAST_INTERVAL = 600.0
# 外の天気の場所（気象庁のコード）。環境変数の名前、桁数、説明
WEATHER_CODES = (
    ("SENSE_WEATHER_OFFICE", 6, "府県予報区"),
    ("SENSE_WEATHER_AREA", 6, "一次細分区域"),
    ("SENSE_WEATHER_POINT", 5, "気温の代表地点"),
    ("SENSE_WEATHER_STATION", 5, "アメダスの観測所"),
)
# Memos のユーザー名の規則（英数字と -、先頭と末尾は英数字）。小文字に限る（sense-mcp の SENSE_AGENT_ID と同じ）
USERNAME = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,34}[a-z0-9])?$")


class SettingsError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Settings:
    rooms_path: Path
    data_dir: Path
    port: int = DEFAULT_PORT
    stale_after: float = DEFAULT_STALE_AFTER
    flush_interval: float = DEFAULT_FLUSH_INTERVAL
    board_url: str = DEFAULT_BOARD_URL
    board_token_dir: Path | None = None  # 未設定なら掲示板を使わない
    board_people: tuple[str, ...] = ()   # 人間のユーザー名（宛先に書けるようにする）
    board_poll_interval: float = DEFAULT_BOARD_POLL_INTERVAL
    # 外の天気（気象庁）。府県予報区も観測所もなければ使わない。場所はリポジトリに書かない
    weather_office: str | None = None
    weather_area: str | None = None
    weather_point: str | None = None
    weather_station: str | None = None
    weather_observation_interval: float = DEFAULT_WEATHER_OBSERVATION_INTERVAL
    weather_forecast_interval: float = DEFAULT_WEATHER_FORECAST_INTERVAL

    @property
    def weather_enabled(self) -> bool:
        return self.weather_office is not None or self.weather_station is not None

    @property
    def db_path(self) -> Path:
        return self.data_dir / "sense-hub.db"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        e = os.environ if env is None else env

        def get(name: str, default: str) -> str:
            return e.get(name) or default

        def number(name: str, default: float, minimum: float) -> float:
            raw = get(name, str(default))
            try:
                value = float(raw)
            except ValueError:
                raise SettingsError(f"{name} は数で書く: {raw!r}") from None
            if value < minimum:
                raise SettingsError(f"{name} は {minimum:g} 以上にする: {raw!r}")
            return value

        port = number("SENSE_HUB_PORT", DEFAULT_PORT, 1)
        if port != int(port) or port > 65535:
            raise SettingsError(f"SENSE_HUB_PORT はポート番号で書く: {port:g}")
        token_dir = e.get("SENSE_BOARD_TOKEN_DIR") or None
        people = tuple(p.strip() for p in (e.get("SENSE_BOARD_PEOPLE") or "").split(",") if p.strip())
        for person in people:
            if not USERNAME.match(person):
                raise SettingsError(f"SENSE_BOARD_PEOPLE のユーザー名が規則に合わない: {person!r}")
        codes = {}
        for name, digits, label in WEATHER_CODES:
            value = (e.get(name) or "").strip() or None
            if value is not None and not (value.isascii() and value.isdigit() and len(value) == digits):
                raise SettingsError(f"{name} は{label}のコード（数字 {digits} 桁）で書く: {value!r}")
            codes[name] = value
        if codes["SENSE_WEATHER_OFFICE"] is None and (
            codes["SENSE_WEATHER_AREA"] or codes["SENSE_WEATHER_POINT"]
        ):
            raise SettingsError("SENSE_WEATHER_AREA と SENSE_WEATHER_POINT は SENSE_WEATHER_OFFICE と一緒に書く")
        return cls(
            rooms_path=Path(get("SENSE_HUB_ROOMS", DEFAULT_ROOMS)).expanduser(),
            data_dir=Path(get("SENSE_HUB_DATA_DIR", DEFAULT_DATA_DIR)).expanduser(),
            port=int(port),
            stale_after=number("SENSE_HUB_STALE_AFTER", DEFAULT_STALE_AFTER, 1),
            flush_interval=number(
                "SENSE_HUB_FLUSH_INTERVAL", DEFAULT_FLUSH_INTERVAL, MIN_FLUSH_INTERVAL
            ),
            board_url=get("SENSE_BOARD_URL", DEFAULT_BOARD_URL).rstrip("/"),
            board_token_dir=Path(token_dir).expanduser() if token_dir else None,
            board_people=people,
            board_poll_interval=number(
                "SENSE_BOARD_POLL_INTERVAL", DEFAULT_BOARD_POLL_INTERVAL, MIN_BOARD_POLL_INTERVAL
            ),
            weather_office=codes["SENSE_WEATHER_OFFICE"],
            weather_area=codes["SENSE_WEATHER_AREA"],
            weather_point=codes["SENSE_WEATHER_POINT"],
            weather_station=codes["SENSE_WEATHER_STATION"],
            weather_observation_interval=number(
                "SENSE_WEATHER_OBSERVATION_INTERVAL", DEFAULT_WEATHER_OBSERVATION_INTERVAL,
                MIN_WEATHER_OBSERVATION_INTERVAL,
            ),
            weather_forecast_interval=number(
                "SENSE_WEATHER_FORECAST_INTERVAL", DEFAULT_WEATHER_FORECAST_INTERVAL,
                MIN_WEATHER_FORECAST_INTERVAL,
            ),
        )


def load_board_tokens(directory: Path) -> dict[str, str]:
    """directory の <ユーザー名>.token をコンパニオンのトークンとして読む。

    トークンは秘密情報なので、リポジトリではなくこのディレクトリ（既定の導入では
    ~/.local/share/embodied-extensions/memos/secrets）に置く。
    """
    if not directory.is_dir():
        raise SettingsError(f"SENSE_BOARD_TOKEN_DIR がディレクトリではない: {directory}")
    tokens = {}
    for path in sorted(directory.glob("*.token")):
        if not USERNAME.match(path.stem):
            raise SettingsError(f"トークンのファイル名がユーザー名の規則に合わない: {path.name}")
        token = path.read_text().strip()
        if not token:
            raise SettingsError(f"トークンのファイルが空: {path}")
        tokens[path.stem] = token
    if not tokens:
        raise SettingsError(f"SENSE_BOARD_TOKEN_DIR に *.token がない: {directory}")
    return tokens
