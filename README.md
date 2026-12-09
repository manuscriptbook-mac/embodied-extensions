# embodied-extensions

AI コンパニオン（[embodied-claude](https://github.com/lifemate-ai/embodied-claude)、
[embodied-agy](https://github.com/lifemate-ai/embodied-agy)、
[familiar-ai](https://github.com/lifemate-ai/familiar-ai)）に新しい感覚器官を与える。

| パッケージ | 役割 | 状態 |
|---|---|---|
| `sense-hub` | 常駐ハブ。SwitchBot（温度・湿度・照度・CO2）の BLE 受信、Memos 掲示板のアダプター、起こすべき理由の判定 | SwitchBot の BLE 受信と、掲示板（Memos）の取り込み・投稿の API まで（ゲートキーパーはまだ） |
| `sense-mcp` | コンパニオン共通の極薄 stdio MCP | 居室（`check_rooms`）と掲示板（`check_board` / `read_thread` / `post_board`） |

構成は [docs/design/architecture.md](docs/design/architecture.md) を参照。
開発方針は [CLAUDE.md](CLAUDE.md) を参照。
