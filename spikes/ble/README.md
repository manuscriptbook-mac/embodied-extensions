# spikes/ble: SwitchBot BLE パッシブ受信の検証

BLE パッシブ受信の検証で使った**参考用**のスクリプト。`sense-hub` の実装ではない。
workspace のパッケージには含めず、テストもない。検証結果は [architecture.md](../../docs/design/architecture.md) の補足にまとめてある。

| ファイル | 内容 |
|---|---|
| `scan_raw.py` | SwitchBot の広告（会社 ID `0x0969` / サービス UUID `fd3d`）を、デコードせずに JSONL に記録する |
| `decode.py` | 記録した広告を機種ごとにデコードして、値の範囲と受信の間隔を要約する |
| `blescan-test.plist.example` | LaunchAgent から 1 回だけスキャンし、TCC（Bluetooth 権限）の扱いを確かめるための雛形 |

## 使い方

```bash
cd spikes/ble

# ターミナルから（ターミナルアプリに Bluetooth の権限が必要）
uv run --no-project --python 3.13 --with bleak python scan_raw.py 120 adverts.jsonl
python3 decode.py adverts.jsonl
```

LaunchAgent から確かめる場合:

```bash
uv venv --python 3.13 .venv && uv pip install --python .venv/bin/python bleak
sed "s#/PATH/TO/spikes/ble#$PWD#g" blescan-test.plist.example > /tmp/blescan-test.plist
launchctl bootstrap gui/$(id -u) /tmp/blescan-test.plist   # 初回は Mac の画面に許可ダイアログが出る
cat launchd.out
launchctl bootout gui/$(id -u)/local.embodied-extensions.blescan-test
```

`adverts.jsonl` などの記録には実機の MAC アドレスが入るので、コミットしない（`.gitignore` 済み）。

## 参照した仕様

- [OpenWonderLabs/SwitchBotAPI-BLE](https://github.com/OpenWonderLabs/SwitchBotAPI-BLE): README（機種の判別表、製品 ID）、`devicetypes/meter.md`（温湿度計の広告形式）
- Hub 2 には公式仕様がない。`decode.py` の Hub 2 部分は非公式（pySwitchbot 相当）のオフセット。
  照度レベルが SwitchBot アプリの表示と一致することを確認した
