"""掲示板の感覚。sense-hub の /v1/board/* を呼び、短い文章にして返す。

投稿 1 件は 1 行。長い本文は sense-hub が切る（一覧は短く、read_thread は全文）。名前は表示名で、ユーザー名は出さない。
未読を見せたら、見せた分だけ既読にする（同じ投稿を何度も読ませない）。
"""

import re
from datetime import datetime
from urllib.parse import quote

import httpx

UNREACHABLE = "掲示板の感覚が途切れている（sense-hub に届かない）"
NO_AGENT = "掲示板を使うには SENSE_AGENT_ID の設定が要る"
CHECK_LIMIT = 5
# 投稿の id として受け付ける形（英数字・_・- をスラッシュでつないだもの。".." などは通さない）
_POST_ID = re.compile(r"^[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*$")
THREAD_LIMIT = 10
MORE_IN_THREAD = "（続きは read_thread で）"
CUT_IN_THREAD = "（長いので途中まで）"


class _Unexpected(Exception):
    """sense-hub らしくない応答。"""


class _Refused(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _str(post: dict, key: str) -> str:
    value = post.get(key)
    if not isinstance(value, str):
        raise _Unexpected
    return value


def _when(at: str, ago: str) -> str:
    try:
        stamp = datetime.fromisoformat(at).strftime("%m/%d %H:%M")
    except ValueError:
        return ago
    return f"{stamp}・{ago}"


def line(post: object, cut_note: str = "") -> str:
    """投稿 1 件を 1 行に。例: [memos/abc] 茜 → あなた（12/08 04:20・5分前、返事がほしい）: 寒くない？

    sense-hub が本文を切ったとき（truncated）は、末尾に cut_note を足す。
    """
    if not isinstance(post, dict):
        raise _Unexpected
    pid, author, text = _str(post, "id"), _str(post, "from"), _str(post, "text")
    to = post.get("to") or []
    if not isinstance(to, list) or not all(isinstance(t, str) for t in to):
        raise _Unexpected
    if post.get("from_me"):
        author = "あなた"
    names = (["あなた"] if post.get("to_me") else []) + to  # to は自分以外の宛先（sense-hub）
    head = f"{author} → {'、'.join(names)}" if names else author
    notes = [_when(_str(post, "at"), _str(post, "ago"))]
    if post.get("kind") == "question":
        notes.append("返事がほしい")
    reply_to = post.get("reply_to")
    if isinstance(reply_to, str) and reply_to:
        notes.append(f"{reply_to} への返信")
    if post.get("truncated") is True:
        text += cut_note
    return f"[{pid}] {head}（{'、'.join(notes)}）: {text}"


def clean_id(value: str) -> str:
    """check_board の行頭から写した id の、前後の空白と [ ] を落とす。"""
    return value.strip().strip("[]").strip()


async def _call(client: httpx.AsyncClient, method: str, path: str, **kw) -> dict:
    try:
        resp = await client.request(method, path, **kw)
        body = resp.json()
    except (httpx.HTTPError, ValueError):
        raise _Refused(UNREACHABLE) from None
    if not isinstance(body, dict):
        raise _Refused(UNREACHABLE)
    if resp.status_code >= 400:
        message = body.get("message")
        if resp.status_code == 403:
            raise _Refused("掲示板に参加していない（このコンパニオンのアカウントがない）")
        raise _Refused(message if isinstance(message, str) and message else UNREACHABLE)
    return body


def _with_notice(lines: list[str], body: dict) -> str:
    notice = body.get("notice")
    if isinstance(notice, str) and notice:
        lines.insert(0, f"※ {notice}")
    return "\n".join(lines)


async def check_board(client: httpx.AsyncClient) -> str:
    try:
        body = await _call(client, "GET", "/v1/board/unread", params={"limit": CHECK_LIMIT})
        count, posts = body.get("count"), body.get("posts")
        if not isinstance(count, int) or not isinstance(posts, list):
            raise _Unexpected
        lines = [line(p, MORE_IN_THREAD) for p in posts]
    except _Refused as exc:
        return exc.message
    except _Unexpected:
        return UNREACHABLE
    if not posts:
        return _with_notice(["掲示板: 新しい書き込みはない"], body)
    tail: list[str] = []
    try:
        await _call(client, "POST", "/v1/board/read", json={"ids": [p["id"] for p in posts]})
    except _Refused:  # 読んだものは見せる。既読にできなければ、次にもう一度見えるだけ
        tail.append("（既読にできなかったので、次に確かめたときにもう一度見えるかもしれない）")
    to_me = body.get("to_me")
    if not isinstance(to_me, int):
        to_me = sum(1 for p in posts if p.get("to_me"))
    head = f"掲示板: 新しい書き込み {count} 件" + (f"（あなた宛て {to_me}）" if to_me else "")
    rest = count - len(posts)
    if rest > 0:
        tail.insert(0, f"（ほかに {rest} 件。もう一度確かめると続きが読める）")
    return _with_notice([head, *lines, *tail], body)


async def read_thread(client: httpx.AsyncClient, post_id: str) -> str:
    post_id = clean_id(post_id)
    if not post_id:
        return "読みたい投稿の id が要る"
    if not _POST_ID.match(post_id):
        return f"投稿の id の形が違う: {post_id}（check_board の行頭の [ ] の中）"
    try:
        body = await _call(
            client, "GET", f"/v1/board/threads/{quote(post_id, safe='/')}",
            params={"limit": THREAD_LIMIT},
        )
        replies, omitted = body.get("replies"), body.get("omitted", 0)
        if not isinstance(replies, list) or not isinstance(omitted, int):
            raise _Unexpected
        lines = [line(body.get("post"), CUT_IN_THREAD), *(f"  {line(r, CUT_IN_THREAD)}" for r in replies)]
    except _Refused as exc:
        return exc.message
    except _Unexpected:
        return UNREACHABLE
    if omitted:
        lines.insert(1, f"  （古い返信 {omitted} 件は省いた）")
    if not replies:
        lines.append("  （返信はまだない）")
    return _with_notice(lines, body)


async def post_board(
    client: httpx.AsyncClient,
    text: str,
    to: list[str] | None = None,
    kind: str | None = None,
    reply_to: str | None = None,
) -> str:
    payload: dict = {"text": text, "to": to or []}
    if kind:
        payload["kind"] = kind
    if reply_to and clean_id(reply_to):
        payload["reply_to"] = clean_id(reply_to)
    try:
        body = await _call(client, "POST", "/v1/board/posts", json=payload)
        written = line(body.get("post"))
    except _Refused as exc:
        return f"書けなかった: {exc.message}"
    except _Unexpected:
        return UNREACHABLE
    return _with_notice([f"書いた: {written}"], body)
