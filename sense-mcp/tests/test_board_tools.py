"""掲示板のツール。sense-hub の API は httpx.MockTransport で置き換える。"""

import json

import httpx
import pytest
from sense_mcp.board import UNREACHABLE, check_board, line, post_board, read_thread
from sense_mcp.config import Config
from sense_mcp.server import dispatch, make_client


def post(**kw) -> dict:
    base = {"id": "memos/a1", "from": "茜", "from_me": False, "by_ai": True,
            "at": "2026-12-08T04:20:00+09:00", "ago": "5分前", "kind": "fyi", "to": [],
            "to_me": False, "reply_to": None, "text": "ただいま"}
    return {**base, **kw}


def client(handler, agent="saki") -> httpx.AsyncClient:
    return make_client(Config(agent_id=agent), transport=httpx.MockTransport(handler))


def test_line_formats():
    assert line(post()) == "[memos/a1] 茜（12/08 04:20・5分前）: ただいま"
    assert line(post(kind="question", to=["ヒト"], to_me=True)) == (
        "[memos/a1] 茜 → あなた、ヒト（12/08 04:20・5分前、返事がほしい）: ただいま"
    )
    assert line(post(from_me=True, reply_to="memos/r")) == (
        "[memos/a1] あなた（12/08 04:20・5分前、memos/r への返信）: ただいま"
    )


async def test_check_board_shows_unread_and_marks_shown_as_read():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/v1/board/unread":
            return httpx.Response(200, json={
                "count": 7, "notice": None,
                "posts": [post(), post(id="memos/a2", kind="question", to=[], to_me=True)],
            })
        return httpx.Response(200, json={"read": 2})

    async with client(handler) as c:
        text = await check_board(c)
    assert text.splitlines() == [
        "掲示板: 新しい書き込み 7 件（あなた宛て 1）",
        "[memos/a1] 茜（12/08 04:20・5分前）: ただいま",
        "[memos/a2] 茜 → あなた（12/08 04:20・5分前、返事がほしい）: ただいま",
        "（ほかに 5 件。もう一度確かめると続きが読める）",
    ]
    assert seen[0].url.params["limit"] == "5" and seen[0].headers["X-Sense-Agent"] == "saki"
    assert seen[1].method == "POST" and json.loads(seen[1].content) == {"ids": ["memos/a1", "memos/a2"]}


async def test_check_board_empty_does_not_mark_and_shows_notice():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"count": 0, "posts": [], "notice": "掲示板の新着を5分確かめられていない"})

    async with client(handler) as c:
        text = await check_board(c)
    assert text == "※ 掲示板の新着を5分確かめられていない\n掲示板: 新しい書き込みはない"
    assert len(seen) == 1


async def test_check_board_does_not_mark_when_response_is_malformed():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"count": 1, "posts": [{"id": "memos/a1"}]})

    async with client(handler) as c:
        assert await check_board(c) == UNREACHABLE
    assert len(seen) == 1


@pytest.mark.parametrize(
    "handler",
    [
        lambda r: (_ for _ in ()).throw(httpx.ConnectError("refused", request=r)),
        lambda r: httpx.Response(200, text="not json"),
        lambda r: httpx.Response(200, json=["x"]),
        lambda r: httpx.Response(200, json={"count": "1", "posts": []}),
    ],
)
async def test_check_board_unreachable(handler):
    async with client(handler) as c:
        assert await check_board(c) == UNREACHABLE


async def test_unknown_agent_and_disabled_board():
    async with client(lambda r: httpx.Response(403, json={"error": "unknown_agent", "message": "x"})) as c:
        assert "参加していない" in await check_board(c)
    async with client(lambda r: httpx.Response(
            503, json={"error": "board_disabled", "message": "掲示板は使えるようになっていない"})) as c:
        assert await check_board(c) == "掲示板は使えるようになっていない"


async def test_read_thread():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={
            "post": post(kind="question"), "replies": [post(id="memos/b1", from_me=True, reply_to="memos/a1")],
            "omitted": 3, "notice": None,
        })

    async with client(handler) as c:
        text = await read_thread(c, " memos/a1 ")
    assert seen[0].url.path == "/v1/board/threads/memos/a1" and seen[0].url.params["limit"] == "10"
    assert text.splitlines() == [
        "[memos/a1] 茜（12/08 04:20・5分前、返事がほしい）: ただいま",
        "  （古い返信 3 件は省いた）",
        "  [memos/b1] あなた（12/08 04:20・5分前、memos/a1 への返信）: ただいま",
    ]


async def test_read_thread_not_found_and_empty_id():
    async with client(lambda r: httpx.Response(
            404, json={"error": "unknown_post", "message": "投稿 memos/x が見つからない"})) as c:
        assert await read_thread(c, "memos/x") == "投稿 memos/x が見つからない"
        assert await read_thread(c, "  ") == "読みたい投稿の id が要る"


async def test_post_board_sends_payload_and_reports():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(201, json={"post": post(from_me=True, kind="question", to=["茜"]),
                                         "notice": None})

    async with client(handler) as c:
        text = await post_board(c, "寒くない？", ["茜"], None, " memos/r ")
    assert json.loads(seen[0].content) == {"text": "寒くない？", "to": ["茜"], "reply_to": "memos/r"}
    assert text == "書いた: [memos/a1] あなた → 茜（12/08 04:20・5分前、返事がほしい）: ただいま"


async def test_post_board_refusal_message_is_passed_through():
    msg = "投稿が多すぎる（1 時間に 6 件まで）。次に書けるのは 05:10 ごろ"
    async with client(lambda r: httpx.Response(429, json={"error": "rate_limited", "message": msg})) as c:
        assert await post_board(c, "x") == f"書けなかった: {msg}"


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ({}, "書けなかった: text（書く内容）が要る"),
        ({"text": "  "}, "書けなかった: text（書く内容）が要る"),
        ({"text": "x", "to": [1]}, "書けなかった: to は名前の配列"),
        ({"text": "x", "kind": "chat"}, "書けなかった: kind は fyi か question"),
        ({"text": "x", "reply_to": 3}, "書けなかった: reply_to は投稿の id"),
    ],
)
async def test_post_board_argument_errors_do_not_call_hub(args, expected):
    calls = []
    async with client(lambda r: calls.append(r) or httpx.Response(500)) as c:
        assert await dispatch(Config(agent_id="saki"), c, "post_board", args) == expected
    assert calls == []


async def test_dispatch_routes_board_tools_and_to_string():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(201, json={"post": post(), "notice": None})

    cfg = Config(agent_id="saki")
    async with client(handler) as c:
        await dispatch(cfg, c, "post_board", {"text": "x", "to": "茜", "kind": "question"})
    assert json.loads(seen[0].content) == {"text": "x", "to": ["茜"], "kind": "question"}


async def test_dispatch_without_agent_or_disabled():
    async with client(lambda r: httpx.Response(500), agent=None) as c:
        assert "SENSE_AGENT_ID" in await dispatch(Config(), c, "check_board", {})
        disabled = Config(agent_id="saki", disabled=frozenset({"board"}))
        assert await dispatch(disabled, c, "check_board", {}) == "知らないツール: check_board"


async def test_check_board_still_shows_posts_when_marking_read_fails():
    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json={"count": 1, "to_me": 0, "posts": [post()]})
        raise httpx.ReadTimeout("slow", request=request)

    async with client(handler) as c:
        text = await check_board(c)
    assert text.splitlines() == [
        "掲示板: 新しい書き込み 1 件",
        "[memos/a1] 茜（12/08 04:20・5分前）: ただいま",
        "（既読にできなかったので、次に確かめたときにもう一度見えるかもしれない）",
    ]


async def test_check_board_uses_total_to_me_from_hub():
    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json={"count": 9, "to_me": 2, "posts": [post()]})
        return httpx.Response(200, json={"read": 1})

    async with client(handler) as c:
        assert (await check_board(c)).splitlines()[0] == "掲示板: 新しい書き込み 9 件（あなた宛て 2）"


@pytest.mark.parametrize(
    "bad", ["../unread", "memos/../../rooms", "memos/a1?limit=100", "memos/a 1", "memos//a1", "/memos/a1"],
)
async def test_read_thread_rejects_malformed_ids_without_calling_hub(bad):
    calls = []
    async with client(lambda r: calls.append(r) or httpx.Response(500)) as c:
        assert (await read_thread(c, bad)).startswith("投稿の id の形が違う")
    assert calls == []


async def test_ids_copied_with_brackets_are_accepted():
    seen = []

    def handler(request):
        seen.append(request)
        if request.method == "GET":
            return httpx.Response(200, json={"post": post(), "replies": [], "omitted": 0})
        return httpx.Response(201, json={"post": post(from_me=True)})

    async with client(handler) as c:
        await read_thread(c, " [memos/a1] ")
        await post_board(c, "x", reply_to="[memos/a1]")
    assert seen[0].url.path == "/v1/board/threads/memos/a1"
    assert json.loads(seen[1].content)["reply_to"] == "memos/a1"


def test_line_adds_note_only_when_truncated():
    assert line(post(text="ながい…", truncated=True), "（続きは read_thread で）") == (
        "[memos/a1] 茜（12/08 04:20・5分前）: ながい…（続きは read_thread で）"
    )
    assert line(post(truncated=False), "（続きは read_thread で）") == "[memos/a1] 茜（12/08 04:20・5分前）: ただいま"
    assert line(post(text="ながい…", truncated=True)) == "[memos/a1] 茜（12/08 04:20・5分前）: ながい…"


async def test_check_board_points_to_read_thread_for_long_posts():
    def handler(request):
        if request.url.path == "/v1/board/unread":
            return httpx.Response(200, json={"count": 1, "posts": [post(text="ながい…", truncated=True)]})
        return httpx.Response(200, json={"read": 1})

    async with client(handler) as c:
        text = await check_board(c)
    assert text.splitlines()[1] == "[memos/a1] 茜（12/08 04:20・5分前）: ながい…（続きは read_thread で）"


async def test_read_thread_shows_full_text_and_marks_cut_only_past_its_limit():
    def handler(request):
        return httpx.Response(200, json={
            "post": post(text="あ" * 900, truncated=False),
            "replies": [post(id="memos/b1", text="い" * 2000 + "…", truncated=True)],
            "omitted": 0, "notice": None,
        })

    async with client(handler) as c:
        lines = (await read_thread(c, "memos/a1")).splitlines()
    assert lines[0] == "[memos/a1] 茜（12/08 04:20・5分前）: " + "あ" * 900
    assert lines[1] == "  [memos/b1] 茜（12/08 04:20・5分前）: " + "い" * 2000 + "…（長いので途中まで）"
    assert "read_thread" not in "\n".join(lines)
