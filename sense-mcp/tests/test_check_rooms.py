import asyncio
import json

import httpx
import pytest
from sense_mcp.config import Config
from sense_mcp.rooms import UNREACHABLE, check_rooms
from sense_mcp.server import dispatch, make_client

ROOMS = {
    "rooms": [
        {"id": "living", "name": "リビング", "line": "リビング 21.4℃ 67% 薄明るい 今"},
        {"id": "entrance", "name": "玄関（屋外）", "line": "玄関（屋外） 12.3℃ 94% 今"},
    ],
    "notice": None,
}


def client_for(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url="http://hub", transport=httpx.MockTransport(handler))


def json_hub(body, status=200, seen=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=body)

    return handler


async def test_all_rooms_one_line_each():
    async with client_for(json_hub(ROOMS)) as c:
        assert await check_rooms(c) == "リビング 21.4℃ 67% 薄明るい 今\n玄関（屋外） 12.3℃ 94% 今"


@pytest.mark.parametrize("query", ["living", "LIVING", "リビング", " リビング "])
async def test_one_room_by_id_or_name(query):
    async with client_for(json_hub(ROOMS)) as c:
        assert await check_rooms(c, query) == "リビング 21.4℃ 67% 薄明るい 今"


@pytest.mark.parametrize("query", ["", "   ", None])
async def test_blank_room_means_all_rooms(query):
    async with client_for(json_hub(ROOMS)) as c:
        assert len((await check_rooms(c, query)).splitlines()) == 2


async def test_unknown_room_is_shown_trimmed():
    async with client_for(json_hub(ROOMS)) as c:
        assert (await check_rooms(c, " キッチン ")).startswith("「キッチン」という部屋は")


async def test_client_ignores_proxy_environment(monkeypatch):
    """HTTP_PROXY などがあっても、127.0.0.1 の sense-hub に直接つなぐ。"""
    body = json.dumps(ROOMS).encode()

    async def handle(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
            + f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode()
            + body
        )
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")  # つながらないプロキシ
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    async with server, make_client(Config(hub_url=f"http://127.0.0.1:{port}")) as client:
        assert (await check_rooms(client)).startswith("リビング")


async def test_unknown_room_lists_known_rooms():
    async with client_for(json_hub(ROOMS)) as c:
        text = await check_rooms(c, "キッチン")
    assert text == "「キッチン」という部屋は感じられない（感じられる部屋: リビング、玄関（屋外））"


async def test_notice_comes_first():
    body = {**ROOMS, "notice": "BLE の受信ができない"}
    async with client_for(json_hub(body)) as c:
        assert (await check_rooms(c)).splitlines()[0] == "※ BLE の受信ができない"


@pytest.mark.parametrize(
    "handler",
    [
        json_hub({"error": "boom"}, status=500),
        lambda request: httpx.Response(200, text="not json"),
        lambda request: (_ for _ in ()).throw(httpx.ConnectError("refused")),
        lambda request: (_ for _ in ()).throw(httpx.ReadTimeout("slow")),
        # 同じポートで sense-hub 以外が動いている場合など、形の違う JSON
        json_hub([]),
        json_hub({}),
        json_hub({"rooms": "living"}),
        json_hub({"rooms": [None]}),
        json_hub({"rooms": [{"id": "living", "name": "リビング"}]}),
        json_hub({"rooms": [{"id": 1, "name": "リビング", "line": "x"}]}),
    ],
)
async def test_hub_problems_are_not_exceptions(handler):
    async with client_for(handler) as c:
        assert await check_rooms(c) == UNREACHABLE


async def test_agent_id_is_sent_as_header_and_not_an_argument():
    seen = []
    config = Config(agent_id="saki")
    async with make_client(config, transport=httpx.MockTransport(json_hub(ROOMS, seen=seen))) as client:
        # 引数で agent を変えようとしても無視される
        await dispatch(config, client, "check_rooms", {"room": "living", "agent": "other"})
    assert seen[0].headers["X-Sense-Agent"] == "saki"
    assert seen[0].url.path == "/v1/rooms"


async def test_disabled_sense_is_not_callable():
    config = Config(disabled=frozenset({"rooms"}))
    async with client_for(json_hub(ROOMS)) as c:
        assert await dispatch(config, c, "check_rooms", {}) == "知らないツール: check_rooms"
