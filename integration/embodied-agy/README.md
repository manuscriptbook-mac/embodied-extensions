# embodied-agy への組み込み

MCP の設定は [`sense-mcp/README.md`](../../sense-mcp/README.md) を見てください。ここには、本体に当てるパッチと、手元のファイルへの追記手順をまとめます。
方針は [`integration/README.md`](../README.md) にあります。

## パッチ（`patches/`）

本体の git が管理しているファイルへの変更です。当てる本体のコミットは `patches/BASE` にあります。
0001 と 0002 は `BASE` に単独で当たります。0001 は 0002 より先に当ててください。0003 は 0002 の上に当たります。

| パッチ | 種類 | 中身 |
|---|---|---|
| `0001-desire-system-fix-identity_coherence-set-point-and-t.patch` | 上位の不具合の修正。上位で直ったら外す | `identity_coherence` のセットポイントを 0.9 から 0.3 に直す（`desire_updater.py` と `kernel-mcp` の `allostasis.py`。[lifemate-ai/embodied-agy#2](https://github.com/lifemate-ai/embodied-agy/issues/2)）。タイムゾーンのない記憶の時刻を `DESIRE_TIMEZONE` の現地時刻として読み、最新の充足記録を解釈した時刻で選ぶ。テストを `.env` から切り離す（[lifemate-ai/embodied-agy#3](https://github.com/lifemate-ai/embodied-agy/issues/3)） |
| `0002-desire-system-record-partial-satisfaction-for-embodi.patch` | embodied-extensions のための改造。当て続ける | `satisfy_desire` を `partially_satisfied` で呼んだとき、`partial_keywords` で証拠を記録する。そうすると欲求は 0 まで下がらず、`DESIRE_PARTIAL_SATISFACTION_FLOOR` までしか下がらない。`check_rooms` で部屋の空気や外の気温を確かめたとき（`observe_room` / `look_outside`）に使う |
| `0003-desire-system-let-words-on-the-board-partly-satisfy-.patch` | embodied-extensions のための改造。当て続ける | `miss_companion`（「〈人〉に会いたい」）に `partial_keywords` を足す。掲示板で相手の言葉を読んだとき（#11）に使う |

当てる・戻す（本体のリポジトリの直下で）:

```bash
P=../embodied-extensions/integration/embodied-agy/patches
git apply $P/0001-*.patch $P/0002-*.patch $P/0003-*.patch      # 当てる（コミットはしない）
git apply -R $P/0003-*.patch $P/0002-*.patch $P/0001-*.patch   # 戻す（逆の順）
```

上位で #2 と #3 が直ったら、すべて戻してから上位を取り込み（`git pull`）、0002 と 0003 だけを当て直します。
0002 や 0003 が当たらなくなったら、新しい上位に合わせて作り直し、`BASE` を更新してください。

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
