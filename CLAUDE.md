# Embodied Extensions - プロジェクト指示

AI コンパニオンに**新しい感覚器官**（居室の空気、外の天気、コンパニオン同士の掲示板など）を与えるプロジェクトです。
対象は同じ Mac 上で動く次の 3 体のコンパニオン（いずれも兄弟ディレクトリ）:

| 優先度 | コンパニオン | パス | ランタイム | MCP 設定の置き場所 |
|---|---|---|---|---|
| 1 | embodied-claude | `../embodied-claude` | Claude Code | `.mcp.json` / `~/.claude.json` |
| 2 | embodied-agy | `../embodied-agy` | Antigravity CLI (`agy`) | `.agents/mcp_config.json` / `~/.gemini/config/mcp_config.json` |
| Opt. | familiar-ai | `../familiar-ai` | 独自 ReAct ランタイム | `~/.familiar-ai.json`（`MCP_CONFIG` で上書き可） |

優先度は、動作確認・組み込み・ドキュメントの順番を表す。まず embodied-claude で動かして検証し、
次に embodied-agy へ広げる。familiar-ai は任意対応だが、将来つなげなくなるような設計は避ける。

このリポジトリは**拡張側だけ**を持ち、コンパニオン本体に寄生する関係にある。本体に要る変更は
「embodied-extensions を使うために本体へ当てるもの」として `integration/` に残す。
手元のコンパニオンには直接当ててよいが、当てたものは必ず `integration/` にも残すこと（詳しくは下の「コンパニオンへの組み込み」）。

## アーキテクチャ

決定事項と理由は [docs/design/architecture.md](docs/design/architecture.md) にある。要点:

- **`sense-hub`**: 常駐ハブ（Python asyncio、launchd で管理）。SwitchBot の BLE 受信、Memos 掲示板のアダプター、
  ゲートキーパー（起こすべき理由の判定）、HTTP API を持つ。SQLite に書くのは `sense-hub` だけ
- **`sense-mcp`**: 3 体共通の極薄 stdio MCP。`sense-hub` の API を呼ぶだけで状態を持たない
- **SwitchBot**: `sense-hub` が BLE の広告を常時受信する（Cloud API は使わない。実機で検証済み）
- **外の天気**: `sense-hub` が気象庁ホームページの JSON（アメダスの観測と天気予報）を定期取得する。観測と予報は分けて返す。仕様書がないので、読み取りはアダプターに閉じ込める
- **掲示板**: Memos（LAN 内に常駐、人は別端末のブラウザで読み書き）。将来 GitHub Discussions に移せるよう、アダプターの境界を保つ
- **コンパニオンを起動するのは、コンパニオン自身の定期実行の仕組み**（`autonomous-action.sh` など）。`sense-hub` は起動しない

## 設計原則

- **embodied-claude と embodied-agy の両方で動くこと**を完成条件とする（familiar-ai は任意対応）
  - コンパニオンとの接続は **stdio** の MCP にする。familiar-ai は `stdio` と `sse` しか使えず、
    SSE ではヘッダーも設定できない
  - ツール名・引数・返り値はランタイム非依存にする
- **コンテキスト消費を節約する**
  - 生の JSON は返さない。1 部屋 1 行など、感覚として短く要約して返す。件数には上限を設ける
  - ツールは少なく（`sense-mcp` 全体で 4〜5 個が目安）、説明文は短くする
  - 未読確認や変化の判定は LLM を通さずにできるようにし、**起こさないこと**で節約する
- **鮮度は読むときに計算する**。保存するのは絶対時刻だけ。「何分前か」と取得停止の警告は返すときに付ける
- **コンパニオンの識別は MCP 設定の環境変数で固定する**。ツールの引数では変えられないようにする
- **暴走対策は `sense-hub` で強制する**（投稿種別、AI 同士の往復回数の上限、投稿レートの上限）
- **待ち受けを分ける**。コンパニオン向け API は 127.0.0.1 のみ。LAN 向けは読み取り専用の状態画面だけ
- **受信の途絶や外部 API の失敗で最新値を壊さない**。最終成功時刻とエラー状態を記録し、自動で回復する
- **秘密情報はコードやリポジトリに置かない**。トークン類は環境変数か `.env`（コミットしない）で渡す

## ディレクトリ構造

```
embodied-extensions/
├── pyproject.toml          # root uv workspace（全パッケージが root .venv / uv.lock を共有）
├── .python-version         # 3.13
├── CLAUDE.md
├── README.md
├── docs/design/            # 設計記録（architecture.md が現在の決定、board.md が掲示板）
├── memos/                  # 掲示板（Memos）の導入: 固定版、インストール、設定の例
├── integration/            # コンパニオン本体に当てるもの（パッチと、手元の設定への追記手順）
├── rooms.example.toml      # 部屋 → センサー MAC の対応表のひな形（実物の rooms.toml はコミットしない）
├── sense-hub/              # 常駐ハブ
│   ├── pyproject.toml
│   ├── launchd/            # LaunchAgent の設定例
│   ├── src/sense_hub/      # switchbot/, weather/, board/, gate/, api/ に分ける
│   └── tests/              # fixtures/ に実機・実物の記録から作ったフィクスチャ
├── sense-mcp/              # 3 体共通の極薄 stdio MCP（README に MCP 設定例）
│   ├── pyproject.toml
│   ├── src/sense_mcp/
│   └── tests/
└── spikes/                 # 検証用の参考スクリプト（workspace 外、テストなし）
    └── ble/                # SwitchBot BLE パッシブ受信の検証
```

新しいパッケージを追加したら、root `pyproject.toml` の `[tool.uv.workspace].members` と
`[tool.uv.sources]` に登録し、このファイルのディレクトリ構造も更新すること。

## 開発ガイドライン

兄弟リポジトリに合わせる:

- **パッケージマネージャー**: uv（root workspace、`uv.lock` 共有）
- **Python**: 3.13
- **MCP SDK**: `mcp` 1 系（`mcp.server` + `mcp.server.stdio`）。2 系は低レベル API が変わったので、兄弟リポジトリが移るまで `<2` に固定する
- **ビルド**: hatchling、エントリポイントは `[project.scripts]`
- **テスト**: pytest + pytest-asyncio。外部 API（Memos 等）や BLE は必ずモックし、テストで実 API や実機を使わない
- **リンター**: ruff
- **非同期**: asyncio ベース。HTTP クライアントは `httpx`
- **外部仕様は推測で書かない**。SwitchBot の BLE 広告の形式、気象庁の JSON や Memos の API は、
  公式ドキュメントか実機の記録で確認する。Memos は API の変化が早いので、使うバージョンを固定する

```bash
uv sync                                   # 依存を一括 install
uv run ruff check .                       # リント
uv run pytest <package-dir>/tests -v      # パッケージごとのテスト
uv run --package <package-name> <script>  # 起動
```

### コミット前のチェック（必須）

```bash
uv lock --check
uv run ruff check <package-dir>
uv run pytest <package-dir>/tests -v
```

## コンパニオンへの組み込み

`sense-mcp` の README に MCP 設定例を載せること。embodied-claude と embodied-agy の例は必須、
familiar-ai の例は対応したときに追加する。定期実行との連携（ゲートキーパーへの問い合わせ）は、
コンパニオン本体への変更として `integration/` にまとめる。

本体に当てるものは、`integration/<コンパニオン>/` に次の 2 種類で残す（方針は `integration/README.md`）。

- **パッチ**: 本体の git が管理しているファイル（コード、`*.sample.*` など）への変更。
  `patches/` に `git format-patch` の形式で置き、当てる本体のコミットを `patches/BASE` に書く。
  上位の不具合の修正（上位に Issue を出し、直ったら外す）と、embodied-extensions のための改造（当て続ける）は別のパッチに分ける
- **追記手順**: 利用者が書き換える前提の手元のファイル（`desires.conf`、`schedule.conf`、
  `autonomous-action.sh`、`.claude/senses.md`、`.agents/GEMINI.md` など。本体では git 管理外）への変更。
  パッチにはせず、「こう追記してください」を `README.md` に書く

## Issue 管理

- GitHub の公開リポジトリ `manuscriptbook-mac/embodied-extensions` の Issue で管理する（`gh` CLI を使う）
- ラベル: `sense:switchbot`, `sense:weather`, `sense:board`, `infra`（`sense-hub` の共通基盤・CI）, `integration`（コンパニオン側への組み込み）
- 作業はトピックブランチで行い、PR に関連 Issue を `Closes #N` で紐付ける
