"""外の天気の値。取得元（気象庁など）に依存しない形で持つ。時刻は絶対時刻（UNIX 秒）。"""

from dataclasses import asdict, dataclass, field
from typing import Protocol


class WeatherError(Exception):
    """取得元につながらない、または応答の形が想定と違う。"""


@dataclass(frozen=True, slots=True)
class Observation:
    station: str                       # 観測所の名前
    observed_at: float
    temperature: float | None = None   # ℃
    humidity: int | None = None        # %
    precipitation_10m: float | None = None  # mm（直近 10 分）
    precipitation_1h: float | None = None   # mm（直近 1 時間）
    wind_direction: str | None = None  # 16 方位の言葉。風が弱すぎるときは「静穏」
    wind_speed: float | None = None    # m/s
    sunshine: bool | None = None       # 直近 10 分に日が差したか

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Observation":
        return cls(**d)


@dataclass(frozen=True, slots=True)
class Chance:
    """降水確率。start_hour 時から 6 時間。"""
    start_hour: int
    percent: int


@dataclass(frozen=True, slots=True)
class Day:
    date: str                          # YYYY-MM-DD（発表元の地方時）
    weather: str | None = None         # 天気の文（例: くもり明け方まで雨）
    temp_min: int | None = None        # 朝の最低気温 ℃
    temp_max: int | None = None        # 日中の最高気温 ℃
    chances: tuple[Chance, ...] = ()


@dataclass(frozen=True, slots=True)
class Forecast:
    area: str                          # 予報の地域の名前（例: 東京地方）
    reported_at: float                 # 発表時刻
    days: tuple[Day, ...] = field(default_factory=tuple)

    def day(self, date: str) -> Day | None:
        return next((d for d in self.days if d.date == date), None)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Forecast":
        days = tuple(
            Day(
                date=x["date"], weather=x.get("weather"), temp_min=x.get("temp_min"),
                temp_max=x.get("temp_max"),
                chances=tuple(Chance(**c) for c in x.get("chances", ())),
            )
            for x in d.get("days", ())
        )
        return cls(area=d["area"], reported_at=d["reported_at"], days=days)


class WeatherSource(Protocol):
    """取得元の境界。気象庁から別の取得元に替えるときは、これを満たすものを作る。"""

    name: str  # 感覚として返すときの出典（例: 気象庁）

    async def observation(self) -> Observation | None: ...
    async def forecast(self) -> Forecast | None: ...
    async def close(self) -> None: ...
