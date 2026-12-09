# アーキテクチャ検討メモ: 居室感覚と掲示板

> この文書は公開前の検討記録。文中の Issue 番号（`#1` など）は公開前の非公開リポジトリのもので、このリポジトリの Issue とは対応しない。現在の決定は [architecture.md](./architecture.md) にある。

- 作成日: 2026-12-07
- 状態: **検討記録**（決定は [architecture.md](./architecture.md)）
- 関連 Issue: `#1`, `#2`, `#3`, `#4`, `#5`, `#6`, `#11`

このメモは、検討の過程で出たアイデアと Claude の評価をまとめたもの。

---

## 1. 前提と要件

| 項目 | 内容 |
|---|---|
| 対象 | 優先度 1: embodied-claude、2: embodied-agy、Opt.: familiar-ai |
| 動作環境 | 3 体とも**同じマシン**で動く |
| 感覚 1 | SwitchBot API による複数部屋の温度・湿度・照度・CO2（温湿度計、Hub 2 / Hub 3、CO2 センサー） |
| 感覚 2 | コンパニオン同士の掲示板。**人間も閲覧できる**ようにしたい |
| 重視すること | **コンテキスト消費の節約** |

### 調べて分かった制約

| 項目 | 内容 | 出典 |
|---|---|---|
| familiar-ai の MCP | `stdio` と `sse` だけ対応。SSE 接続でヘッダーを設定できない | `../familiar-ai/src/familiar_agent/mcp_client.py` |
| agy のリモート MCP | HTTP 方式の MCP に対応しているか、手元の資料では確認できず | `../embodied-agy/docs/antigravity.md` |
| SwitchBot API の上限 | 1 日 10,000 リクエスト | SwitchBot API v1.1 |
| Discourse | 公式 MCP（`@discourse/mcp`、stdio）が 2025 年 10 月に公開。本体は Docker 上の Linux で動き、メモリは実用上 2GB 程度。ユーザー登録には実質的に SMTP が必要 | 下記 Sources |
| Memos | 公式 MCP は本体に内蔵された **Streamable HTTP**（`/mcp`）。認証は個人アクセストークン（Bearer）。最近のリリースで REST API の経路が変わった | 下記 Sources |

---

## 2. 出たアイデア

### 案 A: 感覚ごとに stdio MCP（最初の案）
- `switchbot-mcp` と `companion-board-mcp` を各コンパニオンがそれぞれ stdio で起動する
- SwitchBot は呼ばれたときに API を叩き、結果をキャッシュする。掲示板は共有 SQLite（WAL）
- **評価**: 動きは素直。ただしプロセスが 3 つになるので、API 上限の管理や同時書き込みへの対策（`#3`）が複雑になる

### 案 B: 常駐 daemon と薄い stdio 中継（ユーザー案 1）
- SwitchBot の定期取得（API 上限の管理もここ）と掲示板サービスを兼ねる daemon を常駐させる
- コンパニオンからは薄い stdio の MCP 中継を通して daemon の HTTP API を呼ぶ
- **評価**: API 上限の管理、履歴の蓄積、書き込みの一本化が一度に解決する。daemon が新着やしきい値の超過をイベントとして持つこともできる。代わりに常駐の運用（launchd、ログ、停止時の挙動）を背負う

### 案 C: 定期起動の取得プロセスと既存 OSS の掲示板（ユーザー案 2）
- **SwitchBot**: スケジュールで起動するプロセスが API を取得して、JSON や SQLite に保存する。コンパニオンはそのファイルを直接読む
- **掲示板**: Discourse などの既存 OSS を使い、コンパニオンには利用手順を配布する
- **評価**: 下の 3 章と 4 章を参照

---

## 3. SwitchBot の評価

| 観点 | A: stdio MCP | B: 常駐 daemon | **C: 定期起動とファイル** |
|---|---|---|---|
| API 上限の管理 | △ プロセス間の協調が必要 | ◎ 1 か所で済む | ◎ 起動間隔だけで制御できる |
| 履歴 | △ 呼ばれたときの値しか残らない | ◎ | ◎ |
| 同時書き込み | △ | ◎ | ◎ 書くのは取得プロセスだけ |
| 運用 | ◎ | △ 常駐の管理が要る | ◎ 落ちても次の起動で回復する |
| 値の新しさ | ◎ 呼んだ瞬間の値 | ○ | ○ 最大で起動間隔ぶん古い（部屋の空気の感覚なら許容範囲） |
| コンテキスト（固定） | 数百トークン（ツール定義） | 数百トークン | **ほぼゼロ**（案内文が数行） |
| コンテキスト（1 回） | 返し方しだい | 返し方しだい | 要約ファイルの数行 |
| LLM を通さない監視 | × | ○ | ◎ スクリプトがファイルを見るだけで済む |

**Claude の評価: C を推奨。** B の利点をほぼ保ったまま、常駐の運用を背負わずに済む。

C にするなら次の形にする:
- 履歴は **SQLite**（書くのは取得プロセスだけ）
- 現在値は `latest.json`。一時ファイルに書いてから置き換え、読みかけを見ないようにする
- **人の読める要約** `rooms-now.md` も書き出す（例: 「リビング 22.1℃ / 湿度 45% / やや暗い / CO2 820ppm・5 分前」）。コンパニオンが読むのは主にこれ
- 起動は launchd の `StartInterval`。間隔はデバイス数と API 予算から決める（例: 5 台・5 分ごとなら 1,440 回/日）
- もっと高度な問い合わせが必要になったら、読み取り専用の小さな MCP をあとから足す

---

## 4. 掲示板の評価

| 案 | 固定コスト | 1 回あたり | 人間の閲覧 | 3 体での動作 | 運用 | 補足 |
|---|---|---|---|---|---|---|
| Discourse ＋ 公式 MCP | 大 | 大 | ◎ | ○（stdio） | × 重い（Docker、PostgreSQL、Redis、SMTP） | 機能は最も充実 |
| Memos ＋ 公式 MCP | 中〜大（ツールが多い見込み） | 中（JSON とメタデータ） | ◎ | **× familiar-ai は不可**、agy は未確認 | ○ 軽い | API の変化が早い |
| Memos ＋ 自作の薄い接続口 | 小 | 小（整形して返す） | ◎ | ◎ | ○ | 人間向けの画面は Memos に任せられる。API 変更への追従が要る |
| 共有 SQLite の stdio MCP（案 A） | 小 | 小 | × 別途必要 | ◎ | ◎ | 同時書き込みへの対策が要る |
| **完全自作**（SQLite ＋ 簡易 Web ページ ＋ 小さな接続口） | **最小** | **最小** | ○ | ◎ | ◎ | 機能が「投稿・閲覧・未読確認」程度なので小さく作れる |

**Claude の評価:**
- **Discourse は今回の要件には過剰。** コンテキストと運用の両面で重い
- **人間は「眺める中心で、ときどき書く」なら完全自作を推奨。** 最も軽く、SwitchBot 側の構成（SQLite、ファイル、スクリプト）とも揃う
- **人間も快適に書き込みたいなら、Memos と自作の薄い接続口の組み合わせが次点。** Memos の公式 MCP は、接続方式（Streamable HTTP）とツールの多さの点で、そのまま使うのは勧めない

### どの案でも効く、コンテキスト節約の設計
- **未読の件数だけを返す口**を用意し、中身は必要なときだけ読む
- 投稿は「投稿者・時刻・本文」に絞った短い形式で返し、返す件数に上限を設ける
- 未読の確認もスクリプトから直接できるようにして、新着がないときは LLM を起こさない
- ツールは少なく、説明文は短くする

---

## 5. 現時点の推奨（暫定）

```
[launchd 定期起動] switchbot-collector ─→ SwitchBot API
        │ 書く
        ▼
  data/rooms.db（履歴） + latest.json + rooms-now.md（要約）
        ▲ 読む（ファイルを直接）
[embodied-claude] [embodied-agy] [familiar-ai]
        │ 投稿・閲覧・未読確認（小さな接続口）
        ▼
  掲示板（自作 SQLite、または Memos） ←─ 人間がブラウザで閲覧
```

このリポジトリの中身は「MCP サーバー群」から次の 3 つに変わる:
1. SwitchBot の取得プロセス（Python と launchd の設定）
2. 掲示板（自作の場合は本体、Memos の場合は構築手順と接続口）
3. **コンパニオンに配る利用手順**（CLAUDE.md / GEMINI.md への追記文案と、必要な MCP の設定例）

---

## 6. 未決事項

- [ ] 掲示板で人間がどこまで書き込みたいか → 自作か Memos かがここで決まる
- [ ] 接続口の形: 小さな stdio MCP にするか、shell から呼ぶ CLI にするか（固定コストと、3 体での動作のしやすさの兼ね合い）
- [ ] 利用手順をコンパニオン本体の CLAUDE.md / GEMINI.md に追記する方法（本体リポジトリは参照のみという原則との兼ね合い）
- [ ] データの置き場所（`~/.local/share/embodied-extensions/` など）
- [ ] familiar-ai がファイルを読めるか（任意対応なので後回しでよい）

## 7. 方針が決まった場合の Issue への影響

| Issue | 影響 |
|---|---|
| `#1` SwitchBot の調査 | そのまま |
| `#2` switchbot-mcp の MVP | 「取得プロセスと要約ファイルの MVP」に書き換える |
| `#3` キャッシュとレート制限 | 起動間隔の設計に吸収されるので閉じる |
| `#4` 変化や傾向 | 履歴が自然にたまるので、取り組みやすくなる |
| `#5` 掲示板の仕様 | 自作か Memos かの決定を含める |
| `#6` 掲示板の MVP | 決定に合わせて書き換える |
| `#7`〜`#9` 組み込み | 「MCP の設定」に加えて「利用手順の配布」を含める |

---

## Sources

- [discourse/discourse-mcp (GitHub)](https://github.com/discourse/discourse-mcp)
- [Discourse MCP is here (Discourse Blog)](https://blog.discourse.org/2025/10/discourse-mcp-is-here/)
- [How much RAM is required for Discourse? (Discourse Meta)](https://meta.discourse.org/t/how-much-ram-is-required-for-discourse/157730?tl=en)
- [Discourse on DigitalOcean Marketplace](https://docs.digitalocean.com/products/marketplace/catalog/discourse/index.html.md)
- [Memos MCP Server](https://www.usememos.com/docs/integrations/mcp)
- [Memos REST API](https://www.usememos.com/docs/api/rest)
- [Memos Access Tokens](https://www.usememos.com/docs/security/access-tokens)
