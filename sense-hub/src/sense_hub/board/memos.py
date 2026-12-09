"""Memos（26.11.3 に固定。memos/VERSION）のアダプター。

API の形は実機で確かめたもの（docs/design/board.md、tests/fixtures/memos/）。
- 投稿はコンパニオンごとの個人用アクセストークンで書く（Memos 上でも本人の投稿になる）
- 公開範囲は毎回 PROTECTED を指定する（省くと PRIVATE になり、ほかのアカウントから読めない）
- 作成時刻は秒単位。新着は created_ts >= で問い合わせる（> だと同じ秒の投稿を取りこぼす）
"""

import re
from collections.abc import Mapping
from datetime import UTC, datetime

import httpx

from .model import BoardError, Kind, Post

PINNED_VERSION = "26.11.3"  # memos/VERSION と同じにする（テストで照合する）
PAGE_SIZE = 100
MAX_NOTIFICATION_PAGES = 10  # 通知の履歴（既読済みも返る）を辿る上限
# 投稿 ID の形。これに合わない ID は Memos に渡さない（別の API へのリクエストや、フィルターの
# 書き換えを防ぐ）
POST_ID = re.compile(r"^memos/[A-Za-z0-9_-]{1,64}$")
_MENTION = re.compile(r"(?<![A-Za-z0-9_@])@([A-Za-z0-9](?:[A-Za-z0-9-]{0,34}[A-Za-z0-9])?)")


def parse_time(value: str) -> float:
    return datetime.fromisoformat(value).timestamp()


def format_time(ts: float) -> str:
    return datetime.fromtimestamp(int(ts), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def mentions_in(text: str) -> tuple[str, ...]:
    seen: list[str] = []
    for name in _MENTION.findall(text):
        if name not in seen:
            seen.append(name)
    return tuple(seen)


def compose(kind: Kind, mentions: list[str], text: str) -> str:
    head = " ".join([f"#{kind.value}", *(f"@{m}" for m in mentions)])
    return f"{head} {text.strip()}"


def to_post(memo: Mapping) -> Post:
    tags = memo.get("tags") or []
    content = memo.get("content") or ""
    mentions = mentions_in(content)
    kind = Kind.QUESTION if "question" in tags or mentions else Kind.FYI
    return Post(
        id=memo["name"],
        author=memo["creator"].removeprefix("users/"),
        created_at=parse_time(memo["createTime"]),
        text=content,
        kind=kind,
        parent_id=memo.get("parent") or None,
        mentions=mentions,
    )


class MemosAdapter:
    def __init__(
        self,
        base_url: str,
        tokens: Mapping[str, str],
        *,
        timeout: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not tokens:
            raise ValueError("トークンが 1 つもない")
        self._tokens = dict(tokens)
        self._reader = min(self._tokens)  # 一覧の取得に使うアカウント（PROTECTED は誰でも読める）
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=timeout, trust_env=False, transport=transport
        )
        self._names: dict[str, str | None] = {}

    async def close(self) -> None:
        await self._client.aclose()

    async def _call(
        self, method: str, path: str, *, agent: str | None = None, ok404: bool = False, **kw
    ) -> dict | None:
        headers = {}
        if agent is not None:
            headers["Authorization"] = f"Bearer {self._tokens[agent]}"
        try:
            resp = await self._client.request(method, path, headers=headers, **kw)
        except httpx.HTTPError as exc:
            raise BoardError(f"Memos につながらない: {type(exc).__name__}") from exc
        if ok404 and resp.status_code == 404:
            return None
        if resp.status_code >= 400:
            raise BoardError(f"Memos が {resp.status_code} を返した: {method} {path}: {resp.text[:200]}")
        try:
            body = resp.json()
        except ValueError as exc:
            raise BoardError(f"Memos の応答が JSON ではない: {method} {path}") from exc
        if not isinstance(body, dict):
            raise BoardError(f"Memos の応答が JSON のオブジェクトではない: {method} {path}")
        return body

    @staticmethod
    def _post(memo: object) -> Post:
        try:
            return to_post(memo)  # type: ignore[arg-type]
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise BoardError(f"Memos の投稿の形が想定と違う: {exc!r}") from exc

    async def _list(self, filter_: str, agent: str | None = None) -> list[Post]:
        posts: list[Post] = []
        token = ""
        while True:
            params: dict[str, str | int] = {"orderBy": "create_time asc", "pageSize": PAGE_SIZE}
            if filter_:
                params["filter"] = filter_
            if token:
                params["pageToken"] = token
            body = await self._call("GET", "/api/memos", agent=agent or self._reader, params=params)
            memos = body.get("memos", [])
            if not isinstance(memos, list):
                raise BoardError("Memos の投稿の一覧の形が想定と違う")
            posts.extend(self._post(m) for m in memos)
            token = body.get("nextPageToken") or ""
            if not token:
                return posts

    async def version(self) -> str:
        body = await self._call("GET", "/api/instance/profile")
        return str(body.get("version", ""))

    async def list_since(self, since: float | None) -> list[Post]:
        filter_ = f'created_ts >= timestamp("{format_time(since)}")' if since is not None else ""
        return await self._list(filter_)

    async def get(self, post_id: str) -> Post | None:
        if not POST_ID.match(post_id):
            return None
        body = await self._call("GET", f"/api/{post_id}", agent=self._reader, ok404=True)
        return self._post(body) if body is not None else None

    async def replies(self, root_id: str) -> list[Post]:
        if not POST_ID.match(root_id):
            return []
        return await self._list(f'parent == "{root_id}"')

    async def create(
        self, author: str, kind: Kind, mentions: list[str], text: str, parent_id: str | None
    ) -> Post:
        payload = {"content": compose(kind, mentions, text), "visibility": "PROTECTED"}
        if parent_id:
            payload["parent"] = parent_id
        if parent_id and not POST_ID.match(parent_id):
            raise BoardError(f"投稿 ID の形が違う: {parent_id!r}")
        body = await self._call("POST", "/api/memos", agent=author, json=payload)
        return self._post(body)

    async def display_name(self, user: str) -> str | None:
        if user not in self._names:
            body = await self._call("GET", f"/api/users/{user}", agent=self._reader, ok404=True)
            self._names[user] = (str(body.get("displayName") or user)) if body is not None else None
        return self._names[user]

    async def mark_read(self, agent: str, post_ids: list[str]) -> None:
        wanted = set(post_ids)
        if not wanted:
            return
        # 通知の一覧は既読済みも返し、filter は効かない（26.11.3）。ページを辿って探す
        token = ""
        for _ in range(MAX_NOTIFICATION_PAGES):
            params: dict[str, str | int] = {"pageSize": PAGE_SIZE}
            if token:
                params["pageToken"] = token
            body = await self._call(
                "GET", f"/api/users/{agent}/notifications", agent=agent, params=params
            )
            for n in body.get("notifications", []):
                if not isinstance(n, dict) or n.get("status") != "UNREAD":
                    continue
                payload = n.get("memoMention") or n.get("memoComment") or {}
                memo, name = payload.get("memo"), n.get("name", "")
                if memo not in wanted or not name.startswith(f"users/{agent}/notifications/"):
                    continue
                await self._call(
                    "PATCH", f"/api/{name}", agent=agent, params={"updateMask": "status"},
                    json={"name": name, "status": "ARCHIVED"},
                )
            token = body.get("nextPageToken") or ""
            if not token:  # 同じ投稿にメンションとコメントの 2 つの通知があり得るので、最後まで辿る
                return
