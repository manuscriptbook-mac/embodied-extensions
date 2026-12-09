"""掲示板の取り込み・既読・投稿・暴走ガード。バックエンドはメモリ上の偽物に置き換える。"""

import logging

import pytest
from sense_hub.board.memos import compose, mentions_in
from sense_hub.board.model import BoardError, Kind, Post
from sense_hub.board.service import RATE_DAY, RATE_HOUR, THREAD_AI_RUN, Board, Refused
from sense_hub.store import Store

T0 = 1_800_000_000.0
NAMES = {"saki": "沙希", "akane": "茜", "human": "ヒト"}


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> float:
        return self.now


class FakeAdapter:
    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.posts: list[Post] = []
        self.fail = False
        self.ver = "26.11.3"
        self.read_calls: list[tuple[str, list[str]]] = []
        self.since_calls: list[float | None] = []

    def _check(self) -> None:
        if self.fail:
            raise BoardError("Memos につながらない: ConnectError")

    def add(self, author, text, *, at=None, parent=None, pid=None) -> Post:
        mentions = mentions_in(text)
        kind = Kind.QUESTION if "#question" in text or mentions else Kind.FYI
        p = Post(pid or f"memos/p{len(self.posts)}", author,
                 float(int(self.clock.now if at is None else at)), text, kind, parent, mentions)
        self.posts.append(p)
        return p

    async def version(self):
        self._check()
        return self.ver

    async def list_since(self, since):
        self._check()
        self.since_calls.append(since)
        return sorted((p for p in self.posts if since is None or p.created_at >= int(since)),
                      key=lambda p: p.created_at)

    async def get(self, post_id):
        self._check()
        return next((p for p in self.posts if p.id == post_id), None)

    async def replies(self, root_id):
        self._check()
        return [p for p in self.posts if p.parent_id == root_id]

    async def create(self, author, kind, mentions, text, parent_id):
        self._check()
        return self.add(author, compose(kind, mentions, text), parent=parent_id)

    async def display_name(self, user):
        self._check()
        return NAMES.get(user)

    async def mark_read(self, agent, post_ids):
        self._check()
        self.read_calls.append((agent, post_ids))

    async def close(self):
        pass


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def fake(clock):
    return FakeAdapter(clock)


@pytest.fixture
def board(fake, clock):
    store = Store(":memory:")
    yield Board(fake, store, ["saki", "akane"], ["human"], pinned_version="26.11.3",
                poll_interval=60, clock=clock)
    store.close()


# --- 取り込み ---


async def test_refresh_ingests_and_learns_names(board, fake):
    fake.add("human", "#fyi ただいま")
    assert await board.refresh() == 1
    assert board.names == NAMES
    assert board.notice() is None and board.status()["version_ok"] is True


async def test_refresh_asks_with_latest_time_and_keeps_same_second_posts(board, fake, clock):
    fake.add("human", "一つ目")
    await board.refresh()
    fake.add("akane", "同じ秒の二つ目")          # 前回の取り込みと同じ秒にできた投稿
    clock.now += 0.5
    assert await board.refresh() == 1           # >= で問い合わせるので取りこぼさない
    assert fake.since_calls[-1] == T0
    assert await board.refresh() == 0           # 既にある ID は重ねない
    assert board.unread("saki", 10)["count"] == 2


async def test_reply_arriving_before_parent_in_same_second_is_kept(board, fake):
    fake.posts.append(Post("memos/c", "akane", T0, "#fyi 返信", Kind.FYI, "memos/r"))
    fake.posts.append(Post("memos/r", "human", T0, "#question 親", Kind.QUESTION))
    await board.refresh()
    posts = board.unread("saki", 10)["posts"]
    assert [p["id"] for p in posts] == ["memos/c", "memos/r"]
    assert posts[0]["reply_to"] == "memos/r"


async def test_refresh_failure_is_recorded_and_recovers(board, fake, clock, caplog):
    fake.fail = True
    assert await board.refresh() == 0
    assert "まだ確かめられていない" in board.notice()
    fake.fail = False
    await board.refresh()
    assert board.notice() is None
    fake.fail = True
    clock.now += 600
    await board.refresh()
    assert board.notice() == "掲示板の新着を10分確かめられていない"
    assert board.status()["last_error"].startswith("Memos につながらない")


async def test_stale_success_gives_notice(board, clock):
    await board.refresh()
    clock.now += 3 * 60 + 1
    assert board.notice() is not None


async def test_version_mismatch_is_warned(board, fake, caplog):
    fake.ver = "27.0.0"
    with caplog.at_level(logging.WARNING):
        await board.refresh()
    assert board.status()["version_ok"] is False
    assert "differs from pinned" in caplog.text


# --- 読む ---


async def test_unread_excludes_own_posts_and_is_per_agent(board, fake):
    fake.add("saki", "#fyi 沙希の投稿")
    fake.add("akane", "#question @saki 寒くない？")
    fake.add("human", "#fyi おやすみ")
    await board.refresh()
    saki = board.unread("saki", 10)
    assert saki["count"] == 2
    assert [p["from"] for p in saki["posts"]] == ["茜", "ヒト"]
    first = saki["posts"][0]
    assert first["to"] == [] and first["to_me"] is True and first["by_ai"] is True
    assert first["text"] == "@沙希 寒くない？" and first["kind"] == "question"
    assert first["ago"] == "今" and first["from_me"] is False
    assert board.unread("akane", 10)["count"] == 2
    assert board.unread_count("saki") == {"count": 2, "to_me": 1, "questions": 1, "notice": None}


async def test_unread_limit_is_capped_and_oldest_first(board, fake, clock):
    for i in range(30):
        fake.add("human", f"#fyi {i}", at=T0 + i)
    await board.refresh()
    got = board.unread("saki", 999)
    assert got["count"] == 30 and len(got["posts"]) == 20
    assert got["posts"][0]["text"] == "0"
    assert board.unread("saki", -1)["posts"] == []


async def test_mark_read_is_per_agent_and_archives_notifications(board, fake):
    a = fake.add("human", "#question @saki @akane 起きてる？")
    b = fake.add("human", "#fyi もう一つ")
    await board.refresh()
    assert await board.mark_read("saki", [a.id, "memos/unknown", a.id]) == {"read": 1}
    await board.settle()
    assert fake.read_calls == [("saki", [a.id])]
    assert [p["id"] for p in board.unread("saki", 10)["posts"]] == [b.id]
    assert board.unread("akane", 10)["count"] == 2
    assert await board.mark_read("saki", [a.id]) == {"read": 0}   # 二度目は何もしない
    await board.settle()
    assert len(fake.read_calls) == 1


async def test_mark_read_keeps_local_state_when_backend_is_down(board, fake):
    a = fake.add("human", "#fyi x")
    await board.refresh()
    fake.fail = True
    assert await board.mark_read("saki", [a.id]) == {"read": 1}
    assert board.unread("saki", 10)["count"] == 0


async def test_view_trims_kind_tags_and_long_text(board, fake):
    fake.add("human", "#fyi " + "あ" * 500 + " #question")
    await board.refresh()
    got = board.unread("saki", 1)["posts"][0]
    assert "#" not in got["text"] and len(got["text"]) == 401 and got["text"].endswith("…")
    assert got["truncated"] is True


@pytest.mark.parametrize(("body", "shown", "truncated"), [
    ("あ" * 400, "あ" * 400, False),
    ("あ" * 401, "あ" * 400 + "…", True),
    ("あ" * 200 + "\n\n  " + "い" * 200, "あ" * 200 + " " + "い" * 199 + "…", True),  # 詰めたあとで数える
])
async def test_unread_cuts_at_view_text(board, fake, body, shown, truncated):
    fake.add("human", "#fyi " + body)
    await board.refresh()
    got = board.unread("saki", 1)["posts"][0]
    assert got["text"] == shown and got["truncated"] is truncated


async def test_thread_returns_long_posts_in_full(board, fake):
    long_root = "あ" * 600 + "\n\n" + "い" * 300          # 一覧では切れる長さ
    root = fake.add("human", "#question " + long_root, at=T0)
    fake.add("akane", "#fyi " + "う" * 900, at=T0 + 1, parent=root.id)
    fake.add("human", "#fyi " + "え" * 2500, at=T0 + 2, parent=root.id)   # Memos の画面からは長く書ける
    await board.refresh()
    assert board.unread("saki", 1)["posts"][0]["truncated"] is True
    t = await board.thread("saki", root.id, 10)
    assert t["post"]["text"] == "あ" * 600 + " " + "い" * 300 and t["post"]["truncated"] is False
    assert t["replies"][0]["text"] == "う" * 900 and t["replies"][0]["truncated"] is False
    assert t["replies"][1]["text"] == "え" * 2000 + "…" and t["replies"][1]["truncated"] is True
    assert board.store.thread_posts(root.id)[0].text.endswith("い" * 300)   # 保存する本文は切らない


async def test_thread_returns_root_and_latest_replies(board, fake):
    root = fake.add("human", "#question 今日なに食べた？", at=T0)
    for i in range(12):
        fake.add("saki" if i % 2 else "akane", f"#fyi 返信 {i}", at=T0 + i + 1, parent=root.id)
    await board.refresh()
    t = await board.thread("saki", root.id, 5)
    assert t["post"]["id"] == root.id and t["omitted"] == 7
    assert [r["text"] for r in t["replies"]] == [f"返信 {i}" for i in range(7, 12)]
    t2 = await board.thread("saki", fake.posts[3].id, 50)   # 返信の ID でも親のスレッドになる
    assert t2["post"]["id"] == root.id and len(t2["replies"]) == 12


async def test_thread_falls_back_to_local_copy(board, fake):
    root = fake.add("human", "#fyi 親")
    fake.add("akane", "#fyi 子", parent=root.id)
    await board.refresh()
    fake.fail = True
    t = await board.thread("saki", root.id, 10)
    assert [r["from"] for r in t["replies"]] == ["茜"]


async def test_thread_unknown_post(board):
    with pytest.raises(Refused) as e:
        await board.thread("saki", "memos/none", 10)
    assert e.value.status == 404


def test_check_agent(board):
    assert board.check_agent("saki") == "saki"
    for bad in (None, "human", "someone"):
        with pytest.raises(Refused) as e:
            board.check_agent(bad)
        assert e.value.status == 403


# --- 書く ---


async def test_post_resolves_display_names_and_becomes_question(board, fake):
    await board.refresh()
    res = await board.post("saki", "寒くない？", Kind.FYI, ["茜", "ヒトさん"], None)
    created = fake.posts[-1]
    assert created.text == "#question @akane @human 寒くない？"
    assert created.author == "saki" and created.parent_id is None
    assert res["post"]["to"] == ["茜", "ヒト"] and res["post"]["from_me"] is True
    assert board.unread("saki", 10)["count"] == 0       # 自分の投稿は未読にならない
    assert board.unread("akane", 10)["count"] == 1      # 取り込みを待たずに見える


async def test_post_plain_fyi(board, fake):
    await board.refresh()
    await board.post("saki", "  暖房を入れました  ", Kind.FYI, [], None)
    assert fake.posts[-1].text == "#fyi 暖房を入れました"


@pytest.mark.parametrize(
    ("text", "to", "code"),
    [("", [], "empty"), ("   ", [], "empty"), ("あ" * 1001, [], "too_long"),
     ("x", ["だれか"], "unknown_recipient"), ("x", ["沙希"], "self_mention")],
)
async def test_post_rejects(board, text, to, code):
    await board.refresh()
    with pytest.raises(Refused) as e:
        await board.post("saki", text, Kind.FYI, to, None)
    assert e.value.code == code


async def test_unknown_recipient_lists_known_names(board):
    await board.refresh()
    with pytest.raises(Refused, match="茜") as e:
        await board.post("saki", "x", Kind.FYI, ["だれか"], None)
    assert e.value.message.endswith("書ける相手: ヒト、茜")   # 自分は入れない


async def test_reply_to_a_reply_goes_to_root(board, fake):
    root = fake.add("human", "#question 親")
    child = fake.add("akane", "#fyi 子", parent=root.id)
    await board.refresh()
    await board.post("saki", "孫のつもり", Kind.FYI, [], child.id)
    assert fake.posts[-1].parent_id == root.id


async def test_hourly_rate_limit(board, fake, clock):
    await board.refresh()
    for i in range(RATE_HOUR):
        clock.now = T0 + i * 60
        await board.post("saki", f"{i}", Kind.FYI, [], None)
    clock.now = T0 + 3000
    with pytest.raises(Refused) as e:
        await board.post("saki", "多すぎ", Kind.FYI, [], None)
    assert e.value.code == "rate_limited" and e.value.status == 429 and "1 時間に 6 件" in e.value.message
    await board.post("akane", "ほかの子は書ける", Kind.FYI, [], None)
    clock.now = T0 + 3600 + 1     # 最も古い投稿が 1 時間の外に出たら書ける
    await board.post("saki", "また書ける", Kind.FYI, [], None)


async def test_daily_rate_limit(board, fake, clock):
    await board.refresh()
    for i in range(RATE_DAY):
        clock.now = T0 + i * 700  # 1 時間に 6 件を超えない間隔
        await board.post("saki", f"{i}", Kind.FYI, [], None)
    clock.now += 700
    with pytest.raises(Refused, match="1 日に 30 件"):
        await board.post("saki", "多すぎ", Kind.FYI, [], None)


async def test_thread_limit_counts_ai_root_and_resets_on_human(board, fake, clock):
    await board.refresh()
    root = (await board.post("saki", "話そう", Kind.QUESTION, [], None))["post"]["id"]
    for i in range(THREAD_AI_RUN - 1):           # 親 1 件 + 返信 5 件 = 6 件
        clock.now += 1
        await board.post("akane" if i % 2 == 0 else "saki", f"返信{i}", Kind.FYI, [], root)
    clock.now += 1
    with pytest.raises(Refused) as e:
        await board.post("akane", "7 件目", Kind.FYI, [], root)
    assert e.value.code == "thread_limit" and "6 件" in e.value.message
    fake.add("human", "#fyi 人が書いた", parent=root, at=clock.now)
    clock.now += 1
    await board.post("akane", "人が書いたので再開", Kind.FYI, [], root)


async def test_thread_limit_ignores_human_root(board, fake, clock):
    root = fake.add("human", "#question 人の親")
    await board.refresh()
    for i in range(THREAD_AI_RUN):               # 人の親のあと AI が 6 件まで
        clock.now += 1
        await board.post("saki" if i % 2 else "akane", f"{i}", Kind.FYI, [], root.id)
    clock.now += 1
    with pytest.raises(Refused, match="thread_limit|AI だけで"):
        await board.post("saki", "7", Kind.FYI, [], root.id)


async def test_post_when_backend_is_down(board, fake):
    await board.refresh()
    fake.fail = True
    with pytest.raises(Refused) as e:
        await board.post("saki", "x", Kind.FYI, [], None)
    assert e.value.code == "board_unavailable" and e.value.status == 503
    with pytest.raises(Refused) as e:
        await board.post("saki", "x", Kind.FYI, [], "memos/unknown")
    assert e.value.status == 503


async def test_concurrent_posts_cannot_pass_rate_limit_together(board, fake, clock):
    import asyncio

    await board.refresh()
    for i in range(RATE_HOUR - 1):
        await board.post("saki", f"{i}", Kind.FYI, [], None)
    real_create = fake.create

    async def slow_create(*args):
        await asyncio.sleep(0.01)  # 書き込みの途中で、もう一方の投稿が割り込めるようにする
        return await real_create(*args)

    fake.create = slow_create
    results = await asyncio.gather(
        board.post("saki", "a", Kind.FYI, [], None),
        board.post("saki", "b", Kind.FYI, [], None),
        return_exceptions=True,
    )
    assert sum(isinstance(r, Refused) for r in results) == 1
    assert sum(1 for p in fake.posts if p.author == "saki") == RATE_HOUR


async def test_duplicate_recipients_are_merged(board, fake):
    await board.refresh()
    await board.post("saki", "x", Kind.FYI, ["茜", "茜さん", "akane"], None)
    assert fake.posts[-1].text == "#question @akane x"


async def test_own_posts_are_not_marked_read(board, fake):
    own = fake.add("saki", "#fyi 自分")
    await board.refresh()
    assert await board.mark_read("saki", [own.id]) == {"read": 0}
    await board.settle()
    assert fake.read_calls == []


async def test_notice_never_shows_negative_time(board, fake, clock):
    await board.refresh()
    fake.fail = True
    clock.now -= 5           # 時計が少し戻った
    await board.refresh()
    assert board.notice() == "掲示板の新着を0秒確かめられていない"


async def test_thread_learns_names_of_mentioned_users(board, fake, clock):
    root = fake.add("akane", "#fyi 親")
    await board.refresh()
    del board.names["human"]
    fake.add("akane", "#question @human 見てる？", parent=root.id)
    t = await board.thread("saki", root.id, 10)
    assert t["replies"][0]["to"] == ["ヒト"]


async def test_to_lists_other_recipients_for_each_reader(board, fake):
    fake.add("akane", "#question @saki @human 起きてる？")
    await board.refresh()
    saki = board.unread("saki", 1)["posts"][0]
    assert saki["to"] == ["ヒト"] and saki["to_me"] is True
    fake.add("human", "#question @saki @akane 二人とも")
    await board.refresh()
    akane = board.unread("akane", 5)["posts"][-1]
    assert akane["to"] == ["沙希"] and akane["to_me"] is True


async def test_mark_read_returns_before_slow_notification_archiving(board, fake):
    import asyncio

    a = fake.add("human", "#question @saki x")
    await board.refresh()
    gate = asyncio.Event()
    real = fake.mark_read

    async def slow(agent, ids):
        await gate.wait()
        await real(agent, ids)

    fake.mark_read = slow
    assert await asyncio.wait_for(board.mark_read("saki", [a.id]), 0.5) == {"read": 1}
    assert fake.read_calls == [] and board.unread("saki", 5)["count"] == 0
    gate.set()
    await board.settle()
    assert fake.read_calls == [("saki", [a.id])]


async def test_unread_to_me_counts_all_unread_not_just_returned(board, fake, clock):
    for i in range(6):
        fake.add("human", f"#fyi {i}", at=T0 + i)
    fake.add("akane", "#question @saki 最後", at=T0 + 10)
    await board.refresh()
    got = board.unread("saki", 2)
    assert got["count"] == 7 and got["to_me"] == 1 and len(got["posts"]) == 2
