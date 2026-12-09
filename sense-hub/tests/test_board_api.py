"""掲示板の HTTP API。Board はメモリ上の偽のバックエンドで動かす。"""

import pytest
from aiohttp.test_utils import TestClient, TestServer
from sense_hub.api import create_app
from sense_hub.board.service import Board
from sense_hub.hub import Hub
from sense_hub.store import Store
from sense_hub.switchbot.scanner import ScanState, ScanStatus
from sense_hub.switchbot.tracker import Tracker
from test_board import T0, Clock, FakeAdapter

SAKI = {"X-Sense-Agent": "saki"}


def make_hub():
    return Hub([], Tracker(), lambda: ScanStatus(ScanState.SCANNING, T0), stale_after=300,
               clock=lambda: T0)


@pytest.fixture
async def env():
    clock = Clock()
    fake = FakeAdapter(clock)
    store = Store(":memory:")
    board = Board(fake, store, ["saki", "akane"], ["human"], pinned_version="26.11.3", clock=clock)
    client = TestClient(TestServer(create_app(make_hub(), board)))
    await client.start_server()
    yield client, board, fake
    await client.close()
    store.close()


async def test_unread_read_and_count(env):
    client, board, fake = env
    p = fake.add("human", "#question @saki ただいま")
    await board.refresh()
    r = await client.get("/v1/board/unread/count", headers=SAKI)
    assert (await r.json())["to_me"] == 1
    r = await client.get("/v1/board/unread", headers=SAKI, params={"limit": "3"})
    body = await r.json()
    assert r.status == 200 and body["count"] == 1 and body["posts"][0]["from"] == "ヒト"
    r = await client.post("/v1/board/read", headers=SAKI, json={"ids": [p.id]})
    assert await r.json() == {"read": 1}
    assert (await (await client.get("/v1/board/unread", headers=SAKI)).json())["count"] == 0


async def test_post_and_thread_with_slash_in_id(env):
    client, board, _ = env
    await board.refresh()
    r = await client.post("/v1/board/posts", headers=SAKI,
                          json={"text": "寒くない？", "kind": "question", "to": "茜"})
    assert r.status == 201
    post = (await r.json())["post"]
    assert post["to"] == ["茜"] and post["id"].startswith("memos/")
    r = await client.post("/v1/board/posts", headers={"X-Sense-Agent": "akane"},
                          json={"text": "大丈夫", "reply_to": post["id"]})
    assert r.status == 201
    r = await client.get(f"/v1/board/threads/{post['id']}", headers=SAKI)
    body = await r.json()
    assert r.status == 200 and body["post"]["id"] == post["id"]
    assert [x["from"] for x in body["replies"]] == ["茜"]


@pytest.mark.parametrize("headers", [{}, {"X-Sense-Agent": "human"}, {"X-Sense-Agent": "x"}])
async def test_unknown_agent_is_forbidden(env, headers):
    client, _, _ = env
    r = await client.get("/v1/board/unread", headers=headers)
    assert r.status == 403 and (await r.json())["error"] == "unknown_agent"


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/v1/board/posts", {"text": 1}),
        ("/v1/board/posts", {"text": "x", "kind": "chat"}),
        ("/v1/board/posts", {"text": "x", "to": [1]}),
        ("/v1/board/posts", {"text": "x", "reply_to": 3}),
        ("/v1/board/posts", ["x"]),
        ("/v1/board/read", {"ids": "memos/x"}),
        ("/v1/board/read", {"ids": ["m"] * 101}),
    ],
)
async def test_bad_requests(env, path, body):
    client, _, _ = env
    r = await client.post(path, headers=SAKI, json=body)
    assert r.status == 400 and (await r.json())["error"] == "bad_request"


async def test_not_json_and_bad_limit(env):
    client, _, _ = env
    r = await client.post("/v1/board/posts", headers=SAKI, data=b"{")
    assert r.status == 400
    r = await client.get("/v1/board/unread", headers=SAKI, params={"limit": "many"})
    assert r.status == 400


async def test_refusal_carries_message(env):
    client, board, _ = env
    await board.refresh()
    r = await client.post("/v1/board/posts", headers=SAKI, json={"text": "x", "to": ["だれか"]})
    body = await r.json()
    assert r.status == 400 and body["error"] == "unknown_recipient" and "だれか" in body["message"]


async def test_status_includes_board(env):
    client, board, _ = env
    await board.refresh()
    body = await (await client.get("/v1/status")).json()
    assert body["board"]["version_ok"] is True and body["board"]["agents"] == ["akane", "saki"]


async def test_board_disabled():
    client = TestClient(TestServer(create_app(make_hub())))
    await client.start_server()
    r = await client.get("/v1/board/unread", headers=SAKI)
    assert r.status == 503 and (await r.json())["error"] == "board_disabled"
    assert (await (await client.get("/v1/status")).json())["board"] is None
    await client.close()
