"""外の天気の定期取得と、感覚として返す文章。"""

import json
from datetime import datetime

import pytest
from aiohttp.test_utils import TestClient, TestServer
from conftest import FIXTURES
from sense_hub.api import create_app
from sense_hub.hub import Hub
from sense_hub.store import Store
from sense_hub.switchbot.scanner import ScanState, ScanStatus
from sense_hub.switchbot.tracker import Tracker
from sense_hub.weather.jma import parse_forecast, parse_observation
from sense_hub.weather.model import Observation, WeatherError
from sense_hub.weather.service import Weather, day_text, observation_text

JMA = FIXTURES / "jma"
OBS = parse_observation(json.loads((JMA / "amedas_point_44132.json").read_text()), "東京")
FC = parse_forecast(json.loads((JMA / "forecast_130000_1700.json").read_text()))


def at(text: str) -> float:
    return datetime.fromisoformat(text).timestamp()


class FakeSource:
    name = "気象庁"

    def __init__(self, obs=OBS, fc=FC):
        self.obs, self.fc = obs, fc

    async def observation(self):
        if isinstance(self.obs, Exception):
            raise self.obs
        return self.obs

    async def forecast(self):
        if isinstance(self.fc, Exception):
            raise self.fc
        return self.fc

    async def close(self):
        pass


class Clock:
    def __init__(self, now: str):
        self.now = at(now)

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def store():
    s = Store(":memory:")
    yield s
    s.close()


async def test_lines_separate_observation_and_forecast(store):
    clock = Clock("2026-12-10T22:15:00+09:00")
    w = Weather(FakeSource(), store, clock=clock)
    assert await w.refresh_observation() and await w.refresh_forecast()
    assert w.view()["lines"] == [
        "観測（気象庁 アメダス 東京、12/10 22:10・5分前）: 7.0℃ 湿度97% いまは降っていない（1時間に1mm） 北の風 3.4m/s",
        "予報（気象庁 東京地方、12/10 17:00 発表）",
        "今日: 雨 / 降水確率 18-24時 70%",
        "明日: くもり明け方まで雨 / 最低8℃ 最高13℃ / 降水確率 0-6時 60%、6-12時 20%、12-18時 10%、18-24時 10%",
    ]


async def test_today_and_tomorrow_follow_the_clock(store):
    """日付が変わると、前日 17 時の発表の「明日」が「今日」になる。"""
    clock = Clock("2026-12-11T07:00:00+09:00")
    w = Weather(FakeSource(), store, clock=clock)
    await w.refresh_forecast()
    lines = w.view()["lines"]
    assert lines[1] == "今日: くもり明け方まで雨 / 最低8℃ 最高13℃ / 降水確率 6-12時 20%、12-18時 10%、18-24時 10%"
    assert lines[2] == "明日: くもり / 最低8℃ 最高14℃"


async def test_failure_keeps_last_values_and_says_so(store, caplog):
    clock = Clock("2026-12-10T22:15:00+09:00")
    src = FakeSource()
    w = Weather(src, store, clock=clock)
    await w.refresh_observation()
    await w.refresh_forecast()
    src.obs = src.fc = WeatherError("気象庁につながらない: ConnectError")
    clock.now += 2 * 3600
    assert not await w.refresh_observation()
    assert not await w.refresh_forecast()
    lines = w.view()["lines"]
    assert lines[0].endswith("（観測の取得が2時間止まっている）")
    assert "7.0℃" in lines[0]
    assert lines[1].endswith("（予報の取得が2時間止まっている）")
    status = w.status()
    assert status["observation"]["last_error"] == "気象庁につながらない: ConnectError"
    # 回復したらエラーを消す
    src.obs = OBS
    assert await w.refresh_observation()
    assert w.status()["observation"]["last_error"] is None


async def test_never_fetched(store):
    w = Weather(FakeSource(obs=WeatherError("x"), fc=None), store, clock=Clock("2026-12-10T22:15:00+09:00"))
    assert w.view()["lines"] == ["外の天気をまだ確かめられていない"]
    await w.refresh_observation()
    assert w.view()["lines"] == ["観測: まだ取れていない（x）"]


async def test_values_survive_restart(tmp_path):
    clock = Clock("2026-12-10T22:15:00+09:00")
    store = Store(tmp_path / "hub.db")
    w = Weather(FakeSource(), store, clock=clock)
    await w.refresh_observation()
    await w.refresh_forecast()
    lines = w.view()["lines"]
    store.close()

    store = Store(tmp_path / "hub.db")
    w2 = Weather(FakeSource(obs=WeatherError("x"), fc=WeatherError("x")), store, clock=clock)
    assert w2.view()["lines"] == lines
    store.close()


async def test_saved_value_in_unexpected_shape_is_ignored(store):
    store.save_weather("observation", {"nope": 1}, 1.0)
    w = Weather(FakeSource(), store, clock=Clock("2026-12-10T22:15:00+09:00"))
    assert w.view()["observation"] is None


async def test_unconfigured_parts_are_left_out(store):
    w = Weather(FakeSource(obs=None), store, clock=Clock("2026-12-10T22:15:00+09:00"))
    assert not await w.refresh_observation()
    await w.refresh_forecast()
    assert w.view()["lines"][0].startswith("予報（")


@pytest.mark.parametrize(
    ("obs", "text"),
    [
        (Observation("x", 0, precipitation_10m=0.5, precipitation_1h=2.5), "降水あり（1時間に2.5mm）"),
        (Observation("x", 0, precipitation_10m=0.0, precipitation_1h=0.0), "降水なし"),
        (Observation("x", 0, sunshine=True, wind_direction="静穏", wind_speed=0.1),
         "日が差している 風はほとんどない"),
        (Observation("x", 0, wind_speed=2.0), "風 2m/s"),
        (Observation("x", 0), "観測値なし"),
    ],
)
def test_observation_text(obs, text):
    assert observation_text(obs) == text


def test_day_text_without_temperatures():
    assert day_text(FC.day("2026-12-10"), from_hour=23) == "雨 / 降水確率 18-24時 70%"
    assert day_text(FC.day("2026-12-12")) == "くもり / 最低8℃ 最高14℃"


# --- API ---


async def make_client(weather):
    hub = Hub([], Tracker(), lambda: ScanStatus(ScanState.SCANNING, 0.0, None), stale_after=300)
    client = TestClient(TestServer(create_app(hub, weather=weather)))
    await client.start_server()
    return client


async def test_api_weather(store):
    w = Weather(FakeSource(), store, clock=Clock("2026-12-10T22:15:00+09:00"))
    await w.refresh_observation()
    client = await make_client(w)
    try:
        body = await (await client.get("/v1/weather")).json()
        assert body["lines"][0].startswith("観測（気象庁 アメダス 東京")
        assert body["observation"]["age_seconds"] == 300
        assert at(body["observation"]["observed_at"]) == at("2026-12-10T22:10:00+09:00")
        assert body["forecast"] is None
        status = await (await client.get("/v1/status")).json()
        assert status["weather"]["source"] == "気象庁"
    finally:
        await client.close()


async def test_api_weather_disabled():
    client = await make_client(None)
    try:
        resp = await client.get("/v1/weather")
        assert resp.status == 503
        assert (await resp.json())["error"] == "weather_disabled"
        assert (await (await client.get("/v1/status")).json())["weather"] is None
    finally:
        await client.close()
