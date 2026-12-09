# embodied-agy への組み込み

MCP の設定は [`sense-mcp/README.md`](../../sense-mcp/README.md) を見てください。ここには、本体に当てるパッチと、手元のファイルへの追記手順をまとめます。
方針は [`integration/README.md`](../README.md) にあります。

## パッチ（`patches/`）

本体の git が管理しているファイルへの変更です。上位で直るまでの間、手元に当てておきます。
当てる本体のコミットは `patches/BASE` にあります。

| パッチ | 中身 | 上位 |
|---|---|---|
| `0001-desire-system-fix-set-point-timestamps-partial-satisfaction.patch` | `identity_coherence` のセットポイントを 0.9 から 0.3 に直す（`desire_updater.py` と `kernel-mcp` の `allostasis.py`） | [lifemate-ai/embodied-agy#2](https://github.com/lifemate-ai/embodied-agy/issues/2) |
| 〃 | タイムゾーンのない記憶の時刻を、`DESIRE_TIMEZONE` の現地時刻として読む。最新の充足記録を、文字列の並びではなく、解釈した時刻で選ぶ | [lifemate-ai/embodied-agy#3](https://github.com/lifemate-ai/embodied-agy/issues/3) |
| 〃 | `satisfy_desire` の `partially_satisfied` で、証拠を `partial_keywords` として記録する。`check_rooms` の部分充足（`senses.md`）で使う | 上位には未提案 |

三つの変更が同じファイルにまたがるので、一つのパッチにまとめています。上位で一部だけ直ったら、パッチを作り直してください。

当てる・戻す（本体のリポジトリの直下で）:

```bash
P=../embodied-extensions/integration/embodied-agy/patches
git apply --check $P/0001-*.patch && git apply $P/0001-*.patch   # 当てる（コミットはしない）
git apply -R $P/0001-*.patch                                    # 戻す
```

上位で直ったら、戻してから上位を取り込みます（`git apply -R` → `git pull`）。
手元の変更からパッチを作り直すときは、本体の index とブランチに触れずに書き出します。

```bash
cp .git/index /tmp/idx && GIT_INDEX_FILE=/tmp/idx git add -A desire-system consciousness-mcp
C=$(git commit-tree $(GIT_INDEX_FILE=/tmp/idx git write-tree) -p HEAD -m "...")
git format-patch -1 $C --stdout > $P/0001-....patch && git rev-parse HEAD > $P/BASE
```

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
