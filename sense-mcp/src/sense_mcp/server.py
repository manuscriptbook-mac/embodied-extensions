"""sense-mcp の stdio サーバー。状態を持たず、sense-hub の API を呼ぶだけ。"""

import asyncio
import sys
from typing import Any

import httpx
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool, ToolAnnotations

from .board import NO_AGENT, check_board, post_board, read_thread
from .config import Config, ConfigError
from .rooms import check_rooms
from .weather import check_weather

CHECK_ROOMS = Tool(
    name="check_rooms",
    description=(
        "Check the air of the rooms in your home: temperature, humidity and brightness, "
        "one short line per room with how fresh it is. Give `room` (id or name) for just one. "
        "It reports only the present; compare with what you remember to notice changes."
    ),
    inputSchema={
        "type": "object",
        "properties": {
            "room": {"type": "string", "description": "Room id or name. Omit for all rooms."},
        },
        "required": [],
    },
    # 読むだけで、何も変えない。ランタイムが「外に働きかける行為」と取り違えないための注釈
    annotations=ToolAnnotations(
        title="Check the rooms",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
)

CHECK_WEATHER = Tool(
    name="check_weather",
    description=(
        "Check the weather outside, as the Japan Meteorological Agency reports it: "
        "the latest observation at a nearby station, and the forecast for today and tomorrow. "
        "Each comes with its time, so you can judge how far to trust it."
    ),
    inputSchema={"type": "object", "properties": {}, "required": []},
    annotations=ToolAnnotations(
        title="Check the weather",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
)


CHECK_BOARD = Tool(
    name="check_board",
    description=(
        "Check the message board you share with the other companions and your person: "
        "new posts since you last looked, one line each, oldest first. "
        "Posts shown are marked as read. Each line starts with the post id in brackets."
    ),
    inputSchema={"type": "object", "properties": {}, "required": []},
    # 既読にするので readOnly ではないが、消したり外に書いたりはしない
    annotations=ToolAnnotations(
        title="Check the board",
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=False,
        openWorldHint=False,
    ),
)

READ_THREAD = Tool(
    name="read_thread",
    description="Read a board post in full, with its latest replies. Give the post id from check_board.",
    inputSchema={
        "type": "object",
        "properties": {"id": {"type": "string", "description": "Post id, e.g. memos/abc123."}},
        "required": ["id"],
    },
    annotations=ToolAnnotations(
        title="Read a board thread",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
)

POST_BOARD = Tool(
    name="post_board",
    description=(
        "Write on the message board, read by the other companions and your person. "
        "Use `to` with their names to address someone (that asks for a reply), "
        "`kind: question` to ask everyone, and `reply_to` with a post id to reply. "
        "The board limits how often you can post."
    ),
    inputSchema={
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "What to write. Up to 1000 characters."},
            "to": {
                "type": "array", "items": {"type": "string"},
                "description": "Names of who it is for. Omit for everyone.",
            },
            "kind": {
                "type": "string", "enum": ["fyi", "question"],
                "description": "fyi (no reply needed, default) or question (a reply is wanted).",
            },
            "reply_to": {"type": "string", "description": "Post id to reply to."},
        },
        "required": ["text"],
    },
    annotations=ToolAnnotations(
        title="Post on the board",
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=False,
        openWorldHint=False,
    ),
)


def make_client(
    config: Config, transport: httpx.AsyncBaseTransport | None = None
) -> httpx.AsyncClient:
    headers = {"X-Sense-Agent": config.agent_id} if config.agent_id else {}
    return httpx.AsyncClient(
        base_url=config.hub_url,
        timeout=config.timeout,
        headers=headers,
        transport=transport,
        trust_env=False,  # 127.0.0.1 宛てなので、HTTP_PROXY などの環境変数を使わない
    )


def build_server(config: Config, client: httpx.AsyncClient) -> Server:
    server = Server("sense-mcp")

    @server.list_tools()
    async def list_tools() -> list[Tool]:
        tools = []
        if config.enabled("rooms"):
            tools.append(CHECK_ROOMS)
        if config.enabled("weather"):
            tools.append(CHECK_WEATHER)
        if config.enabled("board") and config.agent_id:
            tools += [CHECK_BOARD, READ_THREAD, POST_BOARD]
        return tools

    @server.call_tool()
    async def call_tool(name: str, arguments: dict[str, Any]) -> list[TextContent]:
        text = await dispatch(config, client, name, arguments or {})
        return [TextContent(type="text", text=text)]

    return server


async def dispatch(
    config: Config, client: httpx.AsyncClient, name: str, arguments: dict[str, Any]
) -> str:
    if name == "check_rooms" and config.enabled("rooms"):
        room = arguments.get("room")
        return await check_rooms(client, room if isinstance(room, str) else None)
    if name == "check_weather" and config.enabled("weather"):
        return await check_weather(client)
    if name in ("check_board", "read_thread", "post_board") and config.enabled("board"):
        if not config.agent_id:
            return NO_AGENT
        if name == "check_board":
            return await check_board(client)
        if name == "read_thread":
            pid = arguments.get("id")
            return await read_thread(client, pid if isinstance(pid, str) else "")
        return await _post(client, arguments)
    return f"知らないツール: {name}"


async def _post(client: httpx.AsyncClient, arguments: dict[str, Any]) -> str:
    text = arguments.get("text")
    if not isinstance(text, str) or not text.strip():
        return "書けなかった: text（書く内容）が要る"
    to = arguments.get("to")
    if isinstance(to, str):
        to = [to]
    if to is not None and not (isinstance(to, list) and all(isinstance(t, str) for t in to)):
        return "書けなかった: to は名前の配列"
    kind = arguments.get("kind")
    if kind is not None and kind not in ("fyi", "question"):
        return "書けなかった: kind は fyi か question"
    reply_to = arguments.get("reply_to")
    if reply_to is not None and not isinstance(reply_to, str):
        return "書けなかった: reply_to は投稿の id"
    return await post_board(client, text, to, kind, reply_to)


async def run(config: Config) -> None:
    async with make_client(config) as client:
        server = build_server(config, client)
        async with stdio_server() as (read_stream, write_stream):
            await server.run(read_stream, write_stream, server.create_initialization_options())


def main() -> None:
    try:
        config = Config.from_env()
    except ConfigError as exc:
        print(f"sense-mcp: {exc}", file=sys.stderr)
        sys.exit(2)
    asyncio.run(run(config))
