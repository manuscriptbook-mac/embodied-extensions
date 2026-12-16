import httpx
import pytest
from sense_mcp.config import Config
from sense_mcp.server import dispatch
from sense_mcp.weather import DISABLED, UNREACHABLE, check_weather

LINES = [
    "観測（気象庁 アメダス 東京、12/10 22:10・5分前）: 7.0℃ 湿度97% 降水なし 北の風 3.4m/s",
    "予報（気象庁 東京地方、12/10 17:00 発表）",
    "明日: くもり / 最低8℃ 最高13℃",
]


def client_for(body, status=200, seen=None) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if isinstance(body, bytes):
            return httpx.Response(status, content=body)
        return httpx.Response(status, json=body)

    return httpx.AsyncClient(base_url="http://hub", transport=httpx.MockTransport(handler))


async def test_lines_are_joined():
    seen = []
    async with client_for({"lines": LINES, "observation": {}}, seen=seen) as c:
        assert await check_weather(c) == "\n".join(LINES)
    assert seen[0].url.path == "/v1/weather"


async def test_disabled():
    body = {"error": "weather_disabled", "message": "外の天気は使えるようになっていない"}
    async with client_for(body, status=503) as c:
        assert await check_weather(c) == DISABLED


@pytest.mark.parametrize(
    ("body", "status"),
    [({"lines": []}, 200), ({"lines": "x"}, 200), ({"lines": [1]}, 200), ([], 200),
     (b"<html>", 200), ({"error": "x"}, 500), ({"error": "other"}, 503)],
)
async def test_unexpected_answers(body, status):
    async with client_for(body, status=status) as c:
        assert await check_weather(c) == UNREACHABLE


async def test_dispatch_and_disable():
    async with client_for({"lines": LINES}) as c:
        assert (await dispatch(Config(), c, "check_weather", {})).startswith("観測（")
        disabled = Config(disabled=frozenset({"weather"}))
        assert await dispatch(disabled, c, "check_weather", {}) == "知らないツール: check_weather"
