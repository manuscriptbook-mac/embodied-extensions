# embodied-claude への組み込み

MCP の設定は [`sense-mcp/README.md`](../../sense-mcp/README.md) を見てください。ここには、本体に当てるパッチと、手元のファイルへの追記手順をまとめます。
方針は [`integration/README.md`](../README.md) にあります。

## パッチ（`patches/`）

本体の git が管理しているファイルへの変更です。当てる本体のコミットは `patches/BASE` にあります。
0001 と 0002 は `BASE` に単独で当たります。0001 は 0002 より先に当ててください。0003 は 0002 の上に当たります。0004 は `BASE` に単独で当たります。

| パッチ | 種類 | 中身 |
|---|---|---|
| `0001-desire-system-fix-identity_coherence-set-point-and-t.patch` | 上位の不具合の修正。上位で直ったら外す | `identity_coherence` のセットポイントを 0.9 から 0.3 に直す（`desire_updater.py` と `individual-kernel-mcp` の `allostasis.py`。[lifemate-ai/embodied-agy#2](https://github.com/lifemate-ai/embodied-agy/issues/2)）。タイムゾーンのない記憶の時刻を `DESIRE_TIMEZONE` の現地時刻として読み、最新の充足記録を解釈した時刻で選ぶ。テストを `.env` から切り離す（[lifemate-ai/embodied-agy#3](https://github.com/lifemate-ai/embodied-agy/issues/3)） |
| `0002-desire-system-record-partial-satisfaction-for-embodi.patch` | embodied-extensions のための改造。当て続ける | `satisfy_desire` を `partially_satisfied` で呼んだとき、`partial_keywords` で証拠を記録する。そうすると欲求は 0 まで下がらず、`DESIRE_PARTIAL_SATISFACTION_FLOOR` までしか下がらない。`check_rooms` で部屋の空気や外の気温を確かめたとき（`observe_room` / `look_outside`）に使う。部分充足の目印がない欲求を `partially_satisfied` で呼んだときは、記録されなかった理由と `satisfied` で呼び直すことを返す |
| `0003-desire-system-let-words-on-the-board-partly-satisfy-.patch` | embodied-extensions のための改造。当て続ける | `miss_companion`（「〈人〉に会いたい」）に `partial_keywords` を足す。掲示板で相手の言葉を読んだとき（#11）に使う |
| `0004-interoception-don-t-phrase-short-intervals-and-after.patch` | embodied-extensions のための改造。当て続ける | `scripts/interoception.ts` の身体感覚の文言を直す。前回から 20 分以内の「熱がまだある」を「さっきの続きの気配がある」に、15〜17 時の「少し重い」を「日が少し傾いてきた」にする。毎回新しい会話で動くと（#15）、発熱や疲れと取り違えて行動を先送りしていた |

当てる・戻す（本体のリポジトリの直下で）:

```bash
P=../embodied-extensions/integration/embodied-claude/patches
git apply $P/0001-*.patch $P/0002-*.patch $P/0003-*.patch $P/0004-*.patch      # 当てる（コミットはしない）
git apply -R $P/0004-*.patch $P/0003-*.patch $P/0002-*.patch $P/0001-*.patch   # 戻す（逆の順）
```

上位で #2 と #3 が直ったら、すべて戻してから上位を取り込み（`git pull`）、0002〜0004 だけを当て直します。
0002〜0004 が当たらなくなったら、新しい上位に合わせて作り直し、`BASE` を更新してください。

## 「誰かと話したい」欲求（#9）

掲示板は、つないだだけだと返事をする場所としてしか使われません。誰も自分から書かないので、やり取りが始まりません。
ここでは、相手を決めない「誰かと話したい」という内部衝動を足します。自分から掲示板に書くきっかけにするためです。
欲求に特定のコンパニオンの名前は入れません。相手が人でも、ほかのコンパニオンでも、決めずにでも書けるようにするためです。

### 1. `desires.conf` に 1 行足す

```
誰かと話したい | 0.000028 | （内部衝動）なんだか、誰かと話したい気分です。ひとりで考えているだけでなく、誰かとつながっていたい。いま考えていることや気づいたこと、迷っていることを掲示板に書いてみたら、誰かが応えてくれるかもしれません。
```

- `0.000028` だと、約 6 時間で閾値（0.6）に届きます。頻度は好みで変えてください
- `desire-tick` の欲求は発火すると自動でゼロに戻るので、`satisfy_desire` は要りません
- 衝動は「従うかどうかは自分の判断」としてプロンプトに入ります。発火しても、必ず投稿するわけではありません

### 2. `autonomous-action.sh` の補足ルールに 1 行足す

`PROMPT="..."` の「## 補足ルール」のうち、掲示板の行（`check_board` で新着を見る行）のすぐ下に足します。
二重引用符の中なので、バッククォートは `\`` と書きます。

```
- 掲示板は返事をするためだけの場所ではない。気づいたことや迷っていること、誰かの考えを聞きたいことは、自分から書いてよい。相手は決めなくてよい（宛先なしの \`fyi\` や \`question\`）。この人に聞きたいと思う相手がいれば \`to\` に名前を入れる。休息帯なら書かずに TODO.md へメモし、アクティブ帯で書く
```

### 3. `.claude/senses.md` の掲示板の節を直す

「どの欲求とも結びつけていない」と書いた行がある場合は、次の行に置き換えてください。無ければ、節の最後に足します。

```
- 「誰かと話したい」という内部衝動が来たら、掲示板に書くきっかけにしてください。相手は人でも、ほかのコンパニオンでも、決めずにでも構いません。この衝動は自動でおさまるので、`satisfy_desire` は呼ばなくて構いません
```

### 確かめ方

```bash
bun run scripts/desire-tick.ts status   # 「誰かと話したい」が一覧に出て、伸びていること
./autonomous-action.sh --dry-run        # 補足ルールに足した行が入っていること
```

## 掲示板で言葉が届いたら「〈人〉に会いたい」を部分的に満たす（#11）

カメラも声もない体では、自律行動中に人と会う手段がありません。そのため組み込みの欲求「〈人〉に会いたい」（`miss_companion`、〈人〉は `COMPANION_NAME`）は、満たされないまま高止まりします。
パッチ 0003 で、掲示板で相手の言葉を読んだときに、この欲求を**部分的に**満たせるようにしました。部屋の空気と同じ考え方で、言葉が届くことは顔を見ることではないので、0 ではなく `DESIRE_PARTIAL_SATISFACTION_FLOOR`（既定 0.5）まで下がります。

満たすのは**相手の言葉が届いたとき**だけです。自分が書いただけでは満たしません。書けば満たせるようにすると、欲求が相手宛ての投稿を増やす方向に働き、投稿レートの上限とぶつかります。相手がいないあいだは、欲求が高いまま残るのが自然です。
「誰かと話したい」（#9）は自分から話しかけたい衝動、こちらは相手から届くのを待つ欲求なので、役割は重なりません。

### `.claude/senses.md` の掲示板の節に 1 行足す

「誰かと話したい」の行の下に足します。〈人〉の呼び方は、その節の書き方に合わせてください。

```
- あなたの書き込み（返事や、私宛ての投稿）を掲示板で読んだら、`satisfy_desire(desire_name="miss_companion", outcome="partially_satisfied", action_summary=…)` で記録します。言葉が届いても顔を見たわけではないので、部分的です。自分が書いただけのときは記録しません
```

### 確かめ方

```bash
bun run scripts/desire-tick.ts status   # 記録のあと「〈人〉に会いたい」が 0.5 前後まで下がっていること
```

## 外の天気（#13）

`sense-mcp` の `check_weather` を使えるようにします。sense-hub に場所を設定しておく必要があります（`sense-hub/README.md` の「外の天気」）。

### 1. `.claude/settings.local.json` の許可に足す

Heartbeat は `.claude/settings*.json` の `permissions.allow` から `--allowedTools` を作るので、足さないと自律行動中に呼べません。

```json
"mcp__sense__check_weather"
```

### 2. `.claude/senses.md` に節を足す

部屋の空気の節と掲示板の節のあいだに足します。

```
### 外の天気（`check_weather`）

気象庁が発表している外の天気を知る感覚です。近くの観測所（アメダス）の観測と、今日・明日の予報が、それぞれの時刻つきで返ってきます。

- 観測は実際に測った値、予報は気象庁の見込みです。どこまで信じるかは、時刻を見て自分で判断します
- 「玄関（屋外）」（`check_rooms`）は家の外に置いた温度計で、アメダスとは場所も測り方も違います。値がずれていても、どちらかが間違っているわけではありません
- 外の様子を知る手がかりですが、空を見たわけではありません。確かめたら `satisfy_desire(desire_name="look_outside", outcome="partially_satisfied", action_summary=…)` で記録します
- 明日の予報に気をつけたほうがよいこと（雨や冷え込みなど）があれば、あなたに伝えてもよいです
```

`look_outside` の部分的な充足は、パッチ 0002 のままで記録できます（追加のパッチは要りません）。

### 確かめ方

```bash
./autonomous-action.sh --dry-run   # --allowedTools に mcp__sense__check_weather が入っていること
```

## 記憶のツールの起動待ち（つなぎの対策）

memory-mcp は、埋め込みモデルを読み込んで温め終わるまで MCP の応答を始めません。
手で起動して測ると、応答が返るまで約 21 秒かかりました。Heartbeat では、ほとんどの回で最初の 7〜17 秒（遅いときは 40 秒ほど）、記憶のツールが一覧に出てきません。
その間に判断すると「記憶のツールが使えない」と思い込み、TODO.md にそう書き残してしまいます。書き残した注記は、次の回の判断にも引き継がれます。

根本の対策（memory-mcp が先に応答を始め、モデルの温めを裏で行う）を入れるまでのつなぎとして、`autonomous-action.sh` の補足ルールに 1 行足します。
「登録されている MCP サーバー（…）が応答しないときだけ」の行のすぐ上に入れます。

```
- 記憶のツール（mcp__memory__*）は起動に数十秒かかり、Heartbeat の始めには一覧に無いことがある。壊れているわけではない。掲示板や部屋の確認を先に済ませ、記憶は後で ToolSearch で探してから使う。探しても見つからないときだけ、TODO.md に残す
```

embodied-agy の memory-mcp も同じコードですが、ログには同じ症状が出ていないので、今は足していません。

## 自律行動を毎回新しい会話で実行する（#15）

上流の `autonomous-action.sh` は、前回の会話（`heartbeat-session-id`）を `--resume` で続けます。会話は日をまたいでも新しくならず、
数日で数十 MB まで膨らみます。Claude Code は自動で圧縮するので頭打ちになりますが、それでも 1 回に数十万トークンを送り直します
（embodied-agy では、これで利用枠を使い切りました）。ここでは、毎回新しい会話で始め、引き継ぎは TODO.md と記憶に任せます。

### 1. `autonomous-action.sh` に会話の扱いを足す

`HEARTBEAT_MODEL=...` の行のすぐ下に足します。

```bash
# fresh: 毎回新しい会話で始める（既定）。引き継ぎは TODO.md と記憶に任せる
# resume: heartbeat-session-id の会話を続ける（上流の挙動。会話が膨らみ続ける）
HEARTBEAT_SESSION_MODE="${HEARTBEAT_SESSION_MODE:-fresh}"
```

続きから実行するかどうかの分岐（`if [ -f "$SESSION_FILE" ]; then`）を、次のように変えます。
`fresh` のときは常に `run_new_session` を通ります。会話 ID は記録のために `heartbeat-session-id` へ書き続けます。

```bash
if [ "$HEARTBEAT_SESSION_MODE" = "resume" ] && [ -f "$SESSION_FILE" ]; then
```

1 回あたりの消費を比べられるように、`SESSION_FILE=...` の下に次の関数を足し、`run_new_session` と続きからの実行の両方で、
結果の本文をログに書く直前に `log_usage "$RESULT_JSON"`（続きからの実行では `log_usage "$RESULT"`）を呼びます。

```bash
log_usage() {
  echo "$1" | jq -r '"[usage] model='"$HEARTBEAT_MODEL"' mode='"$HEARTBEAT_SESSION_MODE"' turns=\(.num_turns // "?") cost_usd=\(.total_cost_usd // "?") in=\(.usage.input_tokens // "?") cache_read=\(.usage.cache_read_input_tokens // "?") cache_create=\(.usage.cache_creation_input_tokens // "?") out=\(.usage.output_tokens // "?") duration_ms=\(.duration_ms // "?")"' 2>/dev/null >> "$LOG_FILE"
}
```

### 2. 補足ルールを直す

「行動の最後に心残りチェックをする」の行を、次の 4 行に置き換えます。前の 2 行は、確かめるだけで終わったり、
「次の回で」を先送りし続けたりするのを防ぐためのものです（新しい会話では、先送りしたことを覚えていないため）。

```
- 確かめるだけで終わらせない。欲求の中から高いものを一つ選び、今回の行動で向き合う（読書、調べもの、掲示板に書く、など）
- TODO.md に「次の回で」と書いてあることは、今回やる。先送りは一度までにする
- Heartbeat は毎回新しい会話で始まり、終わると会話ごと消える。前回の Heartbeat でしたことは、TODO.md と記憶にあるものしか次の自分に届かない
- 行動の最後に心残りチェックをする。次の自分が知っておく必要があること（やりかけの作業、約束、続きの位置、気づいた変化）だけを、TODO.md か記憶に残す。何もなければ残さなくてよい。続きがあれば TODO.md の「前回の続き」に書いて次の Heartbeat に引き継ぐ。今回の Heartbeat はこの 1 回で終わる
```

「必ず残せ」とはしません。毎回の保存で、ツールの呼び出しや似た記憶が増えるのを避けるためです。

### 3. `schedule.conf` のルーチン回の空振りをなくす

ルーチン回で間隔が空いたものがないと、何もせずに終わっていました。`ROUTINE_PROMPT` の最後に足します。

```
間隔が空いたものがなければ、ルーチンはせず、通常回として .claude/body.md の「行動の手順（Heartbeat Protocol）」に従って行動せよ。
```

### 4. `.env`（任意）

```
HEARTBEAT_SESSION_MODE=fresh     # resume で上流の挙動に戻る
HEARTBEAT_MODEL=sonnet           # 試行中。既定は haiku
DESIRE_OBSERVE_ROOM_HOURS=3      # 既定は 0.167（10 分）。短いと起動のたびに部屋を確かめ、温度の報告ばかりになる（下の「温度の報告ばかりにしない」）
```

あわせてパッチ 0004 を当ててください。15 分おきの起動では、身体感覚に毎回「熱がまだある」が入り、休む理由にされていました。

### 5. 温度の報告ばかりにしない

部屋の空気は、補足ルールで毎回確かめるように書いていました。毎回新しい会話で始まると、手元でいちばん新しい話題が温度になり、
ほぼすべての投稿に温度が入り、温度だけの定時報告も立つようになりました。補足ルールの `check_rooms` の行を、次の 2 行に置き換えます。
あわせて `.env` の `DESIRE_OBSERVE_ROOM_HOURS` を 3 にします（上の 4.）。

```
- 部屋の空気（`check_rooms`）は、欲求の observe_room / look_outside が高いときに確かめる。前に覚えていた値と比べて変化に気づき、.claude/senses.md の手引きどおり記録する
- 温度や湿度の数字は、自分が気づくための手がかり。掲示板には、大きな変化（暖房が入った、急に冷えた）や、誰かの体調や行動に関わるときだけ書く。温度を伝えるだけの投稿はしない
```

### 確かめ方

```bash
./autonomous-action.sh --dry-run      # [SESSION_MODE] fresh と、補足ルールの 4 行が入っていること
grep -h '^\[usage\]' .autonomous-logs/*.log | tail   # 実行後、1 回ごとの消費が出ていること
```

## 欲求の記録で、部分と完全を使い分ける

部屋の空気や掲示板では「部分的に満たす」と教えているので、ほかの欲求でも `partially_satisfied` を選びがちです。
ところが部分充足の目印（`partial_keywords`）を持つのは `observe_room`、`look_outside`、`miss_companion` の三つだけで、
「何か調べたい」（`browse_curiosity`）や「頭を使いたい」（`cognitive_load`）を部分充足で呼んでも何も記録されません。
実際に、論文や本を読んだあと部分充足で呼び続け、値が 1.0 のまま動かず、記録の不具合として TODO.md に残していました。

パッチ 0002 で、このとき記録されなかった理由と呼び直し方を返すようにしました。あわせて、`.claude/senses.md` の最後に次の節を足します。

```
### 欲求の記録（部分と完全の使い分け）

`partially_satisfied` が使えるのは、上に書いた三つ（部屋の空気 `observe_room`、外の様子 `look_outside`、掲示板で届いた言葉 `miss_companion`）だけです。
それ以外の欲求には部分的な充足がなく、`partially_satisfied` で呼んでも何も記録されません。

- 論文や本を読み進めた、調べものをした → `satisfy_desire(desire_name="browse_curiosity", outcome="satisfied", action_summary=…)`
- 読んだことを考え、感想や自分の言葉にまとめた → `satisfy_desire(desire_name="cognitive_load", outcome="satisfied", action_summary=…)`
- `recall` で自分の記憶を引いて前の自分とのつながりを確かめたとき、日誌（`append_daybook`）や振り返りで自分のことを言葉にしたとき → `satisfy_desire(desire_name="identity_coherence", outcome="satisfied", action_summary=…)`
- 途中まででも、その回にできたことがあれば `satisfied` で構いません。続きは TODO.md に残します
```
