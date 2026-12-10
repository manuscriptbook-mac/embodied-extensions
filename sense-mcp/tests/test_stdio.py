"""実際に sense-mcp を子プロセスで起動し、MCP クライアントから stdio で呼ぶ。"""

import os
import shutil
import socket

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from sense_mcp.board import UNREACHABLE as BOARD_UNREACHABLE
from sense_mcp.rooms import UNREACHABLE
from sense_mcp.weather import UNREACHABLE as WEATHER_UNREACHABLE


def unused_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def params(**env) -> StdioServerParameters:
    exe = shutil.which("sense-mcp")
    if exe is None:
        pytest.skip("sense-mcp is not installed in this environment")
    # 実行環境の SENSE_* に左右されないよう、取り除いてから上書きする
    base = {k: v for k, v in os.environ.items() if not k.startswith("SENSE_")}
    return StdioServerParameters(command=exe, env={**base, **env})


async def test_tools_over_stdio_and_unreachable_hub():
    p = params(SENSE_HUB_URL=f"http://127.0.0.1:{unused_port()}", SENSE_AGENT_ID="test")
    async with stdio_client(p) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = await session.list_tools()
        by_name = {t.name: t for t in tools.tools}
        assert list(by_name) == ["check_rooms", "check_weather", "check_board", "read_thread", "post_board"]
        hints = by_name["check_rooms"].annotations
        assert hints.readOnlyHint is True and hints.destructiveHint is False
        assert by_name["read_thread"].annotations.readOnlyHint is True
        assert by_name["post_board"].annotations.readOnlyHint is False
        result = await session.call_tool("check_rooms", {})
        assert result.content[0].text == UNREACHABLE
        result = await session.call_tool("check_weather", {})
        assert result.content[0].text == WEATHER_UNREACHABLE
        result = await session.call_tool("check_board", {})
        assert result.content[0].text == BOARD_UNREACHABLE


async def test_disabled_sense_hides_tool():
    async with stdio_client(params(SENSE_MCP_DISABLE="rooms,weather,board", SENSE_AGENT_ID="saki")) as (read, write), \
            ClientSession(read, write) as session:
        await session.initialize()
        assert (await session.list_tools()).tools == []


async def test_board_tools_need_agent_id():
    async with stdio_client(params()) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        assert [t.name for t in (await session.list_tools()).tools] == ["check_rooms", "check_weather"]
