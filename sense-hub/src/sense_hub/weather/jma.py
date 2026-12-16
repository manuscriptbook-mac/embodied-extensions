"""気象庁ホームページの JSON（アメダスの観測と天気予報）を読むアダプター。

公開された仕様書はなく、予告なく変わりうる。形は実物（tests/fixtures/jma/）で確かめ、
値の意味はアメダスのページのスクリプトで確かめた（fixtures/jma/README.md）。
形が想定と違えば WeatherError にし、前回の値を壊さない（呼ぶ側が持ち続ける）。

予報は気象庁の発表をそのまま伝える（独自の予想は足さない）。
出典: 気象庁ホームページ（https://www.jma.go.jp/）
"""

import re
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import httpx

from .model import Chance, Day, Forecast, Observation, WeatherError

BASE_URL = "https://www.jma.go.jp/bosai"
JST = timezone(timedelta(hours=9))
OFFICE = re.compile(r"^\d{6}$")    # 府県予報区（例: 130000）
AREA = re.compile(r"^\d{6}$")      # 一次細分区域（例: 130010）
STATION = re.compile(r"^\d{5}$")   # アメダスの観測所、予報の気温の代表地点（例: 44132）
_OBSERVED_AT = re.compile(r"^\d{14}$")  # YYYYMMDDHHMMSS（地方時）
_GOOD_QUALITY = (0, 1)             # アメダスのページが表示に使う品質
_WIND = (
    "静穏", "北北東", "北東", "東北東", "東", "東南東", "南東", "南南東",
    "南", "南南西", "南西", "西南西", "西", "西北西", "北西", "北北西", "北",
)


def _time(value: object) -> datetime:
    if not isinstance(value, str):
        raise TypeError(f"時刻が文字列ではない: {value!r}")
    t = datetime.fromisoformat(value)
    return t if t.tzinfo else t.replace(tzinfo=JST)


def _value(record: Mapping, key: str) -> float | None:
    """アメダスの [値, 品質] から、品質のよい値だけを取り出す。"""
    item = record.get(key)
    if not isinstance(item, list) or len(item) < 2:
        return None
    value, quality = item[0], item[1]
    if quality not in _GOOD_QUALITY or not isinstance(value, int | float):
        return None
    return float(value)


def parse_observation(points: Mapping, station: str) -> Observation:
    """アメダスの地点の JSON（data/point/...）から、いちばん新しい観測を取り出す。"""
    if not isinstance(points, Mapping) or not points:
        raise WeatherError("アメダスの観測の形が想定と違う（空か、オブジェクトではない）")
    key = max(points, key=str)
    record = points[key]
    try:
        if not isinstance(key, str) or not _OBSERVED_AT.match(key):
            raise ValueError
        observed = datetime.strptime(key, "%Y%m%d%H%M%S").replace(tzinfo=JST)
    except ValueError:
        raise WeatherError(f"アメダスの観測時刻の形が想定と違う: {key!r}") from None
    if not isinstance(record, Mapping):
        raise WeatherError("アメダスの観測の形が想定と違う")

    humidity = _value(record, "humidity")
    direction = _value(record, "windDirection")
    sun = _value(record, "sun10m")
    return Observation(
        station=station,
        observed_at=observed.timestamp(),
        temperature=_value(record, "temp"),
        humidity=round(humidity) if humidity is not None else None,
        precipitation_10m=_value(record, "precipitation10m"),
        precipitation_1h=_value(record, "precipitation1h"),
        wind_direction=_WIND[int(direction)] if direction is not None and 0 <= direction <= 16 else None,
        wind_speed=_value(record, "wind"),
        sunshine=sun > 0 if sun is not None else None,
    )


def _series(report: Mapping, key: str) -> tuple[list[datetime], list[Mapping]] | None:
    """報の timeSeries のうち、areas が key を持つもの。"""
    for ts in report.get("timeSeries", []):
        areas = ts.get("areas") or []
        if areas and isinstance(areas[0], Mapping) and key in areas[0]:
            return [_time(t) for t in ts["timeDefines"]], areas
    return None


def _pick(areas: list[Mapping], code: str | None) -> Mapping | None:
    if code is None:
        return areas[0]
    return next((a for a in areas if a.get("area", {}).get("code") == code), None)


def _int(value: object) -> int | None:
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value)
    return None


def parse_forecast(reports: object, area: str | None = None, point: str | None = None) -> Forecast:
    """天気予報の JSON（forecast/{府県予報区}.json）から、日ごとの天気・気温・降水確率を取り出す。

    area は一次細分区域、point は気温の代表地点のコード。省けば先頭のもの。
    """
    try:
        return _parse_forecast(reports, area, point)
    except WeatherError:
        raise
    except (AttributeError, KeyError, IndexError, TypeError, ValueError) as exc:
        raise WeatherError(f"天気予報の形が想定と違う: {exc!r}") from exc


def _parse_forecast(reports: object, area: str | None, point: str | None) -> Forecast:
    if not isinstance(reports, list) or not reports:
        raise WeatherError("天気予報の形が想定と違う（報の配列ではない）")
    short = reports[0]
    reported = _time(short["reportDatetime"])
    days: dict[str, dict] = {}

    def day(t: datetime) -> dict:
        return days.setdefault(t.date().isoformat(), {"chances": []})

    weathers = _series(short, "weathers")
    if weathers is None:
        raise WeatherError("天気予報に天気の文がない")
    times, areas = weathers
    picked = _pick(areas, area)
    if picked is None:
        codes = [a.get("area", {}).get("code") for a in areas]
        raise WeatherError(f"天気予報に一次細分区域 {area} がない（あるのは {codes}）")
    area_name = str(picked["area"]["name"])
    area_code = picked["area"]["code"]
    for t, text in zip(times, picked["weathers"], strict=False):
        if isinstance(text, str) and text.strip():
            day(t)["weather"] = re.sub(r"\s+", "", text)

    pops = _series(short, "pops")
    if pops is not None:
        times, areas = pops
        a = _pick(areas, area_code)
        for t, value in zip(times, a["pops"] if a else [], strict=False):
            if (percent := _int(value)) is not None:
                day(t)["chances"].append(Chance(t.hour, percent))

    # 代表地点の気温: 00:00 は朝の最低、09:00 は日中の最高。発表日の 00:00 は使わない
    # （その日の朝はもう過ぎていて、最低気温として確かめられていないため）
    temps = _series(short, "temps")
    point_code = point
    if temps is not None:
        times, areas = temps
        a = _pick(areas, point)
        if a is None:
            codes = [x.get("area", {}).get("code") for x in areas]
            raise WeatherError(f"天気予報に気温の代表地点 {point} がない（あるのは {codes}）")
        point_code = a["area"]["code"]
        for t, value in zip(times, a["temps"], strict=False):
            if (v := _int(value)) is None:
                continue
            if t.hour == 0 and t.date() > reported.date():
                day(t)["temp_min"] = v
            elif t.hour == 9:
                day(t)["temp_max"] = v

    # 週間予報の気温で、まだない日を埋める（週間予報の初日は空のことがある）
    if len(reports) > 1 and (weekly := _series(reports[1], "tempsMax")) is not None:
        times, areas = weekly
        a = _pick(areas, point_code) if point_code else None
        for i, t in enumerate(times if a else []):
            d = days.get(t.date().isoformat())
            if d is None:
                continue
            if "temp_min" not in d and (v := _int(a["tempsMin"][i])) is not None:
                d["temp_min"] = v
            if "temp_max" not in d and (v := _int(a["tempsMax"][i])) is not None:
                d["temp_max"] = v

    return Forecast(
        area=area_name,
        reported_at=reported.timestamp(),
        days=tuple(
            Day(
                date=k, weather=v.get("weather"), temp_min=v.get("temp_min"),
                temp_max=v.get("temp_max"), chances=tuple(v["chances"]),
            )
            for k, v in sorted(days.items())
        ),
    )


def point_file(latest: datetime) -> str:
    """アメダスの地点の JSON は 3 時間ごとのファイル（例: 20261210_21）。"""
    return f"{latest:%Y%m%d}_{latest.hour // 3 * 3:02d}"


class JmaSource:
    name = "気象庁"

    def __init__(
        self,
        *,
        office: str | None = None,
        area: str | None = None,
        point: str | None = None,
        station: str | None = None,
        base_url: str = BASE_URL,
        timeout: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        for value, pattern, label in (
            (office, OFFICE, "府県予報区"), (area, AREA, "一次細分区域"),
            (point, STATION, "気温の代表地点"), (station, STATION, "アメダスの観測所"),
        ):
            if value is not None and not pattern.match(value):
                raise ValueError(f"{label}のコードの形が違う: {value!r}")
        self.office, self.area, self.point, self.station = office, area, point, station
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=timeout, transport=transport,
            headers={"User-Agent": "sense-hub (embodied-extensions)"},
        )
        self._station_name: str | None = None
        self._office_name: str | None = None

    async def close(self) -> None:
        await self._client.aclose()

    async def _get(self, path: str) -> httpx.Response:
        try:
            resp = await self._client.get(path)
        except httpx.HTTPError as exc:
            raise WeatherError(f"気象庁につながらない: {type(exc).__name__}") from exc
        if resp.status_code != 200:
            raise WeatherError(f"気象庁が {resp.status_code} を返した: {path}")
        return resp

    async def _json(self, path: str) -> object:
        resp = await self._get(path)
        try:
            return resp.json()
        except ValueError as exc:
            raise WeatherError(f"気象庁の応答が JSON ではない: {path}") from exc

    async def _name(self) -> str:
        """観測所の名前。一覧を取れなければ今回はコードで代え、次の回に取り直す。"""
        if self._station_name is None:
            try:
                table = await self._json("/amedas/const/amedastable.json")
                name = table[self.station]["kjName"]  # type: ignore[index]
                if not isinstance(name, str) or not name:
                    raise TypeError
                self._station_name = name
            except (WeatherError, KeyError, TypeError):
                return f"観測所{self.station}"
        return self._station_name

    async def observation(self) -> Observation | None:
        if self.station is None:
            return None
        text = (await self._get("/amedas/data/latest_time.txt")).text.strip()
        try:
            latest = _time(text).astimezone(JST)
        except ValueError as exc:
            raise WeatherError(f"アメダスの最新時刻の形が想定と違う: {text[:40]!r}") from exc
        points = await self._json(f"/amedas/data/point/{self.station}/{point_file(latest)}.json")
        return parse_observation(points, await self._name())  # type: ignore[arg-type]

    async def forecast(self) -> Forecast | None:
        if self.office is None:
            return None
        reports = await self._json(f"/forecast/data/forecast/{self.office}.json")
        forecast = parse_forecast(reports, self.area, self.point)
        office = await self._office()
        return replace(forecast, area=f"{office}{forecast.area}") if office else forecast

    async def _office(self) -> str | None:
        """府県の名前（例: 千葉県）。地域の名前（例: 北西部）だけでは分かりにくいので前に付ける。

        天気概況の JSON の targetArea から取る。取れなければ今回は付けず、次の回に取り直す。
        """
        if self._office_name is None:
            try:
                body = await self._json(f"/forecast/data/overview_forecast/{self.office}.json")
                name = body["targetArea"]  # type: ignore[index]
                if not isinstance(name, str) or not name:
                    raise TypeError
                self._office_name = name
            except (WeatherError, KeyError, TypeError):
                return None
        return self._office_name
