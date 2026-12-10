"""SQLite への保存。書き込むのは sense-hub だけ。時刻は絶対時刻（UNIX 秒）で持つ。

スキーマの版は PRAGMA user_version で管理し、MIGRATIONS を先頭から順に当てる。
既存のマイグレーションは書き換えず、末尾に足すこと。
"""

import json
import sqlite3
from collections.abc import Iterable
from pathlib import Path

from .board.model import Kind, Post
from .switchbot.decode import Model, Values
from .switchbot.tracker import Reading

MIGRATIONS: list[str] = [
    # 1: SwitchBot の受信履歴（センサーごと・保存間隔ごとの最新値）
    """
    CREATE TABLE switchbot_readings (
        id          INTEGER PRIMARY KEY,
        mac         TEXT    NOT NULL,
        model       TEXT    NOT NULL,
        received_at REAL    NOT NULL,
        temperature REAL,
        humidity    INTEGER,
        light_level INTEGER,
        co2         INTEGER,
        battery     INTEGER,
        rssi        INTEGER
    );
    CREATE INDEX switchbot_readings_mac_time ON switchbot_readings (mac, received_at);
    """,
    # 2: 掲示板の投稿の写しと、コンパニオンごとの既読
    """
    CREATE TABLE board_posts (
        seq        INTEGER PRIMARY KEY,
        id         TEXT    NOT NULL UNIQUE,
        author     TEXT    NOT NULL,
        created_at REAL    NOT NULL,
        text       TEXT    NOT NULL,
        kind       TEXT    NOT NULL,
        parent_id  TEXT,
        mentions   TEXT    NOT NULL
    );
    CREATE INDEX board_posts_time ON board_posts (created_at, seq);
    CREATE INDEX board_posts_author_time ON board_posts (author, created_at);
    CREATE INDEX board_posts_parent ON board_posts (parent_id);
    CREATE TABLE board_reads (
        agent   TEXT NOT NULL,
        post_id TEXT NOT NULL,
        read_at REAL NOT NULL,
        PRIMARY KEY (agent, post_id)
    );
    """,
    # 3: 外の天気の最新値（観測と予報、それぞれ 1 行。値は取得元に依存しない形の JSON）
    """
    CREATE TABLE weather_latest (
        kind       TEXT PRIMARY KEY,
        data       TEXT NOT NULL,
        fetched_at REAL NOT NULL
    );
    """,
]

_POST_COLUMNS = "id, author, created_at, text, kind, parent_id, mentions"


def _post(row: tuple) -> Post:
    pid, author, created_at, text, kind, parent_id, mentions = row
    return Post(pid, author, created_at, text, Kind(kind), parent_id, tuple(json.loads(mentions)))


class Store:
    def __init__(self, path: Path | str) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path))
        self._db.execute("PRAGMA journal_mode=WAL")
        self.migrate()

    def close(self) -> None:
        self._db.close()

    @property
    def schema_version(self) -> int:
        return self._db.execute("PRAGMA user_version").fetchone()[0]

    def migrate(self) -> None:
        version = self.schema_version
        for number, sql in enumerate(MIGRATIONS[version:], start=version + 1):
            try:
                self._db.executescript(f"BEGIN; {sql}; PRAGMA user_version = {number}; COMMIT;")
            except sqlite3.Error:
                if self._db.in_transaction:
                    self._db.rollback()
                raise

    def save_readings(self, readings: list[Reading]) -> None:
        if not readings:
            return
        rows = [
            (
                r.values.mac, r.model.value, r.received_at, r.values.temperature,
                r.values.humidity, r.values.light_level, r.values.co2, r.values.battery, r.rssi,
            )
            for r in readings
        ]
        with self._db:
            self._db.executemany(
                "INSERT INTO switchbot_readings (mac, model, received_at, temperature, humidity,"
                " light_level, co2, battery, rssi) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )

    def latest_readings(self, macs: Iterable[str]) -> list[Reading]:
        """指定したセンサーごとの最後の記録（起動時の読み戻し用）。

        行数が増えても重くならないよう、MAC ごとに (mac, received_at) の索引で 1 行だけ引く。
        """
        rows = []
        for mac in macs:
            row = self._db.execute(
                """
                SELECT mac, model, received_at, temperature, humidity, light_level, co2,
                       battery, rssi
                FROM switchbot_readings WHERE mac = ?
                ORDER BY received_at DESC, id DESC LIMIT 1
                """,
                (mac,),
            ).fetchone()
            if row is not None:
                rows.append(row)
        out = []
        for mac, model, at, temp, hum, light, co2, batt, rssi in rows:
            try:
                m = Model(model)
            except ValueError:
                continue
            values = Values(mac, temp, hum, light, co2, batt)
            out.append(Reading(model=m, values=values, received_at=at, rssi=rssi))
        return out

    # --- 掲示板 ---

    def save_posts(self, posts: Iterable[Post]) -> int:
        """投稿の写しを足す（既にある ID は無視する）。足した件数を返す。"""
        rows = [
            (p.id, p.author, p.created_at, p.text, p.kind.value, p.parent_id, json.dumps(p.mentions))
            for p in posts
        ]
        with self._db:
            before = self._db.total_changes
            self._db.executemany(
                f"INSERT OR IGNORE INTO board_posts ({_POST_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
            return self._db.total_changes - before

    def latest_post_time(self) -> float | None:
        return self._db.execute("SELECT MAX(created_at) FROM board_posts").fetchone()[0]

    def get_post(self, post_id: str) -> Post | None:
        row = self._db.execute(
            f"SELECT {_POST_COLUMNS} FROM board_posts WHERE id = ?", (post_id,)
        ).fetchone()
        return _post(row) if row else None

    def thread_posts(self, root_id: str) -> list[Post]:
        rows = self._db.execute(
            f"SELECT {_POST_COLUMNS} FROM board_posts WHERE id = ? OR parent_id = ?"
            " ORDER BY created_at, seq",
            (root_id, root_id),
        ).fetchall()
        return [_post(r) for r in rows]

    def count_posts_by(self, author: str, since: float) -> tuple[int, float | None]:
        """since 以降の author の投稿の件数と、そのうち最も古い時刻。"""
        n, oldest = self._db.execute(
            "SELECT COUNT(*), MIN(created_at) FROM board_posts WHERE author = ? AND created_at >= ?",
            (author, since),
        ).fetchone()
        return n, oldest

    def unread(self, agent: str, limit: int) -> tuple[int, list[Post]]:
        """agent がまだ読んでいない、ほかの人の投稿の件数と、古い順に limit 件。"""
        where = (
            "FROM board_posts p WHERE p.author != ? AND NOT EXISTS ("
            "SELECT 1 FROM board_reads r WHERE r.agent = ? AND r.post_id = p.id)"
        )
        count = self._db.execute(f"SELECT COUNT(*) {where}", (agent, agent)).fetchone()[0]
        rows = self._db.execute(
            f"SELECT {', '.join('p.' + c.strip() for c in _POST_COLUMNS.split(','))} {where}"
            " ORDER BY p.created_at, p.seq LIMIT ?",
            (agent, agent, limit),
        ).fetchall()
        return count, [_post(r) for r in rows]

    def unread_counts(self, agent: str) -> dict[str, int]:
        """未読の件数と、そのうち agent 宛て・返事がほしいものの件数（SQL で数える）。"""
        count, to_me, questions = self._db.execute(
            "SELECT COUNT(*),"
            " COALESCE(SUM(EXISTS (SELECT 1 FROM json_each(p.mentions) WHERE value = ?)), 0),"
            " COALESCE(SUM(p.kind = 'question'), 0)"
            " FROM board_posts p WHERE p.author != ? AND NOT EXISTS ("
            "SELECT 1 FROM board_reads r WHERE r.agent = ? AND r.post_id = p.id)",
            (agent, agent, agent),
        ).fetchone()
        return {"count": count, "to_me": to_me, "questions": questions}

    def unread_ids(self, agent: str, post_ids: Iterable[str]) -> list[str]:
        """post_ids のうち、写しにあって agent がまだ読んでいない、ほかの人の投稿。"""
        out = []
        for pid in dict.fromkeys(post_ids):
            row = self._db.execute(
                "SELECT 1 FROM board_posts p WHERE p.id = ? AND p.author != ? AND NOT EXISTS ("
                "SELECT 1 FROM board_reads r WHERE r.agent = ? AND r.post_id = p.id)",
                (pid, agent, agent),
            ).fetchone()
            if row:
                out.append(pid)
        return out

    def mark_read(self, agent: str, post_ids: Iterable[str], at: float) -> None:
        with self._db:
            self._db.executemany(
                "INSERT OR IGNORE INTO board_reads (agent, post_id, read_at) VALUES (?, ?, ?)",
                [(agent, pid, at) for pid in post_ids],
            )

    # --- 外の天気 ---

    def save_weather(self, kind: str, data: dict, fetched_at: float) -> None:
        with self._db:
            self._db.execute(
                "INSERT INTO weather_latest (kind, data, fetched_at) VALUES (?, ?, ?)"
                " ON CONFLICT (kind) DO UPDATE SET data = excluded.data, fetched_at = excluded.fetched_at",
                (kind, json.dumps(data, ensure_ascii=False), fetched_at),
            )

    def load_weather(self, kind: str) -> tuple[dict, float] | None:
        row = self._db.execute(
            "SELECT data, fetched_at FROM weather_latest WHERE kind = ?", (kind,)
        ).fetchone()
        if row is None:
            return None
        try:
            data = json.loads(row[0])
        except ValueError:
            return None
        return (data, row[1]) if isinstance(data, dict) else None
