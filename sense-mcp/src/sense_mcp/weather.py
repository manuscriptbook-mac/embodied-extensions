"""外の天気の感覚。sense-hub の /v1/weather を呼び、観測と予報を分けた短い文章で返す。"""

import httpx

UNREACHABLE = "外の天気の感覚が途切れている（sense-hub に届かない）"
DISABLED = "外の天気は感じられるようになっていない（sense-hub に場所が設定されていない）"


async def check_weather(client: httpx.AsyncClient) -> str:
    try:
        resp = await client.get("/v1/weather")
        if resp.status_code == 503 and resp.json().get("error") == "weather_disabled":
            return DISABLED
        resp.raise_for_status()
        lines = resp.json().get("lines")
    except (httpx.HTTPError, ValueError, AttributeError):
        return UNREACHABLE
    if not isinstance(lines, list) or not lines or not all(isinstance(x, str) for x in lines):
        return UNREACHABLE
    return "\n".join(lines)
