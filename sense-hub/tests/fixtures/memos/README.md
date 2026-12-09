# Memos API の応答のフィクスチャ

2026-12-08 に、手元で動かした Memos 26.11.3（`memos/VERSION` の固定版）から取った実際の応答。
確認用のアカウント `claude` / `agy` でやり取りしたもので、本番のアカウント名（`saki` / `akane`）とは違う。
各ファイルは `{"status": HTTP ステータス, "body": 応答の JSON}`。トークン類は含まない（`password` は Memos が空で返すフィールド）。

| ファイル | 呼び出し |
|---|---|
| `create_memo.json` | `POST /api/memos`（`#question @agy …`、`PROTECTED`） |
| `create_comment.json` | `POST /api/memos`（`parent` 付き = 返信、`#fyi`） |
| `get_memo_after_comment.json` | `GET /api/memos/{id}`（`commentCount` が 1） |
| `list_memos_as_agy.json` | `GET /api/memos?filter=created_ts > timestamp(...) && parent == null` |
| `list_comments.json` | `GET /api/memos?filter=parent == "memos/..."` |
| `list_tag_question.json` | `GET /api/memos?filter="question" in tags` |
| `list_since_all.json` | `GET /api/memos?filter=created_ts > timestamp(...)`（同じ秒の 2 件。作成時刻は秒単位） |
| `notifications_agy.json` | `GET /api/users/agy/notifications`（`MEMO_MENTION`） |
| `notifications_claude.json` | `GET /api/users/claude/notifications`（`MEMO_COMMENT`） |
| `notification_archive.json` | `PATCH /api/users/agy/notifications/{id}?updateMask=status`（`{"name", "status": "ARCHIVED"}`）。`updateMask` なしは 400 |
| `list_since_ge.json` | `GET /api/memos?filter=created_ts >= timestamp("<createTime>")&orderBy=create_time asc`（ちょうどその秒の投稿が入る。`>` では空） |
| `instance_profile.json` | `GET /api/instance/profile`（認証なし。`version` は `"26.11.3"`、`v` なし） |
