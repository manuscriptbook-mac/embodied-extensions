# コンパニオン本体への組み込み

embodied-extensions は、コンパニオン本体（embodied-claude、embodied-agy など）に寄生する形で動く。
そのため本体の側にも、少し手を入れる必要がある。ここには、embodied-extensions を使うために
本体へ当てるものを、コンパニオンごとにまとめている。

MCP の設定例は [`sense-mcp/README.md`](../sense-mcp/README.md) にある。

## 当てるものの 2 種類

| 種類 | 対象 | 置き方 |
|---|---|---|
| パッチ | 本体の git が管理しているファイル（コード、`*.sample.*` など） | `<コンパニオン>/patches/` に `git format-patch` の形式で置く。当てる本体のコミットは `patches/BASE` に書く。上位の不具合の修正（上位で直ったら外す）と、embodied-extensions のための改造（当て続ける）は、別のパッチに分ける |
| 追記手順 | 利用者が書き換える前提の手元のファイル（本体では git 管理外） | パッチにはしない。`<コンパニオン>/README.md` に「こう追記してください」を書く |

追記手順の対象になる、手元のファイルの例:

- `desires.conf`、`schedule.conf`（`*.sample.conf` から作る設定）
- `autonomous-action.sh`（`autonomous-action.sample.sh` から作り、各自で書き換えて使う）
- 人格と手引きのファイル（embodied-claude の `.claude/CLAUDE.md`、`.claude/senses.md`、embodied-agy の `.agents/GEMINI.md`）

これらは利用者ごとに中身が違う。なので diff ではなく、「どこに、何を足すか」で書く。
文言は例として示す。コンパニオンの口調に合わせて変えてよい。

## コンパニオンごとの手順

- [embodied-claude](embodied-claude/README.md)
- [embodied-agy](embodied-agy/README.md)
