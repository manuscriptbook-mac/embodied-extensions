# embodied-claude への組み込み

MCP の設定は [`sense-mcp/README.md`](../../sense-mcp/README.md) を見てください。ここには、本体に当てるパッチと、手元のファイルへの追記手順をまとめます。
方針は [`integration/README.md`](../README.md) にあります。

## パッチ（`patches/`）

本体の git が管理しているファイルへの変更です。当てる本体のコミットは `patches/BASE` にあります。
どちらのパッチも `BASE` に単独で当たります。0001 は 0002 より先に当ててください。

| パッチ | 種類 | 中身 |
|---|---|---|
| `0001-desire-system-fix-identity_coherence-set-point-and-t.patch` | 上位の不具合の修正。上位で直ったら外す | `identity_coherence` のセットポイントを 0.9 から 0.3 に直す（`desire_updater.py` と `individual-kernel-mcp` の `allostasis.py`。[lifemate-ai/embodied-agy#2](https://github.com/lifemate-ai/embodied-agy/issues/2)）。タイムゾーンのない記憶の時刻を `DESIRE_TIMEZONE` の現地時刻として読み、最新の充足記録を解釈した時刻で選ぶ。テストを `.env` から切り離す（[lifemate-ai/embodied-agy#3](https://github.com/lifemate-ai/embodied-agy/issues/3)） |
| `0002-desire-system-record-partial-satisfaction-for-embodi.patch` | embodied-extensions のための改造。当て続ける | `satisfy_desire` を `partially_satisfied` で呼んだとき、`partial_keywords` で証拠を記録する。そうすると欲求は 0 まで下がらず、`DESIRE_PARTIAL_SATISFACTION_FLOOR` までしか下がらない。`check_rooms` で部屋の空気や外の気温を確かめたとき（`observe_room` / `look_outside`）に使う |

当てる・戻す（本体のリポジトリの直下で）:

```bash
P=../embodied-extensions/integration/embodied-claude/patches
git apply $P/0001-*.patch $P/0002-*.patch   # 当てる（コミットはしない）
git apply -R $P/0002-*.patch $P/0001-*.patch   # 戻す（逆の順）
```

上位で #2 と #3 が直ったら、両方戻してから上位を取り込み（`git pull`）、0002 だけを当て直します。
0002 が当たらなくなったら、新しい上位に合わせて作り直し、`BASE` を更新してください。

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
