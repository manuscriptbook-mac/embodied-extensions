"""外の天気の定期取得と、感覚として返す文章。

- 観測と予報は別々に取り、別々の行で返す。行ごとに観測時刻・発表時刻を付ける
- 取得に失敗しても前回の値を持ち続ける。最終成功時刻とエラーを記録し、次の回に取り直す
- 最新の値は SQLite に保存し、起動したときに読み戻す
- 鮮度（何分前か、取得が止まっているか）は読むときに計算する
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from ..store import Store
from ..view import age_phrase, elapsed_phrase, iso
from .model import Day, Forecast, Observation, WeatherError, WeatherSource

log = logging.getLogger("sense_hub.weather")

JST = timezone(timedelta(hours=9))  # 気象庁の発表の地方時。「今日」「明日」はこれで決める
DEFAULT_OBSERVATION_INTERVAL = 600.0   # アメダスは 10 分ごとに更新される
DEFAULT_FORECAST_INTERVAL = 1800.0     # 予報は 1 日 3 回（5・11・17 時）と、臨時の発表
OBSERVATION_STALE = 3600.0             # 観測時刻からこれより古ければ、古いと添える


@dataclass(slots=True)
class _Part:
    """観測か予報の、最新の値と取得の状態。"""
    value: Observation | Forecast | None = None
    fetched_at: float | None = None
    last_success_at: float | None = None
    last_error: str | None = None

    def status(self) -> dict:
        return {
            "fetched_at": iso(self.fetched_at) if self.fetched_at else None,
            "last_success_at": iso(self.last_success_at) if self.last_success_at else None,
            "last_error": self.last_error,
        }


def _stamp(ts: float) -> str:
    return datetime.fromtimestamp(ts, JST).strftime("%m/%d %H:%M")


def observation_text(o: Observation) -> str:
    parts = []
    if o.temperature is not None:
        parts.append(f"{o.temperature:.1f}℃")
    if o.humidity is not None:
        parts.append(f"湿度{o.humidity}%")
    p10, p1h = o.precipitation_10m, o.precipitation_1h
    hour = f"（1時間に{p1h:g}mm）" if p1h else ""
    if p10:
        parts.append(f"降水あり{hour}")
    elif p1h:
        parts.append(f"いまは降っていない{hour}")
    elif p10 is not None or p1h is not None:
        parts.append("降水なし")
    if o.sunshine:
        parts.append("日が差している")
    if o.wind_direction == "静穏":
        parts.append("風はほとんどない")
    elif o.wind_speed is not None:
        parts.append(f"{o.wind_direction or ''}の風 {o.wind_speed:g}m/s".removeprefix("の"))
    return " ".join(parts) or "観測値なし"


def day_text(d: Day, from_hour: int = 0) -> str:
    """1 日分の予報。from_hour より前に終わる降水確率は省く。"""
    parts = [d.weather or "天気不明"]
    temps = []
    if d.temp_min is not None:
        temps.append(f"最低{d.temp_min}℃")
    if d.temp_max is not None:
        temps.append(f"最高{d.temp_max}℃")
    if temps:
        parts.append(" ".join(temps))
    chances = [c for c in d.chances if c.start_hour + 6 > from_hour]
    if chances:
        parts.append("降水確率 " + "、".join(
            f"{c.start_hour}-{c.start_hour + 6}時 {c.percent}%" for c in chances
        ))
    return " / ".join(parts)


class Weather:
    def __init__(
        self,
        source: WeatherSource,
        store: Store,
        *,
        observation_interval: float = DEFAULT_OBSERVATION_INTERVAL,
        forecast_interval: float = DEFAULT_FORECAST_INTERVAL,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.source = source
        self.store = store
        self.observation_interval = observation_interval
        self.forecast_interval = forecast_interval
        self._clock = clock
        self._obs = _Part()
        self._fc = _Part()
        self._restore()

    def _restore(self) -> None:
        for kind, part, cls in (
            ("observation", self._obs, Observation), ("forecast", self._fc, Forecast),
        ):
            saved = self.store.load_weather(kind)
            if saved is None:
                continue
            data, fetched_at = saved
            try:
                part.value = cls.from_dict(data)
            except (KeyError, TypeError, ValueError):
                log.warning("ignoring saved %s in an unexpected shape", kind)
                continue
            part.fetched_at = fetched_at

    # --- 取得 ---

    async def _refresh(
        self, kind: str, part: _Part, fetch: Callable[[], Awaitable[Observation | Forecast | None]],
    ) -> bool:
        try:
            value = await fetch()
        except WeatherError as exc:
            if part.last_error != str(exc):
                log.warning("weather %s failed: %s", kind, exc)
            part.last_error = str(exc)
            return False
        if value is None:  # 設定されていない
            return False
        now = self._clock()
        if part.last_error is not None:
            log.info("weather %s recovered", kind)
        part.value, part.fetched_at, part.last_success_at, part.last_error = value, now, now, None
        self.store.save_weather(kind, value.to_dict(), now)
        return True

    async def refresh_observation(self) -> bool:
        return await self._refresh("observation", self._obs, self.source.observation)

    async def refresh_forecast(self) -> bool:
        return await self._refresh("forecast", self._fc, self.source.forecast)

    async def run(self) -> None:
        async def loop(refresh: Callable[[], Awaitable[bool]], interval: float) -> None:
            while True:
                try:
                    await refresh()
                except Exception:  # 予期しない失敗（SQLite など）でも、取得は止めない
                    log.exception("weather refresh crashed; will retry")
                await asyncio.sleep(interval)

        await asyncio.gather(
            loop(self.refresh_observation, self.observation_interval),
            loop(self.refresh_forecast, self.forecast_interval),
        )

    # --- 返す ---

    def _observation_line(self, now: float) -> str | None:
        o = self._obs.value
        if not isinstance(o, Observation):
            if self._obs.last_error:
                return f"観測: まだ取れていない（{self._obs.last_error}）"
            return None
        age = max(0.0, now - o.observed_at)
        when = f"{_stamp(o.observed_at)}・{age_phrase(age)}"
        line = f"観測（{self.source.name} アメダス {o.station}、{when}）: {observation_text(o)}"
        if age > OBSERVATION_STALE:
            line += f"（観測の取得が{elapsed_phrase(age)}止まっている）"
        return line

    def _forecast_lines(self, now: float) -> list[str]:
        f = self._fc.value
        if not isinstance(f, Forecast):
            if self._fc.last_error:
                return [f"予報: まだ取れていない（{self._fc.last_error}）"]
            return []
        head = f"予報（{self.source.name} {f.area}、{_stamp(f.reported_at)} 発表）"
        since = self._fc.last_success_at or self._fc.fetched_at
        if since is not None and now - since > 3 * self.forecast_interval:
            head += f"（予報の取得が{elapsed_phrase(now - since)}止まっている）"
        lines = [head]
        today = datetime.fromtimestamp(now, JST)
        for label, date, from_hour in (
            ("今日", today, today.hour), ("明日", today + timedelta(days=1), 0),
        ):
            d = f.day(date.date().isoformat())
            if d is not None:
                lines.append(f"{label}: {day_text(d, from_hour)}")
        if len(lines) == 1:
            lines.append("今日と明日の予報がない（発表が古い）")
        return lines

    def view(self) -> dict:
        now = self._clock()
        lines = []
        if (obs := self._observation_line(now)) is not None:
            lines.append(obs)
        lines += self._forecast_lines(now)
        if not lines:
            lines.append("外の天気をまだ確かめられていない")
        o, f = self._obs.value, self._fc.value
        return {
            "lines": lines,
            "source": self.source.name,
            "observation": {
                **o.to_dict(), "observed_at": iso(o.observed_at),
                "age_seconds": round(max(0.0, now - o.observed_at)),
            } if isinstance(o, Observation) else None,
            "forecast": {
                **f.to_dict(), "reported_at": iso(f.reported_at),
            } if isinstance(f, Forecast) else None,
        }

    def status(self) -> dict:
        return {
            "source": self.source.name,
            "observation": self._obs.status(),
            "forecast": self._fc.status(),
        }
