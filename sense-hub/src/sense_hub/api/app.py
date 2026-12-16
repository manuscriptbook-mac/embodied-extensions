"""コンパニオン（sense-mcp）とスクリプト向けの HTTP API。127.0.0.1 だけで待ち受ける。

掲示板の API は X-Sense-Agent（sense-mcp の SENSE_AGENT_ID）でコンパニオンを見分ける。
"""

import json

from aiohttp import web

from ..board.model import Kind
from ..board.service import Board, Refused
from ..hub import Hub
from ..weather.service import Weather

HUB_KEY = web.AppKey("hub", Hub)
BOARD_KEY = web.AppKey("board", Board)
WEATHER_KEY = web.AppKey("weather", Weather)
AGENT_HEADER = "X-Sense-Agent"
DEFAULT_LIMIT = 5
DEFAULT_THREAD_LIMIT = 10


async def _rooms(request: web.Request) -> web.Response:
    return web.json_response(request.app[HUB_KEY].all_rooms())


async def _room(request: web.Request) -> web.Response:
    hub = request.app[HUB_KEY]
    view = hub.room(request.match_info["room_id"])
    if view is None:
        return web.json_response(
            {"error": "unknown_room", "rooms": sorted(hub.rooms)}, status=404
        )
    return web.json_response({**view, "notice": hub.notice()})


async def _status(request: web.Request) -> web.Response:
    body = request.app[HUB_KEY].status()
    board = request.app.get(BOARD_KEY)
    body["board"] = board.status() if board is not None else None
    weather = request.app.get(WEATHER_KEY)
    body["weather"] = weather.status() if weather is not None else None
    return web.json_response(body)


async def _weather(request: web.Request) -> web.Response:
    weather = request.app.get(WEATHER_KEY)
    if weather is None:
        return web.json_response(
            {"error": "weather_disabled", "message": "外の天気は使えるようになっていない"}, status=503
        )
    return web.json_response(weather.view())


async def _healthz(request: web.Request) -> web.Response:
    return web.Response(text="ok")


# --- 掲示板 ---


def _board(request: web.Request) -> tuple[Board, str]:
    board = request.app.get(BOARD_KEY)
    if board is None:
        raise Refused("board_disabled", "掲示板は使えるようになっていない", 503)
    return board, board.check_agent(request.headers.get(AGENT_HEADER))


def _limit(request: web.Request, default: int) -> int:
    raw = request.query.get("limit", str(default))
    try:
        return int(raw)
    except ValueError:
        raise Refused("bad_request", f"limit は整数で書く: {raw!r}") from None


async def _json(request: web.Request) -> dict:
    try:
        body = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise Refused("bad_request", "JSON で送る") from None
    if not isinstance(body, dict):
        raise Refused("bad_request", "JSON のオブジェクトで送る")
    return body


def _handler(fn):
    async def wrapped(request: web.Request) -> web.Response:
        try:
            return await fn(request)
        except Refused as exc:
            return web.json_response(
                {"error": exc.code, "message": exc.message}, status=exc.status
            )
    return wrapped


@_handler
async def _unread(request: web.Request) -> web.Response:
    board, agent = _board(request)
    return web.json_response(board.unread(agent, _limit(request, DEFAULT_LIMIT)))


@_handler
async def _unread_count(request: web.Request) -> web.Response:
    board, agent = _board(request)
    return web.json_response(board.unread_count(agent))


@_handler
async def _read(request: web.Request) -> web.Response:
    board, agent = _board(request)
    ids = (await _json(request)).get("ids")
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids) or len(ids) > 100:
        raise Refused("bad_request", "ids は投稿 ID の配列（100 件まで）")
    return web.json_response(await board.mark_read(agent, ids))


@_handler
async def _post(request: web.Request) -> web.Response:
    board, agent = _board(request)
    body = await _json(request)
    text, to, reply_to = body.get("text"), body.get("to", []), body.get("reply_to")
    try:
        kind = Kind(body.get("kind", Kind.FYI.value))
    except ValueError:
        raise Refused("bad_request", "kind は fyi か question") from None
    if not isinstance(text, str):
        raise Refused("bad_request", "text は文字列")
    if isinstance(to, str):
        to = [to]
    if not isinstance(to, list) or not all(isinstance(t, str) for t in to) or len(to) > 5:
        raise Refused("bad_request", "to は宛先の名前の配列（5 件まで）")
    if reply_to is not None and not isinstance(reply_to, str):
        raise Refused("bad_request", "reply_to は投稿 ID")
    result = await board.post(agent, text, kind, [t for t in to if t.strip()], reply_to or None)
    return web.json_response({**result, "notice": board.notice()}, status=201)


@_handler
async def _thread(request: web.Request) -> web.Response:
    board, agent = _board(request)
    limit = _limit(request, DEFAULT_THREAD_LIMIT)
    return web.json_response(await board.thread(agent, request.match_info["post_id"], limit))


def create_app(
    hub: Hub, board: Board | None = None, weather: Weather | None = None
) -> web.Application:
    app = web.Application(client_max_size=64 * 1024)
    app[HUB_KEY] = hub
    if board is not None:
        app[BOARD_KEY] = board
    if weather is not None:
        app[WEATHER_KEY] = weather
    app.router.add_get("/v1/rooms", _rooms)
    app.router.add_get("/v1/rooms/{room_id}", _room)
    app.router.add_get("/v1/status", _status)
    app.router.add_get("/healthz", _healthz)
    app.router.add_get("/v1/weather", _weather)
    app.router.add_get("/v1/board/unread", _unread)
    app.router.add_get("/v1/board/unread/count", _unread_count)
    app.router.add_post("/v1/board/read", _read)
    app.router.add_post("/v1/board/posts", _post)
    app.router.add_get("/v1/board/threads/{post_id:.+}", _thread)
    return app
