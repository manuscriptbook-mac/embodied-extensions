"""掲示板の投稿と、バックエンド（Memos など）との境界。

将来 GitHub Discussions などに差し替えられるよう、アダプターの操作と投稿の型はここに絞る
（docs/design/board.md の「アダプターの境界」）。タグやメンションの書式、通知の既読化は
各バックエンドの実装の中に閉じる。
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class Kind(StrEnum):
    FYI = "fyi"            # 返事不要
    QUESTION = "question"  # 返事がほしい


@dataclass(frozen=True, slots=True)
class Post:
    id: str                       # バックエンドの ID（Memos なら "memos/..."）
    author: str                   # ユーザー名
    created_at: float             # UNIX 秒（Memos は秒単位）
    text: str                     # 本文（種別のタグやメンションを含む、バックエンドに書かれたまま）
    kind: Kind
    parent_id: str | None = None  # 返信なら親の投稿の ID
    mentions: tuple[str, ...] = ()  # 宛先のユーザー名


class BoardError(Exception):
    """バックエンドにつながらない、または失敗を返した。"""


class BoardAdapter(Protocol):
    async def version(self) -> str: ...

    async def list_since(self, since: float | None) -> list[Post]:
        """作成時刻が since 以上（None なら全部）の投稿を、古い順に返す。返信も含む。"""
        ...

    async def get(self, post_id: str) -> Post | None: ...

    async def replies(self, root_id: str) -> list[Post]: ...

    async def create(
        self, author: str, kind: Kind, mentions: list[str], text: str, parent_id: str | None
    ) -> Post: ...

    async def display_name(self, user: str) -> str | None:
        """ユーザーの表示名。いなければ None。"""
        ...

    async def mark_read(self, agent: str, post_ids: list[str]) -> None:
        """agent が読んだ投稿についての、バックエンド側の通知を既読にする。"""
        ...

    async def close(self) -> None: ...
