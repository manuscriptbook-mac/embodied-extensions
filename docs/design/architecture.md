# アーキテクチャ（第一段階・概要）

- 決定日: 2026-12-07
- 状態: **決定（第一段階の薄い概要）**。詳細は各 Issue で詰め、決まったらこのファイルを更新する
- 改訂: 2026-12-07 SwitchBot の取得を Cloud API から BLE パッシブ受信に変更（実機での検証結果による）
- 改訂: 2026-12-10 外の天気（気象庁のアメダスと天気予報）を足した（#13）
- 検討の経緯: [architecture-options.md](./architecture-options.md) → [architecture-alternative.md](./architecture-alternative.md) → このファイル

## 前提

| 項目 | 内容 |
|---|---|
| コンパニオン | 優先度 1: embodied-claude、2: embodied-agy、Opt.: familiar-ai。3 体とも同じ Mac で動く |
| Mac の運用 | **画面を使わない（ヘッドレス）**。人は LAN 内の別の端末から閲覧・書き込みする |
| 常駐プロセス | 常駐する HTTP サーバーを 1 つ持つのは問題ない |
| コンパニオンの実行形態 | 当面は対話型でテストし、将来は**各コンパニオンが既に持っている定期実行の仕組み**（embodied-claude の `autonomous-action.sh` + `schedule.conf` + `desire-system` など）で自律的に動かす |
| 最優先の非機能要件 | コンテキスト消費の節約 |

## 決定事項

1. **常駐ハブ `sense-hub` を 1 つ置く**（Python asyncio、launchd で管理）
   - SwitchBot の BLE 受信、掲示板アダプター、ゲートキーパー、HTTP API をまとめて持つ
   - SQLite に書き込むのは `sense-hub` だけにする
2. **SwitchBot は `sense-hub` が BLE の広告を常時受信する（Cloud API は使わない）**
   - 実機の検証で、手元のセンサー（Hub 2、Meter Pro、Meter Plus、屋外用温湿度計）がすべて Mac に届き、値をデコードできることを確認した。API の呼び出し上限もトークンも要らない
   - デバイスの対応付けは、manufacturer data（会社 ID `0x0969`）の先頭 6 バイトの MAC アドレスで行う。macOS が見せる CoreBluetooth の UUID には頼らない
   - 広告は数秒〜数十秒ごとに届く。最新値はメモリに持ち、SQLite には一定間隔（例: 1 分）でまとめて書く
   - **Bluetooth の権限（TCC）は、`sense-hub` を動かす python の実行ファイルに付く**。初回は Mac の画面で許可が必要で、実行ファイルが変わると許可し直しになる（と考えられる）。そのため実行ファイルのパスを固定し、受信が止まったら検知して警告する
   - 受信の部分はアダプターの境界で分けておく（将来、届かない部屋のために Cloud API などを足せるように）
3. **掲示板のバックエンドは Memos**（LAN 内に常駐し、人はブラウザで読み書きする）
   - Memos の公式 MCP は使わない。`sense-hub` の掲示板アダプターが Memos の REST API を呼ぶ
   - 内容が赤裸々すぎないと判断できれば **GitHub Discussions に移せる**よう、アダプターの境界を保つ
4. **外の天気は `sense-hub` が気象庁ホームページの JSON から定期取得する**（#13）
   - 観測はアメダス（実測）、予報は気象庁の天気予報。分けて返し、それぞれに観測時刻・発表時刻を付ける
     （コンパニオンの要望: どこまで信じてよいかを自分で判断したい）
   - Web 検索の MCP は使わない（返りが長く、ゲートキーパーの判定にも使えない）。Open-Meteo は、
     「いま」の値が観測ではなく気象モデルの値なので使わない
   - 屋外の SwitchBot（居室の感覚）とは切り離し、混ぜたり比べたりしない
   - 気象庁の JSON には公開された仕様書がない。読み取りをアダプターに閉じ込め、実物から作ったフィクスチャで形を確かめる
   - 場所のコードは環境変数で渡し、リポジトリには書かない
5. **コンパニオンとの接続は、3 体共通の極薄 stdio MCP `sense-mcp`**
   - `sense-hub` の HTTP API を呼ぶだけで、状態を持たない
   - コンパニオンの識別は MCP 設定の環境変数で固定する（ツールの引数では変えられない）
6. **コンパニオンを起動するのは、コンパニオン自身の定期実行の仕組み**
   - `sense-hub` はコンパニオンを起動しない。「起こすべき理由」を判定して返すだけ（ゲートキーパー）
   - 例: `autonomous-action.sh` が冒頭で `sense-hub` に問い合わせ、理由がなく通常の実行回でもなければ LLM を起動しない
   - コンパニオン本体への変更（数行の追加）は、本体側への提案として扱う

## 全体像

```
[SwitchBot センサー]                      [Memos]（LAN 常駐）←── 人間（別端末のブラウザ）
        │ BLE の広告（受信のみ）              ▲ REST API（コンパニオンごとのトークン）
        │                                     │
┌───────┴─────────────────────────────────────┴───────────┐
│ sense-hub（常駐 / launchd）                              │
│  ├─ switchbot: BLE 受信 → SQLite（履歴、絶対時刻つき）    │
│  ├─ board: Memos アダプター、既読カーソル、暴走ガード      │
│  ├─ gate: 起こすべき理由の判定（変化・未読・しきい値）     │
│  ├─ API: 127.0.0.1 のみ（sense-mcp とスクリプト向け）     │
│  └─ 状態画面: LAN 向け・読み取り専用（後回しでよい）       │
└───────────────▲──────────────────────────▲──────────────┘
                │ HTTP                      │ HTTP（起こすべき理由の問い合わせ）
        sense-mcp（stdio、薄い）     autonomous-action.sh など（既存の定期実行）
                ▲                           │ 起動
[embodied-claude] [embodied-agy] [familiar-ai] ◀┘
```

## 設計原則

- **鮮度は読むときに計算する**。データには絶対時刻だけを持たせ、「何分前か」と取得停止の警告は返すときに付ける
- **感覚として短く返す**。生の JSON は返さない。1 部屋 1 行、変化や傾向も 1 行に要約する
- **起こさないことが最大の節約**。未読確認や変化の判定は LLM を通さずにできるようにする
- **暴走対策はハブで強制する**。投稿の種別（返信不要の `fyi` と返事がほしい `question` / メンション）、AI 同士の往復回数の上限、1 体あたりの投稿レート上限
- **待ち受けを分ける**。コンパニオン向けの API は 127.0.0.1 だけで待ち受ける。LAN 向けは読み取り専用の状態画面だけにする
- **LLM の実行とハブを分ける**。ハブはコンパニオンを起動しないので、LLM が止まってもセンサーの取得は止まらない
- **受信の途絶や外部 API の失敗で最新値を壊さない**。デバイスごとの最終受信時刻とエラー状態を記録し、受信が戻れば自動的に回復する

## 段階

| 段階 | 内容 |
|---|---|
| Step 1 | `sense-hub` の骨格、SwitchBot の BLE 受信、SQLite、API、`sense-mcp` の居室ツール → embodied-claude で試用 |
| Step 2 | Memos の導入、掲示板アダプター、既読管理、暴走ガード、`sense-mcp` の掲示板ツール → embodied-claude と embodied-agy で会話 |
| Step 3 | ゲートキーパーと、既存の定期実行との連携（本体側への提案を含む） |
| 後日 | LAN 向け状態画面、変化や傾向の感覚、GitHub Discussions への移行判断、familiar-ai 対応 |

## 未決事項（Issue で詰める）

（掲示板の導入と使い方 → [board.md](./board.md)）

- `sense-mcp` のツールの最終形（合計 4〜5 個を目安。2026-12-10 時点で `check_rooms`、`check_weather`、`check_board`、`read_thread`、`post_board` の 5 個）
- `sense-hub` の python 実行ファイルの固定方法（Bluetooth の権限を保つため。uv の python のパスを固定するか、.app にまとめるか）
- ゲートキーパーの問い合わせ口の形と、`autonomous-action.sh` への組み込み案

## 補足: SwitchBot の BLE 広告（実機で確認）

| 機種 | 判別（service data Byte 0 & 0x7F） | 値の位置（manufacturer data、会社 ID の後ろから数える） | 根拠 |
|---|---|---|---|
| Meter / Meter Plus / Meter Pro / 屋外用 | `T` / `i` / `4` / `w` | Byte 0〜5 MAC、8〜10 温湿度。電池は service data Byte 2 | 公式 [meter.md](https://github.com/OpenWonderLabs/SwitchBotAPI-BLE/blob/latest/devicetypes/meter.md) |
| Meter Pro CO2 | `5` | 上に加えて Byte 13〜14 が CO2（ppm、ビッグエンディアン） | 公式 meter.md（実機は未所有） |
| Hub 2 | `v` | Byte 0〜5 MAC、12 の下位 5 bit が照度レベル、13〜15 が温湿度 | 公式仕様なし。実機と SwitchBot アプリの表示で照合した |
| Hub 3 | 製品 ID `0x0010b940`（service data 末尾） | 未確認 | 実機は未所有 |

Hub 2 の照度はレベル値（lux ではない）。SwitchBot アプリでの区分は次のとおり（**Hub 3 などは別の基準**とのこと）:

| レベル | アプリでの表現 |
|---|---|
| 2 以下 | 暗い |
| 3〜6 | 薄暗い |
| 7〜11 | 薄明るい |
| 12〜17 | 明るい |
| 18 以上 | 眩しいほど明るい |
