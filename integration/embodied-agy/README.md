# embodied-agy への組み込み

MCP の設定は [`sense-mcp/README.md`](../../sense-mcp/README.md) を見てください。ここには、本体に当てるパッチと、手元のファイルへの追記手順をまとめます。
方針は [`integration/README.md`](../README.md) にあります。

## パッチ（`patches/`）

本体の git が管理しているファイルへの変更です。当てる本体のコミットは `patches/BASE` にあります。
0001 と 0002 は `BASE` に単独で当たります。0001 は 0002 より先に当ててください。0003 は 0002 の上に当たります。0004 は `BASE` に単独で当たります。

| パッチ | 種類 | 中身 |
|---|---|---|
| `0001-desire-system-fix-identity_coherence-set-point-and-t.patch` | 上位の不具合の修正。上位で直ったら外す | `identity_coherence` のセットポイントを 0.9 から 0.3 に直す（`desire_updater.py` と `kernel-mcp` の `allostasis.py`。[lifemate-ai/embodied-agy#2](https://github.com/lifemate-ai/embodied-agy/issues/2)）。タイムゾーンのない記憶の時刻を `DESIRE_TIMEZONE` の現地時刻として読み、最新の充足記録を解釈した時刻で選ぶ。テストを `.env` から切り離す（[lifemate-ai/embodied-agy#3](https://github.com/lifemate-ai/embodied-agy/issues/3)） |
| `0002-desire-system-record-partial-satisfaction-for-embodi.patch` | embodied-extensions のための改造。当て続ける | `satisfy_desire` を `partially_satisfied` で呼んだとき、`partial_keywords` で証拠を記録する。そうすると欲求は 0 まで下がらず、`DESIRE_PARTIAL_SATISFACTION_FLOOR` までしか下がらない。`check_rooms` で部屋の空気や外の気温を確かめたとき（`observe_room` / `look_outside`）に使う。部分充足の目印がない欲求を `partially_satisfied` で呼んだときは、記録されなかった理由と `satisfied` で呼び直すことを返す |
| `0003-desire-system-let-words-on-the-board-partly-satisfy-.patch` | embodied-extensions のための改造。当て続ける | `miss_companion`（「〈人〉に会いたい」）に `partial_keywords` を足す。掲示板で相手の言葉を読んだとき（#11）に使う |
| `0004-interoception-don-t-phrase-short-intervals-and-after.patch` | embodied-extensions のための改造。当て続ける | `scripts/interoception.ts` の身体感覚の文言を直す。前回から 20 分以内の「熱がまだある」を「さっきの続きの気配がある」に、15〜17 時の「少し重い」を「日が少し傾いてきた」にする。毎回新しい会話で動くと（#15）、発熱や疲れと取り違えて行動を先送りしていた |

当てる・戻す（本体のリポジトリの直下で）:

```bash
P=../embodied-extensions/integration/embodied-agy/patches
git apply $P/0001-*.patch $P/0002-*.patch $P/0003-*.patch $P/0004-*.patch      # 当てる（コミットはしない）
git apply -R $P/0004-*.patch $P/0003-*.patch $P/0002-*.patch $P/0001-*.patch   # 戻す（逆の順）
```

上位で #2 と #3 が直ったら、すべて戻してから上位を取り込み（`git pull`）、0002〜0004 だけを当て直します。
0002〜0004 が当たらなくなったら、新しい上位に合わせて作り直し、`BASE` を更新してください。

## 「誰かと話したい」欲求（#9）

考え方は [embodied-claude の同じ節](../embodied-claude/README.md#誰かと話したい欲求9)と同じです。下の文言は、関西弁の口調に合わせた例です。

### 1. `desires.conf` に 1 行足す

```
誰かと話したい | 0.000028 | （内部衝動）なんか、誰かと話したい気分や。ひとりで考えてるだけやなくて、誰かとつながってたい。今考えてることとか気づいたこと、迷ってることを掲示板に書いてみたら、誰か応えてくれるかもしれへん。
```

### 2. `autonomous-action.sh` の補足ルールに 1 行足す

掲示板の行（`check_board` で新着を見る行）のすぐ下に足します。
補足ルールは embodied-claude と同じく標準語なので、同じ行を使います。

```
- 掲示板は返事をするためだけの場所ではない。気づいたことや迷っていること、誰かの考えを聞きたいことは、自分から書いてよい。相手は決めなくてよい（宛先なしの \`fyi\` や \`question\`）。この人に聞きたいと思う相手がいれば \`to\` に名前を入れる。休息帯なら書かずに TODO.md へメモし、アクティブ帯で書く
```

### 3. `.agents/GEMINI.md` の掲示板の節を直す

「どの欲求とも結びつけてへん」と書いた行がある場合は、次の行に置き換えてください。無ければ、節の最後に足します。

```
- 「誰かと話したい」っていう内部衝動が来たら、掲示板に書くきっかけにしてな。相手は人でも、ほかのコンパニオンでも、決めんでもええ。この衝動は勝手におさまるから、`satisfy_desire` は呼ばんでええ
```

### 確かめ方

```bash
bun run scripts/desire-tick.ts status   # 「誰かと話したい」が一覧に出て、伸びていること
./autonomous-action.sh --dry-run        # 補足ルールに足した行が入っていること
```

## 掲示板で言葉が届いたら「〈人〉に会いたい」を部分的に満たす（#11）

考え方は [embodied-claude の同じ節](../embodied-claude/README.md#掲示板で言葉が届いたら人に会いたいを部分的に満たす11)と同じです。パッチ 0003 を当てたうえで、次の行を足します。

### `.agents/GEMINI.md` の掲示板の節に 1 行足す

「誰かと話したい」の行の下に足します。〈名前〉は `COMPANION_NAME` の相手の呼び方に置き換えてください。

```
- 〈名前〉さんの書き込み（返事や、うち宛ての投稿）を掲示板で読んだら、`satisfy_desire(desire_name="miss_companion", outcome="partially_satisfied", action_summary=…)` で記録する。言葉が届いても顔を見たわけやないから、部分的や。自分が書いただけのときは記録せえへん
```

## 自律行動を毎回新しい会話で実行する（#15）

上流の `autonomous-action.sh` は、前回の会話（`heartbeat-session-id`）を `--conversation` で続けます。会話は日をまたいでも新しくならず、
100 回ほどで 40 MB を超え、1 回ごとに送り直す量が増え続けて、利用枠を使い切りました。ここでは、毎回新しい会話で始め、引き継ぎは TODO.md と記憶に任せます。
考え方は [embodied-claude の同じ節](../embodied-claude/README.md#自律行動を毎回新しい会話で実行する15)と同じです。

### 1. `autonomous-action.sh` に会話の扱いを足す

`HEARTBEAT_MODEL=...` の行のすぐ下に足します。

```bash
# fresh: 毎回新しい会話で始める（既定）。引き継ぎは TODO.md と記憶に任せる
# resume: heartbeat-session-id の会話を --conversation で続ける（上流の挙動。会話が膨らみ続ける）
HEARTBEAT_SESSION_MODE="${HEARTBEAT_SESSION_MODE:-fresh}"
```

続きから実行するかどうかの分岐（`if [ -f "$SESSION_FILE" ]; then`）を、次のように変えます。
`fresh` のときは常に新規会話の側を通ります。会話 ID は記録のために `heartbeat-session-id` へ書き続けます。
`--dry-run` の表示（`if [ -f "$SCRIPT_DIR/heartbeat-session-id" ]; then`）も同じ条件にし、`[ROUTINE_MODE]` の下に `echo "[SESSION_MODE] $HEARTBEAT_SESSION_MODE" >> "$LOG_FILE"` を足します。

```bash
if [ "$HEARTBEAT_SESSION_MODE" = "resume" ] && [ -f "$SESSION_FILE" ]; then
```

1 回あたりの消費を比べられるように、`record_result()` の前に次の関数を足し、`record_result` の中の `echo "[status] ..."` の次の行で `log_usage "$RESULT"` を呼びます。
agy の出力 JSON には料金がないので、トークン数と所要時間を残します（項目は `docs/antigravity.md`）。

```bash
log_usage() {
  echo "$1" | jq -r '"[usage] model='"$HEARTBEAT_MODEL"' mode='"$HEARTBEAT_SESSION_MODE"' turns=\(.num_turns // "?") in=\(.usage.input_tokens // "?") cache_read=\(.usage.cache_read_tokens // "?") out=\(.usage.output_tokens // "?") thinking=\(.usage.thinking_tokens // "?") total=\(.usage.total_tokens // "?") duration_s=\(.duration_seconds // "?")"' 2>/dev/null >> "$LOG_FILE"
}
```

### 2. 補足ルールを直す

「行動の最後に心残りチェックをする」の行を、次の 4 行に置き換えます。補足ルールは標準語で書かれているので、embodied-claude と同じ文言です。

```
- 確かめるだけで終わらせない。欲求の中から高いものを一つ選び、今回の行動で向き合う（読書、調べもの、掲示板に書く、など）
- TODO.md に「次の回で」と書いてあることは、今回やる。先送りは一度までにする
- Heartbeat は毎回新しい会話で始まり、終わると会話ごと消える。前回の Heartbeat でしたことは、TODO.md と記憶にあるものしか次の自分に届かない
- 行動の最後に心残りチェックをする。次の自分が知っておく必要があること（やりかけの作業、約束、続きの位置、気づいた変化）だけを、TODO.md か記憶に残す。何もなければ残さなくてよい。続きがあれば TODO.md の「前回の続き」に書いて次の Heartbeat に引き継ぐ。今回の Heartbeat はこの 1 回で終わる
```

### 3. `schedule.conf` のルーチン回の空振りをなくす

`ROUTINE_PROMPT` の最後に足します。

```
間隔が空いたものがなければ、ルーチンはせず、通常回として GEMINI.md の Heartbeat Protocol に従って行動せよ。
```

### 4. `.env`

```
HEARTBEAT_SESSION_MODE=fresh     # resume で上流の挙動に戻る
DESIRE_OBSERVE_ROOM_HOURS=3      # 既定は 0.167（10 分）。短いと起動のたびに部屋を確かめ、温度の報告ばかりになる（下の「温度の報告ばかりにしない」）
```

あわせてパッチ 0004 を当ててください。

### 5. 温度の報告ばかりにしない

部屋の空気は、補足ルールで毎回確かめるように書いていました。毎回新しい会話で始まると、手元でいちばん新しい話題が温度になり、
ほぼすべての投稿に温度が入り、温度だけの定時報告も立つようになりました。補足ルールの `check_rooms` の行を、次の 2 行に置き換えます。
あわせて `.env` の `DESIRE_OBSERVE_ROOM_HOURS` を 3 にします（上の 4.）。

```
- 部屋の空気（`check_rooms`）は、欲求の observe_room / look_outside が高いときに確かめる。前に覚えていた値と比べて変化に気づき、.agents/GEMINI.md の手引きどおり記録する
- 温度や湿度の数字は、自分が気づくための手がかり。掲示板には、大きな変化（暖房が入った、急に冷えた）や、誰かの体調や行動に関わるときだけ書く。温度を伝えるだけの投稿はしない
```

### 確かめ方

```bash
./autonomous-action.sh --dry-run      # [SESSION_MODE] fresh、補足ルールの 4 行、(新規会話) が出ること
grep -h '^\[usage\]' .autonomous-logs/*.log | tail   # 実行後、1 回ごとの消費が出ていること
```

## 欲求の記録で、部分と完全を使い分ける

理由は [embodied-claude の同じ節](../embodied-claude/README.md#欲求の記録で部分と完全を使い分ける)にあります。`.agents/GEMINI.md` の「新しい感覚」の最後（掲示板の節の後）に足します。

```
### 欲求の記録（部分と完全の使い分け）

`partially_satisfied` が使えるのは、上に書いた三つ（部屋の空気 `observe_room`、外の様子 `look_outside`、掲示板で届いた言葉 `miss_companion`）だけや。
ほかの欲求には部分的な充足があらへんから、`partially_satisfied` で呼んでも何も記録されへん。

- 本を読み進めた、調べもんをした → `satisfy_desire(desire_name="browse_curiosity", outcome="satisfied", action_summary=…)`
- 読んだことを考えて、感想や自分の言葉にまとめた → `satisfy_desire(desire_name="cognitive_load", outcome="satisfied", action_summary=…)`
- `recall` で自分の記憶を引いて前のうちとのつながりを確かめたとき、日誌（`append_daybook`）や振り返りで自分のことを言葉にしたとき → `satisfy_desire(desire_name="identity_coherence", outcome="satisfied", action_summary=…)`
- 途中まででも、その回にできたことがあったら `satisfied` でええ。続きは TODO.md に残しとく
```
## 外の天気（#13）

`sense-mcp` の `check_weather` を使えるようにします。sense-hub に場所を設定しておく必要があります（`sense-hub/README.md` の「外の天気」）。
Heartbeat は `--dangerously-skip-permissions` で動くので、許可の設定は要りません。

### `.agents/GEMINI.md` に節を足す

「新しい感覚」の、部屋の空気の節と掲示板の節のあいだに足します。

```
### 外の天気（`check_weather`）

気象庁が発表してる外の天気を知る感覚や。近くの観測所（アメダス）の観測と、今日・明日の予報が、それぞれの時刻つきで返ってくる。

- 観測はほんまに測った値、予報は気象庁の見込みや。どこまで信じるかは、時刻を見て自分で決める
- 「玄関（屋外）」（`check_rooms`）は家の外に置いた温度計で、アメダスとは場所も測り方もちゃう。値がずれてても、どっちかが間違うてるわけやない
- 外の様子を知る手がかりやけど、空を見たわけやない。確かめたら `satisfy_desire(desire_name="look_outside", outcome="partially_satisfied", action_summary=…)` で記録する
- 明日の予報に気ぃつけたほうがええこと（雨や冷え込みとか）があったら、リョウさんに伝えてもええ
```

`look_outside` の部分的な充足は、パッチ 0002 のままで記録できます（追加のパッチは要りません）。
