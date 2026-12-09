"""掲示板の取り込み・既読・投稿・暴走ガード。決めごとは docs/design/board.md。

- 新着はバックエンドから定期的に取り込み、SQLite に写しを持つ（バックエンドが落ちても読める）
- 既読はコンパニオンごとに投稿 ID で持つ（作成時刻が秒単位でも、同じ秒の投稿を取りこぼさない）
- ユーザー名はコンパニオンに覚えさせない。投稿者や宛先は表示名で見せ、宛先は表示名でも受け付ける
- 暴走ガードはここで強制する
"""

import asyncio
import logging
import re
import time
from collections.abc import Callable, Iterable

from ..store import Store
from ..view import age_phrase, elapsed_phrase, iso
from .model import BoardAdapter, BoardError, Kind, Post

log = logging.getLogger("sense_hub.board")

MAX_TEXT = 1000          # 1 投稿の本文の上限（文字）
VIEW_TEXT = 400          # 一覧で返すときの本文の上限（文字）
THREAD_TEXT = 2000       # スレッドで返すときの本文の上限（文字。人が Memos で長く書くこともある）
MAX_LIMIT = 20           # 一度に返す件数の上限
THREAD_AI_RUN = 6        # 人間が書かないまま AI が続けて書ける件数（親の投稿も数える）
RATE_HOUR = 6            # 1 体あたり 1 時間の投稿数
RATE_DAY = 30            # 1 体あたり 1 日の投稿数
_KIND_TAG = re.compile(r"(?<!\S)#(?:fyi|question)(?!\S)")


class Refused(Exception):
    """受け付けない。code は API のエラー、message はコンパニオンに返す短い文章。"""

    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


class Board:
    def __init__(
        self,
        adapter: BoardAdapter,
        store: Store,
        agents: Iterable[str],
        people: Iterable[str] = (),
        *,
        pinned_version: str,
        poll_interval: float = 60.0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.adapter = adapter
        self.store = store
        self.agents = frozenset(agents)
        self.people = tuple(people)
        self.pinned_version = pinned_version
        self.poll_interval = poll_interval
        self._clock = clock
        self.names: dict[str, str] = {}   # ユーザー名 → 表示名（分かったものだけ）
        self.version: str | None = None
        self.last_success_at: float | None = None
        self.last_error: str | None = None
        # 確認から書き込みまでを直列にする（並行した投稿で暴走ガードをすり抜けないように）
        self._post_lock = asyncio.Lock()
        self._background: set[asyncio.Task] = set()  # Memos の通知の既読化（応答を待たせない）

    # --- 取り込み ---

    async def refresh(self) -> int:
        """新着を取り込む。取り込んだ件数を返す。失敗しても例外は出さず、状態に残す。"""
        try:
            if self.version is None:
                await self._check_version()
            await self._learn_names([*self.agents, *self.people])
            posts = await self.adapter.list_since(self.store.latest_post_time())
            await self._learn_names(
                {p.author for p in posts} | {m for p in posts for m in p.mentions}
            )
            added = self.store.save_posts(posts)
        except BoardError as exc:
            if self.last_error != str(exc):
                log.warning("board refresh failed: %s", exc)
            self.last_error = str(exc)
            return 0
        self.last_success_at = self._clock()
        if self.last_error is not None:
            log.info("board refresh recovered")
        self.last_error = None
        if added:
            log.info("board: %d new post(s)", added)
        return added

    async def _check_version(self) -> None:
        self.version = await self.adapter.version()
        if self.version != self.pinned_version:
            log.warning(
                "Memos version %s differs from pinned %s (memos/VERSION)",
                self.version, self.pinned_version,
            )

    async def _learn_names(self, users: Iterable[str]) -> None:
        for user in users:
            if user in self.names:
                continue
            name = await self.adapter.display_name(user)
            if name is not None:
                self.names[user] = name

    # --- 状態 ---

    def notice(self) -> str | None:
        now = self._clock()
        if self.last_success_at is None:
            return "掲示板の新着をまだ確かめられていない" + (
                f"（{self.last_error}）" if self.last_error else ""
            )
        elapsed = max(0.0, now - self.last_success_at)
        if self.last_error is not None or elapsed > 3 * self.poll_interval:
            return f"掲示板の新着を{elapsed_phrase(elapsed)}確かめられていない"
        return None

    def status(self) -> dict:
        return {
            "version": self.version,
            "pinned_version": self.pinned_version,
            "version_ok": self.version == self.pinned_version if self.version else None,
            "last_success_at": iso(self.last_success_at) if self.last_success_at else None,
            "last_error": self.last_error,
            "agents": sorted(self.agents),
            "notice": self.notice(),
        }

    # --- 読む ---

    def check_agent(self, agent: str | None) -> str:
        if agent not in self.agents:
            raise Refused("unknown_agent", "掲示板を使えるコンパニオンとして登録されていない", 403)
        return agent

    def unread(self, agent: str, limit: int) -> dict:
        limit = max(0, min(limit, MAX_LIMIT))
        count, posts = self.store.unread(agent, limit)
        return {
            "count": count,
            "to_me": self.store.unread_counts(agent)["to_me"],  # 返す分だけでなく、未読全体のうち
            "posts": [self.view(p, agent) for p in posts],
            "notice": self.notice(),
        }

    def unread_count(self, agent: str) -> dict:
        return {**self.store.unread_counts(agent), "notice": self.notice()}

    async def mark_read(self, agent: str, post_ids: list[str]) -> dict:
        ids = self.store.unread_ids(agent, post_ids)
        self.store.mark_read(agent, ids, self._clock())
        if ids:  # Memos の通知の既読化は付随的なもの。応答は待たせず、後ろで行う
            task = asyncio.create_task(self._archive(agent, ids))
            self._background.add(task)
            task.add_done_callback(self._background.discard)
        return {"read": len(ids)}

    async def _archive(self, agent: str, ids: list[str]) -> None:
        try:
            await self.adapter.mark_read(agent, ids)
        except BoardError as exc:  # sense-hub 側の既読は保つ
            log.warning("failed to archive notifications for %s: %s", agent, exc)
        except Exception:
            log.exception("archiving notifications crashed for %s", agent)

    async def settle(self, timeout: float | None = None) -> None:
        """後ろで動いている通知の既読化が終わるのを待つ（止めるときとテスト用）。"""
        if self._background:
            await asyncio.wait(set(self._background), timeout=timeout)

    async def thread(self, agent: str, post_id: str, limit: int) -> dict:
        limit = max(1, min(limit, MAX_LIMIT))
        root = await self._root_of(post_id)
        try:
            replies = await self.adapter.replies(root.id)
            self.store.save_posts(replies)
            await self._learn_names({p.author for p in replies} | {m for p in replies for m in p.mentions})
        except BoardError:
            replies = [p for p in self.store.thread_posts(root.id) if p.id != root.id]
        replies = sorted(replies, key=lambda p: p.created_at)
        return {
            "post": self.view(root, agent, THREAD_TEXT),
            "replies": [self.view(p, agent, THREAD_TEXT) for p in replies[-limit:]],
            "omitted": max(0, len(replies) - limit),
            "notice": self.notice(),
        }

    # --- 書く ---

    async def post(
        self, agent: str, text: str, kind: Kind, to: list[str], reply_to: str | None
    ) -> dict:
        text = text.strip()
        if not text:
            raise Refused("empty", "本文が空")
        if len(text) > MAX_TEXT:
            raise Refused("too_long", f"本文が長すぎる（{MAX_TEXT} 文字まで）")
        mentions = list(dict.fromkeys(self.resolve(name, agent) for name in to))
        if agent in mentions:
            raise Refused("self_mention", "自分宛てにはできない")
        if mentions:
            kind = Kind.QUESTION

        async with self._post_lock:
            self._check_rate(agent, self._clock())
            root = None
            if reply_to:
                root = await self._root_of(reply_to)
                await self._check_thread(root)
            try:
                created = await self.adapter.create(
                    agent, kind, mentions, text, root.id if root else None
                )
            except BoardError as exc:
                log.warning("board post failed for %s: %s", agent, exc)
                raise Refused(
                    "board_unavailable", "掲示板に書けなかった（Memos につながらない）", 503
                ) from exc
            self.store.save_posts([created])
        return {"post": self.view(created, agent)}

    def resolve(self, name: str, agent: str | None = None) -> str:
        """宛先（表示名かユーザー名）をユーザー名にする。"""
        key = name.strip().removeprefix("@").removesuffix("さん")
        for user, display in self.names.items():
            if key in (user, display):
                return user
        others = [d for u, d in self.names.items() if u != agent]
        known = "、".join(sorted(others)) or "（まだ分からない）"
        raise Refused("unknown_recipient", f"宛先「{name}」が分からない。書ける相手: {known}")

    def _check_rate(self, agent: str, now: float) -> None:
        for window, limit, label in ((3600, RATE_HOUR, "1 時間"), (86400, RATE_DAY, "1 日")):
            n, oldest = self.store.count_posts_by(agent, now - window)
            if n >= limit:
                at = time.strftime("%H:%M", time.localtime((oldest or now) + window))
                raise Refused(
                    "rate_limited",
                    f"投稿が多すぎる（{label}に {limit} 件まで）。次に書けるのは {at} ごろ",
                    429,
                )

    async def _check_thread(self, root: Post) -> None:
        try:
            replies = await self.adapter.replies(root.id)
            self.store.save_posts(replies)
        except BoardError as exc:
            raise Refused("board_unavailable", "掲示板を確かめられない（Memos につながらない）", 503) from exc
        run = 0
        for p in sorted([root, *replies], key=lambda p: p.created_at):
            run = run + 1 if p.author in self.agents else 0
        if run >= THREAD_AI_RUN:
            raise Refused(
                "thread_limit",
                f"このスレッドは AI だけで {run} 件続いている。人が書くまで返信できない",
                429,
            )

    async def _root_of(self, post_id: str) -> Post:
        post = self.store.get_post(post_id)
        if post is None:
            try:
                post = await self.adapter.get(post_id)
            except BoardError as exc:
                raise Refused("board_unavailable", "掲示板を確かめられない（Memos につながらない）", 503) from exc
            if post is None:
                raise Refused("unknown_post", f"投稿 {post_id} が見つからない", 404)
            self.store.save_posts([post])
        if post.parent_id:  # 返信への返信は、元の投稿への返信にまとめる（1 段だけ）
            return await self._root_of(post.parent_id)
        return post

    # --- 見せ方 ---

    def display(self, user: str) -> str:
        return self.names.get(user, user)

    def view(self, post: Post, agent: str, max_text: int = VIEW_TEXT) -> dict:
        """返す形。本文は改行や空白を詰めてから max_text 文字で切る（保存する本文は切らない）。"""
        text = _KIND_TAG.sub("", post.text)
        for user in post.mentions:
            if user in self.names:
                text = re.sub(rf"(?<![A-Za-z0-9_@])@{re.escape(user)}(?![A-Za-z0-9-])",
                              f"@{self.names[user]}", text)
        text = " ".join(text.split())
        truncated = len(text) > max_text
        if truncated:
            text = text[:max_text] + "…"
        return {
            "id": post.id,
            "from": self.display(post.author),
            "from_me": post.author == agent,
            "by_ai": post.author in self.agents,
            "at": iso(post.created_at),
            "ago": age_phrase(max(0.0, self._clock() - post.created_at)),
            "kind": post.kind.value,
            "to": [self.display(m) for m in post.mentions if m != agent],  # 自分は to_me で表す
            "to_me": agent in post.mentions,
            "reply_to": post.parent_id,
            "text": text,
            "truncated": truncated,
        }
