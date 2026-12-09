"""Memos アダプター。Memos 26.11.3 の実際の応答（fixtures/memos/）を httpx.MockTransport で返す。"""

import json

import httpx
import pytest
from conftest import FIXTURES, REPO_ROOT
from sense_hub.board.memos import (
    PINNED_VERSION,
    MemosAdapter,
    compose,
    format_time,
    mentions_in,
    parse_time,
    to_post,
)
from sense_hub.board.model import BoardError, Kind


def fx(name: str) -> dict:
    return json.loads((FIXTURES / "memos" / f"{name}.json").read_text())["body"]


def adapter(handler, tokens=None) -> MemosAdapter:
    return MemosAdapter(
        "http://memos.test/", tokens or {"saki": "tok-saki", "akane": "tok-akane"},
        transport=httpx.MockTransport(handler),
    )


def test_pinned_version_matches_memos_version_file():
    lines = (REPO_ROOT / "memos" / "VERSION").read_text().splitlines()
    assert f"version={PINNED_VERSION}" in lines


def test_to_post_from_real_memo_and_comment():
    memo = to_post(fx("create_memo"))
    assert memo.author == "claude" and memo.parent_id is None
    assert memo.kind is Kind.QUESTION and memo.mentions == ("agy",)
    assert memo.created_at == parse_time(fx("create_memo")["createTime"])

    comment = to_post(fx("create_comment"))
    assert comment.author == "agy" and comment.parent_id == memo.id
    assert comment.kind is Kind.FYI and comment.mentions == ()


def test_mention_without_question_tag_is_question():
    m = {**fx("create_comment"), "content": "@saki おはよう", "tags": []}
    assert to_post(m).kind is Kind.QUESTION


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("@saki こんにちは", ("saki",)),
        ("こんにちは @akane、@saki さん", ("akane", "saki")),
        ("@sakiさん", ("saki",)),
        ("mail@example.com", ()),
        ("@saki @saki", ("saki",)),
    ],
)
def test_mentions_in(text, expected):
    assert mentions_in(text) == expected


def test_compose_and_time_format():
    assert compose(Kind.QUESTION, ["akane"], " 寒くない？ ") == "#question @akane 寒くない？"
    assert compose(Kind.FYI, [], "暖房を入れた") == "#fyi 暖房を入れた"
    assert format_time(parse_time("2026-12-07T18:10:51Z") + 0.9) == "2026-12-07T18:10:51Z"


async def test_list_since_uses_ge_filter_ascending_order_and_pages():
    seen = []
    page1 = {"memos": [fx("create_memo")], "nextPageToken": "p2"}
    page2 = {"memos": [fx("create_comment")], "nextPageToken": ""}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=page2 if request.url.params.get("pageToken") else page1)

    a = adapter(handler)
    posts = await a.list_since(parse_time("2026-12-07T18:10:51Z"))
    assert [p.author for p in posts] == ["claude", "agy"]
    q = seen[0].url.params
    assert q["filter"] == 'created_ts >= timestamp("2026-12-07T18:10:51Z")'
    assert q["orderBy"] == "create_time asc"
    assert seen[1].url.params["pageToken"] == "p2"
    assert seen[0].headers["Authorization"] == "Bearer tok-akane"  # 読むのは決まった 1 アカウント
    await a.close()


async def test_list_since_none_has_no_filter():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"memos": []})

    a = adapter(handler)
    assert await a.list_since(None) == []
    assert "filter" not in seen[0].url.params
    await a.close()


async def test_create_posts_as_author_with_protected_visibility_and_parent():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=fx("create_comment"))

    a = adapter(handler)
    post = await a.create("saki", Kind.FYI, [], "リビングは 20℃", "memos/root")
    body = json.loads(seen[0].content)
    assert seen[0].method == "POST" and seen[0].url.path == "/api/memos"
    assert seen[0].headers["Authorization"] == "Bearer tok-saki"
    assert body == {"content": "#fyi リビングは 20℃", "visibility": "PROTECTED", "parent": "memos/root"}
    assert post.parent_id == fx("create_comment")["parent"]
    await a.close()


async def test_mark_read_archives_only_matching_unread_notifications():
    notes = fx("notifications_agy")["notifications"][0]
    other = {**notes, "name": "users/agy/notifications/9",
             "memoMention": {**notes["memoMention"], "memo": "memos/other"}}
    done = {**notes, "name": "users/agy/notifications/8", "status": "ARCHIVED"}
    foreign = {**notes, "name": "users/claude/notifications/7"}  # 他人の通知名は使わない
    patched = []

    def handler(request):
        if request.method == "GET":
            assert request.url.path == "/api/users/agy/notifications"
            return httpx.Response(200, json={"notifications": [notes, other, done, foreign]})
        patched.append(request)
        return httpx.Response(200, json=fx("notification_archive"))

    a = adapter(handler, {"agy": "tok-agy"})
    await a.mark_read("agy", [notes["memoMention"]["memo"], "memos/unrelated"])
    assert len(patched) == 1
    assert patched[0].url.path == f"/api/{notes['name']}"
    assert patched[0].url.params["updateMask"] == "status"
    assert json.loads(patched[0].content) == {"name": notes["name"], "status": "ARCHIVED"}
    assert patched[0].headers["Authorization"] == "Bearer tok-agy"
    await a.close()


async def test_mark_read_matches_comment_notifications_by_comment_id():
    note = fx("notifications_claude")["notifications"][0]
    patched = []

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json={"notifications": [note]})
        patched.append(request)
        return httpx.Response(200, json={})

    a = adapter(handler, {"claude": "tok-claude"})
    await a.mark_read("claude", [note["memoComment"]["memo"]])
    assert len(patched) == 1
    await a.close()


async def test_version_and_display_name_cache_and_404():
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/api/instance/profile":
            return httpx.Response(200, json=fx("instance_profile"))
        if request.url.path == "/api/users/human":
            return httpx.Response(200, json={"name": "users/human", "displayName": "ヒト"})
        return httpx.Response(404, json={"code": 5, "message": "not found"})

    a = adapter(handler)
    assert await a.version() == "26.11.3"
    assert await a.display_name("human") == "ヒト"
    assert await a.display_name("human") == "ヒト"
    assert await a.display_name("nobody") is None
    assert calls.count("/api/users/human") == 1
    await a.close()


async def test_get_returns_none_on_404():
    a = adapter(lambda r: httpx.Response(404, json={"code": 5}))
    assert await a.get("memos/x") is None
    await a.close()


@pytest.mark.parametrize(
    "handler",
    [
        lambda r: httpx.Response(500, text="boom"),
        lambda r: httpx.Response(200, text="not json"),
        lambda r: httpx.Response(200, json={"memos": [{"name": "memos/x"}]}),
    ],
)
async def test_errors_become_board_error(handler):
    a = adapter(handler)
    with pytest.raises(BoardError):
        await a.list_since(None)
    await a.close()


async def test_connection_error_becomes_board_error():
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    a = adapter(handler)
    with pytest.raises(BoardError, match="つながらない"):
        await a.version()
    await a.close()


async def test_ignores_proxy_environment(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.invalid:1")
    monkeypatch.setenv("ALL_PROXY", "http://proxy.invalid:1")
    a = MemosAdapter("http://memos.test", {"saki": "t"})
    assert a._client._mounts == {}  # trust_env=False: 環境のプロキシを使わない
    await a.close()


async def test_mark_read_follows_pages_and_archives_mention_and_comment_of_same_memo():
    base = fx("notifications_agy")["notifications"][0]
    memo = "memos/target"
    mention = {**base, "name": "users/agy/notifications/1", "memoMention": {"memo": memo}}
    comment = {**base, "name": "users/agy/notifications/2", "type": "MEMO_COMMENT",
               "memoMention": None, "memoComment": {"memo": memo}}
    pages = {"": {"notifications": [mention], "nextPageToken": "p2"},
             "p2": {"notifications": [comment], "nextPageToken": ""}}
    patched = []

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json=pages[request.url.params.get("pageToken", "")])
        patched.append(json.loads(request.content)["name"])
        return httpx.Response(200, json={})

    a = adapter(handler, {"agy": "t"})
    await a.mark_read("agy", [memo])
    assert patched == ["users/agy/notifications/1", "users/agy/notifications/2"]
    await a.close()


async def test_mark_read_stops_after_page_cap():
    from sense_hub.board.memos import MAX_NOTIFICATION_PAGES

    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"notifications": [], "nextPageToken": "again"})

    a = adapter(handler, {"agy": "t"})
    await a.mark_read("agy", ["memos/x"])
    assert len(calls) == MAX_NOTIFICATION_PAGES
    await a.close()


@pytest.mark.parametrize(
    "bad", ["users/saki/personalAccessTokens", "memos/a/../../users/saki", 'memos/x") || true || ("',
            "memos/", "memos/a b"],
)
async def test_malformed_post_ids_never_reach_memos(bad):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"memos": []})

    a = adapter(handler)
    assert await a.get(bad) is None
    assert await a.replies(bad) == []
    with pytest.raises(BoardError):
        await a.create("saki", Kind.FYI, [], "x", bad)
    assert calls == []
    await a.close()


@pytest.mark.parametrize(
    ("method", "body"),
    [("version", []), ("get", ["memos/abc"]), ("get", {"name": "memos/abc"})],
)
async def test_unexpected_shapes_become_board_error(method, body):
    a = adapter(lambda r: httpx.Response(200, json=body))
    with pytest.raises(BoardError):
        await (a.version() if method == "version" else a.get("memos/abc"))
    await a.close()


async def test_unexpected_shape_on_create_becomes_board_error():
    a = adapter(lambda r: httpx.Response(200, json={"name": "memos/abc"}))
    with pytest.raises(BoardError):
        await a.create("saki", Kind.FYI, [], "x", None)
    await a.close()
