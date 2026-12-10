"""気象庁のアダプター。実物の JSON（fixtures/jma/）を httpx.MockTransport で返す。"""

import copy
import json
from datetime import datetime

import httpx
import pytest
from conftest import FIXTURES
from sense_hub.weather.jma import (
    JST,
    JmaSource,
    parse_forecast,
    parse_observation,
    point_file,
)
from sense_hub.weather.model import Chance, WeatherError

JMA = FIXTURES / "jma"


def fx(name: str) -> object:
    return json.loads((JMA / name).read_text())


def ts(text: str) -> float:
    return datetime.fromisoformat(text).timestamp()


# --- 観測 ---


def test_observation_from_real_point():
    o = parse_observation(fx("amedas_point_44132.json"), "東京")
    assert o.station == "東京"
    assert o.observed_at == ts("2026-12-10T22:10:00+09:00")
    assert (o.temperature, o.humidity) == (7.0, 97)
    assert (o.precipitation_10m, o.precipitation_1h) == (0.0, 1.0)
    assert (o.wind_direction, o.wind_speed) == ("北", 3.4)
    assert o.sunshine is False


def test_observation_drops_bad_quality_and_missing_values():
    points = {"20261210221000": {
        "temp": [7.0, 5],               # 品質が悪い
        "humidity": [None, 0],          # 値がない
        "windDirection": [0, 0], "wind": [0.2, 0],
        "sun10m": [6, 1],               # 品質 1 は使う（アメダスのページと同じ）
    }}
    o = parse_observation(points, "x")
    assert o.temperature is None and o.humidity is None
    assert o.wind_direction == "静穏" and o.sunshine is True
    assert o.precipitation_10m is None  # 降水を観測しない地点もある


@pytest.mark.parametrize("bad", [{}, [], {"2026121022": {}}, {"20261310221000": {}}, {"20261210221000": []}])
def test_observation_in_unexpected_shape(bad):
    with pytest.raises(WeatherError):
        parse_observation(bad, "x")


@pytest.mark.parametrize(
    ("latest", "name"),
    [("2026-12-10T22:10:00+09:00", "20261210_21"), ("2026-12-11T00:00:00+09:00", "20261211_00"),
     ("2026-12-11T02:50:00+09:00", "20261211_00"), ("2026-12-11T03:00:00+09:00", "20261211_03")],
)
def test_point_file(latest, name):
    assert point_file(datetime.fromisoformat(latest)) == name


# --- 予報 ---


def test_forecast_from_real_1700_report():
    f = parse_forecast(fx("forecast_130000_1700.json"))
    assert f.area == "東京地方"
    assert f.reported_at == ts("2026-12-10T17:00:00+09:00")
    today, tomorrow, after = (f.day(d) for d in ("2026-12-10", "2026-12-11", "2026-12-12"))
    assert today.weather == "雨" and today.chances == (Chance(18, 70),)
    assert (today.temp_min, today.temp_max) == (None, None)
    assert tomorrow.weather == "くもり明け方まで雨"  # 全角の空白を詰める
    assert (tomorrow.temp_min, tomorrow.temp_max) == (8, 13)
    assert [c.percent for c in tomorrow.chances] == [60, 20, 10, 10]
    # 明後日の気温は週間予報から埋める
    assert (after.weather, after.temp_min, after.temp_max) == ("くもり", 8, 14)


def test_forecast_picks_configured_area_and_point():
    f = parse_forecast(fx("forecast_130000_1700.json"), area="130020", point="44172")
    assert f.area == "伊豆諸島北部"
    assert f.day("2026-12-11").temp_min is not None


@pytest.mark.parametrize("kw", [{"area": "999999"}, {"point": "99999"}])
def test_forecast_unknown_area_or_point_is_an_error(kw):
    with pytest.raises(WeatherError, match="99999"):
        parse_forecast(fx("forecast_130000_1700.json"), **kw)


def test_forecast_ignores_morning_minimum_of_the_report_day():
    """05 時の発表などで、発表日の 00:00 の気温は最低気温として使わない。"""
    reports = copy.deepcopy(fx("forecast_130000_1700.json"))
    temps = reports[0]["timeSeries"][2]
    temps["timeDefines"] = ["2026-12-10T00:00:00+09:00", "2026-12-10T09:00:00+09:00"]
    temps["areas"][0]["temps"] = ["13", "13"]
    reports[0]["reportDatetime"] = "2026-12-10T05:00:00+09:00"
    day = parse_forecast(reports).day("2026-12-10")
    assert (day.temp_min, day.temp_max) == (None, 13)


@pytest.mark.parametrize("bad", [None, [], {}, [{"reportDatetime": "x"}], [{"timeSeries": []}]])
def test_forecast_in_unexpected_shape(bad):
    with pytest.raises(WeatherError):
        parse_forecast(bad)


# --- 取得 ---


def source(handler, **kw) -> JmaSource:
    return JmaSource(transport=httpx.MockTransport(handler), base_url="https://jma.test/bosai", **kw)


def real_handler(request: httpx.Request) -> httpx.Response:
    files = {
        "/bosai/amedas/data/latest_time.txt": "latest_time.txt",
        "/bosai/amedas/data/point/44132/20261210_21.json": "amedas_point_44132.json",
        "/bosai/amedas/const/amedastable.json": "amedastable.json",
        "/bosai/forecast/data/forecast/130000.json": "forecast_130000_1700.json",
        "/bosai/forecast/data/overview_forecast/130000.json": "overview_forecast_130000.json",
    }
    name = files.get(request.url.path)
    if name is None:
        return httpx.Response(404)
    return httpx.Response(200, content=(JMA / name).read_bytes())


async def test_source_fetches_observation_and_forecast():
    s = source(real_handler, office="130000", station="44132")
    o = await s.observation()
    assert o.station == "東京" and o.temperature == 7.0
    f = await s.forecast()
    assert f.area == "東京都東京地方"  # 府県の名前を前に付ける
    await s.close()


async def test_office_name_is_left_out_when_unavailable_and_retried():
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if "overview_forecast" in request.url.path and len(calls) <= 2:
            return httpx.Response(404)
        return real_handler(request)

    s = source(handler, office="130000")
    assert (await s.forecast()).area == "東京地方"
    assert (await s.forecast()).area == "東京都東京地方"
    await s.close()


async def test_source_without_settings_returns_none():
    s = source(real_handler)
    assert await s.observation() is None and await s.forecast() is None
    await s.close()


async def test_station_name_falls_back_to_code_and_is_retried():
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.url.path.endswith("amedastable.json") and calls.count(request.url.path) == 1:
            return httpx.Response(500)
        return real_handler(request)

    s = source(handler, station="44132")
    assert (await s.observation()).station == "観測所44132"
    assert (await s.observation()).station == "東京"
    await s.close()


@pytest.mark.parametrize(
    "response",
    [httpx.Response(503), httpx.Response(200, content=b"<html>"), httpx.Response(200, content=b"[]")],
)
async def test_source_errors_become_weather_errors(response):
    s = source(lambda r: response, office="130000")
    with pytest.raises(WeatherError):
        await s.forecast()
    await s.close()


async def test_connection_error_becomes_weather_error():
    def handler(request):
        raise httpx.ConnectError("down")

    s = source(handler, station="44132")
    with pytest.raises(WeatherError, match="つながらない"):
        await s.observation()
    await s.close()


@pytest.mark.parametrize("kw", [{"office": "13"}, {"station": "../x"}, {"area": "abcdef"}])
def test_codes_are_checked(kw):
    with pytest.raises(ValueError):
        JmaSource(**kw)


def test_jst_is_used_for_observation_times():
    o = parse_observation({"20261211000000": {"temp": [1.0, 0]}}, "x")
    assert datetime.fromtimestamp(o.observed_at, JST).hour == 0
